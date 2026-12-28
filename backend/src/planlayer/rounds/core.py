"""Rounds themselves (ADR 0007, ADR 0008): finding one, its fiscal periods and closed months,
the valid cost centers of a year, the latest actuals, and the round's status, deadline and
planned cost centers."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from sqlalchemy import (
    ColumnElement,
    Connection,
    Engine,
    Select,
    Table,
    case,
    delete,
    func,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert

from planlayer.access import User
from planlayer.domain.periods import (
    closed_months,
    fiscal_year_periods,
)
from planlayer.domain.totals import Placement
from planlayer.domain.workflow import RoundStatus, round_transition
from planlayer.store.schema import (
    ACCOUNT,
    AMOUNT,
    COST_CENTER,
    H_ACCOUNT,
    H_COST_CENTER,
    MODULE_COST_CENTER,
    MODULE_SALES,
    account_set_account,
    account_set_assignment,
    account_total_line,
    closure,
    fact_cost_center,
    fact_sales,
    installation,
    member,
    module_account,
    planning_round,
    round_member,
    version,
    workflow_status,
    workforce_transfer,
)
from planlayer.store.uow import system_rights, unit_of_work
from planlayer.texts import and_list, plural, tr

ComparisonKind = Literal["prior_year_actuals", "actuals", "version", "projection"]


Grain = Literal["month", "quarter"]  # how a round is planned (ADR 0015)


GRAINS: tuple[Grain, ...] = ("month", "quarter")


class NotFoundError(LookupError):
    pass


class RoundError(ValueError):
    """A setup change that can't be made as asked; nothing was changed."""


@dataclass
class RoundRef:
    version_id: int
    code: str
    name: str
    kind: str
    fiscal_year: int
    status: RoundStatus
    deadline: date | None
    grain: Grain = "month"
    # A forecast's last closed month (ADR 0015); None: no month is closed.
    actuals_through: date | None = None


_ROUNDS = select(
    version.c.version_id,
    version.c.code,
    version.c.name,
    version.c.kind,
    planning_round.c.fiscal_year,
    planning_round.c.status,
    planning_round.c.deadline,
    planning_round.c.grain,
    planning_round.c.actuals_through,
).join(planning_round, planning_round.c.version_id == version.c.version_id)


def get_round(
    conn: Connection, code: str, lock: Literal["share", "update"] | None = None
) -> RoundRef:
    query = _ROUNDS.where(version.c.code == code)
    if lock is not None:
        query = query.with_for_update(read=lock == "share", of=planning_round)
    row = conn.execute(query).first()
    if row is None:
        raise NotFoundError(tr("planning round {code} not found", code=code))
    return RoundRef(**row._mapping)


def fiscal_periods(conn: Connection, fiscal_year: int) -> list[date]:
    start = conn.execute(select(installation.c.fiscal_year_start_month)).scalar_one()
    return fiscal_year_periods(fiscal_year, start)


def valid_cost_centers(conn: Connection, fiscal_year: int) -> list[int]:
    """Leaf cost centers valid at some point of the fiscal year."""
    periods = fiscal_periods(conn, fiscal_year)
    return list(
        conn.execute(
            select(member.c.member_id).where(
                member.c.dim_id == COST_CENTER,
                member.c.is_group.is_(False),
                member.c.valid_from.is_(None) | (member.c.valid_from <= periods[-1]),
                member.c.valid_to.is_(None) | (member.c.valid_to >= periods[0]),
            )
        ).scalars()
    )


def _member_id(conn: Connection, dim_id: int, code: str, *, leaf: bool | None = None) -> int:
    query = select(member.c.member_id).where(member.c.dim_id == dim_id, member.c.code == code)
    if leaf is not None:
        query = query.where(member.c.is_group.is_(not leaf))
    found = conn.execute(query).scalar()
    if found is None:
        raise NotFoundError(
            tr("account {code} not found", code=code)
            if dim_id == ACCOUNT
            else tr("member {code} not found", code=code)
        )
    return int(found)


def _version_id(conn: Connection, code: str) -> int:
    found = conn.execute(select(version.c.version_id).where(version.c.code == code)).scalar()
    if found is None:
        raise NotFoundError(tr("version {code} not found", code=code))
    return int(found)


def closed_periods(conn: Connection, r: RoundRef) -> list[date]:
    """The round's closed months (ADR 0015): a forecast's months up to its actuals through."""
    periods = fiscal_periods(conn, r.fiscal_year)
    return periods[: closed_months(periods, r.actuals_through)]


