"""Review (ADR 0037): a hierarchy node's plan against a reference, read as the user.

The *Overview* is the cost center sheet for a node: the accounts of every cost center below it
that the user reads, summed, with the sheet's comparison columns and total lines, year totals
only, and the deviation from one reference column. A value's *breakdown* lists the cost centers
that make it up. *Deviations* lists cost center x account (or account group) lines, largest
first.

Values are summed in SQL per cost center x account, positive and negative parts apart, so an
account placed *by sign* splits as it does month by month on the sheet (ADR 0038). Reads run
with the user's rights: every sum holds only what the user may read, small groups of personnel
costs included (ADR 0022), whether row-level security narrows the rows or not.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Literal

from sqlalchemy import Connection, Engine, case, func, select

from planlayer.access import User, cost_center_rights, pay_cost_centers, shows_pay_total
from planlayer.domain.projection import project
from planlayer.domain.totals import (
    TOTALS,
    Placement,
    Total,
    Use,
    deviation,
    placement,
    plus,
    shown_sign,
    totals,
)
from planlayer.domain.workflow import Action, Status
from planlayer.notes import markers_of
from planlayer.personnel.common import pay_accounts
from planlayer.planning import (
    ColumnSource,
    _forwarded,
    comparison_specs,
    round_context,
    sheet_order,
)
from planlayer.rounds import (
    NotFoundError,
    RoundError,
    line_settings,
    module_accounts,
)
from planlayer.sheet import ComparisonColumn, SheetContext, version_year
from planlayer.store.schema import (
    AMOUNT,
    BASE_LAYER,
    COST_CENTER,
    H_COST_CENTER,
    MODULE_CAPACITY,
    MODULE_COST_CENTER,
    closure,
    credit_account,
    fact_cost_center,
    member,
    pay_small_group,
    round_member,
    workflow_status,
)
from planlayer.store.tree import children_of
from planlayer.store.uow import unit_of_work
from planlayer.texts import tr
from planlayer.workflow import enabled_members
from planlayer.workflow import overview as workflow_overview

Key = tuple[int, int]  # cost center, account
# Folded keys (the Overview): every productive cost center sums into one, every other into
# another; member ids are positive, so these never meet a cost center.
PRODUCTIVE, OTHER = -1, -2
Parts = tuple[Decimal | None, Decimal | None]  # a year's positive and negative part
Amount = Decimal | None
ZERO = Decimal(0)


# --- Reading a node -------------------------------------------------------------------------------


@dataclass
class Node:
    code: str
    name: str
    depth: int
    is_group: bool


@dataclass
class _Read:
    ctx: SheetContext
    node: Node
    nodes: list[Node]  # the cost center tree as far as the user reads it
    columns: list[ComparisonColumn]
    cost_centers: dict[int, tuple[str, str]]  # below the node: code, name
    placed: dict[Key, Placement]
    values: list[dict[Key, Parts]]  # per comparison column, the plan last
    accounts: list[tuple[int, str, str, str, str, str | None]]  # sheet order
    status: dict[int, Status] = field(default_factory=dict)
    # Small-group personnel cost lines hidden from this reader (ADR 0022), by account and group.
    hidden_small: set[Key] = field(default_factory=set)
    hidden_groups: set[tuple[int, str]] = field(default_factory=set)


def _join(a: Parts, b: Parts) -> Parts:
    return plus(a[0], b[0]), plus(a[1], b[1])


def _split(value: Amount) -> Parts:
    if value is None:
        return None, None
    return (value, None) if value >= 0 else (None, value)


def _fold_key(cc: int, fold: set[int]) -> int:
    """The key a cost center sums into when folded: productive or not (``fold``)."""
    return PRODUCTIVE if cc in fold else OTHER


def _parts(
    conn: Connection,
    version_id: int,
    periods: list[date],
    ccs: Iterable[int],
    fold: set[int] | None = None,
) -> dict[Key, Parts]:
    """A version's values over ``periods``, per cost center x account, positive and negative
    months apart. A cell nobody filled is missing, so a key with no cells has no entry. With
    ``fold``, summed in the database per account over the productive cost centers (``fold``)
    and over the others, keyed PRODUCTIVE and OTHER in place of a cost center."""
    f = fact_cost_center
    if not periods:
        return {}
    by = (
        f.c.dim_cost_center
        if fold is None
        else case((f.c.dim_cost_center.in_(sorted(fold)), PRODUCTIVE), else_=OTHER)
    )
    return {
        (cc, a): (pos, neg)
        for cc, a, pos, neg in conn.execute(
            select(
                by,
                f.c.dim_account,
                func.sum(f.c.amount).filter(f.c.amount >= 0),
                func.sum(f.c.amount).filter(f.c.amount < 0),
            )
            .where(
                f.c.version_id == version_id,
                f.c.layer_id == BASE_LAYER,
                f.c.measure_id == AMOUNT,
                f.c.period.in_(periods),
                f.c.dim_cost_center.in_(list(ccs)),
                shows_pay_total(f.c.version_id, f.c.dim_cost_center, f.c.dim_account),
            )
            .group_by(by, f.c.dim_account)
        )
    }


def _merge(*sources: dict[Key, Parts]) -> dict[Key, Parts]:
    out: dict[Key, Parts] = {}
    for source in sources:
        for k, v in source.items():
            out[k] = _join(out.get(k, (None, None)), v)
    return out


def _full_year(
    conn: Connection,
    ctx: SheetContext,
    version_id: int,
    ccs: list[int],
    fold: set[int] | None = None,
) -> dict[Key, Parts]:
    """A round's year as its sheet shows it: a forecast's closed months are actuals (ADR 0015).
    A version without a round (the actuals) over this round's year."""
    periods, closed = version_year(conn, version_id, ctx.periods)
    if not closed:
        return _parts(conn, version_id, periods, ccs, fold)
    return _merge(
        _parts(conn, version_id, periods[closed:], ccs, fold),
        _parts(conn, ctx.actuals_id, periods[:closed], ccs, fold),
    )


