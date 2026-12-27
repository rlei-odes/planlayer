"""The app store's invariants (F-07): rules every installation's data keeps, each a check that
returns what breaks it. `planlayer check` runs them; CI runs them on test data, each with a
fixture that must make it fail.

They run in one transaction as the system user, so row-level security hides nothing, and roll
back: the checks that recompute stored values (personnel costs, forwardings, capacity credits,
FTE and headcount from positions) and compare change nothing. Those take the round's locks
while they run, as a save would.

What the database enforces on every write is not repeated here: the lock triggers refuse writes
in a closed round or a submitted cost center (tests: test_rounds, test_workflow), and the
spreads tie to the year total by construction (tests/golden, test_spreading). The signs: values
are natural-positive in the app store (T-7), shown and compared in the sheet's signs, so revenue
above plan is a favourable deviation (test_invariants); the published output follows the sign
convention (test_publish)."""

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CTE,
    ColumnElement,
    Connection,
    Engine,
    Select,
    Table,
    and_,
    any_,
    except_,
    exists,
    func,
    insert,
    or_,
    select,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import array

from planlayer import access, forwarding
from planlayer.capacity import common as capacity_common
from planlayer.capacity.credits import _write_credits
from planlayer.domain.workflow import EDITABLE
from planlayer.personnel.common import module_on
from planlayer.personnel.costs import recompute as recompute_personnel
from planlayer.rounds import RoundRef, fiscal_periods, get_round
from planlayer.store import security
from planlayer.store.schema import (
    AMOUNT,
    BASE_LAYER,
    capex_item,
    check_run,
    closure,
    credit_account,
    fact_capacity,
    fact_cost_center,
    fact_sales,
    fact_workforce,
    goal,
    goal_contribution,
    goal_investment,
    hier_edge,
    hierarchy,
    initiative,
    member,
    planning_round,
    version,
    workforce_position,
)
from planlayer.store.uow import system_rights, unit_of_work
from planlayer.texts import mark, tr
from planlayer.workflow import statuses_of
from planlayer.workforce import common as workforce_common
from planlayer.workforce.positions import write_rollup

LIMIT = 20  # violations listed per check; the count is always complete

Finder = Callable[[Connection, str], list[str]]


@dataclass(frozen=True)
class Check:
    name: str
    rule: str  # what holds when nothing is found
    find: Finder  # the violations, one line each
    hint: str  # what to do about a violation


@dataclass(frozen=True)
class Result:
    check: Check
    violations: list[str]


# --- Structure ------------------------------------------------------------------------------------

FACTS: dict[str, Table] = {
    "fact_cost_center": fact_cost_center,
    "fact_capacity": fact_capacity,
    "fact_workforce": fact_workforce,
}


def _grain(conn: Connection, schema: str) -> list[str]:
    out = []
    for name, table in FACTS.items():
        grain = [c.name for c in table.primary_key.columns]
        stored = conn.execute(
            text("""
            SELECT array(
                SELECT a.attname FROM unnest(k.conkey) WITH ORDINALITY u(n, i)
                JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = u.n ORDER BY i)
            FROM pg_constraint k
            WHERE k.conrelid = CAST(:table AS regclass) AND k.contype = 'p'
            """),
            {"table": f"{schema}.{name}"},
        ).scalar()
        if stored != grain:
            out.append(f"{name}: primary key {stored or 'missing'}, the grain is {grain}")
    return out


def _unplaced(conn: Connection, schema: str) -> list[str]:
    m, h, e = member, hierarchy, hier_edge
    rows = conn.execute(
        select(h.c.code, m.c.code)
        .join(m, m.c.dim_id == h.c.dim_id)
        .where(~exists().where(e.c.hier_id == h.c.hier_id, e.c.member_id == m.c.member_id))
        .order_by(h.c.code, m.c.code)
    )
    return [f"{mc} is not placed in the hierarchy {hc}" for hc, mc in rows]


def _reached() -> CTE:
    """Each member placed, with its path from a root; a member in a circle is never reached."""
    e = hier_edge
    roots = select(e.c.hier_id, e.c.member_id, array([e.c.member_id]).label("path")).where(
        e.c.parent_id.is_(None)
    )
    reached = roots.cte("reached", recursive=True)
    step = (
        select(e.c.hier_id, e.c.member_id, reached.c.path.op("||")(e.c.member_id))
        .join(reached, and_(reached.c.hier_id == e.c.hier_id, e.c.parent_id == reached.c.member_id))
        .where(~(e.c.member_id == any_(reached.c.path)))
    )
    return reached.union_all(step)