def _check_periods(
    conn: Connection, kind: str, fiscal_year: int, grain: str, actuals_through: date | None
) -> None:
    """A round's grain and closed months as ADR 0015 allows them."""
    if grain not in GRAINS:
        raise RoundError(tr("unknown grain {grain}", grain=grain))
    if actuals_through is None:
        return
    if kind != "forecast":
        raise RoundError(tr("only a forecast closes months"))
    periods = fiscal_periods(conn, fiscal_year)
    if actuals_through not in periods[:-1]:
        raise RoundError(
            tr(
                "actuals through must be a month of the fiscal year before its last, as the "
                "first day of the month"
            )
        )
    if grain == "quarter" and closed_months(periods, actuals_through) % 3:
        raise RoundError(
            tr(
                "a forecast planned by quarter closes whole quarters; plan it by month to "
                "close {count} months",
                count=closed_months(periods, actuals_through),
            )
        )


def start_month(engine: Engine) -> int:
    """The installation's first fiscal month (T-18)."""
    with engine.connect() as conn:
        return int(conn.execute(select(installation.c.fiscal_year_start_month)).scalar_one())


def latest_actuals(engine: Engine, user: User) -> date | None:
    """The latest month holding synced actuals the user may read: what a forecast proposes as
    its actuals through (ADR 0015)."""
    f = fact_cost_center
    with unit_of_work(engine, user) as conn:
        found: date | None = conn.execute(
            select(func.max(f.c.period))
            .join(version, version.c.version_id == f.c.version_id)
            .where(version.c.kind == "actuals", f.c.measure_id == AMOUNT)
        ).scalar()
    return found


def account_scopes(
    conn: Connection, version_id: int, cost_centers: Iterable[int]
) -> dict[int, set[int] | None]:
    """Per cost center, the leaf accounts of its account set: the nearest assignment on it or a
    node above it (ADR 0014). None: no set, every account."""
    ids = list(cost_centers)
    if not ids:
        return {}
    a = account_set_assignment
    nearest: dict[int, tuple[int, int]] = {}
    for cc_id, depth, set_id in conn.execute(
        select(closure.c.descendant_id, closure.c.depth, a.c.set_id)
        .join(a, a.c.member_id == closure.c.ancestor_id)
        .where(
            closure.c.hier_id == H_COST_CENTER,
            closure.c.descendant_id.in_(ids),
            a.c.version_id == version_id,
            a.c.module == MODULE_COST_CENTER,
        )
    ):
        if cc_id not in nearest or depth < nearest[cc_id][0]:
            nearest[cc_id] = (depth, set_id)
    leaves: dict[int, set[int]] = defaultdict(set)
    used = {set_id for _, set_id in nearest.values()}
    if used:
        for set_id, account_id in conn.execute(
            select(account_set_account.c.set_id, closure.c.descendant_id)
            .join(closure, closure.c.ancestor_id == account_set_account.c.account_id)
            .join(member, member.c.member_id == closure.c.descendant_id)
            .where(
                closure.c.hier_id == H_ACCOUNT,
                account_set_account.c.set_id.in_(used),
                member.c.is_group.is_(False),
            )
        ):
            leaves[set_id].add(account_id)
    return {cc: (leaves[nearest[cc][1]] if cc in nearest else None) for cc in ids}


def module_accounts(
    conn: Connection, version_id: int, module: str = MODULE_COST_CENTER
) -> set[int] | None:
    """The leaf accounts of the groups a module plans in the round (ADR 0038). None: the round
    lists no groups, so the module plans the whole chart."""
    listed = select(module_account.c.account_id).where(
        module_account.c.version_id == version_id, module_account.c.module == module
    )
    if conn.execute(listed.limit(1)).first() is None:
        return None
    return set(
        conn.execute(
            select(closure.c.descendant_id)
            .join(member, member.c.member_id == closure.c.descendant_id)
            .where(
                closure.c.hier_id == H_ACCOUNT,
                closure.c.ancestor_id.in_(listed),
                member.c.is_group.is_(False),
            )
        ).scalars()
    )


