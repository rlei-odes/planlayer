"""The planning grid for one cost center in a planning round (T-25): read it, and apply edits.

Rows are the accounts with comparison values or plan values for the cost center, the accounts
the planner added, and the accounts of the cost center's account set (ADR 0007, ADR 0014). An
account not planned in the round, or outside the cost center's set, shows read only where it
has values, so every total includes it. Rows are grouped by their parent in the account
hierarchy, with group subtotals computed here (ADR 0003).

Each account row carries its entry form, which decides the editable cells and how a year total
is spread. Each plan cell carries its ``row_version``; an edit states the versions it was made
against, and a cell changed by someone else in the meantime is a conflict (D-19). Blank and
zero stay distinct: a blank cell has no row.

Whether the cost center can be edited at all (round open, or in setup for a controller; cost
center enabled; status not submitted or approved) is checked here for a clear message, and
enforced by the lock trigger.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Literal, cast

from sqlalchemy import Connection, Engine, and_, delete, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import DBAPIError

from planlayer.access import (
    User,
    cost_center_rights,
    plans,
    reads_cost_center,
    shows_pay_total,
)
from planlayer.domain.entry_forms import Basis, EntryForm, Form, resolve, weights
from planlayer.domain.periods import closed_months, quarter_months
from planlayer.domain.projection import project
from planlayer.domain.spreading import Profile, spread
from planlayer.domain.totals import (
    Placement,
    Total,
    Use,
    as_shown,
    placement,
    shown_lines,
    shown_sign,
    totals,
)
from planlayer.domain.workflow import EDITABLE, RoundStatus, Status
from planlayer.item_lists import markers as list_markers
from planlayer.notes import Marker
from planlayer.notes import markers as note_markers
from planlayer.personnel.common import pay_accounts
from planlayer.rounds import (
    Grain,
    NotFoundError,
    account_scopes,
    fiscal_periods,
    get_round,
    line_settings,
    module_accounts,
    not_open,
)
from planlayer.sheet import (
    MONTHS,
    Cell,
    ComparisonColumn,
    Conflict,
    ConflictError,
    EditError,
    LockedError,
    SheetContext,
    locked_error,
    parse_amount,
)
from planlayer.store.schema import (
    ACCOUNT,
    AMOUNT,
    BASE_LAYER,
    COST_CENTER,
    ENTITY,
    H_ACCOUNT,
    MODULE_CAPACITY,
    MODULE_COST_CENTER,
    change_log,
    closure,
    comparison,
    credit_account,
    entry_form,
    fact_cost_center,
    forwarding,
    forwarding_account,
    forwarding_receiver,
    hier_edge,
    line_spread,
    member,
    not_planned_account,
    planning_round,
    round_member,
    round_module,
    seasonality_profile,
    sheet_account,
    version,
)
from planlayer.store.uow import system_rights, unit_of_work
from planlayer.sync import ACTUALS_CODE
from planlayer.workflow import (
    Returned,
    enabled_members,
    lock_status,
    returned,
    status_of,
    statuses_of,
)

__all__ = ["NotFoundError"]

MONTH_NAME = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


@dataclass(frozen=True)
class LineSpread:
    """How one line spreads, chosen on the sheet: even, prior-year actuals (``reference``) or a
    profile."""

    basis: Basis
    profile_code: str | None = None


@dataclass
class ListMarker:
    """A line's item list as its marker shows it (ADR 0017)."""

    list_id: int
    total: Decimal
    visibility: str


@dataclass
class Forwarded:
    """A line written by cost forwarding (ADR 0018): which forwarding, and the other side."""

    code: str
    name: str
    side: Literal["charge", "credit"]
    method: str
    source_code: str
    source_name: str
    receivers: int


@dataclass
class Row:
    kind: Literal["group", "account"]
    code: str
    name: str
    group_code: str
    comparisons: list[list[Decimal | None]]  # one list of 12 months per comparison column
    plan: list[Cell]
    # Account rows:
    entry_form: Form | None = None
    basis: str | None = None  # what a year total spreads by, e.g. "prior-year actuals"
    fallback: bool = False  # the reference is empty, so the year total spreads evenly
    spread: Basis | None = None  # the kind of basis, chosen on the sheet or by the entry form
    chosen_spread: LineSpread | None = None  # chosen on the sheet for this line
    reference_version: str | None = None  # a reference basis other than prior-year actuals
    profile: str | None = None  # the profile a profile basis spreads by
    months_visible: bool = True
    months_editable: bool = False
    total_editable: bool = False
    capacity: bool = False  # credited by capacity planning: read only (ADR 0013)
    forwarded: Forwarded | None = None  # written by cost forwarding: read only (ADR 0018)
    personnel: bool = False  # written by personnel costs: read only (ADR 0022)
    # A credit (capacity, forwarding or placed in activity credits): green on the sheet.
    credit: bool = False
    # The total line the account is placed in (ADR 0037, ADR 0038). Where the cost center passes
    # on, is credited or earns, amounts are stored natural-positive and shown negative (T-7), and
    # typed in as shown.
    line: Placement = "primary"
    # Why the line takes no plan values in this round (ADR 0014); None: it is planned.
    not_planned: Literal["round", "set"] | None = None
    # The line's notes and item list (ADR 0017); None: it has none the user can see.
    notes: Marker | None = None
    item_list: ListMarker | None = None


@dataclass
class TotalRow:
    """One total line at the bottom of the sheet, read only (ADR 0037)."""

    line: Total
    comparisons: list[list[Decimal | None]]  # one list of 12 months per comparison column
    plan: list[Decimal | None]


@dataclass
class Grid:
    version_code: str
    version_name: str
    fiscal_year: int
    round_status: RoundStatus
    deadline: date | None
    cost_center_code: str
    cost_center_name: str
    status: Status
    lock_reason: str | None  # None: editable
    periods: list[date]
    comparisons: list[ComparisonColumn]
    rows: list[Row] = field(default_factory=list)
    version_kind: str = "budget"
    grain: Grain = "month"
    # A forecast's closed months (ADR 0015): the first ``closed_months`` plan cells hold actuals.
    actuals_through: date | None = None
    closed_months: int = 0
    # Back with the planner after a reject or a reopen, until the next submit.
    returned: Returned | None = None
    can_recall: bool = False  # the user may take the submission back
    totals: list[TotalRow] = field(default_factory=list)


