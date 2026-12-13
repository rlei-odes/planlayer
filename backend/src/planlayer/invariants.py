"""The app store's invariants (F-07): rules every installation's data keeps, each a check that
returns what breaks it. `planlayer check` runs them; CI runs them on test data, each with a
fixture that must make it fail.

They run in one transaction as the system user, so row-level security hides nothing, and roll
back: the checks that recompute stored values (personnel costs, forwardings) and compare change
nothing. Those take the round's locks while they run, as a save would.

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

from sqlalchemy import (
    CTE,
    ColumnElement,
    Connection,
    Engine,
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
from planlayer.personnel.common import module_on
from planlayer.personnel.costs import recompute as recompute_personnel
from planlayer.rounds import RoundRef, fiscal_periods, get_round
from planlayer.store import security
from planlayer.store.schema import (
    BASE_LAYER,
    check_run,
    closure,
    fact_capacity,
    fact_cost_center,
    fact_sales,
    fact_workforce,
    hier_edge,
    hierarchy,
    member,
    planning_round,
    version,
)
from planlayer.store.uow import system_rights, unit_of_work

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


CHECKS: list[Check] = [
    Check(
        "row-level security",
        "row-level security applies to the app: no policy skipped, every scoped table has it",
        security.problems,
        "Give the app a role without superuser or BYPASSRLS, as the install script creates it; a "
        "table's security switched off: re-enable and force it with the DBA.",
    ),
    Check(
        "fact grain",
        "each fact table's primary key is its grain: one value per cell",
        _grain,
        "The table was changed outside Planlayer: restore its primary key with the DBA.",
    ),
    Check(
        "placed",
        "every member is placed in each hierarchy of its dimension",
        _unplaced,
        "Sync the master data again; place a manual member on the Master data page.",
    ),
    Check(
        "no circles",
        "every member reaches a root of its hierarchy",
        _circles,
        "Correct the parent on the Master data page or in the source, then sync.",
    ),
    Check(
        "closure",
        "the closure table holds exactly the paths the hierarchy gives",
        _closure,
        "Sync the master data again: the sync rebuilds the paths.",
    ),
    Check(
        "open periods",
        "plan values only in the round's open months",
        _periods,
        "Only a change outside Planlayer leaves these: report them with the round's code.",
    ),
    Check(
        "personnel costs",
        "stored personnel costs equal a recompute",
        _personnel,
        "Save the round's pay rules again (Personnel, Rules): that recomputes every cost center.",
    ),
    Check(
        "forwardings",
        "stored forwarded values equal a recompute",
        _forwardings,
        "Save one of the round's forwardings again: that recomputes all of them.",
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
                raise ChecksRunning("the checks are running already")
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
