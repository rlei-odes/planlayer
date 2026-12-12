"""Test fixtures.

Database tests need ``PLANLAYER_TEST_DATABASE_URL``, a Postgres 18 connection allowed to create
schemas and roles (CI sets it). Each test works in its own pair of random schemas, so tests never
touch existing data. Without the variable, database tests are skipped.

Planlayer itself connects as the unprivileged role ``planlayer_test``, which owns the test
schemas, as the app role does in an installation: a superuser would bypass row-level security.
"""

import os
import secrets
from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, make_url, text

from planlayer import access, rounds, sync
from planlayer.adapters.source import create_source
from planlayer.api.app import create_app
from planlayer.config import Settings
from planlayer.store import migrate
from planlayer.store.db import create_app_engine

TEST_DATABASE_URL = os.environ.get("PLANLAYER_TEST_DATABASE_URL")
APP_ROLE = "planlayer_test"
# The source's role, as install.sql's: it reads the source schema and nothing of Planlayer's.
SOURCE_ROLE = "planlayer_test_source"
# The tests' pay key (ADR 0029); never one of an installation.
PAY_KEY = "dGVzdC1rZXktdGVzdC1rZXktdGVzdC1rZXktdGVzdC0="


def _url(role: str) -> str:
    assert TEST_DATABASE_URL
    url = make_url(TEST_DATABASE_URL).set(username=role, password=role)
    return url.render_as_string(hide_password=False)


def _create_role(admin: Engine, role: str) -> None:
    with admin.begin() as conn:
        conn.execute(
            text(f"""
            DO $$ BEGIN
                IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{role}') THEN
                    CREATE ROLE {role} LOGIN PASSWORD '{role}' NOSUPERUSER;
                END IF;
            -- Test workers run in parallel (pytest-xdist): another one may create it first.
            EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL;
            END $$
        """)
        )


@pytest.fixture
def db_settings() -> Iterator[Settings]:
    """Settings pointing at a fresh, empty app schema and output schema."""
    if not TEST_DATABASE_URL:
        pytest.skip("PLANLAYER_TEST_DATABASE_URL is not set")
    suffix = secrets.token_hex(4)
    app_schema, output_schema = f"test_app_{suffix}", f"test_out_{suffix}"
    admin = create_engine(TEST_DATABASE_URL)
    for role in (APP_ROLE, SOURCE_ROLE):
        _create_role(admin, role)
    with admin.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {app_schema} AUTHORIZATION {APP_ROLE}"))
        conn.execute(text(f"CREATE SCHEMA {output_schema} AUTHORIZATION {APP_ROLE}"))
    try:
        yield Settings(
            _env_file=None,  # type: ignore[call-arg]
            environment="development",
            app_database_url=_url(APP_ROLE),  # type: ignore[arg-type]
            source_database_url=_url(SOURCE_ROLE),  # type: ignore[arg-type]
            app_schema=app_schema,
            output_schema=output_schema,
            demo=True,
            pay_key=PAY_KEY,  # type: ignore[arg-type]
            scheduler=False,  # tests run jobs.tick themselves
        )
    finally:
        with admin.begin() as conn:
            conn.execute(text(f"DROP SCHEMA {app_schema} CASCADE"))
            conn.execute(text(f"DROP SCHEMA {output_schema} CASCADE"))
        admin.dispose()


@pytest.fixture
def migrated(db_settings: Settings) -> Settings:
    """Settings whose app schema is migrated to head."""
    migrate.upgrade(db_settings)
    return db_settings


# --- The end-to-end slice -------------------------------------------------------------------------