def _column(
    conn: Connection,
    ctx: SheetContext,
    source: ColumnSource,
    ccs: list[int],
    fold: set[int] | None = None,
) -> dict[Key, Parts]:
    match source.kind:
        case "actuals":
            return _parts(conn, ctx.actuals_id, source.periods, ccs, fold)
        case "projection":
            f = fact_cost_center
            months: dict[Key, list[Amount]] = defaultdict(lambda: [None] * len(source.periods))
            for cc, a, period, amount in conn.execute(
                select(f.c.dim_cost_center, f.c.dim_account, f.c.period, f.c.amount).where(
                    f.c.version_id == ctx.actuals_id,
                    f.c.layer_id == BASE_LAYER,
                    f.c.measure_id == AMOUNT,
                    f.c.period.in_(source.periods),
                    f.c.dim_cost_center.in_(ccs),
                    shows_pay_total(f.c.version_id, f.c.dim_cost_center, f.c.dim_account),
                )
            ):
                months[(cc, a)][source.periods.index(period)] = amount
            # A projection extrapolates each cost center's year (not additive, so before any
            # folding); split by the sign of its year total.
            out: dict[Key, Parts] = {}
            for (cc, a), values in months.items():
                year: Amount = None
                for v in project(values, source.booked):
                    year = plus(year, v)
                k = (cc, a) if fold is None else (_fold_key(cc, fold), a)
                out[k] = _join(out.get(k, (None, None)), _split(year))
            return out
        case "version":
            assert source.version_id is not None
            return _full_year(conn, ctx, source.version_id, ccs, fold)


def _tree(
    conn: Connection, readable: set[int]
) -> tuple[list[Node], dict[str, int], dict[int, list[int]]]:
    """The cost center tree down to the cost centers in ``readable``, in hierarchy order, with
    member ids by code and each node's children that hold readable cost centers."""
    info = {
        m: (code, name, is_group)
        for m, code, name, is_group in conn.execute(
            select(member.c.member_id, member.c.code, member.c.name, member.c.is_group).where(
                member.c.dim_id == COST_CENTER
            )
        )
    }
    children = children_of(conn, H_COST_CENTER)
    nodes: list[Node] = []
    kept: dict[int, list[int]] = {}

    def visit(m: int, depth: int) -> bool:
        code, name, is_group = info[m]
        if not is_group:
            if m in readable:
                nodes.append(Node(code, name, depth, False))
                return True
            return False
        at = len(nodes)
        nodes.append(Node(code, name, depth, True))
        kept[m] = [c for c in children[m] if visit(c, depth + 1)]
        if not kept[m]:
            del nodes[at:]
            return False
        return True

    roots = [r for r in children[None] if visit(r, 0)]
    kept[-1] = roots
    ids = {info[m][0]: m for m in info}
    return nodes, ids, {k: v for k, v in kept.items() if v}


