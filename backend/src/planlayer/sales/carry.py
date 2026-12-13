"""What a new round set up like another takes of its sales (ADR 0043, ADR 0014): the lines its
planners added, prospects among them, and the plan values in the new year."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import Connection, insert, literal, select

from planlayer.rounds import RoundRef, fiscal_periods
from planlayer.sales.setup import COLUMNS
from planlayer.store.bulk import insert_all
from planlayer.store.schema import AMOUNT, BASE_LAYER, fact_sales, sales_line

CENT = Decimal("0.01")


def carry_lines(conn: Connection, source_id: int, target_id: int, entities: set[int]) -> None:
    """The lines planners added to the entities' sheets, prospects' lines included."""
    if not entities:
        return
    s = sales_line
    columns = [s.c.dim_entity, s.c.outer_id, s.c.inner_id, s.c.added_by]
    conn.execute(
        insert(s).from_select(
            ["version_id", *(c.name for c in columns)],
            select(literal(target_id, s.c.version_id.type), *columns).where(
                s.c.version_id == source_id, s.c.dim_entity.in_(entities)
            ),
        )
    )


def carry_values(
    conn: Connection,
    source: RoundRef,
    target_id: int,
    fiscal_year: int,
    entities: set[int],
    uplift: Decimal,
    actuals_through: date | None,
) -> int:
    """The source round's sales plan values of the entities in the new year, month by month,
    times 1 + uplift %, in the months the new round hasn't closed. Returns the cells written."""
    if not entities:
        return 0
    moved = {
        old: new
        for old, new in zip(
            fiscal_periods(conn, source.fiscal_year), fiscal_periods(conn, fiscal_year), strict=True
        )
        if actuals_through is None or new > actuals_through
    }
    factor = 1 + uplift / 100
    f = fact_sales
    dims = [f.c[c] for c in ("dim_entity", *COLUMNS.values())]
    rows = [
        {
            "version_id": target_id,
            "layer_id": BASE_LAYER,
            "measure_id": AMOUNT,
            "figure": row.figure,
            "period": moved[row.period],
            **{c.name: row._mapping[c.name] for c in dims},
            "amount": (row.amount * factor).quantize(CENT, ROUND_HALF_UP),
        }
        for row in conn.execute(
            select(f.c.figure, f.c.period, *dims, f.c.amount).where(
                f.c.version_id == source.version_id,
                f.c.layer_id == BASE_LAYER,
                f.c.measure_id == AMOUNT,
                f.c.period.in_(list(moved)),
                f.c.dim_entity.in_(entities),
            )
        )
    ]
    insert_all(conn, f, rows)  # one statement: the lock and audit triggers run once
    return len(rows)