def _circles(conn: Connection, schema: str) -> list[str]:
    e, h, m = hier_edge, hierarchy, member
    reached = _reached()
    rows = conn.execute(
        select(h.c.code, m.c.code)
        .select_from(e)
        .join(h, h.c.hier_id == e.c.hier_id)
        .join(m, m.c.member_id == e.c.member_id)
        .where(
            ~exists().where(reached.c.hier_id == e.c.hier_id, reached.c.member_id == e.c.member_id)
        )
        .order_by(h.c.code, m.c.code)
    )
    return [f"{mc} in {hc} reaches no root: its parents run in a circle" for hc, mc in rows]


def _closure(conn: Connection, schema: str) -> list[str]:
    """The closure table holds exactly the ancestor paths the edges give."""
    reached = _reached()
    step = (
        func.unnest(reached.c.path)
        .table_valued("ancestor_id", with_ordinality="i")
        .render_derived()
        .lateral()
    )
    paths = (
        select(
            reached.c.hier_id,
            step.c.ancestor_id,
            reached.c.member_id.label("descendant_id"),
            (func.cardinality(reached.c.path) - step.c.i).label("depth"),
        )
        .select_from(reached.join(step, true()))
        .distinct()
    )
    c = closure
    stored = select(c.c.hier_id, c.c.ancestor_id, c.c.descendant_id, c.c.depth)
    out = []
    for kind, rows in (
        ("missing", conn.execute(except_(paths, stored))),
        ("extra", conn.execute(except_(stored, paths))),
    ):
        out += [
            f"closure {kind}: hierarchy {hid}, ancestor {a}, descendant {d}, depth {n}"
            for hid, a, d, n in rows
        ]
    return sorted(out)


# --- Plan values ----------------------------------------------------------------------------------


def _rounds(conn: Connection) -> list[RoundRef]:
    codes = conn.execute(
        select(version.c.code)
        .join(planning_round, planning_round.c.version_id == version.c.version_id)
        .order_by(version.c.code)
    ).scalars()
    return [get_round(conn, code) for code in codes]


def _periods(conn: Connection, schema: str) -> list[str]:
    """Plan values only in the round's fiscal year; on cost centers and the workforce, not in a
    forecast's closed months, which show actuals (ADR 0015)."""
    out = []
    for r in _rounds(conn):
        periods = fiscal_periods(conn, r.fiscal_year)
        for name, table in (*FACTS.items(), ("fact_sales", fact_sales)):
            f = table
            outside: ColumnElement[bool] = f.c.period.not_in(periods)
            if r.actuals_through is not None and table is not fact_capacity:
                outside = or_(outside, f.c.period <= r.actuals_through)
            for period, n in conn.execute(
                select(f.c.period, func.count())
                .where(f.c.version_id == r.version_id, f.c.layer_id == BASE_LAYER, outside)
                .group_by(f.c.period)
                .order_by(f.c.period)
            ):
                out.append(f"{r.code}: {n} {name} value(s) in {period:%Y-%m}, not an open month")
    return out


Cell = tuple[int, int, date, Decimal]  # cost center, account, period, amount


def _cells(conn: Connection, accounts: set[int], r: RoundRef) -> set[Cell]:
    """The round's cost center values on ``accounts``."""
    f = fact_cost_center
    return {
        (cc, a, p, v)
        for cc, a, p, v in conn.execute(
            select(f.c.dim_cost_center, f.c.dim_account, f.c.period, f.c.amount).where(
                f.c.version_id == r.version_id, f.c.dim_account.in_(accounts)
            )
        )
    }


def _codes(conn: Connection, ids: set[int]) -> dict[int, str]:
    return dict(
        conn.execute(select(member.c.member_id, member.c.code).where(member.c.member_id.in_(ids)))
        .tuples()
        .all()
    )


def _writable(r: RoundRef) -> bool:
    return r.status in ("setup", "open")


def _personnel(conn: Connection, schema: str) -> list[str]:
    """Personnel costs stored are what the positions, pay and rules give: a recompute of the
    whole round changes nothing."""
    out = []
    for r in _rounds(conn):
        if not _writable(r) or not module_on(conn, r.version_id):
            continue
        with conn.begin_nested() as nested:
            changed = recompute_personnel(conn, r, "system", by_hr=True)
            nested.rollback()
        names = _codes(conn, changed)
        out += [
            f"{r.code}: personnel costs of {names[cc]} are not current" for cc in sorted(changed)
        ]
    return out