# A small hand-made source shaped like the contract (D-11):
# - cost centers: NW > DEP > CC1, CC2 (entity DE)
# - accounts: PL > A (6000, 6010), B (7000)
# - 2025 actuals for CC1: 6000 = 100.00 every month; 6010 = 50.00 in January only;
#   7000 = -10.00 in February (a correction) and 30.00 in March. CC2: 6000 = 999.00 in January.
SOURCE = """
CREATE TABLE {s}.v_entities AS SELECT 'DE'::text AS entity_code, 'Nordwerk DE'::text AS entity_name;
CREATE TABLE {s}.v_cost_centers (cost_center_code text, cost_center_name text, entity_code text,
    owner text, valid_from date, valid_to date);
INSERT INTO {s}.v_cost_centers VALUES
    ('CC1', 'Machining', 'DE', 'anna@x.example', '2010-01-01', '9999-12-31'),
    ('CC2', 'Assembly', 'DE', NULL, '2010-01-01', '9999-12-31');
CREATE TABLE {s}.v_cost_center_hierarchy (member_code text, member_name text, parent_code text,
    is_group bool, sort_order int);
INSERT INTO {s}.v_cost_center_hierarchy VALUES
    ('NW', 'Group', NULL, true, 0), ('DEP', 'Production', 'NW', true, 1),
    ('CC1', 'Machining', 'DEP', false, 1), ('CC2', 'Assembly', 'DEP', false, 2);
CREATE TABLE {s}.v_accounts (account_code text, account_name text, account_type text);
INSERT INTO {s}.v_accounts VALUES
    ('6000', 'Wages', 'cost'), ('6010', 'Bonus', 'cost'), ('7000', 'Rent', 'cost'),
    ('4900', 'Machine hour credits', 'cost');
CREATE TABLE {s}.v_account_hierarchy (member_code text, member_name text, parent_code text,
    is_group bool, sort_order int);
INSERT INTO {s}.v_account_hierarchy VALUES
    ('PL', 'P&L', NULL, true, 0), ('A', 'Personnel', 'PL', true, 1),
    ('B', 'Facilities', 'PL', true, 2), ('6000', 'Wages', 'A', false, 1),
    ('6010', 'Bonus', 'A', false, 2), ('7000', 'Rent', 'B', false, 1),
    ('C', 'Credits', 'PL', true, 3), ('4900', 'Machine hour credits', 'C', false, 1);
CREATE TABLE {s}.v_gl_actuals_natural (posting_month date, company_code text,
    cost_center text, gl_account text, amount_eur numeric);
INSERT INTO {s}.v_gl_actuals_natural
    SELECT make_date(2025, m, 1), 'DE', 'CC1', '6000', 100.00 FROM generate_series(1, 12) m;
INSERT INTO {s}.v_gl_actuals_natural VALUES
    ('2025-01-01', 'DE', 'CC1', '6010', 50.00),
    ('2025-02-01', 'DE', 'CC1', '7000', -10.00), ('2025-03-01', 'DE', 'CC1', '7000', 30.00),
    ('2025-01-01', 'DE', 'CC2', '6000', 999.00);
-- Capacity planning (ADR 0013): CC1 has a lathe and a mill, CC2 a press.
CREATE TABLE {s}.v_activity_types (activity_type_code text, activity_type_name text,
    account_code text, variable_account_code text);
INSERT INTO {s}.v_activity_types VALUES
    ('MH', 'Machine hours', '4900', NULL), ('RW', 'Repair work', NULL, NULL);
CREATE TABLE {s}.v_work_centers (work_center_code text, work_center_name text,
    cost_center_code text);
INSERT INTO {s}.v_work_centers VALUES
    ('WC1', 'Lathe', 'CC1'), ('WC2', 'Mill', 'CC1'), ('WC9', 'Press', 'CC2');
CREATE TABLE {s}.v_work_center_rates (work_center_code text, activity_type_code text,
    rate numeric);
INSERT INTO {s}.v_work_center_rates VALUES
    ('WC1', 'MH', 80), ('WC2', 'MH', 100.5), ('WC2', 'RW', 60), ('WC9', 'MH', 50);
CREATE TABLE {s}.v_capacity_actuals (posting_month date, work_center text,
    activity_type text, actual_hours numeric);
-- The lathe ran 100 hours a month in 2025, 20 in the August shutdown.
INSERT INTO {s}.v_capacity_actuals
    SELECT make_date(2025, m, 1), 'WC1', 'MH', CASE WHEN m = 8 THEN 20 ELSE 100 END
    FROM generate_series(1, 12) m;
-- Workforce planning (ADR 0020): HR's job families, staff list and month-end figures. Staff
-- types are Planlayer's seeded ones (EMP, APP, TMP, FRL).
CREATE TABLE {s}.v_job_families (job_family text, job_family_name text);
INSERT INTO {s}.v_job_families VALUES ('TECH', 'Technicians'), ('OFF', 'Office');
CREATE TABLE {s}.v_staff (personnel_no text, cost_center text, job_title text,
    employee_name text, employee_group text, job_family text, entry_date date, exit_date date,
    contract_pct numeric, monthly_salary numeric);
INSERT INTO {s}.v_staff VALUES
    ('P001', 'CC1', 'Machinist', 'Max Muster', 'EMP', 'TECH', '2015-03-01', NULL, 100, 4000),
    ('P002', 'CC1', 'Machinist', 'Eva Teil', 'EMP', 'TECH', '2020-01-01', NULL, 50, 2000),
    ('P003', 'CC1', 'Planner', 'Olga Plan', 'EMP', 'OFF', '2019-05-01', '2026-06-30', 80, 3200),
    ('P004', 'CC1', 'CAD support', 'Fred Lance', 'FRL', 'TECH', NULL, NULL, NULL, 9000),
    ('P005', 'CC1', 'Machinist', 'Old Timer', 'EMP', 'TECH', '2001-01-01', '2024-12-31', 100,
     4500),
    ('P009', 'CC2', 'Assembler', 'Ida Line', 'EMP', 'TECH', '2018-01-01', NULL, 100, 3500);
CREATE TABLE {s}.v_workforce_actuals (snapshot_month date, cost_center text,
    employee_group text, job_family text, headcount int, fte numeric);  -- whole heads
INSERT INTO {s}.v_workforce_actuals
    SELECT make_date(2025, m, 1), 'CC1', 'EMP', 'TECH', 2, 1.5 FROM generate_series(1, 12) m;
INSERT INTO {s}.v_workforce_actuals
    SELECT make_date(2025, m, 1), 'CC1', 'EMP', 'OFF', 1, 0.8 FROM generate_series(1, 12) m;
INSERT INTO {s}.v_workforce_actuals
    SELECT make_date(2025, m, 1), 'CC1', 'FRL', 'TECH', 1, NULL FROM generate_series(1, 12) m;
-- Sales planning (ADR 0043): DE sells new pumps (product P1-1) to K1 in Germany every month of
-- 2025, and spare parts to K2 in Austria in March, without a product; K1 ordered in January.
CREATE TABLE {s}.v_business_line_hierarchy (member_code text, member_name text,
    parent_code text, is_group bool, sort_order int);
INSERT INTO {s}.v_business_line_hierarchy VALUES
    ('ALL', 'All business lines', NULL, true, 0), ('NEW', 'New equipment', 'ALL', true, 1),
    ('NEWP', 'New pumps', 'NEW', false, 1), ('AFT', 'Aftermarket', 'ALL', true, 2),
    ('SPA', 'Spare parts', 'AFT', false, 1);
CREATE TABLE {s}.v_product_hierarchy (member_code text, member_name text, parent_code text,
    is_group bool, sort_order int);
INSERT INTO {s}.v_product_hierarchy VALUES
    ('ALL', 'All products', NULL, true, 0), ('P1', 'Pumps', 'ALL', true, 1),
    ('P1-1', 'Pump size 1', 'P1', false, 1), ('P1-2', 'Pump size 2', 'P1', false, 2);
CREATE TABLE {s}.v_country_hierarchy (member_code text, member_name text, parent_code text,
    is_group bool, sort_order int);
INSERT INTO {s}.v_country_hierarchy VALUES
    ('WORLD', 'World', NULL, true, 0), ('DACH', 'DACH', 'WORLD', true, 1),
    ('DE', 'Germany', 'DACH', false, 1), ('AT', 'Austria', 'DACH', false, 2);
CREATE TABLE {s}.v_customers (customer_code text, customer_name text, country_code text,
    sales_rep text, segment text);
INSERT INTO {s}.v_customers VALUES
    ('K1', 'Alder Chemie GmbH', 'DE', 'Lena Fischer', 'Chemicals'),
    ('K2', 'Brennhof Water GmbH', 'AT', NULL, NULL);
CREATE TABLE {s}.v_sales_figures (period date, entity_code text, figure text,
    customer_code text, business_line_code text, product_code text, country_code text,
    quantity numeric, amount numeric);
INSERT INTO {s}.v_sales_figures
    SELECT make_date(2025, m, 1), 'DE', 'sales', 'K1', 'NEWP', 'P1-1', 'DE', 2, 1000.00
    FROM generate_series(1, 12) m;
INSERT INTO {s}.v_sales_figures VALUES
    ('2025-01-01', 'DE', 'order_intake', 'K1', 'NEWP', 'P1-1', 'DE', 24, 12000.00),
    ('2025-03-01', 'DE', 'sales', 'K2', 'SPA', NULL, 'AT', NULL, 300.00);
"""