def line_settings(
    conn: Connection,
    version_id: int,
    account_ids: Iterable[int],
    module: str = MODULE_COST_CENTER,
) -> dict[int, Placement]:
    """Per account, the total line the controller placed it in, on the account or the nearest
    group above it (ADR 0038). Accounts without a setting are left out."""
    ids = list(account_ids)
    if not ids:
        return {}
    t = account_total_line
    nearest: dict[int, tuple[int, Placement]] = {}
    for account_id, depth, line in conn.execute(
        select(closure.c.descendant_id, closure.c.depth, t.c.line)
        .join(t, t.c.account_id == closure.c.ancestor_id)
        .where(
            closure.c.hier_id == H_ACCOUNT,
            closure.c.descendant_id.in_(ids),
            t.c.version_id == version_id,
            t.c.module == module,
        )
    ):
        if account_id not in nearest or depth < nearest[account_id][0]:
            nearest[account_id] = (depth, line)
    return {a: line for a, (_, line) in nearest.items()}


def not_open(status: str) -> str:
    """Why a round that isn't open takes no plan values, in the planner's terms."""
    match status:
        case "setup":
            return tr(
                "the round is still being set up; planners plan once the controller opens it "
                "on the Status page"
            )
    return tr("the round is closed")


def set_round_status(
    engine: Engine, actor: User, code: str, status: RoundStatus, *, unapproved_ok: bool = False
) -> None:
    """Open, close or reopen a round, or take an open one back to setup. Closing with cost
    centers or entities' sales not approved needs ``unapproved_ok``; back to setup only while
    none has started."""
    actor.require_controller()
    with unit_of_work(engine, actor) as conn:
        r = get_round(conn, code, lock="update")
        round_transition(r.status, status)
        # Round-wide questions: every cost center, whatever the controller's own rights reach.
        if (r.status, status) == ("open", "setup"):
            with system_rights(conn, actor=actor.login):
                started = _codes(conn, r.version_id, workflow_status.c.status != "not_started")
                selling = _codes(
                    conn, r.version_id, workflow_status.c.status != "not_started", MODULE_SALES
                )
            if started or selling:
                raise RoundError(
                    tr(
                        "already being planned: {what}; a round goes back to setup only before "
                        "anyone starts",
                        what=_units(started, selling),
                    )
                )
        if status == "closed":
            # No total over fewer people than the minimum stays in a closed round (ADR 0022).
            # Imported here: personnel costs build on rounds.
            from planlayer.personnel import small_groups

            small = small_groups(conn, r.version_id)
            if small:
                raise RoundError(
                    plural(
                        len(small),
                        "{count} cost center has personnel costs of fewer people than the "
                        "minimum; HR charges them to other cost centers first",
                        "{count} cost centers have personnel costs of fewer people than the "
                        "minimum; HR charges them to other cost centers first",
                    )
                )
            # No proposed position transfer stays open in a closed round (E-07).
            with system_rights(conn, actor=actor.login):
                pending_transfers = conn.execute(
                    select(workforce_transfer.c.transfer_id, member.c.code)
                    .join(member, member.c.member_id == workforce_transfer.c.from_cost_center_id)
                    .where(
                        workforce_transfer.c.version_id == r.version_id,
                        workforce_transfer.c.status == "proposed",
                    )
                    .order_by(member.c.code, workforce_transfer.c.transfer_id)
                ).all()
            if pending_transfers:
                codes = sorted({code for _, code in pending_transfers})
                raise RoundError(
                    plural(
                        len(pending_transfers),
                        "{count} position transfer is still proposed ({codes}); decide or cancel "
                        "it before closing the round",
                        "{count} position transfers are still proposed ({codes}); decide or "
                        "cancel them before closing the round",
                        codes=_listed(codes),
                    )
                )
            if not unapproved_ok:
                open_ones: dict[str, list[str]] = {}
                with system_rights(conn, actor=actor.login):
                    for module in (MODULE_COST_CENTER, MODULE_SALES):
                        enabled = set(
                            conn.execute(
                                select(member.c.code)
                                .join(round_member, round_member.c.member_id == member.c.member_id)
                                .where(
                                    round_member.c.version_id == r.version_id,
                                    round_member.c.module == module,
                                    round_member.c.enabled.is_(True),
                                )
                            ).scalars()
                        )
                        approved = _codes(
                            conn, r.version_id, workflow_status.c.status == "approved", module
                        )
                        open_ones[module] = sorted(enabled - set(approved))
                if open_ones[MODULE_COST_CENTER] or open_ones[MODULE_SALES]:
                    raise UnapprovedError(open_ones[MODULE_COST_CENTER], open_ones[MODULE_SALES])
        conn.execute(
            update(planning_round)
            .where(planning_round.c.version_id == r.version_id)
            .values(status=status)
        )