@dataclass
class Edit:
    account_code: str
    month: int | None  # 0-11; None with no quarter: the full year (spread by the line's basis)
    value: str | None  # canonical decimal string ("1234.5", "-3"); None = blank
    expected: list[int | None]  # row_version of each month as the client saw it
    quarter: int | None = None  # 0-3 in a round planned by quarter: spread over its months


@dataclass
class _Line:
    account_id: int
    code: str
    name: str
    group_code: str
    group_name: str
    account_type: str | None
    form: EntryForm
    basis: str
    profile: Profile | None
    reference: list[Decimal | None]
    chosen: LineSpread | None
    reference_code: str | None  # the version a reference basis spreads like; None: actuals
    profile_code: str | None  # the profile a profile basis spreads by


def _context(conn: Connection, user: User, version_code: str, cc_code: str) -> SheetContext:
    r = get_round(conn, version_code)
    cc = conn.execute(
        select(member).where(
            member.c.dim_id == COST_CENTER, member.c.code == cc_code, member.c.is_group.is_(False)
        )
    ).first()
    rights = cost_center_rights(conn, user)
    # A cost center the user may not read is reported as not found, like a missing one.
    if cc is None or cc.member_id not in rights:
        raise NotFoundError(f"cost center {cc_code} not found")
    entity_id = conn.execute(
        select(member.c.member_id).where(member.c.dim_id == ENTITY, member.c.code == cc.entity_code)
    ).scalar_one()
    actuals_id = conn.execute(
        select(version.c.version_id).where(version.c.code == ACTUALS_CODE)
    ).scalar()
    status = status_of(conn, r.version_id, cc.member_id)
    enabled = enabled_members(conn, r.version_id).get(cc.member_id, False)
    if r.status != "open" and not (r.status == "setup" and user.is_controller):
        reason: str | None = not_open(r.status)
    elif not enabled:
        reason = "the cost center is not enabled in this round"
    elif status not in EDITABLE:
        reason = f"the cost center is {status}"
    elif not rights[cc.member_id]:
        reason = "you may only read this cost center"
    else:
        reason = None
    return SheetContext(
        round=r,
        actuals_id=actuals_id if actuals_id is not None else -1,
        cost_center_id=cc.member_id,
        cost_center_name=cc.name,
        entity_id=entity_id,
        status=status,
        lock_reason=reason,
        periods=fiscal_periods(conn, r.fiscal_year),
        prior_periods=fiscal_periods(conn, r.fiscal_year - 1),
    )


def cost_values(
    conn: Connection, version_id: int, cc_id: int, periods: list[date], *, lock: bool = False
) -> dict[int, list[Cell]]:
    """Cells per account over ``periods``; blank cells have no value."""
    f = fact_cost_center
    query = select(f.c.dim_account, f.c.period, f.c.amount, f.c.row_version).where(
        f.c.version_id == version_id,
        f.c.layer_id == BASE_LAYER,
        f.c.measure_id == AMOUNT,
        f.c.dim_cost_center == cc_id,
        f.c.period.in_(periods),
        shows_pay_total(f.c.version_id, f.c.dim_cost_center, f.c.dim_account),
    )
    if lock:
        query = query.with_for_update()
    out: dict[int, list[Cell]] = defaultdict(lambda: [Cell(None, None) for _ in range(MONTHS)])
    for acc, period, amount, rv in conn.execute(query):
        out[acc][periods.index(period)] = Cell(amount, rv)
    return out


def _amounts(cells: dict[int, list[Cell]]) -> dict[int, list[Decimal | None]]:
    return {a: [c.value for c in row] for a, row in cells.items()}


def _version_values(
    conn: Connection, ctx: SheetContext, version_id: int
) -> dict[int, list[Decimal | None]]:
    """Another version's values for the cost center over its round's year. A forecast's closed
    months are its actuals, so it reads as its full year: actuals to date plus forecast (ADR
    0015)."""
    found = conn.execute(
        select(planning_round.c.fiscal_year, planning_round.c.actuals_through).where(
            planning_round.c.version_id == version_id
        )
    ).first()
    if found is None:
        return _amounts(cost_values(conn, version_id, ctx.cost_center_id, ctx.periods))
    periods = fiscal_periods(conn, found.fiscal_year)
    values = _amounts(cost_values(conn, version_id, ctx.cost_center_id, periods))
    closed = closed_months(periods, found.actuals_through)
    if closed:
        actuals = _amounts(cost_values(conn, ctx.actuals_id, ctx.cost_center_id, periods[:closed]))
        for account in set(values) | set(actuals):
            months = values.get(account, [None] * MONTHS)
            values[account] = actuals.get(account, [None] * MONTHS)[:closed] + months[closed:]
    return values


@dataclass
class ColumnSource:
    """Where a comparison column's values come from, the same for every cost center: actuals over
    ``periods``, a projection of actuals over ``periods`` with ``booked`` months, or another
    version's year (``version_id``)."""

    kind: Literal["actuals", "projection", "version"]
    periods: list[date] = field(default_factory=list)
    booked: int = 0
    version_id: int | None = None