def _lowest_common(nodes: list[Node], ids: dict[str, int], kept: dict[int, list[int]]) -> str:
    """The lowest node above every cost center the user reads: an approver's node, the top for a
    controller. Under several roots, the first."""
    roots = kept.get(-1, [])
    if not roots:
        raise NotFoundError(tr("no cost centers to review in this round"))
    at = roots[0]
    while len(roots) == 1 and at in kept and len(kept[at]) == 1:
        at = kept[at][0]
    return next(code for code, m in ids.items() if m == at)


def _read(
    conn: Connection, user: User, version_code: str, node_code: str | None, *, fold: bool = False
) -> _Read:
    """The node's values per cost center x account; with ``fold``, per productive-or-not x
    account (PRODUCTIVE, OTHER in place of a cost center), which is all the Overview needs: a
    line's placement depends on its account and on whether its cost center is productive."""
    ctx = round_context(conn, version_code)
    r = ctx.round
    rights = cost_center_rights(conn, user)
    readable = {m for m, on in enabled_members(conn, r.version_id).items() if on and m in rights}
    nodes, ids, kept = _tree(conn, readable)
    by_code = {n.code: n for n in nodes}
    if node_code is None:
        node_code = _lowest_common(nodes, ids, kept)
    if node_code not in by_code:
        raise NotFoundError(tr("node {code} not found", code=node_code))
    node = by_code[node_code]
    below = set(
        conn.execute(
            select(closure.c.descendant_id).where(
                closure.c.hier_id == H_COST_CENTER, closure.c.ancestor_id == ids[node_code]
            )
        ).scalars()
    )
    ccs = sorted(below & readable)
    cost_centers = {
        m: (code, name)
        for m, code, name in conn.execute(
            select(member.c.member_id, member.c.code, member.c.name).where(
                member.c.member_id.in_(ccs)
            )
        )
    }
    productive = set(
        conn.execute(
            select(round_member.c.member_id).where(
                round_member.c.version_id == r.version_id,
                round_member.c.module == MODULE_CAPACITY,
                round_member.c.enabled.is_(True),
            )
        ).scalars()
    )
    folded = productive if fold else None
    specs = comparison_specs(conn, ctx)
    values = [_column(conn, ctx, source, ccs, folded) for _, source in specs]
    values.append(_full_year(conn, ctx, r.version_id, ccs, folded))

    # Each cost center x account placed as on its sheet; accounts outside the module left out.
    if fold:
        productive = {PRODUCTIVE}
    credits = set(conn.execute(select(credit_account.c.account_id)).scalars())
    forwarded = _forwarded(conn, r.version_id)
    pay = pay_accounts(conn, r.version_id)
    module = module_accounts(conn, r.version_id)
    hidden_small: set[Key] = set()
    if not user.is_hr and ccs:
        readable_pay = pay_cost_centers(conn, user, r.version_id)
        for cc, acc in conn.execute(
            select(pay_small_group.c.cost_center_id, pay_small_group.c.account_id).where(
                pay_small_group.c.version_id == r.version_id,
                pay_small_group.c.cost_center_id.in_(ccs),
            )
        ):
            if cc not in readable_pay:
                hidden_small.add((cc, acc))
    keys = {k for column in values for k in column}
    accounts = sheet_order(conn, {a for _, a in keys} | {a for _, a in hidden_small})
    types = {a[0]: a[5] for a in accounts}
    settings = line_settings(conn, r.version_id, types)
    placed: dict[Key, Placement] = {}
    for cc, a in keys:
        credited = cc in productive and a in credits
        if module is not None and not (credited or a in module or a in forwarded or a in pay):
            continue
        side = forwarded[a].side if a in forwarded else None
        placed[(cc, a)] = placement(
            Use(types.get(a), credited=credited, forwarded=side, setting=settings.get(a))
        )
    values = [{k: v for k, v in column.items() if k in placed} for column in values]
    used = {a for _, a in placed}
    status = {
        cc: s
        for cc, s in conn.execute(
            select(workflow_status.c.unit_id, workflow_status.c.status).where(
                workflow_status.c.version_id == r.version_id,
                workflow_status.c.module == MODULE_COST_CENTER,
                workflow_status.c.unit_id.in_(ccs),
            )
        )
    }
    group_of = {a[0]: a[3] for a in accounts}
    hidden_groups = {(cc, group_of[a]) for cc, a in hidden_small if a in group_of}
    return _Read(
        ctx,
        node,
        nodes,
        [c for c, _ in specs],
        cost_centers,
        placed,
        values,
        [a for a in accounts if a[0] in used],
        {cc: status.get(cc, "not_started") for cc in ccs},
        hidden_small,
        hidden_groups,
    )


