"""The sales sheet of one entity (ADR 0043): its lines, made of the round's outer and inner
dimensions, with the round's sales comparison columns beside the plan (prior-year actuals, the
year's actuals to date, another version), one figure at a time (sales or order intake); edits of
months, quarters or the year, and undo of a change batch.

A line's year or quarter total spreads by the round's sales spread: evenly, like the line's
prior-year actuals (evenly where it has none), or by a seasonality profile. A forecast's closed
months show actuals, read live, and a year total typed there is the full year (ADR 0015)."""

import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from typing import Any, Literal, cast

from sqlalchemy import (
    BigInteger,
    Column,
    Connection,
    Engine,
    and_,
    column,
    delete,
    func,
    insert,
    select,
    update,
    values,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert

from planlayer.access import User, sales_rights
from planlayer.domain.entry_forms import weights
from planlayer.domain.periods import closed_months
from planlayer.domain.spreading import Profile, spread
from planlayer.domain.workflow import EDITABLE, Status
from planlayer.rounds import NotFoundError, RoundRef, fiscal_periods, get_round, not_open
from planlayer.sales.setup import (
    COLUMNS,
    DIMENSION_IDS,
    Dimension,
    Figure,
    SalesSettings,
    Spread,
    settings_of,
)
from planlayer.sheet import (
    MONTHS,
    Cell,
    ComparisonColumn,
    Conflict,
    ConflictError,
    EditError,
    LockedError,
    actuals_id,
    edit_months,
    fits,
    in_batch,
    lock_refusals,
    parse_amount,
    version_year,
    with_actuals,
)
from planlayer.store.bulk import chunked, insert_all
from planlayer.store.schema import (
    AMOUNT,
    AMOUNT_TYPE,
    BASE_LAYER,
    CUSTOMER,
    ENTITY,
    H_BUSINESS_LINE,
    H_COUNTRY,
    H_PRODUCT,
    MODULE_SALES,
    NEW_CUSTOMERS,
    OTHER_CUSTOMERS,
    fact_sales,
    hier_edge,
    member,
    round_member,
    sales_change_log,
    sales_line,
    seasonality_profile,
    version,
    workflow_status,
)
from planlayer.store.uow import system_rights, unit_of_work
from planlayer.texts import tr
from planlayer.words import FIGURE, SALES_DIMENSION, STATUS, month_name

HIERARCHIES: dict[Dimension, int | None] = {
    "business_line": H_BUSINESS_LINE,
    "customer": None,
    "product": H_PRODUCT,
    "country": H_COUNTRY,
}
Key = tuple[int, int | None]  # a line: its outer member, its inner member


@dataclass
class Unit:
    code: str
    name: str
    status: Status
    can_write: bool


@dataclass
class Line:
    kind: str  # "group" or "line"
    code: str  # a group's member; a line's outer member
    name: str
    inner_code: str | None
    inner_name: str | None
    comparisons: list[list[Decimal | None]]  # per comparison column, its months; a group: none
    plan: list[Cell]
    added: bool = False  # added by a planner, so it can be taken off again
    # Last year's actuals per month, whatever the columns: the Overview compares with them.
    prior: list[Decimal | None] = field(default_factory=list)


@dataclass
class SalesGrid:
    round: RoundRef
    entity_code: str
    entity_name: str
    figure: Figure
    figures: list[Figure]
    outer: Dimension
    inner: Dimension | None
    status: Status
    lock_reason: str | None
    periods: list[date]
    closed: int
    comparisons: list[ComparisonColumn]
    rows: list[Line]
    can_recall: bool
    spread: Spread  # what a typed total spreads by
    profile_name: str | None  # the profile a profile spread spreads by


@dataclass
class SalesEdit:
    outer_code: str
    inner_code: str | None
    month: int | None
    quarter: int | None
    value: str | None
    expected: list[int | None]


@dataclass
class _Context:
    round: RoundRef
    settings: SalesSettings
    entity_id: int
    entity_code: str
    entity_name: str
    figure: Figure
    status: Status
    lock_reason: str | None
    can_write: bool
    periods: list[date]
    prior_periods: list[date]
    actuals_id: int
    profile: tuple[str, Profile] | None  # name and values of the profile a total spreads by

    @property
    def version_id(self) -> int:
        return self.round.version_id

    @property
    def closed(self) -> int:
        return closed_months(self.periods, self.round.actuals_through)

    @property
    def outer_col(self) -> Column[int]:
        return cast(Column[int], fact_sales.c[COLUMNS[self.settings.outer]])

    @property
    def inner_col(self) -> Column[int] | None:
        inner = self.settings.inner
        return None if inner is None else cast(Column[int], fact_sales.c[COLUMNS[inner]])


def status_of(conn: Connection, version_id: int, entity_id: int) -> Status:
    found = conn.execute(
        select(workflow_status.c.status).where(
            workflow_status.c.version_id == version_id,
            workflow_status.c.module == MODULE_SALES,
            workflow_status.c.unit_id == entity_id,
        )
    ).scalar()
    return cast(Status, found or "not_started")


def enabled_entities(conn: Connection, version_id: int) -> dict[int, bool]:
    """Every entity the round has seen for sales, enabled or not."""
    return {
        m: e
        for m, e in conn.execute(
            select(round_member.c.member_id, round_member.c.enabled).where(
                round_member.c.version_id == version_id, round_member.c.module == MODULE_SALES
            )
        )
    }


def _context(
    conn: Connection,
    user: User,
    version_code: str,
    entity_code: str,
    figure: str | None,
    *,
    lock: Literal["share", "update"] | None = None,
) -> _Context:
    r = get_round(conn, version_code, lock=lock)
    settings = settings_of(conn, r.version_id)
    if settings is None:
        raise NotFoundError(tr("{code} doesn't plan sales", code=version_code))
    rights = sales_rights(conn, user)
    entity = conn.execute(
        select(member).where(
            member.c.dim_id == ENTITY, member.c.code == entity_code, member.c.is_group.is_(False)
        )
    ).first()
    # An entity the user may not read is not found, like a missing one (ADR 0009).
    if entity is None or entity.member_id not in rights:
        raise NotFoundError(tr("entity {code} not found", code=entity_code))
    chosen = cast(Figure, figure or settings.figures[0])
    if chosen not in settings.figures:
        raise NotFoundError(
            tr(
                "{code} doesn't plan {figure}",
                code=version_code,
                figure=tr(FIGURE[chosen]),
            )
        )
    status = status_of(conn, r.version_id, entity.member_id)
    can_write = rights[entity.member_id]
    reason: str | None = None
    if r.status != "open" and not (r.status == "setup" and user.is_controller):
        reason = not_open(r.status)
    elif not enabled_entities(conn, r.version_id).get(entity.member_id, False):
        reason = tr("the entity's sales are not planned in this round")
    elif status not in EDITABLE:
        reason = tr("the entity's sales are {status}", status=tr(STATUS[status]))
    elif not can_write:
        reason = tr("you may only read this entity's sales")
    periods = fiscal_periods(conn, r.fiscal_year)
    profile = None
    if settings.spread == "profile":
        p = conn.execute(
            select(seasonality_profile).where(seasonality_profile.c.code == settings.profile_code)
        ).one()
        profile = (p.name, Profile(tuple(p.values), p.entered_as))
    return _Context(
        r,
        settings,
        entity.member_id,
        entity.code,
        entity.name,
        chosen,
        status,
        reason,
        can_write,
        periods,
        fiscal_periods(conn, r.fiscal_year - 1),
        actuals_id(conn),
        profile,
    )


def _values(
    conn: Connection,
    ctx: _Context,
    version_id: int,
    periods: list[date],
    *,
    lock: bool = False,
    remap: Callable[[Key], Key | None] | None = None,
) -> dict[Key, dict[date, tuple[int, Decimal, int]]]:
    """Amounts per line and month (id, amount, row version), summed over the dimensions the
    lines don't name for actuals. ``remap`` puts actuals on the line they count on (a customer
    not planned one by one on *Other customers*); None drops them. Rows without the outer member
    are on no line, unless the outer dimension is customers."""
    f = fact_sales
    inner = ctx.inner_col
    where = [
        f.c.version_id == version_id,
        f.c.layer_id == BASE_LAYER,
        f.c.measure_id == AMOUNT,
        f.c.figure == ctx.figure,
        f.c.dim_entity == ctx.entity_id,
        f.c.period.in_(periods),
    ]
    if remap is None or ctx.settings.outer != "customer":
        where.append(ctx.outer_col.is_not(None))
    if inner is not None and (remap is None or ctx.settings.inner != "customer"):
        where.append(inner.is_not(None))
    out: dict[Key, dict[date, tuple[int, Decimal, int]]] = defaultdict(dict)
    query = select(f.c.id, ctx.outer_col, inner if inner is not None else f.c.id, f.c.period,
                   f.c.amount, f.c.row_version).where(*where)  # fmt: skip
    if lock:
        query = query.order_by(f.c.id).with_for_update()
    for fid, outer_id, inner_id, period, amount, row_version in conn.execute(query):
        found: Key | None = (outer_id, inner_id if inner is not None else None)
        if remap is not None:
            found = remap(cast(Key, found))
        if found is None or found[0] is None or (inner is not None and found[1] is None):
            continue
        key = found
        if period in out[key]:  # actuals booked on dimensions the lines don't name: summed
            old = out[key][period]
            out[key][period] = (old[0], old[1] + amount, old[2])
        else:
            out[key][period] = (fid, amount, row_version)
    return out


def _months(
    values: dict[date, tuple[int, Decimal, int]] | None, periods: list[date]
) -> list[Decimal | None]:
    found = values or {}
    return [found[p][1] if p in found else None for p in periods]


def _members(conn: Connection, ids: Iterable[int]) -> dict[int, Any]:
    wanted = sorted(set(ids))
    return {
        r.member_id: r for r in conn.execute(select(member).where(member.c.member_id.in_(wanted)))
    }


def _placement(
    conn: Connection, dim: Dimension, ids: Iterable[int]
) -> dict[int, tuple[int | None, int]]:
    """Each member's parent in the dimension's hierarchy and its order among siblings."""
    hier = HIERARCHIES[dim]
    if hier is None:
        return {}
    return {
        m: (p, o)
        for m, p, o in conn.execute(
            select(hier_edge.c.member_id, hier_edge.c.parent_id, hier_edge.c.sort_order).where(
                hier_edge.c.hier_id == hier, hier_edge.c.member_id.in_(sorted(set(ids)))
            )
        )
    }


def info_code(members: dict[int, Any], member_id: int | None) -> str:
    return members[member_id].code if member_id in members else ""


def _total(values: list[Decimal | None]) -> Decimal:
    return sum((v for v in values if v is not None), Decimal(0))


@dataclass
class _SheetLines:
    """Which lines an entity's sheet has beyond its values: the planner's added lines, the
    built-in *New customers* lines, and the customers planned one by one (the detail rule)."""

    customer: Literal["outer", "inner"] | None  # where customers are on a line, if at all
    detailed: set[int] | None  # None: every customer is planned one by one
    other_id: int
    new_id: int
    added: set[Key]

    def remap(self, key: Key) -> Key | None:
        """The line an actual counts on: a customer not planned one by one, or none, on Other
        customers."""
        if self.customer is None or self.detailed is None:
            return key if key[0] is not None else None
        outer, inner = key
        if self.customer == "outer":
            return (outer if outer in self.detailed else self.other_id, inner)
        if outer is None:
            return None
        return (outer, inner if inner in self.detailed else self.other_id)

    def with_built_in(self, keys: set[Key], *, two_dim: bool = False) -> set[Key]:
        """New customers: on its own, or with each member of the other dimension on the sheet."""
        if self.customer is None:
            return keys
        extra: set[Key]
        match self.customer:
            case "outer" if two_dim:
                extra = {(self.new_id, i) for _, i in keys if i is not None}
            case "outer":
                extra = {(self.new_id, None)}
            case _:
                extra = {(o, self.new_id) for o, _ in keys}
        return keys | extra

    def rank(self, member_id: int) -> int:
        return {self.other_id: 1, self.new_id: 2}.get(member_id, 0)


def _built_in(conn: Connection) -> tuple[int, int]:
    found = dict(
        conn.execute(
            select(member.c.code, member.c.member_id).where(
                member.c.dim_id == CUSTOMER,
                member.c.code.in_([OTHER_CUSTOMERS, NEW_CUSTOMERS]),
            )
        ).all()
    )
    return found[OTHER_CUSTOMERS], found[NEW_CUSTOMERS]


def _sheet_lines(conn: Connection, ctx: _Context) -> _SheetLines:
    settings = ctx.settings
    side: Literal["outer", "inner"] | None = (
        "outer"
        if settings.outer == "customer"
        else "inner"
        if settings.inner == "customer"
        else None
    )
    other_id, new_id = _built_in(conn)
    added = {
        (o, i if settings.inner else None)
        for o, i in conn.execute(
            select(sales_line.c.outer_id, sales_line.c.inner_id).where(
                sales_line.c.version_id == ctx.version_id, sales_line.c.dim_entity == ctx.entity_id
            )
        )
        if settings.inner is None or i is not None
    }
    detailed: set[int] | None = None
    if side is not None and settings.detail_rule != "all":
        detailed = _by_rule(conn, ctx)
        detailed |= {o if side == "outer" else cast(int, i) for o, i in added}
        detailed |= set(
            conn.execute(
                select(fact_sales.c.dim_customer)
                .where(
                    fact_sales.c.version_id == ctx.version_id,
                    fact_sales.c.dim_entity == ctx.entity_id,
                    fact_sales.c.dim_customer.is_not(None),
                )
                .distinct()
            ).scalars()
        )
        detailed |= {other_id, new_id}
    return _SheetLines(side, detailed, other_id, new_id, added)


def _by_rule(conn: Connection, ctx: _Context) -> set[int]:
    """The customers the detail rule picks: by last year's sales (order intake where the round
    plans none), the largest first."""
    settings = ctx.settings
    figure = "sales" if "sales" in settings.figures else "order_intake"
    f = fact_sales
    totals = conn.execute(
        select(f.c.dim_customer, func.sum(f.c.amount).label("total"))
        .where(
            f.c.version_id == ctx.actuals_id,
            f.c.layer_id == BASE_LAYER,
            f.c.measure_id == AMOUNT,
            f.c.figure == figure,
            f.c.dim_entity == ctx.entity_id,
            f.c.period.in_(ctx.prior_periods),
            f.c.dim_customer.is_not(None),
        )
        .group_by(f.c.dim_customer)
        .order_by(func.sum(f.c.amount).desc(), f.c.dim_customer)
    ).all()
    ranked = [(c, t) for c, t in totals if t > 0]
    value = settings.detail_value or Decimal(0)
    if settings.detail_rule == "top":
        return {c for c, _ in ranked[: int(value)]}
    target = sum((t for _, t in ranked), Decimal(0)) * value / 100
    picked: set[int] = set()
    reached = Decimal(0)
    for c, t in ranked:
        if reached >= target:
            break
        picked.add(c)
        reached += t
    return picked


def read_grid(
    engine: Engine, user: User, version_code: str, entity_code: str, figure: str | None = None
) -> SalesGrid:
    with unit_of_work(engine, user) as conn:
        return read_grid_in(conn, user, version_code, entity_code, figure)


def read_grid_in(
    conn: Connection,
    user: User,
    version_code: str,
    entity_code: str,
    figure: str | None = None,
    *,
    with_comparisons: bool = True,
) -> SalesGrid:
    ctx = _context(conn, user, version_code, entity_code, figure)
    lines = _sheet_lines(conn, ctx)
    plan = _values(conn, ctx, ctx.version_id, ctx.periods)
    prior = _values(conn, ctx, ctx.actuals_id, ctx.prior_periods, remap=lines.remap)
    closed = ctx.closed
    actual = (
        _values(conn, ctx, ctx.actuals_id, ctx.periods[:closed], remap=lines.remap)
        if closed
        else {}
    )
    columns, compared = _comparisons(conn, ctx, lines, prior) if with_comparisons else ([], [])
    keys = lines.with_built_in(
        set(plan)
        | set(prior)
        | set(actual)
        | lines.added
        | {k for values in compared for k in values},
        two_dim=ctx.settings.inner is not None,
    )
    info = _members(conn, [k for key in keys for k in key if k is not None])
    outer, inner = ctx.settings.outer, ctx.settings.inner
    outer_place = _placement(conn, outer, {o for o, _ in keys})
    inner_place = _placement(conn, inner, {i for _, i in keys if i is not None}) if inner else {}
    parent_ids = {p for p, _ in outer_place.values() if p is not None}
    parents = _members(conn, parent_ids)
    parent_place = _placement(conn, outer, parent_ids)
    # Imported here: the sales workflow builds on the sheet.
    from planlayer.sales.workflow import can_recall

    recall = can_recall(conn, user, ctx.round.status, ctx.entity_id, ctx.status)

    def line(key: Key) -> Line:
        cells = plan.get(key, {})
        months = [
            Cell(actual[key][p][1] if key in actual and p in actual[key] else None, None)
            if m < closed
            else Cell(cells[p][1], cells[p][2])
            if p in cells
            else Cell(None, None)
            for m, p in enumerate(ctx.periods)
        ]
        o, i = info[key[0]], info[key[1]] if key[1] is not None else None
        return Line(
            "line",
            o.code,
            o.name,
            i.code if i is not None else None,
            i.name if i is not None else None,
            [values.get(key, [None] * MONTHS) for values in compared],
            months,
            key in lines.added,
            _months(prior.get(key), ctx.prior_periods),
        )

    def prior_total(key: Key) -> Decimal:
        return _total(_months(prior.get(key), ctx.prior_periods))

    def order(
        place: dict[int, tuple[int | None, int]], member_id: int, key: Key
    ) -> tuple[Any, ...]:
        # By the hierarchy's order; a dimension without one (customers): the largest first,
        # then Other customers and New customers.
        if place:
            return (place.get(member_id, (None, 0))[1], info[member_id].code)
        return (lines.rank(member_id), -prior_total(key), info[member_id].name)

    rows: list[Line] = []
    blank = [Cell(None, None)] * MONTHS
    if inner is not None:
        by_outer: dict[int, list[Key]] = defaultdict(list)
        for key in keys:
            by_outer[key[0]].append(key)
        outer_total = {
            o: sum((prior_total(k) for k in ks), Decimal(0)) for o, ks in by_outer.items()
        }
        groups = sorted(
            by_outer,
            key=lambda o: (
                (outer_place.get(o, (None, 0))[1], info[o].code)
                if outer_place
                else (lines.rank(o), -outer_total[o], info[o].name)
            ),
        )
        for o in groups:
            rows.append(Line("group", info[o].code, info[o].name, None, None, [], blank))
            for key in sorted(by_outer[o], key=lambda k: order(inner_place, cast(int, k[1]), k)):
                rows.append(line(key))
    else:
        # One dimension: its lines grouped under their parent in its hierarchy, if it has one.
        by_parent: dict[int | None, list[Key]] = defaultdict(list)
        for key in keys:
            by_parent[outer_place.get(key[0], (None, 0))[0]].append(key)
        for p in sorted(
            by_parent,
            key=lambda p: (
                p is None,
                parent_place.get(p, (None, 0))[1] if p else 0,
                info_code(parents, p),
            ),
        ):
            if p is not None:
                rows.append(
                    Line(
                        "group",
                        parents[p].code,
                        parents[p].name,
                        None,
                        None,
                        [],
                        blank,
                    )
                )
            for key in sorted(by_parent[p], key=lambda k: order(outer_place, k[0], k)):
                rows.append(line(key))
    return SalesGrid(
        ctx.round,
        ctx.entity_code,
        ctx.entity_name,
        ctx.figure,
        ctx.settings.figures,
        outer,
        inner,
        ctx.status,
        ctx.lock_reason,
        ctx.periods,
        closed,
        columns,
        rows,
        recall,
        ctx.settings.spread,
        None if ctx.profile is None else ctx.profile[0],
    )


def _comparisons(
    conn: Connection,
    ctx: _Context,
    lines: _SheetLines,
    prior: dict[Key, dict[date, tuple[int, Decimal, int]]],
) -> tuple[list[ComparisonColumn], list[dict[Key, list[Decimal | None]]]]:
    """The round's sales comparison columns and their months per line, on the lines the sheet
    shows (a customer not planned one by one on Other customers). A forecast's year to date stops
    at its closed months; another round reads as its year does, a forecast's closed months as
    actuals (ADR 0015)."""
    year = ctx.round.fiscal_year
    columns: list[ComparisonColumn] = []
    values: list[dict[Key, list[Decimal | None]]] = []

    for c in ctx.settings.comparisons:
        match c.kind:
            case "prior_year_actuals":
                until = _actuals_until(conn, ctx, ctx.prior_periods)
                columns.append(
                    ComparisonColumn(
                        c.kind,
                        tr("Actual {year}", year=year - 1),
                        c.note,
                        until,
                        until is not None and until < ctx.prior_periods[-1],
                    )
                )
                values.append(_year(prior, ctx.prior_periods))
            case "actuals":
                periods = ctx.periods[: ctx.closed] if ctx.closed else ctx.periods
                until = _actuals_until(conn, ctx, periods)
                label = (
                    tr("YTD {period} {year}", period=_period_name(ctx), year=year)
                    if ctx.closed
                    else tr("Actual {year}", year=year)
                )
                partial = bool(ctx.closed) or (until is not None and until < periods[-1])
                columns.append(ComparisonColumn(c.kind, label, c.note, until, partial))
                found = _values(conn, ctx, ctx.actuals_id, periods, remap=lines.remap)
                values.append(_year(found, ctx.periods))
            case _:
                other = conn.execute(
                    select(version.c.version_id, version.c.name).where(
                        version.c.code == c.version_code
                    )
                ).one()
                periods, closed = version_year(conn, other.version_id, ctx.periods)
                own = _year(
                    _values(conn, ctx, other.version_id, periods, remap=lines.remap), periods
                )
                if closed:
                    booked = _values(conn, ctx, ctx.actuals_id, periods[:closed], remap=lines.remap)
                    own = with_actuals(own, _year(booked, periods), closed)
                columns.append(ComparisonColumn(c.kind, other.name, c.note))
                values.append(own)
    return columns, values


def _year(
    found: dict[Key, dict[date, tuple[int, Decimal, int]]], periods: list[date]
) -> dict[Key, list[Decimal | None]]:
    """Each line's amounts over ``periods``, blank to twelve months."""
    return {k: _months(v, periods) + [None] * (MONTHS - len(periods)) for k, v in found.items()}


def _actuals_until(conn: Connection, ctx: _Context, periods: list[date]) -> date | None:
    """The last of ``periods`` with the entity's actuals of the figure: actuals are synced up
    to a month, so the months after it are missing, not zero."""
    f = fact_sales
    last: date | None = conn.execute(
        select(func.max(f.c.period)).where(
            f.c.version_id == ctx.actuals_id,
            f.c.figure == ctx.figure,
            f.c.dim_entity == ctx.entity_id,
            f.c.period.in_(periods),
        )
    ).scalar()
    return last


def _period_name(ctx: _Context) -> str:
    """The last closed month or quarter, as in "YTD Jun" or "YTD Q2"."""
    if ctx.round.grain == "quarter":
        return f"Q{ctx.closed // 3}"
    return month_name(ctx.periods[ctx.closed - 1])


# --- Edits ----------------------------------------------------------------------------------------


def _line_ids(
    conn: Connection, ctx: _Context, lines: list[tuple[str, str | None]]
) -> dict[tuple[str, str | None], Key]:
    """Each line, by the codes of its outer and inner member, by their ids: leaves of the
    round's dimensions."""
    outer, inner = ctx.settings.outer, ctx.settings.inner

    def leaves(dim: Dimension, codes: set[str]) -> dict[str, int]:
        found = dict(
            conn.execute(
                select(member.c.code, member.c.member_id).where(
                    member.c.dim_id == DIMENSION_IDS[dim],
                    member.c.is_group.is_(False),
                    member.c.code.in_(sorted(codes)),
                )
            ).all()
        )
        missing = sorted(codes - set(found))
        if missing:
            raise EditError(
                tr(
                    "{dimension} not found: {codes}",
                    dimension=tr(SALES_DIMENSION[dim]),
                    codes=", ".join(missing),
                )
            )
        return found

    outers = leaves(outer, {o for o, _ in lines})
    if inner is None:
        if any(i is not None for _, i in lines):
            raise EditError(
                tr(
                    "this round's lines name one thing only: {dimension}",
                    dimension=tr(SALES_DIMENSION[outer]),
                )
            )
        return {(o, None): (outers[o], None) for o, _ in lines}
    if any(i is None for _, i in lines):
        raise EditError(tr("a line also needs: {dimension}", dimension=tr(SALES_DIMENSION[inner])))
    inners = leaves(inner, {cast(str, i) for _, i in lines})
    return {(o, i): (outers[o], inners[cast(str, i)]) for o, i in lines}


def _lock(conn: Connection, ctx: _Context) -> dict[Key, dict[date, tuple[int, Decimal, int]]]:
    """The entity's status first, in the order every write takes it, then its cells."""
    # Imported here: workflow builds on what the sheets share.
    from planlayer.workflow import lock_status

    lock_status(conn, ctx.version_id, [ctx.entity_id], MODULE_SALES)
    return _values(conn, ctx, ctx.version_id, ctx.periods, lock=True)


def apply_edits(
    engine: Engine,
    actor: User,
    version_code: str,
    entity_code: str,
    figure: str,
    edits: list[SalesEdit],
) -> str:
    """Apply all edits in one transaction, or none. Returns the change batch, which undo
    reverts."""
    return in_batch(
        engine, actor, lambda conn: _apply(conn, actor, version_code, entity_code, figure, edits)
    )


def _apply(
    conn: Connection,
    actor: User,
    version_code: str,
    entity_code: str,
    figure: str,
    edits: list[SalesEdit],
) -> None:
    ctx = _context(conn, actor, version_code, entity_code, figure, lock="share")
    if ctx.lock_reason is not None:
        raise LockedError(ctx.lock_reason)
    lines = _line_ids(conn, ctx, [(e.outer_code, e.inner_code) for e in edits])
    locked = _lock(conn, ctx)
    by_actuals = ctx.settings.spread == "actuals"
    closed = ctx.closed
    remap = None
    if by_actuals or closed:
        sheet_lines = _sheet_lines(conn, ctx)
        if sheet_lines.detailed is not None:
            # A customer edited directly is about to become detailed, so its own actuals stay on it.
            edited = {
                k[0] if sheet_lines.customer == "outer" else cast(int, k[1]) for k in lines.values()
            }
            sheet_lines = replace(sheet_lines, detailed=sheet_lines.detailed | edited)
        remap = sheet_lines.remap
    prior = _values(conn, ctx, ctx.actuals_id, ctx.prior_periods, remap=remap) if by_actuals else {}
    actual = _values(conn, ctx, ctx.actuals_id, ctx.periods[:closed], remap=remap) if closed else {}
    open_months = list(range(closed, MONTHS))

    conflicts: list[Conflict] = []
    writes: dict[tuple[Key, date], Decimal | None] = {}
    for e in edits:
        if len(e.expected) != MONTHS:
            raise EditError(tr("expected must list 12 row versions"))
        key = lines[(e.outer_code, e.inner_code)]
        label = e.outer_code if e.inner_code is None else f"{e.outer_code}/{e.inner_code}"
        months = edit_months(ctx.round.grain, e.month, e.quarter, closed, ctx.periods, label)
        if months is None:
            months = open_months
        for m in months:
            now = locked.get(key, {}).get(ctx.periods[m])
            if (key, ctx.periods[m]) not in writes and (now[2] if now else None) != e.expected[m]:
                conflicts.append(Conflict(label, m))
        value = parse_amount(e.value)
        if value is None or e.month is not None:
            for m in months:
                writes[(key, ctx.periods[m])] = value
            continue
        if e.quarter is None and closed:
            # A year total in a forecast is the full year: the open months take the rest.
            value -= _total(_months(actual.get(key), ctx.periods[:closed]))
        match ctx.settings.spread:
            case "actuals":
                w = weights(
                    "reference", MONTHS, None, _months(prior.get(key), ctx.prior_periods), months
                )
            case "profile":
                assert ctx.profile is not None
                w = weights("profile", MONTHS, ctx.profile[1], [], months)
            case "even":
                w = weights("even", MONTHS, None, [], months)
        for m, amount in zip(months, spread(value, w.weights), strict=True):
            if not fits(amount):
                raise EditError(tr("{label}: amount is too large", label=label))
            writes[(key, ctx.periods[m])] = amount
    if conflicts:
        raise ConflictError(conflicts)
    _write(conn, ctx, writes, locked)


def _write(
    conn: Connection,
    ctx: _Context,
    writes: dict[tuple[Key, date], Decimal | None],
    current: dict[Key, dict[date, tuple[int, Decimal, int]]],
) -> None:
    """Blank deletes a cell's row, a value updates it with the next row version or inserts it."""
    f = fact_sales
    deletes = [
        current[k][p][0] for (k, p), v in writes.items() if v is None and p in current.get(k, {})
    ]
    for part in chunked(deletes, 1):
        conn.execute(delete(f).where(f.c.id.in_(part)))
    updates = [
        (current[k][p][0], v)
        for (k, p), v in writes.items()
        if v is not None and p in current.get(k, {})
    ]
    for batch in chunked(updates, 2):
        vals = values(
            column("id", BigInteger),
            column("amount", AMOUNT_TYPE),
            name="v",
        ).data(list(batch))
        conn.execute(
            update(f)
            .where(f.c.id == vals.c.id)
            .values(amount=vals.c.amount, row_version=f.c.row_version + 1)
        )
    inserts = [
        {
            "version_id": ctx.version_id,
            "layer_id": BASE_LAYER,
            "measure_id": AMOUNT,
            "figure": ctx.figure,
            "period": p,
            "dim_entity": ctx.entity_id,
            COLUMNS[ctx.settings.outer]: k[0],
            **({COLUMNS[ctx.settings.inner]: k[1]} if ctx.settings.inner else {}),
            "amount": v,
        }
        for (k, p), v in writes.items()
        if v is not None and p not in current.get(k, {})
    ]
    if inserts:
        insert_all(conn, f, inserts)


def undo_batch(
    engine: Engine, actor: User, version_code: str, entity_code: str, figure: str, batch_id: str
) -> str:
    """Revert one of the actor's change batches on an entity's figure: every cell it wrote gets
    its old value back, as a new batch. Refused as a conflict if any of them changed since.
    Returns the new batch, so undoing that one redoes the change."""
    undo_id = uuid.uuid4().hex
    log = sales_change_log
    with lock_refusals(), unit_of_work(engine, actor, undo_id) as conn:
        ctx = _context(conn, actor, version_code, entity_code, figure, lock="share")
        if ctx.lock_reason is not None:
            raise LockedError(ctx.lock_reason)
        outer_log = log.c[COLUMNS[ctx.settings.outer]]
        inner_log = log.c[COLUMNS[ctx.settings.inner]] if ctx.settings.inner else None
        other_logs = [
            log.c[col]
            for dim, col in COLUMNS.items()
            if dim not in (ctx.settings.outer, ctx.settings.inner)
        ]
        with system_rights(conn, actor=actor.login):
            logged = conn.execute(
                select(
                    outer_log,
                    inner_log if inner_log is not None else log.c.id,
                    log.c.period,
                    log.c.old_amount,
                    log.c.new_amount,
                    *other_logs,
                )
                .where(
                    log.c.batch_id == batch_id,
                    log.c.actor == actor.login,
                    log.c.version_id == ctx.version_id,
                    log.c.dim_entity == ctx.entity_id,
                    log.c.figure == ctx.figure,
                    log.c.measure_id == AMOUNT,
                )
                .order_by(log.c.id)
            ).all()
        if not logged:
            raise NotFoundError(tr("no change of yours to undo on {code}", code=entity_code))
        for outer_id, inner_id, _, _, _, *others in logged:
            if (
                outer_id is None
                or (inner_log is not None and inner_id is None)
                or any(o is not None for o in others)
            ):
                raise EditError(tr("the sheet's line dimensions changed since that edit"))
        locked = _lock(conn, ctx)
        before: dict[tuple[Key, date], Decimal | None] = {}
        after: dict[tuple[Key, date], Decimal | None] = {}
        for outer_id, inner_id, period, old, new, *_ in logged:
            key: Key = (outer_id, inner_id if inner_log is not None else None)
            before.setdefault((key, period), old)
            after[(key, period)] = new
        changed = [
            (k, p)
            for (k, p), new in after.items()
            if (locked[k][p][1] if p in locked.get(k, {}) else None) != new
        ]
        if changed:
            info = _members(conn, [i for (k, _) in changed for i in k if i is not None])
            raise ConflictError(
                [
                    Conflict(
                        "/".join(info[i].code for i in k if i is not None), ctx.periods.index(p)
                    )
                    for k, p in changed
                ]
            )
        _write(conn, ctx, before, locked)
    return undo_id


def planning_units(engine: Engine, user: User, version_code: str) -> list[Unit]:
    """The entities whose sales the round plans and the user reads, with their status."""
    with unit_of_work(engine, user) as conn:
        r = get_round(conn, version_code)
        if settings_of(conn, r.version_id) is None:
            return []
        rights = sales_rights(conn, user)
        enabled = [
            m for m, on in enabled_entities(conn, r.version_id).items() if on and m in rights
        ]
        info = _members(conn, enabled)
        statuses = {
            u: cast(Status, s)
            for u, s in conn.execute(
                select(workflow_status.c.unit_id, workflow_status.c.status).where(
                    workflow_status.c.version_id == r.version_id,
                    workflow_status.c.module == MODULE_SALES,
                    and_(workflow_status.c.unit_id.in_(enabled)),
                )
            )
        }
    return sorted(
        (
            Unit(info[m].code, info[m].name, statuses.get(m, "not_started"), rights[m])
            for m in enabled
        ),
        key=lambda u: u.code,
    )


# --- Lines added to the sheet ---------------------------------------------------------------------


def _writable(
    conn: Connection, actor: User, version_code: str, entity_code: str, figure: str | None = None
) -> _Context:
    ctx = _context(conn, actor, version_code, entity_code, figure, lock="share")
    if ctx.lock_reason is not None:
        raise LockedError(ctx.lock_reason)
    from planlayer.workflow import lock_status

    lock_status(conn, ctx.version_id, [ctx.entity_id], MODULE_SALES)
    return ctx


def add_line(
    engine: Engine,
    actor: User,
    version_code: str,
    entity_code: str,
    outer: str,
    inner: str | None,
    figure: str | None = None,
) -> None:
    """A line on the entity's sheet, e.g. a customer lifted out of Other customers; one already
    there stays as it is."""
    with lock_refusals(), unit_of_work(engine, actor) as conn:
        ctx = _writable(conn, actor, version_code, entity_code, figure)
        outer_id, inner_id = _line_ids(conn, ctx, [(outer, inner)])[(outer, inner)]
        conn.execute(
            pg_insert(sales_line)
            .values(
                version_id=ctx.version_id,
                dim_entity=ctx.entity_id,
                outer_id=outer_id,
                inner_id=inner_id,
                added_by=actor.login,
            )
            .on_conflict_do_nothing()
        )


def remove_line(
    engine: Engine,
    actor: User,
    version_code: str,
    entity_code: str,
    outer: str,
    inner: str | None,
    figure: str | None = None,
) -> None:
    """Take an added line off the sheet; one with plan values keeps its line through them."""
    with lock_refusals(), unit_of_work(engine, actor) as conn:
        ctx = _writable(conn, actor, version_code, entity_code, figure)
        outer_id, inner_id = _line_ids(conn, ctx, [(outer, inner)])[(outer, inner)]
        conn.execute(
            delete(sales_line).where(
                sales_line.c.version_id == ctx.version_id,
                sales_line.c.dim_entity == ctx.entity_id,
                sales_line.c.outer_id == outer_id,
                sales_line.c.inner_id.is_(None)
                if inner_id is None
                else sales_line.c.inner_id == inner_id,
            )
        )


PROSPECT = "P-"
PROSPECT_LOCK = 2046  # advisory lock class: one prospect code picked at a time (ADR 0043)


def add_prospect(
    engine: Engine,
    actor: User,
    version_code: str,
    entity_code: str,
    name: str,
    other: str | None,
    figure: str | None = None,
) -> str:
    """A customer not yet won, named by the planner: a manual customer with the next code
    ``P-0001``, ``P-0002`` …, on a line of the entity's sheet with ``other``, the member of the
    other dimension when lines have two. Returns the prospect's code."""
    name = name.strip()
    if not name:
        raise EditError(tr("a prospect needs a name"))
    with lock_refusals(), unit_of_work(engine, actor) as conn:
        ctx = _writable(conn, actor, version_code, entity_code, figure)
        settings = ctx.settings
        if "customer" not in (settings.outer, settings.inner):
            raise EditError(tr("this round's sales lines name no customers"))
        conn.execute(select(func.pg_advisory_xact_lock(PROSPECT_LOCK)))
        taken = set(
            conn.execute(
                select(member.c.code).where(
                    member.c.dim_id == CUSTOMER, member.c.code.like(f"{PROSPECT}%")
                )
            ).scalars()
        )
        n = len(taken) + 1
        while f"{PROSPECT}{n:04d}" in taken:
            n += 1
        code = f"{PROSPECT}{n:04d}"
        conn.execute(
            insert(member).values(
                dim_id=CUSTOMER, code=code, name=name, is_group=False, origin="manual"
            )
        )
        pair: tuple[str, str | None]
        if settings.inner is None:
            pair = (code, None)
        elif other is None:
            raise EditError(
                tr(
                    "a prospect's line also needs: {dimension}",
                    dimension=tr(SALES_DIMENSION[_other(settings)]),
                )
            )
        else:
            pair = (code, other) if settings.outer == "customer" else (other, code)
        outer_id, inner_id = _line_ids(conn, ctx, [pair])[pair]
        conn.execute(
            insert(sales_line).values(
                version_id=ctx.version_id,
                dim_entity=ctx.entity_id,
                outer_id=outer_id,
                inner_id=inner_id,
                added_by=actor.login,
            )
        )
    return code


def _other(settings: SalesSettings) -> Dimension:
    """The dimension beside customers on a line with two."""
    return cast(Dimension, settings.inner if settings.outer == "customer" else settings.outer)


def addable(
    engine: Engine, user: User, version_code: str, entity_code: str
) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """What a line on the sheet can name: the leaves of the outer dimension, and of the inner
    one if lines have two, as (code, name), by name; the built-in customers last."""
    with unit_of_work(engine, user) as conn:
        ctx = _context(conn, user, version_code, entity_code, None)

        def leaves(dim: Dimension | None) -> list[tuple[str, str]]:
            if dim is None:
                return []
            rows = conn.execute(
                select(member.c.code, member.c.name).where(
                    member.c.dim_id == DIMENSION_IDS[dim], member.c.is_group.is_(False)
                )
            ).all()
            return sorted(((c, n) for c, n in rows), key=lambda r: (r[0].startswith("-"), r[1]))

        return leaves(ctx.settings.outer), leaves(ctx.settings.inner)