def comparison_specs(
    conn: Connection, ctx: SheetContext
) -> list[tuple[ComparisonColumn, ColumnSource]]:
    """The round's comparison columns and where their values come from. Uses only the round's
    part of ``ctx``."""
    out = []
    for kind, other_id, other_name, note, through in conn.execute(
        select(
            comparison.c.kind,
            comparison.c.compare_version_id,
            version.c.name,
            comparison.c.note,
            comparison.c.through,
        )
        .outerjoin(version, version.c.version_id == comparison.c.compare_version_id)
        .where(
            comparison.c.version_id == ctx.version_id,
            comparison.c.module == MODULE_COST_CENTER,
        )
        .order_by(comparison.c.position)
    ):
        match kind:
            case "actuals" if ctx.closed:
                # A forecast's actuals of the year stop at its closed months (ADR 0015).
                periods = ctx.periods[: ctx.closed]
                column = ComparisonColumn(
                    kind,
                    f"YTD {_period_name(ctx)} {ctx.round.fiscal_year}",
                    note,
                    _actuals_until(conn, ctx.actuals_id, periods),
                    True,
                )
                source = ColumnSource("actuals", periods)
            case "prior_year_actuals" | "actuals":
                year = ctx.round.fiscal_year - (1 if kind == "prior_year_actuals" else 0)
                periods = ctx.prior_periods if kind == "prior_year_actuals" else ctx.periods
                until = _actuals_until(conn, ctx.actuals_id, periods)
                column = ComparisonColumn(
                    kind, f"Actual {year}", note, until, until is not None and until < periods[-1]
                )
                source = ColumnSource("actuals", periods)
            case "projection":
                periods, booked = projected_months(conn, ctx, through)
                column = ComparisonColumn(
                    kind,
                    f"Projection {ctx.round.fiscal_year - (0 if ctx.closed else 1)}",
                    note,
                    periods[booked - 1] if booked else None,
                )
                source = ColumnSource("projection", periods, booked)
            case _:
                column = ComparisonColumn(kind, other_name, note)
                source = ColumnSource("version", version_id=other_id)
        out.append((column, source))
    return out


def comparison_columns(
    conn: Connection, ctx: SheetContext
) -> tuple[list[ComparisonColumn], list[dict[int, list[Decimal | None]]]]:
    columns, values = [], []
    for column, source in comparison_specs(conn, ctx):
        match source.kind:
            case "actuals":
                amounts = _amounts(
                    cost_values(conn, ctx.actuals_id, ctx.cost_center_id, source.periods)
                )
            case "projection":
                actual = _amounts(
                    cost_values(conn, ctx.actuals_id, ctx.cost_center_id, source.periods)
                )
                amounts = {a: project(months, source.booked) for a, months in actual.items()}
            case "version":
                assert source.version_id is not None
                amounts = _version_values(conn, ctx, source.version_id)
        columns.append(column)
        values.append(amounts)
    return columns, values


def round_context(conn: Connection, version_code: str) -> SheetContext:
    """A round's context without a cost center, for what holds for all of them: its periods and
    comparison columns (``comparison_specs``)."""
    r = get_round(conn, version_code)
    actuals_id = conn.execute(
        select(version.c.version_id).where(version.c.code == ACTUALS_CODE)
    ).scalar()
    return SheetContext(
        round=r,
        actuals_id=actuals_id if actuals_id is not None else -1,
        cost_center_id=-1,
        cost_center_name="",
        entity_id=-1,
        status="not_started",
        lock_reason=None,
        periods=fiscal_periods(conn, r.fiscal_year),
        prior_periods=fiscal_periods(conn, r.fiscal_year - 1),
    )


def projected_months(
    conn: Connection, ctx: SheetContext, through: date | None
) -> tuple[list[date], int]:
    """The year a projection column extrapolates and how many of its months it counts as
    booked: a forecast's own year to its closed months; otherwise the prior year to the
    controller's month, or, without one, to the latest month holding actuals."""
    if ctx.closed:
        return ctx.periods, ctx.closed
    periods = ctx.prior_periods
    if through is None:
        through = _actuals_until(conn, ctx.actuals_id, periods)
    return periods, closed_months(periods, through)


def _period_name(ctx: SheetContext) -> str:
    """The last closed month or quarter, as in "YTD Jun" or "YTD Q2"."""
    if ctx.round.grain == "quarter":
        return f"Q{ctx.closed // 3}"
    return MONTH_NAME[ctx.periods[ctx.closed - 1].month - 1]


def _actuals_until(conn: Connection, actuals_id: int, periods: list[date]) -> date | None:
    """The last of ``periods`` holding actuals on any cost center the user sees: actuals are
    synced up to a month, so the months after it are missing, not zero."""
    f = fact_cost_center
    last: date | None = conn.execute(
        select(func.max(f.c.period)).where(
            f.c.version_id == actuals_id,
            f.c.layer_id == BASE_LAYER,
            f.c.measure_id == AMOUNT,
            f.c.period.between(periods[0], periods[-1]),
            reads_cost_center(f.c.dim_cost_center),
        )
    ).scalar()
    return last


def _not_planned(conn: Connection, version_id: int) -> set[int]:
    return set(
        conn.execute(
            select(not_planned_account.c.account_id).where(
                not_planned_account.c.version_id == version_id,
                not_planned_account.c.module == MODULE_COST_CENTER,
            )
        ).scalars()
    )


@dataclass
class _Scope:
    """Which accounts the cost center plans in the round (ADR 0014)."""

    not_planned: set[int]  # not planned in the round
    account_set: set[int] | None  # the leaves of its account set; None: every account
    credited: set[int]  # written by capacity planning, outside any set
    forwarded: set[int] = field(default_factory=set)  # written by cost forwarding (ADR 0018)
    personnel: set[int] = field(default_factory=set)  # written by personnel costs (ADR 0022)
    module: set[int] | None = None  # the leaves of the module's groups (ADR 0038); None: all
    settings: dict[int, Placement] = field(default_factory=dict)  # the controller's lines

    def in_module(self, account_id: int) -> bool:
        """Whether the cost center module plans the account: inside the round's groups, or
        written by a calculation."""
        return (
            self.module is None
            or account_id in self.module
            or account_id in self.credited
            or account_id in self.forwarded
            or account_id in self.personnel
        )

    def why_not(self, account_id: int) -> Literal["round", "set"] | None:
        if account_id in self.forwarded or account_id in self.personnel:
            return None
        if account_id in self.not_planned:
            return "round"
        if (
            self.account_set is not None
            and account_id not in self.account_set
            and account_id not in self.credited
        ):
            return "set"
        return None

    def offered(self, account_id: int) -> bool:
        """Whether a planner may add the account to the sheet."""
        return (
            self.why_not(account_id) is None
            and self.in_module(account_id)
            and account_id not in self.credited
            and account_id not in self.forwarded
            and account_id not in self.personnel
        )