def _shown(where: Placement, parts: Parts | None) -> Amount:
    """A cost center x account's year as the sheet shows it."""
    if parts is None or (parts[0] is None and parts[1] is None):
        return None
    return ((parts[0] or Decimal(0)) + (parts[1] or Decimal(0))) * shown_sign(where)


def _total_year(lines: list[tuple[Placement, Parts]]) -> dict[Total, Amount]:
    result = totals([(w, list(p)) for w, p in lines], 2)
    return {t: plus(v[0], v[1]) for t, v in result.items()}


def _reference(read: _Read, reference: int | None) -> int | None:
    n = len(read.columns)
    if n == 0:
        return None
    if reference is None:
        return 0
    if not 0 <= reference < n:
        raise RoundError(tr("comparison column {reference} doesn't exist", reference=reference + 1))
    return reference


def _deviate(values: list[Amount], ref: int | None) -> tuple[Amount, Amount]:
    if ref is None:
        return None, None
    return deviation(values[-1], values[ref])


# --- Overview -------------------------------------------------------------------------------------


@dataclass
class OverviewRow:
    kind: Literal["group", "account"]
    code: str
    name: str
    group_code: str
    values: list[Amount]  # per comparison column, the plan last
    deviation: Amount
    percent: Amount
    hidden_small: bool = False  # missing small-group personnel costs hidden from this reader


@dataclass
class OverviewTotal:
    line: Total
    values: list[Amount]
    deviation: Amount
    percent: Amount
    hidden_small: bool = False


@dataclass
class Overview:
    version_code: str
    version_name: str
    fiscal_year: int
    version_kind: str
    node: Node
    nodes: list[Node]
    cost_centers: int
    columns: list[ComparisonColumn]
    reference: int | None
    rows: list[OverviewRow]
    totals: list[OverviewTotal]
    by_status: dict[Status, int]
    # A single cost center as the node: its status and what the user may do on it now.
    status: Status | None = None
    actions: list[Action] = field(default_factory=list)
    hr_review: Literal["waiting", "confirmed"] | None = None
    small_groups: int = 0
    # Cost centers below the node with small-group personnel costs hidden from this reader.
    hidden_small: int = 0


def overview(
    engine: Engine, user: User, version_code: str, node: str | None, reference: int | None
) -> Overview:
    with unit_of_work(engine, user) as conn:
        read = _read(conn, user, version_code, node, fold=True)
    ref = _reference(read, reference)
    width = len(read.values)
    per_account: dict[int, list[Amount]] = defaultdict(lambda: [None] * width)
    for (cc, a), where in read.placed.items():
        row = per_account[a]
        for i, column in enumerate(read.values):
            row[i] = plus(row[i], _shown(where, column.get((cc, a))))
    hidden_accounts = {a for _, a in read.hidden_small}
    hidden_ccs = {cc for cc, _ in read.hidden_small}
    rows: list[OverviewRow] = []
    group: OverviewRow | None = None
    for a, code, name, gcode, gname, _ in read.accounts:
        if group is None or group.code != gcode:
            group = OverviewRow("group", gcode, gname, gcode, [None] * width, None, None)
            rows.append(group)
        values = per_account[a]
        hidden = a in hidden_accounts
        rows.append(
            OverviewRow("account", code, name, gcode, values, *_deviate(values, ref), hidden)
        )
        group.values = [plus(g, v) for g, v in zip(group.values, values, strict=True)]
        if hidden:
            group.hidden_small = True
    for r_ in rows:
        if r_.kind == "group":
            r_.deviation, r_.percent = _deviate(r_.values, ref)
    by_line = [
        _total_year([(w, column[k]) for k, w in read.placed.items() if k in column])
        for column in read.values
    ]
    shown_totals = [
        OverviewTotal(
            t,
            values := [col[t] for col in by_line],
            *_deviate(values, ref),
            bool(hidden_accounts) and t in ("primary_costs", "total_costs", "balance"),
        )
        for t in TOTALS
        if t in ("total_costs", "balance") or any(col[t] is not None for col in by_line)
    ]
    counts: dict[Status, int] = defaultdict(int)
    for s in read.status.values():
        counts[s] += 1
    r = read.ctx.round
    status: Status | None = None
    actions: list[Action] = []
    hr_review: Literal["waiting", "confirmed"] | None = None
    small_groups = 0
    if not read.node.is_group:
        found = next(
            (
                x
                for x in workflow_overview(engine, user, version_code, date.today()).rows
                if x.kind == "cost_center" and x.code == read.node.code
            ),
            None,
        )
        if found is not None:
            status, actions = found.status, found.actions
            hr_review, small_groups = found.hr_review, found.small_groups
    return Overview(
        r.code,
        r.name,
        r.fiscal_year,
        r.kind,
        read.node,
        read.nodes,
        len(read.cost_centers),
        read.columns,
        ref,
        rows,
        shown_totals,
        dict(counts),
        status,
        actions,
        hr_review,
        small_groups,
        len(hidden_ccs),
    )