class UnapprovedError(RoundError):
    """Closing a round with cost centers or entities' sales not approved, without saying so is
    intended."""

    def __init__(self, codes: list[str], entities: list[str] | None = None) -> None:
        self.codes = codes
        self.entities = entities or []
        super().__init__(
            tr(
                "not approved: {what}; close anyway to end the round with them as they are",
                what=_units(codes, self.entities),
            )
        )


def _codes(
    conn: Connection, version_id: int, condition: object, module: str = MODULE_COST_CENTER
) -> list[str]:
    return list(
        conn.execute(
            select(member.c.code)
            .join(workflow_status, workflow_status.c.unit_id == member.c.member_id)
            .where(
                workflow_status.c.version_id == version_id,
                workflow_status.c.module == module,
                condition,  # type: ignore[arg-type]
            )
            .order_by(member.c.code)
        ).scalars()
    )


def _listed(codes: list[str], most: int = 5) -> str:
    if len(codes) <= most:
        return ", ".join(codes)
    return plural(
        len(codes) - most,
        "{codes} and {count} more",
        "{codes} and {count} more",
        codes=", ".join(codes[:most]),
    )


def _units(cost_centers: list[str], entities: list[str]) -> str:
    """What is planned by them: "3 cost centers (CC1, CC2, CC3) and the sales of DE"."""
    what: list[str] = []
    if cost_centers:
        what.append(
            plural(
                len(cost_centers),
                "{count} cost center ({codes})",
                "{count} cost centers ({codes})",
                codes=_listed(cost_centers),
            )
        )
    if entities:
        what.append(tr("the sales of {entities}", entities=_listed(entities)))
    return and_list(what)


# Workflow statuses whose plan values a save may clear; others are locked (submitted, approved).
EDITABLE = ("not_started", "in_progress")


@dataclass
class ClearedCostCenter:
    code: str
    name: str
    cells: int
    # The cost center's workflow status, or "disabled": not planned in the round. Values on a
    # cost center not in EDITABLE stay locked; it must be reopened first.
    status: str


class ClearingError(RoundError):
    """A save in an open round that clears plan values: not confirmed, or on cost centers whose
    values are locked. Nothing was changed."""

    def __init__(self, cells: int, cost_centers: list[ClearedCostCenter]) -> None:
        self.cells = cells
        self.cost_centers = cost_centers
        locked = [c for c in cost_centers if c.status not in EDITABLE]
        if locked:
            message = plural(
                len(locked),
                "the save clears plan values on {count} cost center that is submitted, approved "
                "or not planned ({codes}); reopen it first",
                "the save clears plan values on {count} cost centers that are submitted, approved "
                "or not planned ({codes}); reopen them first",
                codes=_listed([c.code for c in locked]),
            )
        else:
            message = plural(
                cells,
                "the save clears {count} plan value ({codes}); confirm to clear it",
                "the save clears {count} plan values ({codes}); confirm to clear them",
                codes=_listed([c.code for c in cost_centers]),
            )
        super().__init__(message)