def _forwardings(conn: Connection, schema: str) -> list[str]:
    """Forwarded charges and credits stored are what the forwardings give: recomputing them
    changes nothing."""
    out = []
    for r in _rounds(conn):
        if not _writable(r):
            continue
        defs = forwarding._definitions(conn, r.version_id)
        if not defs:
            continue
        accounts = {d.charge_id for d in defs.values()} | {d.credit_id for d in defs.values()}
        before = _cells(conn, accounts, r)
        with conn.begin_nested() as nested:
            forwarding.recompute(conn, r)
            after = _cells(conn, accounts, r)
            nested.rollback()
        differ = {cell[0] for cell in before ^ after}
        names = _codes(conn, differ)
        out += [
            f"{r.code}: forwarded values on {names[cc]} are not current" for cc in sorted(differ)
        ]
    return out


def _editable(conn: Connection, r: RoundRef, ccs: set[int]) -> list[int]:
    """The cost centers a recompute may write: the others are locked by their status."""
    statuses = statuses_of(conn, r.version_id, ccs)
    return sorted(cc for cc in ccs if statuses.get(cc) in EDITABLE)


def _rows(conn: Connection, query: Select[Any]) -> set[tuple[Any, ...]]:
    return {tuple(row) for row in conn.execute(query)}


def _capacity_credits(conn: Connection, schema: str) -> list[str]:
    """Credits stored on productive cost centers are their hours x rates: recomputing them
    changes nothing."""
    f = fact_cost_center
    out = []
    for r in _rounds(conn):
        if not _writable(r):
            continue
        for cc in _editable(conn, r, capacity_common.productive(conn, r.version_id)):
            credits = select(f.c.dim_account, f.c.period, f.c.amount).where(
                f.c.version_id == r.version_id,
                f.c.layer_id == BASE_LAYER,
                f.c.measure_id == AMOUNT,
                f.c.dim_cost_center == cc,
                f.c.dim_account.in_(select(credit_account.c.account_id)),
            )
            before = _rows(conn, credits)
            with conn.begin_nested() as nested:
                _write_credits(conn, capacity_common._plain_context(conn, r, cc))
                after = _rows(conn, credits)
                nested.rollback()
            if before != after:
                name = _codes(conn, {cc})[cc]
                out.append(f"{r.code}: capacity credits of {name} are not current")
    return out


def _workforce_rollup(conn: Connection, schema: str) -> list[str]:
    """FTE and headcount stored for a round planned by positions are what its positions give:
    rolling them up again changes nothing."""
    f = fact_workforce
    out = []
    for r in _rounds(conn):
        if not _writable(r) or workforce_common.mode_of(conn, r.version_id) != "positions":
            continue
        ccs = set(
            conn.execute(
                select(workforce_position.c.cost_center_id).where(
                    workforce_position.c.version_id == r.version_id
                )
            ).scalars()
        ) | set(
            conn.execute(
                select(f.c.dim_cost_center).where(f.c.version_id == r.version_id)
            ).scalars()
        )
        for cc in _editable(conn, r, ccs):
            values = select(
                f.c.measure_id, f.c.dim_staff_type, f.c.dim_staff_category, f.c.period, f.c.amount
            ).where(
                f.c.version_id == r.version_id,
                f.c.layer_id == BASE_LAYER,
                f.c.dim_cost_center == cc,
            )
            before = _rows(conn, values)
            with conn.begin_nested() as nested:
                write_rollup(conn, workforce_common._plain_context(conn, r, "positions", cc))
                after = _rows(conn, values)
                nested.rollback()
            if before != after:
                name = _codes(conn, {cc})[cc]
                out.append(f"{r.code}: FTE and headcount of {name} are not current")
    return out


