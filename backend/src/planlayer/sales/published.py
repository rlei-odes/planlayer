"""What a publish run writes of a round's sales (ADR 0043, ADR 0011): one row per entity, figure,
line and month, and the sales dimensions.

A row names the round's line dimensions; a dimension the lines don't use is ``-``. The scope
"approved" publishes the entities whose sales are approved; "all" every entity the round plans,
its status in a column. A forecast's closed months go out as the actuals at the run, summed to
the round's line dimensions, marked ``origin`` ``actual``; customers keep their own codes there,
also those planned on *Other customers*."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from sqlalchemy import Column, ColumnElement, Connection, func, literal, select

from planlayer.rounds import RoundRef, closed_periods
from planlayer.sales.setup import COLUMNS, DIMENSION_IDS, settings_of
from planlayer.store.schema import (
    AMOUNT,
    BASE_LAYER,
    MODULE_SALES,
    fact_sales,
    member,
    round_member,
    version,
    workflow_status,
)

Scope = Literal["approved", "all"]
NONE = "-"  # a dimension the round's lines don't use
# period, entity, figure, business line, customer, product, country, measure
SalesKey = tuple[date, str, str, str, str, str, str, str]
MEASURE = "amount"


@dataclass(frozen=True)
class SalesRow:
    key: SalesKey
    amount: Decimal
    status: str
    origin: Literal["plan", "actual"] = "plan"


def sales_rows(conn: Connection, r: RoundRef, scope: Scope) -> list[SalesRow]:
    """The round's sales in the scope; nothing when it doesn't plan sales."""
    settings = settings_of(conn, r.version_id)
    if settings is None:
        return []
    f = fact_sales
    used = {settings.outer, *([settings.inner] if settings.inner else [])}
    e = member.alias("e")
    codes: list[ColumnElement[str]] = []  # one per dimension, in DIMENSION_IDS' order
    grouped: list[ColumnElement[str]] = []  # those of the dimensions the lines use
    joins = []
    for dim in DIMENSION_IDS:
        if dim in used:
            m = member.alias(f"m_{dim}")
            column: Column[int] = f.c[COLUMNS[dim]]
            joins.append((m, m.c.member_id == column))
            code = func.coalesce(m.c.code, NONE)
            codes.append(code)
            grouped.append(code)
        else:
            codes.append(literal(NONE))
    status = func.coalesce(workflow_status.c.status, "not_started")
    base = select(f.c.period, e.c.code, f.c.figure, *codes, func.sum(f.c.amount), status).join(
        e, e.c.member_id == f.c.dim_entity
    )
    for m, on in joins:
        base = base.outerjoin(m, on)
    base = (
        base.join(
            round_member,
            (round_member.c.version_id == r.version_id)
            & (round_member.c.module == MODULE_SALES)
            & (round_member.c.member_id == f.c.dim_entity)
            & round_member.c.enabled.is_(True),
        )
        .outerjoin(
            workflow_status,
            (workflow_status.c.version_id == r.version_id)
            & (workflow_status.c.module == MODULE_SALES)
            & (workflow_status.c.unit_id == f.c.dim_entity),
        )
        .where(
            f.c.layer_id == BASE_LAYER,
            f.c.measure_id == AMOUNT,
            f.c.figure.in_(settings.figures),
        )
        .group_by(f.c.period, e.c.code, f.c.figure, *grouped, status)
    )
    if scope == "approved":
        base = base.where(workflow_status.c.status == "approved")
    closed = closed_periods(conn, r)
    planned = base.where(f.c.version_id == r.version_id)
    if closed:
        planned = planned.where(f.c.period > closed[-1])
    rows = [
        SalesRow((p, en, fig, bl, cu, pr, co, MEASURE), amount, s)
        for p, en, fig, bl, cu, pr, co, amount, s in conn.execute(planned)
    ]
    if closed:
        actual = base.join(version, version.c.version_id == f.c.version_id).where(
            version.c.kind == "actuals", f.c.period.in_(closed)
        )
        rows += [
            SalesRow((p, en, fig, bl, cu, pr, co, MEASURE), amount, s, "actual")
            for p, en, fig, bl, cu, pr, co, amount, s in conn.execute(actual)
        ]
    rows.sort(key=lambda row: row.key)
    return rows


def sales_records(r: RoundRef, rows: list[SalesRow]) -> list[dict[str, object]]:
    """The rows of ``fact_plan_sales`` for the round, without the run's time and id."""
    return [
        {
            "version_code": r.code,
            "fiscal_year": r.fiscal_year,
            "period": row.key[0],
            "entity_code": row.key[1],
            "figure": row.key[2],
            "business_line_code": row.key[3],
            "customer_code": row.key[4],
            "product_code": row.key[5],
            "country_code": row.key[6],
            "measure": row.key[7],
            "amount": row.amount,
            "status": row.status,
            "origin": row.origin,
        }
        for row in rows
    ]