@dataclass
class Clearing:
    """Plan values a setup change clears (ADR 0014): on accounts marked not planned, outside an
    account set or the module's accounts, in months a forecast closes. In a round in setup they
    are values the controller carried over or prepared, cleared without asking. In an open round
    planners entered them: they are cleared only when the controller confirmed it, and only on
    cost centers whose values aren't locked; ``check`` refuses otherwise and says what the change
    clears. Every cost center's values count, not only those the controller's own rights reach.
    The clearing is part of the save's change batch, so the change log records it."""

    r: RoundRef
    actor: str
    confirmed: bool = False
    # The cells to clear, each by its module and unit first, then the rest of the fact's key.
    cells: set[tuple[str, int, *tuple[object, ...]]] = field(default_factory=set)

    def clear(
        self, conn: Connection, condition: ColumnElement[bool], f: Table = fact_cost_center
    ) -> None:
        """Clear the values of the fact table ``f`` (amounts, hours, workforce or sales values)
        that ``condition`` selects."""
        where = (f.c.version_id == self.r.version_id) & condition
        module = MODULE_SALES if f is fact_sales else MODULE_COST_CENTER
        unit_col = f.c.dim_entity if f is fact_sales else f.c.dim_cost_center
        with system_rights(conn, actor=self.actor):
            if self.r.status == "setup":
                conn.execute(delete(f).where(where))
                return
            rest = ("version_id", unit_col.name)
            key = [c for c in f.primary_key.columns if c.name not in rest]
            for row in conn.execute(select(unit_col, *key).where(where)):
                self.cells.add((module, row[0], f.name, *row[1:]))
            # Cleared now on the units that allow it, so the rest of the save sees the
            # round as it will be; ``check`` rolls the save back when it may not stay.
            conn.execute(delete(f).where(where, unit_col.in_(self._editable(module))))

    def _editable(self, module: str) -> Select[tuple[int]]:
        m, w = round_member, workflow_status
        return (
            select(m.c.member_id)
            .outerjoin(
                w,
                (w.c.version_id == m.c.version_id)
                & (w.c.module == m.c.module)
                & (w.c.unit_id == m.c.member_id),
            )
            .where(
                m.c.version_id == self.r.version_id,
                m.c.module == module,
                m.c.enabled.is_(True),
                func.coalesce(w.c.status, "not_started").in_(EDITABLE),
            )
        )

    def check(self, conn: Connection) -> None:
        if not self.cells:
            return
        by_module: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
        for cell in self.cells:
            by_module[cell[0]][cell[1]] += 1
        m, w, rm = member, workflow_status, round_member
        cost_centers: list[ClearedCostCenter] = []
        with system_rights(conn, actor=self.actor):
            for module, per_unit in by_module.items():
                rows = conn.execute(
                    select(
                        m.c.member_id,
                        m.c.code,
                        m.c.name,
                        case(
                            (func.coalesce(rm.c.enabled, False).is_(False), "disabled"),
                            else_=func.coalesce(w.c.status, "not_started"),
                        ),
                    )
                    .outerjoin(
                        w,
                        (w.c.version_id == self.r.version_id)
                        & (w.c.module == module)
                        & (w.c.unit_id == m.c.member_id),
                    )
                    .outerjoin(
                        rm,
                        (rm.c.version_id == self.r.version_id)
                        & (rm.c.module == module)
                        & (rm.c.member_id == m.c.member_id),
                    )
                    .where(m.c.member_id.in_(per_unit))
                    .order_by(m.c.code)
                ).all()
                cost_centers.extend(
                    ClearedCostCenter(code, name, per_unit[unit], status)
                    for unit, code, name, status in rows
                )
        if self.confirmed and all(c.status in EDITABLE for c in cost_centers):
            return
        raise ClearingError(len(self.cells), cost_centers)


def set_deadline(engine: Engine, actor: User, code: str, deadline: date | None) -> None:
    actor.require_controller()
    with unit_of_work(engine, actor) as conn:
        r = get_round(conn, code, lock="update")
        conn.execute(
            update(planning_round)
            .where(planning_round.c.version_id == r.version_id)
            .values(deadline=deadline)
        )


def set_member_enabled(engine: Engine, actor: User, code: str, cc_code: str, enabled: bool) -> None:
    """Plan a cost center in the round or stop planning it, as the setup's list of planned cost
    centers does: forwarding values leave it while it is still planned, then the forwardings
    are recomputed (ADR 0018)."""
    actor.require_controller()
    # Imported here: forwarding builds on this module.
    from planlayer.forwarding import recompute, release

    with unit_of_work(engine, actor) as conn:
        r = get_round(conn, code, lock="update")
        if r.status == "closed":
            raise RoundError(tr("the round is closed; reopen it to change its setup"))
        cc_id = _member_id(conn, COST_CENTER, cc_code, leaf=True)
        if not enabled:
            release(conn, r, {cc_id})
        stmt = pg_insert(round_member).values(
            version_id=r.version_id, module=MODULE_COST_CENTER, member_id=cc_id, enabled=enabled
        )
        conn.execute(
            stmt.on_conflict_do_update(
                index_elements=list(round_member.primary_key.columns),
                set_={"enabled": stmt.excluded.enabled},
            )
        )
        recompute(conn, r)


def rounds(engine: Engine) -> list[RoundRef]:
    with engine.connect() as conn:
        rows = conn.execute(
            _ROUNDS.order_by(planning_round.c.fiscal_year.desc(), version.c.code)
        ).all()
    return [RoundRef(**r._mapping) for r in rows]