def _scope(conn: Connection, ctx: SheetContext) -> _Scope:
    return _Scope(
        _not_planned(conn, ctx.version_id),
        account_scopes(conn, ctx.version_id, [ctx.cost_center_id])[ctx.cost_center_id],
        _credited(conn, ctx),
        set(_forwarded(conn, ctx.version_id)),
        pay_accounts(conn, ctx.version_id),
        module_accounts(conn, ctx.version_id),
        line_settings(conn, ctx.version_id, _all_accounts(conn)),
    )


def _all_accounts(conn: Connection) -> list[int]:
    return list(
        conn.execute(
            select(member.c.member_id).where(
                member.c.dim_id == ACCOUNT, member.c.is_group.is_(False)
            )
        ).scalars()
    )


def _placement(scope: _Scope, forwarded: dict[int, "Forwarded"], line: _Line) -> Placement:
    by_forwarding = forwarded.get(line.account_id)
    return placement(
        Use(
            line.account_type,
            credited=line.account_id in scope.credited,
            forwarded=by_forwarding.side if by_forwarding else None,
            setting=scope.settings.get(line.account_id),
        )
    )


_WHY = {"round": "not planned in this round", "set": "not in this cost center's accounts"}


def _added(conn: Connection, ctx: SheetContext) -> set[int]:
    return set(
        conn.execute(
            select(sheet_account.c.account_id).where(
                sheet_account.c.version_id == ctx.version_id,
                sheet_account.c.module == MODULE_COST_CENTER,
                sheet_account.c.cost_center_id == ctx.cost_center_id,
            )
        ).scalars()
    )


# The group of accounts at the top of the hierarchy: a flat chart of accounts before the
# controller groups it (ADR 0012). Listed after every group.
NO_GROUP = ("-", "Without group")


def sheet_order(
    conn: Connection, account_ids: Iterable[int]
) -> list[tuple[int, str, str, str, str, str | None]]:
    """Accounts in sheet order, grouped by their parent in the account hierarchy: (account id,
    code, name, group code, group name, account type). An account without a parent is in
    ``NO_GROUP``."""
    acc, grp = member.alias("acc"), member.alias("grp")
    edge, gedge = hier_edge.alias("edge"), hier_edge.alias("gedge")
    return [
        (r[0], r[1], r[2], r[3] or NO_GROUP[0], r[4] or NO_GROUP[1], r[5])
        for r in conn.execute(
            select(
                acc.c.member_id, acc.c.code, acc.c.name, grp.c.code, grp.c.name, acc.c.account_type
            )
            .join(edge, and_(edge.c.member_id == acc.c.member_id, edge.c.hier_id == H_ACCOUNT))
            .outerjoin(grp, grp.c.member_id == edge.c.parent_id)
            .outerjoin(
                gedge, and_(gedge.c.member_id == grp.c.member_id, gedge.c.hier_id == H_ACCOUNT)
            )
            .where(acc.c.member_id.in_(sorted(set(account_ids))))
            .order_by(
                grp.c.member_id.is_(None),
                gedge.c.sort_order,
                grp.c.code,
                edge.c.sort_order,
                acc.c.code,
            )
        )
    ]


def _lines(conn: Connection, ctx: SheetContext, account_ids: Iterable[int]) -> list[_Line]:
    """The accounts in sheet order, with their resolved entry form and spread basis."""
    ids = sorted(set(account_ids))
    meta = sheet_order(conn, ids)

    default_form, default_profile, default_reference, default_even = conn.execute(
        select(
            round_module.c.default_form,
            round_module.c.profile_id,
            round_module.c.reference_version_id,
            round_module.c.even,
        ).where(
            round_module.c.version_id == ctx.version_id,
            round_module.c.module == MODULE_COST_CENTER,
        )
    ).one()
    default = EntryForm(
        default_form, default_profile, default_reference, "even" if default_even else None
    )
    # Settings on the account or a group above it; the nearest wins.
    chains: dict[int, list[tuple[int, EntryForm]]] = defaultdict(list)
    for descendant, depth, form, profile_id, ref_id, even in conn.execute(
        select(
            closure.c.descendant_id,
            closure.c.depth,
            entry_form.c.form,
            entry_form.c.profile_id,
            entry_form.c.reference_version_id,
            entry_form.c.even,
        )
        .join(entry_form, entry_form.c.account_id == closure.c.ancestor_id)
        .where(
            closure.c.hier_id == H_ACCOUNT,
            closure.c.descendant_id.in_(ids),
            entry_form.c.version_id == ctx.version_id,
            entry_form.c.module == MODULE_COST_CENTER,
        )
    ):
        spread: Basis | None = "even" if even else None
        chains[descendant].append((depth, EntryForm(form, profile_id, ref_id, spread)))
    forms = {
        a: resolve([f for _, f in sorted(chains[a], key=lambda x: x[0])], default) for a in ids
    }
    # A spread chosen on the sheet replaces the form's basis; year-only lines keep theirs.
    chosen: dict[int, LineSpread] = {}
    for account_id, basis, profile_id, profile_code in conn.execute(
        select(
            line_spread.c.account_id,
            line_spread.c.basis,
            line_spread.c.profile_id,
            seasonality_profile.c.code,
        )
        .outerjoin(
            seasonality_profile, seasonality_profile.c.profile_id == line_spread.c.profile_id
        )
        .where(
            line_spread.c.version_id == ctx.version_id,
            line_spread.c.module == MODULE_COST_CENTER,
            line_spread.c.cost_center_id == ctx.cost_center_id,
            line_spread.c.account_id.in_(ids),
        )
    ):
        if forms[account_id].spreads:
            chosen[account_id] = LineSpread(basis, profile_code)
            forms[account_id] = forms[account_id].with_spread(basis, profile_id)

    profile_ids = {f.profile_id for f in forms.values() if f.profile_id is not None}
    profiles = {
        p.profile_id: (p.name, p.code, Profile(tuple(p.values), p.entered_as))
        for p in conn.execute(
            select(seasonality_profile).where(seasonality_profile.c.profile_id.in_(profile_ids))
        )
    }
    prior_actuals = _amounts(
        cost_values(conn, ctx.actuals_id, ctx.cost_center_id, ctx.prior_periods)
    )
    references: dict[int | None, dict[int, list[Decimal | None]]] = {None: prior_actuals}
    names: dict[int | None, str] = {None: "prior-year actuals"}
    codes: dict[int | None, str | None] = {None: None}
    for ref_id in {f.reference_version_id for f in forms.values()} - {None}:
        assert ref_id is not None
        references[ref_id] = _version_values(conn, ctx, ref_id)
        names[ref_id], codes[ref_id] = conn.execute(
            select(version.c.name, version.c.code).where(version.c.version_id == ref_id)
        ).one()

    lines = []
    for account_id, code, name, gcode, gname, account_type in meta:
        form = forms[account_id]
        profile = None
        profile_code = None
        match form.basis:
            case "even":
                basis = "even"
                reference: list[Decimal | None] = [None] * MONTHS
            case "profile":
                assert form.profile_id is not None
                pname, profile_code, profile = profiles[form.profile_id]
                basis = f"profile {pname}"
                reference = [None] * MONTHS
            case "reference":
                basis = names[form.reference_version_id]
                reference = references[form.reference_version_id].get(account_id, [None] * MONTHS)
        lines.append(
            _Line(
                account_id,
                code,
                name,
                gcode,
                gname,
                account_type,
                form,
                basis,
                profile,
                reference,
                chosen.get(account_id),
                codes[form.reference_version_id] if form.basis == "reference" else None,
                profile_code,
            )
        )
    return lines


