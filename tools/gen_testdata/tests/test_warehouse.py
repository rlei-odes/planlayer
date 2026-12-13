"""Loading into Postgres and reading the gold views. Needs PLANLAYER_TEST_DATABASE_URL."""

import os
import secrets
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import psycopg
import pyarrow.parquet as pq
import pytest

from gen_testdata import master as m
from gen_testdata import warehouse
from gen_testdata.actuals import Rows
from gen_testdata.calendar import FIXED_ANCHOR, Calendar

URL = os.environ.get("PLANLAYER_TEST_DATABASE_URL", "").replace("postgresql+psycopg", "postgresql")


@pytest.fixture(scope="module")
def loaded() -> Iterator[tuple[psycopg.Connection, str]]:
    if not URL:
        pytest.skip("PLANLAYER_TEST_DATABASE_URL is not set")
    suffix = secrets.token_hex(4)
    bronze, gold = f"test_bronze_{suffix}", f"test_gold_{suffix}"
    conn = psycopg.connect(URL)
    conn.execute(f"CREATE SCHEMA {bronze}; CREATE SCHEMA {gold}")
    variant = m.VARIANTS["standard"]
    master = m.build(variant, Calendar(FIXED_ANCHOR, 1, variant.full_years), 42)
    warehouse.load(conn, master, Rows(master, 42), "fixed", bronze, gold)
    try:
        yield conn, gold
    finally:
        conn.rollback()
        conn.execute(f"DROP SCHEMA {gold} CASCADE; DROP SCHEMA {bronze} CASCADE")
        conn.commit()
        conn.close()


def one(conn: psycopg.Connection, query: str) -> tuple[object, ...]:
    row = conn.execute(query).fetchone()
    assert row is not None
    return tuple(row)


def test_natural_signs_flip_revenue_and_credits(loaded: tuple[psycopg.Connection, str]) -> None:
    conn, g = loaded
    ledger, natural = one(
        conn,
        f"""
        SELECT sum(l.amount_eur), sum(n.amount_eur)
        FROM {g}.v_gl_actuals_ledger l
        JOIN {g}.v_gl_actuals_natural n USING (posting_month, company_code, cost_center, gl_account)
        JOIN {g}.v_accounts a ON a.account_code = l.gl_account
        WHERE a.account_type = 'revenue'""",
    )
    assert isinstance(ledger, Decimal) and isinstance(natural, Decimal)
    assert ledger < 0 and natural == -ledger
    (cost_differs,) = one(
        conn,
        f"""
        SELECT count(*) FROM {g}.v_gl_actuals_ledger l
        JOIN {g}.v_gl_actuals_natural n USING (posting_month, company_code, cost_center, gl_account)
        JOIN {g}.v_accounts a ON a.account_code = l.gl_account
        WHERE a.account_type = 'cost' AND l.amount_eur <> n.amount_eur
          AND a.account_code NOT IN (SELECT account_code FROM {g}.v_activity_types)""",
    )
    assert cost_differs == 0
    # Activity credits are booked credit-side and arrive positive, as Planlayer plans them.
    ledger, natural = one(
        conn,
        f"""
        SELECT sum(l.amount_eur), sum(n.amount_eur)
        FROM {g}.v_gl_actuals_ledger l
        JOIN {g}.v_gl_actuals_natural n USING (posting_month, company_code, cost_center, gl_account)
        WHERE l.gl_account IN (SELECT account_code FROM {g}.v_activity_types)""",
    )
    assert isinstance(ledger, Decimal) and ledger < 0 and natural == -ledger


def test_zero_and_missing_are_distinct(loaded: tuple[psycopg.Connection, str]) -> None:
    conn, g = loaded
    zero, negative = one(
        conn,
        f"""
        SELECT count(*) FILTER (WHERE amount_eur = 0), count(*) FILTER (WHERE amount_eur < 0)
        FROM {g}.v_gl_actuals_natural""",
    )
    assert isinstance(zero, int) and isinstance(negative, int)
    assert zero > 0 and negative > 0
    # Missing: some series lack months although the cost center was active.
    (gaps,) = one(
        conn,
        f"""
        SELECT count(*) FROM (
            SELECT cost_center, gl_account, count(*) AS months
            FROM {g}.v_gl_actuals_natural GROUP BY 1, 2) s
        JOIN {g}.v_cost_centers c ON c.cost_center_code = s.cost_center
        WHERE c.valid_from < '2024-01-01' AND c.valid_to > '2027-06-30' AND s.months < 42""",
    )
    assert isinstance(gaps, int) and gaps > 0


def test_gl_revenue_reconciles_with_sales(loaded: tuple[psycopg.Connection, str]) -> None:
    conn, g = loaded
    (diff,) = one(
        conn,
        f"""
        SELECT max(abs(gl - sales)) FROM (
            SELECT posting_month AS period, company_code AS entity_code, sum(amount_eur) AS gl
            FROM {g}.v_gl_actuals_natural
            WHERE gl_account IN ('4000', '4010', '4020', '4030', '4040') GROUP BY 1, 2) a
        JOIN (
            SELECT period, entity_code, sum(value) AS sales FROM {g}.v_sales_actuals
            WHERE measure = 'revenue' GROUP BY 1, 2) b USING (period, entity_code)""",
    )
    # FX rounding: converted per GL month total versus per billing line.
    assert isinstance(diff, Decimal) and diff < 1