BLANK = [None] * 12
URL = "/api/versions/B2026/cost-centers/CC1"


@pytest.fixture
def source_schema(migrated: Settings) -> Iterator[str]:
    assert TEST_DATABASE_URL
    schema = f"test_src_{secrets.token_hex(4)}"
    admin = create_engine(TEST_DATABASE_URL)
    with admin.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {schema}"))
        conn.execute(text(SOURCE.format(s=schema)))
        conn.execute(text(f"GRANT USAGE ON SCHEMA {schema} TO {SOURCE_ROLE}"))
        conn.execute(text(f"GRANT SELECT ON ALL TABLES IN SCHEMA {schema} TO {SOURCE_ROLE}"))
    try:
        yield schema
    finally:
        with admin.begin() as conn:
            conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        admin.dispose()


def run_sync(settings: Settings, schema: str) -> sync.SyncResult:
    engine, source = create_app_engine(settings), create_source(settings)
    try:
        actor = access.system_user(engine)
        for m in sync.default_mappings(schema):
            sync.save_mapping(engine, actor, m)
        sync.set_pay_from_source(engine, actor, True)  # the slice delivers HR's salaries
        return sync.run(engine, source, actor)
    finally:
        engine.dispose()
        source.dispose()


# Users of the slice: CC1's owner is matched by e-mail; CC2 has no owner.
CONTROLLER = "ctrl@x.example"
OWNER = "anna"  # login; owner of CC1 through the e-mail below
OWNER_EMAIL = "anna@x.example"
APPROVER = "appr@x.example"  # approver at DEP
VIEWER = "view@x.example"
NOBODY = "bob@x.example"  # no rights