def read_grid(engine: Engine, user: User, version_code: str, cc_code: str) -> Grid:
    with unit_of_work(engine, user) as conn:
        ctx = _context(conn, user, version_code, cc_code)
        columns, compared = comparison_columns(conn, ctx)
        plan = cost_values(conn, ctx.version_id, ctx.cost_center_id, ctx.periods)
        # A forecast's closed months show actuals in the plan cells, read only (ADR 0015).
        closed = ctx.periods[: ctx.closed]
        actual = cost_values(conn, ctx.actuals_id, ctx.cost_center_id, closed) if closed else {}
        for account in set(plan) | set(actual):
            booked = actual.get(account)
            for m in range(ctx.closed):
                plan[account][m] = Cell(booked[m].value if booked else None, None)
        scope = _scope(conn, ctx)
        # Accounts with values always show; added and set accounts only while planned.
        listed = _added(conn, ctx) | (scope.account_set or set())
        shown = set(plan) | {a for a in listed if scope.why_not(a) is None}
        for values in compared:
            shown |= set(values)
        # Accounts outside the module's groups aren't the cost center module's (ADR 0038).
        lines = _lines(conn, ctx, {a for a in shown if scope.in_module(a)})
        credited = scope.credited
        forwarded = _forwarded(conn, ctx.version_id)
        note_marks = note_markers(conn, user, ctx.round, "cost_center", ctx.cost_center_id)
        list_marks = list_markers(conn, ctx.cost_center_id)
        sent_back = returned(conn, ctx.version_id, ctx.cost_center_id, ctx.status)
        recall = (
            ctx.round.status == "open"
            and ctx.status == "submitted"
            and ctx.cost_center_id in plans(conn, user, [ctx.cost_center_id])
        )

    r = ctx.round
    grid = Grid(
        r.code,
        r.name,
        r.fiscal_year,
        r.status,
        r.deadline,
        cc_code,
        ctx.cost_center_name,
        ctx.status,
        ctx.lock_reason,
        ctx.periods,
        columns,
        version_kind=r.kind,
        grain=r.grain,
        actuals_through=r.actuals_through,
        closed_months=ctx.closed,
        returned=sent_back,
        can_recall=recall,
    )
    editable = ctx.lock_reason is None
    blank: list[Decimal | None] = [None] * MONTHS
    group_row: Row | None = None
    stored: list[tuple[Placement, list[list[Decimal | None]], list[Decimal | None]]] = []
    for line in lines:
        if group_row is None or group_row.code != line.group_code:
            group_row = Row(
                "group",
                line.group_code,
                line.group_name,
                line.group_code,
                [[None] * MONTHS for _ in columns],
                [Cell(None, None) for _ in range(MONTHS)],
            )
            grid.rows.append(group_row)
        w = weights(line.form.basis, MONTHS, line.profile, line.reference, ctx.open_months)
        from_capacity = line.account_id in credited
        by_forwarding = forwarded.get(line.account_id)
        by_personnel = line.account_id in scope.personnel
        where = _placement(scope, forwarded, line)
        is_credit = where in ("credits", "forwarded_out")
        read_only = from_capacity or by_forwarding is not None or by_personnel
        why_not = scope.why_not(line.account_id)
        planned = why_not is None
        comparisons = [list(values.get(line.account_id, blank)) for values in compared]
        cells = plan[line.account_id]
        stored.append((where, comparisons, [c.value for c in cells]))
        # Shown in the line's sign, so the group's subtotal is what the cost center carries.
        comparisons = [as_shown(where, months) for months in comparisons]
        cells = [
            Cell(v, c.row_version)
            for v, c in zip(as_shown(where, [c.value for c in cells]), cells, strict=True)
        ]
        row = Row(
            "account",
            line.code,
            line.name,
            line.group_code,
            comparisons,
            cells,
            entry_form=line.form.form,
            basis=line.basis,
            fallback=w.fallback,
            spread=line.form.basis,
            chosen_spread=line.chosen,
            reference_version=line.reference_code,
            profile=line.profile_code,
            months_visible=line.form.months_visible or read_only,
            months_editable=editable and planned and line.form.months_editable and not read_only,
            total_editable=editable and planned and not read_only,
            capacity=from_capacity,
            forwarded=by_forwarding,
            personnel=by_personnel,
            credit=is_credit,
            line=where,
            not_planned=why_not,
            notes=note_marks.get((line.account_id, None, None)),
            item_list=ListMarker(*list_marks[line.account_id])
            if line.account_id in list_marks
            else None,
        )
        grid.rows.append(row)
        for i, months in enumerate(row.comparisons):
            for m in range(MONTHS):
                group_row.comparisons[i][m] = _add(group_row.comparisons[i][m], months[m])
        for m in range(MONTHS):
            group_row.plan[m] = Cell(_add(group_row.plan[m].value, row.plan[m].value), None)
    grid.totals = _total_rows(stored, len(columns))
    return grid