def test_hierarchy_is_current_as_of_anchor(loaded: tuple[psycopg.Connection, str]) -> None:
    conn, g = loaded
    rows = dict(
        conn.execute(f"""
        SELECT member_name, parent_code FROM {g}.v_cost_center_hierarchy
        WHERE member_name IN ('Quality Assurance', 'Legacy Assembly', 'Executive Office')""")
    )
    assert rows == {
        "Quality Assurance": "DEP_PUMP_ENG",
        "Legacy Assembly": "DEP_VALVE_US",
        "Executive Office": "DIV_CORP",
    }
    (name,) = one(
        conn,
        f"""
        SELECT member_name FROM {g}.v_cost_center_hierarchy WHERE member_code = 'DEP_PUMP_PL'""",
    )
    assert name == m.RENAMED_TO
    (roots,) = one(
        conn, f"SELECT count(*) FROM {g}.v_cost_center_hierarchy WHERE parent_code IS NULL"
    )
    assert roots == 1


def test_new_and_closed_cost_centers_have_actuals_only_while_valid(
    loaded: tuple[psycopg.Connection, str],
) -> None:
    conn, g = loaded
    first_new, last_closed = one(
        conn,
        f"""
        SELECT min(a.posting_month) FILTER (WHERE c.cost_center_name = 'Digital Service'),
               max(a.posting_month) FILTER (WHERE c.cost_center_name = 'Legacy Assembly')
        FROM {g}.v_gl_actuals_natural a
        JOIN {g}.v_cost_centers c ON c.cost_center_code = a.cost_center""",
    )
    assert str(first_new) == "2026-07-01"
    assert str(last_closed) == "2026-12-01"
    # Created ahead of the next fiscal year: in the hierarchy, without actuals.
    parent, actuals = one(
        conn,
        f"""
        SELECT h.parent_code, (SELECT count(*) FROM {g}.v_gl_actuals_natural a
                               WHERE a.cost_center = h.member_code)
        FROM {g}.v_cost_center_hierarchy h WHERE h.member_name = 'Additive Manufacturing'""",
    )
    assert (parent, actuals) == ("DEP_PUMP_PROD", 0)


def test_every_hierarchy_has_one_root_and_known_parents(
    loaded: tuple[psycopg.Connection, str],
) -> None:
    conn, g = loaded
    views = (
        "cost_center",
        "cost_center_function",
        "account",
        "product",
        "country",
        "business_line",
    )
    for view in views:
        roots, orphans = one(
            conn,
            f"""
            SELECT count(*) FILTER (WHERE parent_code IS NULL),
                   count(*) FILTER (WHERE parent_code IS NOT NULL AND parent_code NOT IN (
                       SELECT member_code FROM {g}.v_{view}_hierarchy))
            FROM {g}.v_{view}_hierarchy""",
        )
        assert (view, roots, orphans) == (view, 1, 0)


def test_export_keeps_decimals(loaded: tuple[psycopg.Connection, str], tmp_path: Path) -> None:
    conn, g = loaded
    warehouse.export(conn, tmp_path, g)
    table = pq.read_table(tmp_path / "v_gl_actuals_natural.parquet")
    assert str(table.schema.field("amount_eur").type) == "decimal128(18, 2)"
    assert str(table.schema.field("posting_month").type) == "date32[day]"
    (count,) = one(conn, f"SELECT count(*) FROM {g}.v_gl_actuals_natural")
    assert table.num_rows == count


def test_sales_figures_reconcile_with_sales_actuals(loaded: tuple[psycopg.Connection, str]) -> None:
    conn, g = loaded
    (diff, intake) = one(
        conn,
        f"""
        SELECT max(abs(a.amount - b.value)),
               (SELECT sum(amount) FROM {g}.v_sales_figures WHERE figure = 'order_intake')
        FROM (SELECT period, entity_code, sum(amount) AS amount FROM {g}.v_sales_figures
              WHERE figure = 'sales' GROUP BY 1, 2) a
        JOIN (SELECT period, entity_code, sum(value) AS value FROM {g}.v_sales_actuals
              WHERE measure = 'revenue' GROUP BY 1, 2) b USING (period, entity_code)""",
    )
    # FX rounding: converted per customer and business line versus per product.
    assert isinstance(diff, Decimal) and diff < 1
    assert isinstance(intake, Decimal) and intake > 0


def test_opportunities_in_eur_by_month(loaded: tuple[psycopg.Connection, str]) -> None:
    conn, g = loaded
    (deals, below, prospects, unknown) = one(
        conn,
        f"""
        SELECT count(*), count(*) FILTER (WHERE amount <= 0 OR close_period <= last.period
                                          OR billing_period < close_period),
               count(*) FILTER (WHERE customer_code IS NULL),
               count(*) FILTER (WHERE customer_code IS NOT NULL AND customer_code NOT IN
                                (SELECT customer_code FROM {g}.v_customers))
        FROM {g}.v_opportunities,
             (SELECT max(period) AS period FROM {g}.v_sales_actuals) last""",
    )
    assert isinstance(deals, int) and deals > 0
    assert (below, unknown) == (0, 0) and isinstance(prospects, int) and prospects > 0