def _goal_links(conn: Connection, schema: str) -> list[str]:
    """Contributions and investments that no longer fit their goal (ADR 0042): checked when
    made, they can drift when the sync moves a cost center to another entity or an investment
    to another cost center."""
    g, parent = goal.alias("g"), goal.alias("parent")
    cc, ent, unit = member.alias("cc"), member.alias("ent"), member.alias("unit")
    out = [
        f"{r.fiscal_year} {r.unit}: “{r.title}” contributes to “{r.parent}”"
        + (f" of entity {r.entity}" if r.entity else "")
        for r in conn.execute(
            select(
                g.c.fiscal_year,
                func.coalesce(cc.c.code, unit.c.code).label("unit"),
                g.c.title,
                parent.c.title.label("parent"),
                ent.c.code.label("entity"),
            )
            .select_from(goal_contribution)
            .join(g, g.c.goal_id == goal_contribution.c.goal_id)
            .join(parent, parent.c.goal_id == goal_contribution.c.parent_goal_id)
            .outerjoin(cc, cc.c.member_id == g.c.cost_center_id)
            .outerjoin(unit, unit.c.member_id == g.c.entity_id)
            .outerjoin(ent, ent.c.member_id == parent.c.entity_id)
            .where(
                or_(
                    g.c.kind != "strategic",
                    g.c.cost_center_id.is_(None),
                    parent.c.entity_id.is_(None),
                    g.c.fiscal_year != parent.c.fiscal_year,
                    cc.c.entity_code.is_distinct_from(ent.c.code),
                )
            )
            .order_by(g.c.fiscal_year, func.coalesce(cc.c.code, unit.c.code), g.c.title)
        )
    ]
    out += [
        f"{r.fiscal_year} {r.unit}: “{r.title}” contributes to initiative {r.code}"
        for r in conn.execute(
            select(
                g.c.fiscal_year,
                unit.c.code.label("unit"),
                g.c.title,
                initiative.c.code,
            )
            .select_from(goal_contribution)
            .join(g, g.c.goal_id == goal_contribution.c.goal_id)
            .join(initiative, initiative.c.initiative_id == goal_contribution.c.initiative_id)
            .join(unit, unit.c.member_id == func.coalesce(g.c.cost_center_id, g.c.entity_id))
            .where(
                or_(
                    g.c.kind != "strategic",
                    g.c.fiscal_year < initiative.c.first_year,
                    g.c.fiscal_year > func.coalesce(initiative.c.last_year, g.c.fiscal_year),
                )
            )
            .order_by(g.c.fiscal_year, unit.c.code, g.c.title)
        )
    ]
    item_cc = member.alias("item_cc")
    wrong_unit = or_(
        and_(g.c.cost_center_id.is_not(None), g.c.cost_center_id != capex_item.c.cost_center_id),
        and_(g.c.entity_id.is_not(None), item_cc.c.entity_code.is_distinct_from(unit.c.code)),
    )
    out += [
        f"{r.round}: investment “{r.name}” of {r.cc} serves “{r.title}” of {r.unit}"
        for r in conn.execute(
            select(
                version.c.code.label("round"),
                capex_item.c.name,
                item_cc.c.code.label("cc"),
                g.c.title,
                unit.c.code.label("unit"),
            )
            .select_from(goal_investment)
            .join(capex_item, capex_item.c.item_id == goal_investment.c.item_id)
            .join(item_cc, item_cc.c.member_id == capex_item.c.cost_center_id)
            .join(g, g.c.goal_id == goal_investment.c.goal_id)
            .join(
                unit,
                unit.c.member_id == func.coalesce(g.c.cost_center_id, g.c.entity_id),
            )
            .join(planning_round, planning_round.c.version_id == capex_item.c.version_id)
            .join(version, version.c.version_id == capex_item.c.version_id)
            .where(
                or_(
                    wrong_unit,
                    planning_round.c.fiscal_year != g.c.fiscal_year,
                    capex_item.c.project_id.is_not(None),
                )
            )
            .order_by(version.c.code, item_cc.c.code, capex_item.c.name)
        )
    ]
    return out