def _total_rows(
    stored: list[tuple[Placement, list[list[Decimal | None]], list[Decimal | None]]],
    n_columns: int,
) -> list[TotalRow]:
    """The sheet's total lines over every column it has (ADR 0037): computed per comparison
    column and for the plan, then those holding a value in any of them."""
    per_column = [totals([(w, c[i]) for w, c, _ in stored], MONTHS) for i in range(n_columns)]
    plan = totals([(w, p) for w, _, p in stored], MONTHS)
    lines = set(shown_lines(plan)).union(*(shown_lines(c) for c in per_column))
    return [TotalRow(t, [c[t] for c in per_column], plan[t]) for t in plan if t in lines]


def _credited(conn: Connection, ctx: SheetContext) -> set[int]:
    """Accounts credited by activity types, if the cost center is productive in the round: its
    capacity planning writes them (ADR 0013)."""
    productive = conn.execute(
        select(round_member.c.member_id).where(
            round_member.c.version_id == ctx.version_id,
            round_member.c.module == MODULE_CAPACITY,
            round_member.c.member_id == ctx.cost_center_id,
            round_member.c.enabled.is_(True),
        )
    ).first()
    if productive is None:
        return set()
    return set(conn.execute(select(credit_account.c.account_id)).scalars())


def _forwarded(conn: Connection, version_id: int) -> dict[int, Forwarded]:
    """The round's forwarding accounts (ADR 0018), with what the sheet says about them."""
    fa, f, src = forwarding_account, forwarding, member.alias("src")
    receivers = (
        select(func.count())
        .where(forwarding_receiver.c.forwarding_id == f.c.forwarding_id)
        .scalar_subquery()
    )
    return {
        r.account_id: Forwarded(
            r.code, r.name, r.side, r.method, r.source_code, r.source_name, r.receivers
        )
        for r in conn.execute(
            select(
                fa.c.account_id,
                fa.c.side,
                f.c.code,
                f.c.name,
                f.c.method,
                src.c.code.label("source_code"),
                src.c.name.label("source_name"),
                receivers.label("receivers"),
            )
            .join(f, f.c.forwarding_id == fa.c.forwarding_id)
            .join(src, src.c.member_id == f.c.source_id)
            .where(fa.c.version_id == version_id)
        )
    }


def _add(a: Decimal | None, b: Decimal | None) -> Decimal | None:
    if a is None:
        return b
    return a if b is None else a + b


def _leaf_accounts(conn: Connection, codes: set[str]) -> dict[str, int]:
    accounts = dict(
        conn.execute(
            select(member.c.code, member.c.member_id).where(
                member.c.dim_id == ACCOUNT,
                member.c.is_group.is_(False),
                member.c.code.in_(codes),
            )
        ).all()
    )
    missing = codes - set(accounts)
    if missing:
        raise EditError(f"unknown account(s): {', '.join(sorted(missing))}")
    return accounts


def apply_edits(
    engine: Engine, actor: User, version_code: str, cc_code: str, edits: list[Edit]
) -> str:
    """Apply all edits in one transaction, or none: any conflict or invalid edit rolls back.
    Returns the change batch the edits were written as, which undo reverts."""
    batch_id = uuid.uuid4().hex
    try:
        with unit_of_work(engine, actor, batch_id) as conn:
            _apply(conn, actor, version_code, cc_code, edits)
    except DBAPIError as e:
        locked = locked_error(e)
        if locked is None:
            raise
        raise locked from None
    return batch_id


def undo_batch(engine: Engine, actor: User, version_code: str, cc_code: str, batch_id: str) -> str:
    """Revert one of the actor's change batches on a cost center (E-05): every cell it wrote gets
    its old value back, blank where it had none, as a new batch in the change log. Refused as a
    conflict, with nothing written, if any of those cells changed since. Returns the new batch, so
    undoing that one redoes the change.

    The cells are written as they were stored, whatever the line's entry form now allows: undo
    restores a state, it doesn't enter values."""
    undo_id = uuid.uuid4().hex
    log = change_log
    try:
        with unit_of_work(engine, actor, undo_id) as conn:
            ctx = _context(conn, actor, version_code, cc_code)
            if ctx.lock_reason is not None:
                raise LockedError(ctx.lock_reason)
            # The actor's own batch on a cost center they may write: read whole, whatever the
            # change log's row-level security would show.
            with system_rights(conn, actor=actor.login):
                logged = conn.execute(
                    select(log.c.dim_account, log.c.period, log.c.old_amount, log.c.new_amount)
                    .where(
                        log.c.batch_id == batch_id,
                        log.c.actor == actor.login,
                        log.c.version_id == ctx.version_id,
                        log.c.dim_cost_center == ctx.cost_center_id,
                    )
                    .order_by(log.c.id)
                ).all()
            if not logged:
                raise NotFoundError(f"no change of yours to undo on {cc_code}")
            _lock(conn, ctx)
            locked = cost_values(conn, ctx.version_id, ctx.cost_center_id, ctx.periods, lock=True)
            current = {
                (a, ctx.periods[m]): c.row_version
                for a, cells in locked.items()
                for m, c in enumerate(cells)
                if c.row_version is not None
            }
            # A cell gets the value it had before the batch, and must still hold the batch's last.
            before: dict[tuple[int, date], Decimal | None] = {}
            after: dict[tuple[int, date], Decimal | None] = {}
            for account_id, period, old, new in logged:
                before.setdefault((account_id, period), old)
                after[(account_id, period)] = new
            blank = [Cell(None, None)] * MONTHS
            changed = sorted(
                (a, ctx.periods.index(p))
                for (a, p), new in after.items()
                if locked.get(a, blank)[ctx.periods.index(p)].value != new
            )
            if changed:
                codes = dict(
                    conn.execute(
                        select(member.c.member_id, member.c.code).where(
                            member.c.member_id.in_({a for a, _ in changed})
                        )
                    ).all()
                )
                raise ConflictError([Conflict(codes[a], m) for a, m in changed])
            _write(conn, ctx, before, current)
            _follow(conn, ctx)
    except DBAPIError as e:
        refused = locked_error(e)
        if refused is None:
            raise
        raise refused from None
    return undo_id


