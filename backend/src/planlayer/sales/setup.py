"""Sales planning in a round (ADR 0043): on or off, the entities whose sales it plans, the
dimensions the sheet's lines are made of, the figures planned, and what a typed total spreads
by."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Literal, cast

from sqlalchemy import Connection, delete, exists, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from planlayer.access import User
from planlayer.rounds import NotFoundError, RoundError, RoundRef
from planlayer.rounds.forms import Comparison, _set_comparisons
from planlayer.store.schema import (
    BUSINESS_LINE,
    COUNTRY,
    CUSTOMER,
    ENTITY,
    FIGURES,
    MODULE_SALES,
    PRODUCT,
    comparison,
    fact_sales,
    member,
    round_member,
    round_module,
    sales_line,
    sales_setting,
    seasonality_profile,
    version,
    workflow_event,
    workflow_status,
)
from planlayer.store.uow import system_rights
from planlayer.texts import and_list, joined, plural, tr
from planlayer.words import FIGURE, STATUS

Dimension = Literal["business_line", "customer", "product", "country"]
Figure = Literal["sales", "order_intake"]
DetailRule = Literal["share", "top", "all"]
# A year or quarter total spreads evenly, like the line's prior-year actuals (evenly where it has
# none, ADR 0007), or by a seasonality profile.
Spread = Literal["even", "actuals", "profile"]

# A dimension's members, and the fact column holding them.
DIMENSION_IDS: dict[Dimension, int] = {
    "business_line": BUSINESS_LINE,
    "customer": CUSTOMER,
    "product": PRODUCT,
    "country": COUNTRY,
}
COLUMNS: dict[Dimension, str] = {
    "business_line": "dim_business_line",
    "customer": "dim_customer",
    "product": "dim_product",
    "country": "dim_country",
}


@dataclass(frozen=True)
class SalesSettings:
    entities: list[str]  # codes of the entities planned
    outer: Dimension
    inner: Dimension | None
    figures: list[Figure]
    # Customers planned one by one: the largest making ``detail_value`` percent of last year's
    # sales, the top ``detail_value``, or all; the rest is summed on *Other customers*.
    detail_rule: DetailRule = "share"
    detail_value: Decimal | None = Decimal(80)
    spread: Spread = "even"
    profile_code: str | None = None  # the profile a ``profile`` spread spreads by
    # The sheet's comparison columns, in order: prior-year actuals, the year's actuals to date,
    # another version (ADR 0043). Last year's actuals order the lines and pick the customers
    # planned one by one whatever is shown.
    comparisons: list[Comparison] = field(
        default_factory=lambda: [Comparison("prior_year_actuals")]
    )

    def same_lines(self, other: "SalesSettings") -> bool:
        return (self.outer, self.inner) == (other.outer, other.inner)


def settings_of(conn: Connection, version_id: int) -> SalesSettings | None:
    """The round's sales settings; None: the round doesn't plan sales."""
    row = conn.execute(
        select(sales_setting, seasonality_profile.c.code.label("profile_code"))
        .outerjoin(
            seasonality_profile, seasonality_profile.c.profile_id == sales_setting.c.profile_id
        )
        .where(sales_setting.c.version_id == version_id)
    ).first()
    if row is None:
        return None
    entities = conn.execute(
        select(member.c.code)
        .join(round_member, round_member.c.member_id == member.c.member_id)
        .where(
            round_member.c.version_id == version_id,
            round_member.c.module == MODULE_SALES,
            round_member.c.enabled.is_(True),
        )
        .order_by(member.c.code)
    ).scalars()
    columns = [
        Comparison(kind, code, note)
        for kind, code, note in conn.execute(
            select(comparison.c.kind, version.c.code, comparison.c.note)
            .outerjoin(version, version.c.version_id == comparison.c.compare_version_id)
            .where(comparison.c.version_id == version_id, comparison.c.module == MODULE_SALES)
            .order_by(comparison.c.position)
        )
    ]
    return SalesSettings(
        list(entities),
        cast(Dimension, row.outer_dimension),
        cast(Dimension | None, row.inner_dimension),
        [cast(Figure, f) for f in FIGURES if f in row.figures],
        cast(DetailRule, row.detail_rule),
        row.detail_value,
        cast(Spread, row.spread),
        row.profile_code,
        columns,
    )


def _has_values(conn: Connection, r: RoundRef, actor: User, figures: Sequence[str] | None) -> bool:
    """Whether the round holds sales plan values (of ``figures``, if given), on any entity."""
    where = [fact_sales.c.version_id == r.version_id]
    if figures is not None:
        where.append(fact_sales.c.figure.in_(figures))
    with system_rights(conn, actor=actor.login):
        return bool(conn.execute(select(exists().where(*where))).scalar())


def _clear_lines(conn: Connection, r: RoundRef, actor: User) -> None:
    """Remove added lines of the round when sales turns off or its dimensions change."""
    with system_rights(conn, actor=actor.login):
        entities = list(
            conn.execute(
                select(sales_line.c.dim_entity)
                .where(sales_line.c.version_id == r.version_id)
                .distinct()
            ).scalars()
        )
        if not entities:
            return
        locked = conn.execute(
            select(member.c.code, workflow_status.c.status)
            .join(member, member.c.member_id == workflow_status.c.unit_id)
            .where(
                workflow_status.c.version_id == r.version_id,
                workflow_status.c.module == MODULE_SALES,
                workflow_status.c.unit_id.in_(entities),
                workflow_status.c.status.not_in(("not_started", "in_progress")),
            )
            .order_by(member.c.code)
        ).all()
        if locked:
            names = joined([f"{c} ({tr(STATUS[s])})" for c, s in locked])
            raise RoundError(
                tr("sales lines can't be cleared while entities are locked: {names}", names=names)
            )
        # A disabled entity with added lines (no values) is briefly enabled for the delete trigger;
        # the caller removes or re-applies round_member right after.
        conn.execute(
            update(round_member)
            .where(
                round_member.c.version_id == r.version_id,
                round_member.c.module == MODULE_SALES,
                round_member.c.member_id.in_(entities),
            )
            .values(enabled=True)
        )
        conn.execute(delete(sales_line).where(sales_line.c.version_id == r.version_id))


def switch(conn: Connection, r: RoundRef, actor: User, settings: SalesSettings | None) -> None:
    """Sales planning on with its settings, or off. Off, a change of the lines' dimensions or a
    figure dropped are refused while the round holds such plan values: they would be lost."""
    current = settings_of(conn, r.version_id)
    if settings is None:
        if current is None:
            return
        if _has_values(conn, r, actor, None):
            raise RoundError(
                tr("the round has sales plan values; clear them before turning sales off")
            )
        _clear_lines(conn, r, actor)
        for table in (workflow_event, workflow_status, round_member, comparison):
            conn.execute(
                delete(table).where(
                    table.c.version_id == r.version_id, table.c.module == MODULE_SALES
                )
            )
        conn.execute(delete(sales_setting).where(sales_setting.c.version_id == r.version_id))
        conn.execute(
            delete(round_module).where(
                round_module.c.version_id == r.version_id, round_module.c.module == MODULE_SALES
            )
        )
        return

    if not settings.figures:
        raise RoundError(tr("sales planning plans sales, order intake or both"))
    if settings.inner == settings.outer:
        raise RoundError(tr("a sales line's two dimensions differ"))
    match settings.detail_rule, settings.detail_value:
        case "all", _:
            settings = replace(settings, detail_value=None)
        case "share", Decimal() as v if 0 < v <= 100:
            pass
        case "top", Decimal() as v if 1 <= v <= 9999 and v == v.to_integral_value():
            pass
        case "share", _:
            raise RoundError(
                tr("the customers planned one by one make between 0 and 100 % of sales")
            )
        case _:
            raise RoundError(
                tr("the number of customers planned one by one is a whole number from 1 to 9999")
            )
    profile_id = None
    match settings.spread, settings.profile_code:
        case "profile", str() as code:
            profile_id = conn.execute(
                select(seasonality_profile.c.profile_id).where(seasonality_profile.c.code == code)
            ).scalar()
            if profile_id is None:
                raise NotFoundError(tr("seasonality profile {code} not found", code=code))
        case "profile", None:
            raise RoundError(tr("sales spread by a profile: a seasonality profile is needed"))
        case _, str():
            raise RoundError(tr("only a sales spread by a profile names one"))
    if any(c.kind == "projection" for c in settings.comparisons):
        raise RoundError(tr("the sales sheet compares with actuals and versions, not a projection"))
    if current is not None:
        if not current.same_lines(settings) and _has_values(conn, r, actor, None):
            raise RoundError(
                tr(
                    "the round has sales plan values on its lines; clear them before changing what "
                    "the lines are made of"
                )
            )
        dropped = [f for f in current.figures if f not in settings.figures]
        if dropped and _has_values(conn, r, actor, dropped):
            raise RoundError(
                tr(
                    "the round has plan values for {figures}; clear them before no longer "
                    "planning it",
                    figures=and_list([tr(FIGURE[f]) for f in dropped]),
                )
            )
        if not current.same_lines(settings):
            _clear_lines(conn, r, actor)
    entities = dict(
        conn.execute(
            select(member.c.code, member.c.member_id).where(
                member.c.dim_id == ENTITY,
                member.c.is_group.is_(False),
                member.c.code.in_(settings.entities),
            )
        ).all()
    )
    unknown = sorted(set(settings.entities) - set(entities))
    if unknown:
        raise RoundError(
            plural(
                len(unknown),
                "unknown entity: {codes}",
                "unknown entities: {codes}",
                codes=", ".join(unknown),
            )
        )

    conn.execute(
        pg_insert(round_module)
        .values(version_id=r.version_id, module=MODULE_SALES)
        .on_conflict_do_nothing()
    )
    values = {
        "outer_dimension": settings.outer,
        "inner_dimension": settings.inner,
        "figures": list(settings.figures),
        "detail_rule": settings.detail_rule,
        "detail_value": settings.detail_value,
        "spread": settings.spread,
        "profile_id": profile_id,
        "changed_by": actor.login,
    }
    stmt = pg_insert(sales_setting).values(version_id=r.version_id, **values)
    conn.execute(stmt.on_conflict_do_update(index_elements=["version_id"], set_=values))
    _set_comparisons(conn, r, settings.comparisons, MODULE_SALES)
    # Entities planned: enabled; one no longer listed keeps its row, disabled, and its values.
    conn.execute(
        update(round_member)
        .where(
            round_member.c.version_id == r.version_id,
            round_member.c.module == MODULE_SALES,
            round_member.c.member_id.not_in(list(entities.values())),
        )
        .values(enabled=False)
    )
    if entities:
        stmt = pg_insert(round_member).values(
            [
                {
                    "version_id": r.version_id,
                    "module": MODULE_SALES,
                    "member_id": m,
                    "enabled": True,
                }
                for m in entities.values()
            ]
        )
        conn.execute(
            stmt.on_conflict_do_update(
                index_elements=["version_id", "module", "member_id"], set_={"enabled": True}
            )
        )