CHECKS: list[Check] = [
    Check(
        mark("row-level security"),
        mark("row-level security applies to the app: no policy skipped, every scoped table has it"),
        security.problems,
        mark(
            "Give the app a role without superuser or BYPASSRLS, as the install script creates it; "
            "a table's security switched off: re-enable and force it with the DBA."
        ),
    ),
    Check(
        # Translators: name of a data check: one value per cell in the fact tables
        mark("fact grain"),
        mark("each fact table's primary key is its grain: one value per cell"),
        _grain,
        mark("The table was changed outside Planlayer: restore its primary key with the DBA."),
    ),
    Check(
        # Translators: name of a data check: every member has its place in the hierarchies
        mark("placed"),
        mark("every member is placed in each hierarchy of its dimension"),
        _unplaced,
        mark("Sync the master data again; place a manual member on the Master data page."),
    ),
    Check(
        # Translators: name of a data check: no hierarchy runs in a circle
        mark("no circles"),
        mark("every member reaches a root of its hierarchy"),
        _circles,
        mark("Correct the parent on the Master data page or in the source, then sync."),
    ),
    Check(
        # Translators: name of a data check on the hierarchies' closure table, a database term
        mark("closure"),
        mark("the closure table holds exactly the paths the hierarchy gives"),
        _closure,
        mark("Sync the master data again: the sync rebuilds the paths."),
    ),
    Check(
        mark("open periods"),
        mark("plan values only in the round's open months"),
        _periods,
        mark("Only a change outside Planlayer leaves these: report them with the round's code."),
    ),
    Check(
        mark("personnel costs"),
        mark("stored personnel costs equal a recompute"),
        _personnel,
        mark(
            "Save the round's pay rules again (Personnel, Rules): that recomputes every cost "
            "center."
        ),
    ),
    Check(
        mark("forwardings"),
        mark("stored forwarded values equal a recompute"),
        _forwardings,
        mark("Save one of the round's forwardings again: that recomputes all of them."),
    ),
    Check(
        mark("capacity credits"),
        mark("stored capacity credits equal hours x rates"),
        _capacity_credits,
        mark(
            "Change a line's rate on the cost center's capacity sheet and back: that writes its "
            "credits again."
        ),
    ),
    Check(
        mark("workforce from positions"),
        mark("stored FTE and headcount equal a roll-up of the positions"),
        _workforce_rollup,
        mark(
            "Edit one of the cost center's positions and undo it: that rolls its figures up again."
        ),
    ),
    Check(
        mark("goal links"),
        mark("a goal's contributions and investments fit its entity, cost center and year"),
        _goal_links,
        mark("Open the goal on the Goals page and correct its contributions or investments."),
    ),
]


CHECK_LOCK = 2041  # advisory lock class: one run of the checks at a time


class ChecksRunning(Exception):
    """Another run of the checks holds the lock."""


class _Discard(Exception):
    """Ends the checks' transaction by rolling it back."""


def run(engine: Engine, schema: str, checks: list[Check] | None = None) -> list[Result]:
    """Every check (or those given), in one transaction rolled back at the end. One run at a
    time per app schema: the recompute checks hold a round's locks while they run."""
    results = []
    try:
        with unit_of_work(engine, access.system_user(engine)) as conn, system_rights(conn):
            free = conn.execute(
                select(func.pg_try_advisory_xact_lock(CHECK_LOCK, func.hashtext(schema)))
            ).scalar_one()
            if not free:
                raise ChecksRunning(tr("the checks are running already"))
            for check in checks or CHECKS:
                results.append(Result(check, check.find(conn, schema)))
            raise _Discard
    except _Discard:
        pass
    return results


@dataclass(frozen=True)
class Found:
    """A check's outcome as a run keeps it."""

    name: str
    rule: str
    hint: str
    count: int
    first: list[str]  # the first LIMIT


@dataclass(frozen=True)
class Stored:
    started_at: datetime
    finished_at: datetime
    actor: str  # the login, or "system" for the schedule
    found: list[Found]

    @property
    def problems(self) -> int:
        return sum(f.count for f in self.found)


def run_and_record(engine: Engine, schema: str, actor: str) -> Stored:
    """Run every check and keep the run: what the Checks page shows until the next one."""
    started = datetime.now(UTC)
    results = run(engine, schema)
    stored = Stored(
        started,
        datetime.now(UTC),
        actor,
        [
            Found(r.check.name, r.check.rule, r.check.hint, len(r.violations), r.violations[:LIMIT])
            for r in results
        ],
    )
    with unit_of_work(engine, access.system_user(engine)) as conn:
        conn.execute(
            insert(check_run).values(
                started_at=stored.started_at,
                finished_at=stored.finished_at,
                actor=actor,
                results=[asdict(f) for f in stored.found],
            )
        )
    return stored


def latest(engine: Engine) -> Stored | None:
    with unit_of_work(engine, access.system_user(engine)) as conn:
        row = conn.execute(select(check_run).order_by(check_run.c.id.desc()).limit(1)).first()
    if row is None:
        return None
    return Stored(row.started_at, row.finished_at, row.actor, [Found(**f) for f in row.results])


def report(results: list[Result]) -> str:
    """One line per check, its violations below it (the first LIMIT, then how many more)."""
    lines = []
    for r in results:
        n = len(r.violations)
        lines.append(f"{'ok' if n == 0 else 'FAILED':6} {r.check.name}: {r.check.rule}")
        lines += [f"         {v}" for v in r.violations[:LIMIT]]
        if n > LIMIT:
            lines.append(f"         ... and {n - LIMIT} more")
    failed = sum(1 for r in results if r.violations)
    lines.append(f"{len(results) - failed} of {len(results)} checks hold")
    return "\n".join(lines)