def _apply(
    conn: Connection, actor: User, version_code: str, cc_code: str, edits: list[Edit]
) -> None:
    ctx = _context(conn, actor, version_code, cc_code)
    if ctx.lock_reason is not None:
        raise LockedError(ctx.lock_reason)
    accounts = _leaf_accounts(conn, {e.account_code for e in edits})
    scope = _scope(conn, ctx)
    outside = sorted(c for c, a in accounts.items() if not scope.in_module(a))
    if outside:
        raise EditError(f"not in the module's accounts: {', '.join(outside)}")
    for why in ("round", "set"):
        refused = sorted(c for c, a in accounts.items() if scope.why_not(a) == why)
        if refused:
            raise EditError(f"{_WHY[why]}: {', '.join(refused)}")
    credited = sorted(c for c, a in accounts.items() if a in scope.credited)
    if credited:
        raise EditError(f"credited by capacity planning: {', '.join(credited)}")
    by_forwarding = sorted(c for c, a in accounts.items() if a in scope.forwarded)
    if by_forwarding:
        raise EditError(f"written by cost forwarding: {', '.join(by_forwarding)}")
    by_personnel = sorted(c for c, a in accounts.items() if a in scope.personnel)
    if by_personnel:
        raise EditError(f"written by personnel costs: {', '.join(by_personnel)}")
    lines = {line.account_id: line for line in _lines(conn, ctx, accounts.values())}
    forwarded = _forwarded(conn, ctx.version_id)

    # Lock the cells this request may touch, then compare versions (D-19); the cost center's
    # status first, in the order every write takes it.
    _lock(conn, ctx)
    locked = cost_values(conn, ctx.version_id, ctx.cost_center_id, ctx.periods, lock=True)
    current = {
        (a, ctx.periods[m]): c.row_version
        for a, cells in locked.items()
        if a in lines
        for m, c in enumerate(cells)
        if c.row_version is not None
    }

    # A year total typed in a forecast is the full year: the open months take what the closed
    # months' actuals leave (ADR 0015).
    to_date: dict[int, Decimal] = defaultdict(Decimal)
    if ctx.closed:
        for account, cells in cost_values(
            conn, ctx.actuals_id, ctx.cost_center_id, ctx.periods[: ctx.closed]
        ).items():
            to_date[account] = sum((c.value for c in cells if c.value is not None), Decimal(0))

    conflicts: list[Conflict] = []
    writes: dict[tuple[int, date], Decimal | None] = {}
    for e in edits:
        if len(e.expected) != MONTHS:
            raise EditError("expected must list 12 row versions")
        line = lines[accounts[e.account_code]]
        months = _targets(ctx, line, e)
        for m in months:
            key = (line.account_id, ctx.periods[m])
            if key not in writes and current.get(key) != e.expected[m]:
                conflicts.append(Conflict(e.account_code, m))
        value = parse_amount(e.value)
        if value is not None:  # typed as shown: negative where the line is shown negative
            value *= shown_sign(_placement(scope, forwarded, line))
        if value is None or e.month is not None:
            for m in months:
                writes[(line.account_id, ctx.periods[m])] = value
            continue
        if e.month is None and e.quarter is None:
            value -= to_date[line.account_id]
        w = weights(line.form.basis, MONTHS, line.profile, line.reference, months)
        for m, amount in zip(months, spread(value, w.weights), strict=True):
            writes[(line.account_id, ctx.periods[m])] = amount
    if conflicts:
        raise ConflictError(conflicts)
    _write(conn, ctx, writes, current)
    _follow(conn, ctx)


def _lock(conn: Connection, ctx: SheetContext) -> None:
    """The cost center's status, with every cost center its full forwardings then write
    (``_follow``), in one order (lock_status). Imported here: forwarding builds on this module."""
    from planlayer.forwarding import reach

    ccs = {ctx.cost_center_id}
    lock_status(conn, ctx.version_id, ccs | reach(conn, ctx.version_id, ccs))


def _follow(conn: Connection, ctx: SheetContext) -> None:
    """Full forwardings fed by the cost center follow its new values (ADR 0018). Imported here:
    forwarding builds on this module."""
    from planlayer.forwarding import follow

    follow(conn, ctx.round, {ctx.cost_center_id})


def _targets(ctx: SheetContext, line: _Line, e: Edit) -> list[int]:
    """The months an edit writes: one month, a quarter's three, or the year's open months. A
    round planned by quarter takes quarters, not single months (ADR 0015)."""
    grain = ctx.round.grain
    if e.month is not None and e.quarter is not None:
        raise EditError("an edit names a month or a quarter, not both")
    if e.month is not None:
        if not 0 <= e.month < MONTHS:
            raise EditError(f"month {e.month} out of range")
        if grain == "quarter":
            raise EditError("this round is planned by quarter")
        months = [e.month]
    elif e.quarter is not None:
        if not 0 <= e.quarter < 4:
            raise EditError(f"quarter {e.quarter} out of range")
        if grain != "quarter":
            raise EditError("this round is planned by month")
        months = list(quarter_months(e.quarter))
    else:
        return list(ctx.open_months)
    if not line.form.months_editable:
        raise EditError(f"{e.account_code} is entered as a year total")
    if months[0] < ctx.closed:
        raise EditError(
            f"{MONTH_NAME[ctx.periods[months[0]].month - 1]} {ctx.periods[months[0]].year}"
            " is closed: it shows actuals"
        )
    return months