# --- Breakdown ------------------------------------------------------------------------------------

What = Literal["account", "group", "total"]
# What a reviewer decides on a cost center from its amounts; submitting stays the planner's.
DECISIONS: tuple[Action, ...] = ("approve", "reject", "reopen")


@dataclass
class Share:
    """One cost center's part of an Overview value."""

    code: str
    name: str
    status: Status
    values: list[Amount]  # per comparison column, the plan last
    deviation: Amount
    percent: Amount
    actions: list[Action] = field(default_factory=list)  # what the user may do now
    hr_review: Literal["waiting", "confirmed"] | None = None
    small_groups: int = 0


@dataclass
class Breakdown:
    what: What
    code: str
    reference: int | None
    shares: list[Share]


def _per_cost_center(read: _Read, what: What, code: str) -> dict[int, list[Amount]]:
    """Per cost center, the value of an account, a group or a total line, in every column."""
    width = len(read.values)
    out: dict[int, list[Amount]] = {}
    match what:
        case "total":
            line = next((t for t in TOTALS if t == code), None)
            if line is None:
                raise NotFoundError(tr("total line {code} not found", code=code))
            by_cc: dict[int, list[tuple[Key, Placement]]] = defaultdict(list)
            for k, w in read.placed.items():
                by_cc[k[0]].append((k, w))
            for cc in read.cost_centers:
                lines = [
                    _total_year([(w, column[k]) for k, w in by_cc[cc] if k in column])[line]
                    for column in read.values
                ]
                if any(v is not None for v in lines):
                    out[cc] = lines
        case "account" | "group":
            wanted = {
                a
                for a, acode, _, gcode, _, _ in read.accounts
                if code == (acode if what == "account" else gcode)
            }
            if not wanted:
                raise NotFoundError(tr("{what} {code} not found", what=what, code=code))
            for (cc, a), where in read.placed.items():
                if a not in wanted:
                    continue
                row = out.setdefault(cc, [None] * width)
                for i, column in enumerate(read.values):
                    row[i] = plus(row[i], _shown(where, column.get((cc, a))))
    return out


def breakdown(
    engine: Engine,
    user: User,
    version_code: str,
    node: str | None,
    reference: int | None,
    what: What,
    code: str,
) -> Breakdown:
    """The cost centers that make up one value of the Overview, largest deviation first."""
    with unit_of_work(engine, user) as conn:
        read = _read(conn, user, version_code, node)
    ref = _reference(read, reference)
    # The Status page's actions, so a reviewer decides where the amounts are (ADR 0037).
    status_rows = {
        row.code: row
        for row in workflow_overview(engine, user, version_code, date.today()).rows
        if row.kind == "cost_center"
    }
    shares = []
    for cc, values in _per_cost_center(read, what, code).items():
        cc_code, cc_name = read.cost_centers[cc]
        dev, pct = _deviate(values, ref)
        row = status_rows.get(cc_code)
        shares.append(
            Share(
                cc_code,
                cc_name,
                read.status[cc],
                values,
                dev,
                pct,
                [a for a in (row.actions if row else []) if a in DECISIONS],
                row.hr_review if row else None,
                row.small_groups if row else 0,
            )
        )
    shares.sort(key=lambda s: (-abs(s.deviation or Decimal(0)), s.code))
    return Breakdown(what, code, ref, shares)


# --- Deviations -----------------------------------------------------------------------------------

By = Literal["account", "group"]
Sort = Literal["amount", "percent"]
Flag = Literal["new", "dropped"]


@dataclass
class Filters:
    min_amount: Decimal | None = None
    min_percent: Decimal | None = None
    line: Placement | None = None  # where the account is placed
    group: str | None = None  # an account group's code
    status: Status | None = None
    sort: Sort = "amount"