@pytest.fixture
def client(migrated: Settings, source_schema: str) -> Iterator[TestClient]:
    """The slice synced, round B2026 open, users created; logged in as the controller."""
    run_sync(migrated, source_schema)
    engine = create_app_engine(migrated)
    system = access.system_user(engine)
    admin = replace(system, is_admin=True)
    access.create_user(engine, admin, CONTROLLER, "Ctrl", is_controller=True)
    access.create_user(engine, admin, OWNER, "Anna", OWNER_EMAIL)
    access.create_user(engine, admin, APPROVER, "Appr")
    access.create_user(engine, admin, VIEWER, "View", is_viewer=True)
    access.create_user(engine, admin, NOBODY, "Bob")
    access.add_approver(engine, system, "DEP", APPROVER)
    rounds.create_round(engine, system, "B2026", "Budget 2026", "budget", 2026)
    rounds.set_round_status(engine, system, "B2026", "open")
    engine.dispose()
    with TestClient(create_app(migrated)) as c:
        login(c, CONTROLLER)
        yield c


def login(client: TestClient, user: str) -> None:
    response = client.post("/api/auth/demo-login", json={"login": user})
    assert response.status_code == 200, response.text


def rows(grid: dict) -> dict[str, dict]:  # type: ignore[type-arg]
    return {r["code"]: r for r in grid["rows"]}


def plan(grid: dict, code: str) -> list[str | None]:  # type: ignore[type-arg]
    return [c["value"] for c in rows(grid)[code]["plan"]]


def versions_of(grid: dict, code: str) -> list[int | None]:  # type: ignore[type-arg]
    return [c["row_version"] for c in rows(grid)[code]["plan"]]


def limited_controller(engine: Engine) -> access.User:
    """A controller whose own rights reach no cost center, as one limited to another division
    would be: Bob with the controller flag in Python only. Round-wide work must still see every
    cost center when such a user runs it."""
    with engine.connect() as conn:
        bob = access.user_by_login(conn, NOBODY)
    return replace(bob, is_controller=True)


def overview_folds_alike(settings: Settings, round_code: str = "B2026") -> None:
    """The Overview summed in the database per productive-or-not x account (review._read with
    fold) is the Overview summed per cost center: the same rows, totals and counts."""
    from unittest import mock

    from planlayer import review

    engine = create_app_engine(settings)
    with engine.connect() as conn:
        controller = access.user_by_login(conn, CONTROLLER)
    folded = review.overview(engine, controller, round_code, None, None)
    read = review._read

    def per_cost_center(*args: Any, **kwargs: Any) -> Any:
        return read(*args, **{**kwargs, "fold": False})

    with mock.patch.object(review, "_read", per_cost_center):
        plain = review.overview(engine, controller, round_code, None, None)
    engine.dispose()
    assert folded == plain


def bypassing(settings: Settings) -> Engine:
    """An engine past row-level security, for the logs only their triggers write: what a DBA or
    the backup role (BYPASSRLS) reads. Superuser; reads only."""
    from planlayer.store.schema import APP_SCHEMA

    engine = create_engine(TEST_DATABASE_URL or "")
    return engine.execution_options(schema_translate_map={APP_SCHEMA: settings.app_schema})