def _write(
    conn: Connection,
    ctx: SheetContext,
    writes: dict[tuple[int, date], Decimal | None],
    current: dict[tuple[int, date], int],
) -> None:
    """Write cells: blank deletes the row, a value inserts it or updates it with the next
    ``row_version``. ``current`` holds the cells that have a row now."""
    f = fact_cost_center
    deletes = [k for k, v in writes.items() if v is None and k in current]
    if deletes:
        conn.execute(
            delete(f).where(
                f.c.version_id == ctx.version_id,
                f.c.layer_id == BASE_LAYER,
                f.c.measure_id == AMOUNT,
                f.c.dim_cost_center == ctx.cost_center_id,
                tuple_(f.c.dim_account, f.c.period).in_(deletes),
            )
        )
    upserts = [
        {
            "version_id": ctx.version_id,
            "layer_id": BASE_LAYER,
            "measure_id": AMOUNT,
            "period": p,
            "dim_entity": ctx.entity_id,
            "dim_cost_center": ctx.cost_center_id,
            "dim_account": a,
            "amount": v,
        }
        for (a, p), v in writes.items()
        if v is not None
    ]
    if upserts:
        stmt = pg_insert(f).values(upserts)
        conn.execute(
            stmt.on_conflict_do_update(
                index_elements=list(f.primary_key.columns),
                set_={"amount": stmt.excluded.amount, "row_version": f.c.row_version + 1},
            )
        )


def add_account(
    engine: Engine, actor: User, version_code: str, cc_code: str, account_code: str
) -> None:
    """Add an account to a cost center's sheet (ADR 0007): one the cost center plans."""
    with unit_of_work(engine, actor) as conn:
        ctx = _context(conn, actor, version_code, cc_code)
        if ctx.lock_reason is not None:
            raise LockedError(ctx.lock_reason)
        account_id = _leaf_accounts(conn, {account_code})[account_code]
        why = _scope(conn, ctx).why_not(account_id)
        if why is not None:
            raise EditError(f"{account_code} is {_WHY[why]}")
        if not _scope(conn, ctx).in_module(account_id):
            raise EditError(f"{account_code} is not in the module's accounts")
        conn.execute(
            pg_insert(sheet_account)
            .values(
                version_id=ctx.version_id,
                module=MODULE_COST_CENTER,
                cost_center_id=ctx.cost_center_id,
                account_id=account_id,
                added_by=actor.login,
            )
            .on_conflict_do_nothing()
        )


def set_line_spread(
    engine: Engine,
    actor: User,
    version_code: str,
    cc_code: str,
    account_code: str,
    chosen: LineSpread | None,
) -> None:
    """Choose how one line of a cost center spreads its year totals from now on, or (None) go
    back to the entry form's basis. Months already stored keep their values (ADR 0007)."""
    try:
        with unit_of_work(engine, actor) as conn:
            ctx = _context(conn, actor, version_code, cc_code)
            if ctx.lock_reason is not None:
                raise LockedError(ctx.lock_reason)
            account_id = _leaf_accounts(conn, {account_code})[account_code]
            why = _scope(conn, ctx).why_not(account_id)
            if why is not None:
                raise EditError(f"{account_code} is {_WHY[why]}")
            (line,) = _lines(conn, ctx, [account_id])
            if not line.form.spreads:
                raise EditError(f"{account_code} is entered as a year total only")
            key = {
                "version_id": ctx.version_id,
                "module": MODULE_COST_CENTER,
                "cost_center_id": ctx.cost_center_id,
                "account_id": account_id,
            }
            if chosen is None:
                conn.execute(
                    delete(line_spread).where(*(line_spread.c[k] == v for k, v in key.items()))
                )
                return
            profile_id = None
            if chosen.basis == "profile":
                profile_id = conn.execute(
                    select(seasonality_profile.c.profile_id).where(
                        seasonality_profile.c.code == chosen.profile_code
                    )
                ).scalar()
                if profile_id is None:
                    raise NotFoundError(f"seasonality profile {chosen.profile_code} not found")
            elif chosen.profile_code is not None:
                raise EditError("only a profile basis names a profile")
            values = {"basis": chosen.basis, "profile_id": profile_id, "changed_by": actor.login}
            stmt = pg_insert(line_spread).values(**key, **values)
            conn.execute(
                stmt.on_conflict_do_update(
                    index_elements=list(line_spread.primary_key.columns),
                    set_={**values, "changed_at": func.now()},
                )
            )
    except DBAPIError as e:
        locked = locked_error(e)
        if locked is None:
            raise
        raise locked from None


def addable_accounts(
    engine: Engine, user: User, version_code: str, cc_code: str
) -> list[dict[str, object]]:
    """Leaf accounts a planner may add to the cost center's sheet: those it plans, i.e. not
    excluded from the round, inside its account set and not credited by capacity planning."""
    with unit_of_work(engine, user) as conn:
        ctx = _context(conn, user, version_code, cc_code)
        scope = _scope(conn, ctx)
        rows = conn.execute(
            select(member.c.member_id, member.c.code, member.c.name)
            .where(member.c.dim_id == ACCOUNT, member.c.is_group.is_(False))
            .order_by(member.c.code)
        ).all()
    return [{"code": c, "name": n} for m, c, n in rows if scope.offered(m)]


def planning_units(engine: Engine, user: User, version_code: str) -> list[dict[str, object]]:
    """Cost centers enabled in the round that the user may read, with their status and whether
    the user may write them (T-25 switcher)."""
    with unit_of_work(engine, user) as conn:
        r = get_round(conn, version_code)
        rights = cost_center_rights(conn, user)
        enabled = [m for m, e in enabled_members(conn, r.version_id).items() if e and m in rights]
        rows = conn.execute(
            select(
                member.c.member_id,
                member.c.code,
                member.c.name,
                member.c.entity_code,
                member.c.owner,
            )
            .where(member.c.member_id.in_(enabled))
            .order_by(member.c.code)
        ).all()
        statuses = statuses_of(conn, r.version_id, [row.member_id for row in rows])
        return [
            {
                **row._mapping,
                "status": cast(str, statuses[row.member_id]),
                "can_write": rights[row.member_id],
            }
            for row in rows
        ]