@dataclass
class DeviationLine:
    cost_center_code: str
    cost_center_name: str
    status: Status
    code: str  # the account, or the account group
    name: str
    group_code: str
    group_name: str
    lines: list[Placement]  # where its accounts are placed
    plan: Amount
    reference: Amount
    deviation: Amount
    percent: Amount
    flag: Flag | None
    notes_open: int = 0
    notes_resolved: int = 0
    hidden_small: bool = False


@dataclass
class Deviations:
    version_code: str
    node: Node
    nodes: list[Node]
    columns: list[ComparisonColumn]
    reference: int | None
    by: By
    lines: list[DeviationLine]
    total: int  # lines before the filters


def _flag(plan: Amount, ref: Amount) -> Flag | None:
    if not plan and ref:
        return "dropped"
    if plan and not ref:
        return "new"
    return None


def _matches(line: DeviationLine, f: Filters) -> bool:
    if f.min_amount is not None and abs(line.deviation or ZERO) < f.min_amount:
        return False
    if (
        f.min_percent is not None
        and line.flag is None
        and (line.percent is None or abs(line.percent) < f.min_percent)
    ):
        return False
    if f.line is not None:
        # An account placed by sign counts as forwarded in and forwarded out.
        hits = {f.line, "forwarding"} if f.line in ("forwarded_in", "forwarded_out") else {f.line}
        if not hits & set(line.lines):
            return False
    if f.group is not None and line.group_code != f.group:
        return False
    return f.status is None or line.status == f.status


def _order(line: DeviationLine, sort: Sort) -> tuple[int, Decimal, str, str]:
    if sort == "percent":
        rank = 0 if line.flag else 1
        return rank, -abs(line.percent or ZERO), line.cost_center_code, line.code
    return 0, -abs(line.deviation or ZERO), line.cost_center_code, line.code


def deviations(
    engine: Engine,
    user: User,
    version_code: str,
    node: str | None,
    reference: int | None,
    by: By,
    filters: Filters,
) -> Deviations:
    """The node's cost center x account (or account group) lines against the reference, filtered
    and sorted. A line blank on both sides isn't listed; a new or dropped one has no percentage
    (ADR 0037)."""
    with unit_of_work(engine, user) as conn:
        read = _read(conn, user, version_code, node)
        marks = markers_of(conn, user, read.ctx.round, "cost_center", list(read.cost_centers))
    ref = _reference(read, reference)
    meta = {a: (code, name, gcode, gname) for a, code, name, gcode, gname, _ in read.accounts}
    grouped: dict[tuple[int, str], DeviationLine] = {}
    for (cc, a), where in read.placed.items():
        code, name, gcode, gname = meta[a]
        plan = _shown(where, read.values[-1].get((cc, a)))
        refv = None if ref is None else _shown(where, read.values[ref].get((cc, a)))
        key = (cc, code if by == "account" else gcode)
        line = grouped.get(key)
        if line is None:
            cc_code, cc_name = read.cost_centers[cc]
            line = grouped[key] = DeviationLine(
                cc_code,
                cc_name,
                read.status[cc],
                code if by == "account" else gcode,
                name if by == "account" else gname,
                gcode,
                gname,
                [],
                None,
                None,
                None,
                None,
                None,
            )
        line.plan = plus(line.plan, plan)
        line.reference = plus(line.reference, refv)
        if where not in line.lines:
            line.lines.append(where)
        mark = marks.get(cc, {}).get((a, None, None))
        if mark is not None:
            line.notes_open += mark.open
            line.notes_resolved += mark.resolved
        if by == "account" and (cc, a) in read.hidden_small:
            line.hidden_small = True
    if by == "group":
        for cc, gcode in read.hidden_groups:
            if (found := grouped.get((cc, gcode))) is not None:
                found.hidden_small = True
    listed = []
    for line in grouped.values():
        if line.plan is None and line.reference is None:
            continue
        line.deviation, line.percent = deviation(line.plan, line.reference)
        line.flag = _flag(line.plan, line.reference)
        if line.flag:
            line.percent = None
        listed.append(line)
    shown = sorted(
        (x for x in listed if _matches(x, filters)), key=lambda x: _order(x, filters.sort)
    )
    return Deviations(
        read.ctx.round.code,
        read.node,
        read.nodes,
        read.columns,
        ref,
        by,
        shown,
        len(listed),
    )
