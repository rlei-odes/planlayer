"""Dataset mappings, sync preview and confirmation, manual members and overrides (ADR 0012).

The ``client`` fixture syncs ``conftest.SOURCE`` through the default mappings; the controller
is logged in.
"""

from collections.abc import Iterator
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, Integer, create_engine, func, select, text
from sqlalchemy.exc import DBAPIError

from planlayer import access, masterdata, rounds, sync
from planlayer.adapters.source import PostgresSource, Query, SourceRefused, create_source
from planlayer.api.app import create_app
from planlayer.config import Settings
from planlayer.store.db import create_app_engine
from planlayer.store.schema import (
    fact_cost_center,
    hier_edge,
    member,
    member_shadow,
    sync_run,
    version,
)
from planlayer.store.uow import unit_of_work

from .conftest import BLANK, OWNER, SOURCE_ROLE, TEST_DATABASE_URL, login, plan, rows

ADMIN = "root@x.example"


@pytest.fixture
def engine(migrated: Settings, client: TestClient) -> Iterator[Engine]:
    e = create_app_engine(migrated)
    admin = replace(access.system_user(e), is_admin=True)
    access.create_user(e, admin, ADMIN, "Root", is_admin=True)
    yield e
    e.dispose()


@pytest.fixture
def source(migrated: Settings) -> Iterator[PostgresSource]:
    s = create_source(migrated)
    yield s
    s.dispose()


def members(client: TestClient, dataset: str) -> dict[str, dict]:  # type: ignore[type-arg]
    return {m["code"]: m for m in client.get(f"/api/members/{dataset}").json()}


def system(engine: Engine) -> access.User:
    return access.system_user(engine)


# --- Mappings and preview -------------------------------------------------------------------------


def test_only_admins_map_datasets(engine: Engine, client: TestClient) -> None:
    assert client.get("/api/datasets").status_code == 403  # the controller
    login(client, ADMIN)
    ds = {d["dataset"]: d for d in client.get("/api/datasets").json()}
    assert ds["cost_centers"]["has_hierarchy"] and not ds["actuals"]["has_hierarchy"]
    assert ds["cost_centers"]["mapping"]["hierarchy"] == {"parent": "parent_code"}
    assert [f["name"] for f in ds["entities"]["fields"] if f["required"]] == ["code", "name"]


def test_preview_raw_mapped_and_errors(
    engine: Engine, client: TestClient, source_schema: str
) -> None:
    login(client, ADMIN)
    query = f"SELECT account_code, account_name, 'cost' AS t FROM {source_schema}.v_accounts"
    raw = client.post("/api/datasets/accounts/preview", json={"query": query, "fields": {}}).json()
    assert raw["columns"] == ["account_code", "account_name", "t"] and len(raw["rows"]) == 4
    body = {
        "query": query,
        "fields": {"code": "account_code", "name": "account_name", "account_type": "t"},
        "hierarchy": {"levels": [{"code": "t", "name": "t"}]},
        "mapped": True,
    }
    mapped = client.post("/api/datasets/accounts/preview", json=body).json()
    assert mapped["columns"][:3] == ["code", "name", "account_type"] and mapped["error"] is None
    bad = client.post("/api/datasets/accounts/preview", json={**body, "query": "SELECT nope"})
    assert "nope" in bad.json()["error"]
    missing = client.post("/api/datasets/accounts/preview", json={**body, "fields": {"code": "x"}})
    assert missing.json()["error"] == "name a column for: name"
    # A query can't write: a function that would (with the rights to) fails read-only.
    admin_db = create_engine(TEST_DATABASE_URL or "")
    with admin_db.begin() as conn:
        conn.execute(
            text(f"""
            CREATE FUNCTION {source_schema}.sneaky() RETURNS int LANGUAGE sql SECURITY DEFINER
            AS $$ INSERT INTO {source_schema}.v_entities VALUES ('Z', 'Z') RETURNING 1 $$
        """)
        )
    admin_db.dispose()
    write = {"query": f"SELECT {source_schema}.sneaky()", "fields": {}}
    error = client.post("/api/datasets/entities/preview", json=write).json()["error"]
    assert "read-only transaction" in error


def test_previews_show_only_that_a_salary_is_there(
    engine: Engine, client: TestClient, source_schema: str
) -> None:
    login(client, ADMIN)
    assert client.put("/api/datasets/staff/pay-from-source", json={"on": True}).status_code == 200
    staff = {d["dataset"]: d for d in client.get("/api/datasets").json()}["staff"]["mapping"]
    # Raw: the column mapped to pay, whatever its name, and one named like a pay field.
    query = (
        f"SELECT personnel_no, monthly_salary AS pay, monthly_salary FROM {source_schema}.v_staff"
    )
    body = {"query": query, "fields": {"monthly_salary": "pay"}}
    raw = client.post("/api/datasets/staff/preview", json=body).json()
    assert raw["error"] is None and raw["rows"][0] == ["P001", "••••", "••••"]
    mapped = client.post("/api/datasets/staff/preview", json={**staff, "mapped": True}).json()
    assert mapped["error"] is None and "monthly_salary" in mapped["columns"]
    salary = mapped["columns"].index("monthly_salary")
    assert {r[salary] for r in mapped["rows"]} <= {"••••", None}
    assert "••••" in {r[salary] for r in mapped["rows"]}


def test_query_errors_say_what_to_fix(engine: Engine, client: TestClient) -> None:
    login(client, ADMIN)

    def error(query: str) -> str | None:
        body = {"query": query, "fields": {}}
        result: str | None = client.post("/api/datasets/entities/preview", json=body).json()[
            "error"
        ]
        return result

    assert error("dfdf") == "a query starts with SELECT or WITH"
    assert error("-- entities\nSELECT 1 AS x;") is None  # comments, and a semicolon at the end
    syntax = error("SELECT 1 FROM")
    assert syntax is not None and syntax.startswith("the source refused the query: syntax error")
    assert "SELECT … FROM (query) AS src" in syntax


def test_a_missing_table_names_where_it_is(
    engine: Engine, client: TestClient, source_schema: str
) -> None:
    login(client, ADMIN)

    def error(query: str) -> str:
        body = {"query": query, "fields": {}}
        result: str = client.post("/api/datasets/entities/preview", json=body).json()["error"]
        return result

    # Other test workers' source schemas hold a v_entities too.
    hint = error("SELECT * FROM v_entities")
    assert hint.startswith('the source refused the query: relation "v_entities" does not exist.')
    assert hint.endswith(": name the schema with the table.")
    assert f"{source_schema}.v_entities" in hint or " more:" in hint
    assert error(f"SELECT * FROM {source_schema}.nothing").endswith(
        "does not exist. No table or view of that name is readable; Source tables lists those "
        "that are."
    )


def test_the_source_tables_are_listed(
    migrated: Settings, engine: Engine, client: TestClient, source_schema: str
) -> None:
    assert client.get("/api/source/tables").status_code == 403  # the controller
    login(client, ADMIN)
    tables = client.get("/api/source/tables").json()["tables"]
    mine = [t["name"] for t in tables if t["schema"] == source_schema]
    assert len(mine) == 18 and mine == sorted(mine) and "v_entities" in mine
    own = {migrated.app_schema, migrated.output_schema}
    assert not [t for t in tables if t["schema"] in own]


def test_no_query_runs_where_it_could_read_planlayers_own_data(
    migrated: Settings, engine: Engine, source_schema: str
) -> None:
    """On the app role's connection a query could read the app store and set the app's session
    variables past row-level security: none runs. The source role can't read the app store."""
    on_app_role = migrated.model_copy(update={"source_database_url": None})
    on_app_role.__dict__.pop("source_url", None)  # a cached property
    exploit = Query(f"SELECT login, password_hash FROM {migrated.app_schema}.app_user")
    own = PostgresSource(on_app_role.source_url, own_schemas=migrated.own_schemas)
    try:
        with pytest.raises(SourceRefused, match="Planlayer's own schema"):
            own.preview(exploit, 5)
    finally:
        own.dispose()
    source = create_source(migrated)
    try:
        with pytest.raises(DBAPIError, match="permission denied"):
            source.preview(exploit, 5)
        assert source.preview(Query(f"SELECT entity_code FROM {source_schema}.v_entities"), 5)
    finally:
        source.dispose()
    with TestClient(create_app(on_app_role)) as c:
        login(c, ADMIN)
        assert c.get("/api/source/status").json()["reaches_own"] is True
        query = f"SELECT entity_code FROM {source_schema}.v_entities"
        body = {"query": query, "fields": {}, "mapped": False}
        preview = c.post("/api/datasets/entities/preview", json=body).json()
        assert "Planlayer's own schema" in preview["error"]


def test_the_source_connection_is_shown(
    migrated: Settings, engine: Engine, client: TestClient, source_schema: str
) -> None:
    assert client.get("/api/source/status").status_code == 403  # the controller
    login(client, ADMIN)
    status = client.get("/api/source/status").json()
    assert status["ok"] and status["user"] == SOURCE_ROLE and not status["reaches_own"]
    assert status["server"].startswith("PostgreSQL ")
    schemas = {s["name"]: s for s in status["schemas"]}
    # The source role reads the source only: Planlayer's own schemas aren't among its schemas.
    assert migrated.app_schema not in schemas and migrated.output_schema not in schemas
    assert schemas[source_schema] == {"name": source_schema, "relations": 18, "destination": False}
    down = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment="development",
        demo=True,
        app_database_url=migrated.app_url,  # type: ignore[arg-type]
        source_database_url="postgresql+psycopg://nobody:secret@127.0.0.1:1/none",  # type: ignore[arg-type]
        app_schema=migrated.app_schema,
        output_schema=migrated.output_schema,
    )
    with TestClient(create_app(down)) as c:
        login(c, ADMIN)
        failed = c.get("/api/source/status").json()
    assert (
        failed["ok"] is False and "refused" in failed["error"] and "secret" not in failed["error"]
    )


# --- Hierarchy forms ------------------------------------------------------------------------------


def test_level_columns_build_a_ragged_tree(
    engine: Engine, client: TestClient, source_schema: str, source: PostgresSource
) -> None:
    admin_db = create_engine(TEST_DATABASE_URL or "")
    with admin_db.begin() as conn:
        conn.execute(
            text(f"""
            CREATE TABLE {source_schema}.flat_cc AS SELECT * FROM (VALUES
                ('CC1', 'Machining', 'NW', 'Group', 'DEP', 'Production'),
                ('CC2', 'Assembly', 'NW', 'Group', 'DEP', 'Production'),
                ('CC3', 'Board', 'NW', 'Group', NULL, NULL)
            ) t(code, name, l1, l1_name, l2, l2_name);
            GRANT SELECT ON {source_schema}.flat_cc TO {SOURCE_ROLE};
        """)
        )
    admin_db.dispose()
    sync.save_mapping(
        engine,
        system(engine),
        sync.Mapping(
            "cost_centers",
            f"SELECT * FROM {source_schema}.flat_cc",
            {"code": "code", "name": "name"},
            {"levels": [{"code": "l1", "name": "l1_name"}, {"code": "l2", "name": "l2_name"}]},
        ),
    )
    p = sync.plan(engine, source)
    assert p.problems == [] and p.new == ["cost center CC3 Board"]
    sync.run(engine, source, system(engine))
    m = members(client, "cost_centers")
    assert (m["CC3"]["parent"], m["CC3"]["depth"]) == ("NW", 1)  # level 2 empty: ragged
    assert (m["CC1"]["parent"], m["DEP"]["is_group"]) == ("DEP", True)
    assert m["CC3"]["entity_code"] == "-"  # no entity named


def test_without_a_hierarchy_members_are_a_flat_list(
    engine: Engine, client: TestClient, source_schema: str, source: PostgresSource
) -> None:
    admin_db = create_engine(TEST_DATABASE_URL or "")
    with admin_db.begin() as conn:
        conn.execute(
            text(f"""
            CREATE TABLE {source_schema}.list_cc AS SELECT * FROM (VALUES
                ('CC1', 'Machining'), ('CC9', 'Quality')
            ) t(code, name);
            GRANT SELECT ON {source_schema}.list_cc TO {SOURCE_ROLE};
        """)
        )
    admin_db.dispose()
    flat = sync.Mapping(
        "cost_centers", f"SELECT * FROM {source_schema}.list_cc", {"code": "code", "name": "name"}
    )
    sync.save_mapping(engine, system(engine), flat)
    p = sync.plan(engine, source)
    assert p.problems == [] and p.new == ["cost center CC9 Quality"]
    sync.run(engine, source, system(engine))
    m = members(client, "cost_centers")
    assert (m["CC9"]["parent"], m["CC9"]["depth"], m["CC9"]["is_group"]) == (None, 0, False)
    assert m["CC1"]["parent"] is None  # delivered without a parent: moved to the top
    # The controller groups them in Planlayer; the move survives the next sync.
    masterdata.add_member(engine, system(engine), "cost_centers", "QA", "Quality", is_group=True)
    client.patch("/api/members/cost_centers/CC9", json={"parent": "QA"})
    sync.run(engine, source, system(engine))
    m = members(client, "cost_centers")
    assert (m["CC9"]["parent"], m["CC9"]["source_parent"], m["CC9"]["moved"]) == ("QA", None, True)


def test_rows_without_a_value_the_dataset_needs_are_problems(
    engine: Engine, client: TestClient, source_schema: str, source: PostgresSource
) -> None:
    _source_sql(f"""
        CREATE TABLE {source_schema}.null_cc AS SELECT * FROM (VALUES
            ('CC1', 'Machining', 'DE'), ('CC7', NULL, NULL), (NULL, 'Nameless', NULL)
        ) t(code, name, entity_code);
        GRANT SELECT ON {source_schema}.null_cc TO {SOURCE_ROLE};
    """)
    fields = {"code": "code", "name": "name", "entity_code": "entity_code"}
    query = f"SELECT * FROM {source_schema}.null_cc"
    sync.save_mapping(engine, system(engine), sync.Mapping("cost_centers", query, fields))
    assert sync.plan(engine, source).problems == ["cost_centers: 1 row without code"]
    query += " WHERE code IS NOT NULL"
    sync.save_mapping(engine, system(engine), sync.Mapping("cost_centers", query, fields))
    p = sync.plan(engine, source)
    assert p.problems == [] and p.new == ["cost center CC7 CC7"]  # no name: its code
    sync.run(engine, source, system(engine))
    # Stored without an entity as "-": not reported as changed on every sync.
    assert not any("CC7" in c for c in sync.plan(engine, source).changed)
    assert sync.plan(engine, source, entity="XX").problems == ["entity XX not found"]


def test_actuals_read_in_small_batches_add_up_alike(
    engine: Engine, migrated: Settings, source: PostgresSource
) -> None:
    whole = sync.plan(engine, source)
    small = PostgresSource(
        migrated.source_url, batch_rows=3, own_schemas=migrated.own_schemas
    )  # many batches: the plan sums them as they come
    try:
        in_batches = sync.plan(engine, small)
    finally:
        small.dispose()
    assert whole.actual_cells and in_batches.actuals == whole.actuals
    assert in_batches.problems == whole.problems


def test_a_preview_takes_its_rows_whatever_the_query_does_to_the_limit(
    source: PostgresSource,
) -> None:
    # The query closes the subquery itself and comments out what follows, LIMIT included.
    names, rows = source.preview(Query("SELECT g FROM generate_series(1, 100) g) src --"), 20)
    assert names == ["g"] and len(rows) == 20


def test_plan_reports_problems_and_writes_nothing(
    engine: Engine, source_schema: str, source: PostgresSource
) -> None:
    sync.save_mapping(
        engine,
        system(engine),
        sync.Mapping(
            "entities", f"SELECT 'X' AS c FROM {source_schema}.nope", {"code": "c", "name": "c"}
        ),
    )
    p = sync.plan(engine, source)
    assert any(pr.startswith("entities: reading failed") for pr in p.problems)
    with pytest.raises(sync.SyncError):
        sync.run(engine, source, system(engine))


# --- Manual members and matches -------------------------------------------------------------------


def test_build_from_scratch_and_plan(migrated: Settings) -> None:
    """The Simple level: no source at all, master data entered by hand."""
    e = create_app_engine(migrated)
    sys_ = system(e)
    for dataset, code, name, parent, group in (
        ("cost_centers", "ALL", "Company", None, True),
        ("cost_centers", "K100", "Workshop", "ALL", False),
        ("accounts", "COSTS", "Costs", None, True),
        ("accounts", "4000", "Material", "COSTS", False),
    ):
        masterdata.add_member(e, sys_, dataset, code, name, parent=parent, is_group=group)
    rounds.create_round(e, sys_, "B2027", "Budget 2027", "budget", 2027)
    rounds.set_round_status(e, sys_, "B2027", "open")
    admin = replace(sys_, is_admin=True)
    access.create_user(e, admin, "ctl", "Ctl", is_controller=True)
    e.dispose()
    with TestClient(create_app(migrated)) as c:
        login(c, "ctl")
        url = "/api/versions/B2027/cost-centers/K100"
        assert c.post(f"{url}/accounts", json={"account_code": "4000"}).status_code == 200
        edit = {"account_code": "4000", "month": None, "value": "1200", "expected": BLANK}
        grid = c.post(f"{url}/edits", json={"edits": [edit]}).json()
        assert plan(grid, "4000") == ["100.00"] * 12  # no reference: spread evenly
        assert rows(grid)["4000"]["fallback"] is True


def test_manual_member_taken_over_after_confirmation(
    engine: Engine, client: TestClient, source_schema: str, source: PostgresSource
) -> None:
    masterdata.add_member(
        engine, system(engine), "accounts", "7100", "Leasing (manual)", parent="B"
    )
    with engine.connect() as conn:
        before = conn.execute(select(member.c.member_id).where(member.c.code == "7100")).scalar()
    admin_db = create_engine(TEST_DATABASE_URL or "")
    with admin_db.begin() as conn:
        conn.execute(
            text(f"""
            INSERT INTO {source_schema}.v_accounts VALUES ('7100', 'Leasing', 'cost');
            INSERT INTO {source_schema}.v_account_hierarchy
                VALUES ('7100', 'Leasing', 'B', false, 2);
        """)
        )
    admin_db.dispose()
    plan_ = client.post("/api/sync/plan", json={}).json()
    assert plan_["matches"] == [
        {"key": "account:7100", "dimension": "account", "code": "7100", "name": "Leasing"}
    ]
    refused = client.post("/api/sync/run", json={})
    assert refused.status_code == 422
    assert refused.json()["detail"]["problems"] == [
        "confirm the match with the source: account:7100"
    ]
    ok = client.post("/api/sync/run", json={"confirm": ["account:7100"]}).json()
    assert ok["matched"] == ["account:7100"]
    m = members(client, "accounts")["7100"]
    assert (m["origin"], m["name"]) == ("source", "Leasing")
    with engine.connect() as conn:
        assert (
            conn.execute(select(member.c.member_id).where(member.c.code == "7100")).scalar()
            == before
        )
        shadow = conn.execute(select(member_shadow)).one()
    assert (shadow.name, shadow.parents, shadow.confirmed_by) == (
        "Leasing (manual)",
        {"account": "B"},
        "ctrl@x.example",
    )
    assert client.post("/api/sync/plan", json={}).json()["matches"] == []


def test_overrides_survive_sync_and_reset(
    engine: Engine, client: TestClient, source: PostgresSource
) -> None:
    client.patch("/api/members/cost_centers/CC2", json={"name": "Assembly (local)"})
    masterdata.add_member(
        engine, system(engine), "cost_centers", "DEP2", "Logistics", parent="NW", is_group=True
    )
    client.patch("/api/members/cost_centers/CC2", json={"parent": "DEP2"})
    sync.run(engine, source, system(engine))
    m = members(client, "cost_centers")
    assert (m["CC2"]["name"], m["CC2"]["source_name"], m["CC2"]["renamed"]) == (
        "Assembly (local)",
        "Assembly",
        True,
    )
    assert (m["CC2"]["parent"], m["CC2"]["source_parent"], m["CC2"]["moved"]) == (
        "DEP2",
        "DEP",
        True,
    )
    status = {r["code"]: r for r in client.get("/api/versions/B2026/overview").json()["rows"]}
    assert status["CC2"]["depth"] == 2 and "DEP2" in status  # the roll-up follows the move
    client.delete("/api/members/cost_centers/CC2/override")
    m = members(client, "cost_centers")
    assert (m["CC2"]["name"], m["CC2"]["parent"]) == ("Assembly", "DEP")


def test_member_rules(engine: Engine, client: TestClient) -> None:
    assert client.patch("/api/members/cost_centers/DEP", json={"parent": "CC1"}).status_code == 422
    assert client.patch("/api/members/cost_centers/NW", json={"parent": "DEP"}).status_code == 422
    assert client.patch("/api/members/cost_centers/CC1", json={"owner": "x"}).status_code == 422
    assert client.delete("/api/members/cost_centers/CC1").status_code == 422  # synced
    new = {"code": "CC9", "name": "New", "parent": "DEP", "owner": "anna@x.example"}
    assert client.post("/api/members/cost_centers", json=new).status_code == 200
    assert client.post("/api/members/cost_centers", json=new).status_code == 422  # exists
    assert client.delete("/api/members/cost_centers/CC9").status_code == 200
    login(client, OWNER)
    assert client.get("/api/members/cost_centers").status_code == 403
    assert client.post("/api/sync/plan", json={}).status_code == 403


def test_a_change_touches_only_what_it_names(engine: Engine, client: TestClient) -> None:
    new = {
        "code": "CC9",
        "name": "New",
        "parent": "DEP",
        "entity_code": "DE",
        "owner": "a@x.example",
    }
    assert client.post("/api/members/cost_centers", json=new).status_code == 200
    assert (
        client.patch("/api/members/cost_centers/CC9", json={"name": "Renamed"}).status_code == 200
    )
    m = members(client, "cost_centers")["CC9"]
    assert (m["name"], m["entity_code"], m["owner"]) == ("Renamed", "DE", "a@x.example")
    assert (
        client.patch("/api/members/cost_centers/CC9", json={"entity_code": "XX"}).status_code == 422
    )
    # One transaction: the name doesn't change when the move is refused.
    bad = {"name": "Other", "parent": "CC1"}
    assert client.patch("/api/members/cost_centers/CC9", json=bad).status_code == 422
    assert members(client, "cost_centers")["CC9"]["name"] == "Renamed"
    assert (
        client.post(
            "/api/members/cost_centers", json=new | {"code": "CC8", "entity_code": "XX"}
        ).status_code
        == 422
    )


# --- Windows of fiscal years, admins syncing, members no longer delivered ------------------------


def _source_sql(sql: str) -> None:
    admin_db = create_engine(TEST_DATABASE_URL or "")
    with admin_db.begin() as conn:
        conn.execute(text(sql))
    admin_db.dispose()


def _actual_years(engine: Engine) -> dict[int, int]:
    """Stored actual cells per year, read as the system user (row-level security)."""
    f = fact_cost_center
    year = func.extract("year", f.c.period).cast(Integer)
    with unit_of_work(engine, system(engine)) as conn:
        return dict(
            conn.execute(
                select(year, func.count())
                .join(version, version.c.version_id == f.c.version_id)
                .where(version.c.code == "ACT")
                .group_by(year)
            ).all()
        )


def test_actuals_sync_replaces_only_the_window(
    engine: Engine, client: TestClient, source_schema: str, source: PostgresSource
) -> None:
    # Any day of a month counts as the month, so daily rows add up; the window's last day is in.
    _source_sql(
        f"INSERT INTO {source_schema}.v_gl_actuals_natural VALUES "
        "('2024-03-01', 'DE', 'CC1', '6000', 77.00), ('2024-03-17', 'DE', 'CC1', '6000', 23.00),"
        "('2024-12-31', 'DE', 'CC1', '6010', 5.00)"
    )
    sync.run(engine, source, system(engine), years=(2024, 2025))
    assert _actual_years(engine) == {2024: 2, 2025: 16}
    # The admin narrows the query to one year, as a warehouse query often does.
    with engine.connect() as conn:
        m = sync.mappings(conn)["actuals"]
    narrowed = replace(m, query=f"{m.query} WHERE extract(year FROM posting_month) = 2025")
    sync.save_mapping(engine, system(engine), narrowed)
    # The default window is what round B2026 compares with: 2025 and 2026. 2024 stays.
    p = sync.plan(engine, source)
    assert p.window is not None and (p.window.first, p.window.last) == (2025, 2026)
    assert [(y.fiscal_year, y.stored, y.delivered) for y in p.years] == [(2025, 16, 16)]
    sync.run(engine, source, system(engine))
    assert _actual_years(engine) == {2024: 2, 2025: 16}
    # A window reaching 2024 shows that the narrowed query would empty it.
    wide = sync.plan(engine, source, years=(2024, 2025))
    assert [(y.fiscal_year, y.stored, y.delivered) for y in wide.years] == [
        (2024, 2, 0),
        (2025, 16, 16),
    ]
    # The window's filter is added to the query's own, on the column mapped to period.
    own = replace(m, query=f"{m.query} WHERE gl_account <> '6010'")
    sync.save_mapping(engine, system(engine), own)
    by_year = sync.plan(engine, source, years=(2024, 2025)).years
    assert [(y.fiscal_year, y.delivered) for y in by_year] == [(2024, 1), (2025, 15)]
    with pytest.raises(sync.SyncError):
        sync.plan(engine, source, years=(2026, 2025))


def test_an_admin_runs_the_sync(engine: Engine, client: TestClient) -> None:
    """The admin reads no actuals (ADR 0009), but syncs them: the system user writes."""
    login(client, ADMIN)
    p = client.post("/api/sync/plan", json={"years": {"first": 2025, "last": 2025}}).json()
    assert p["years"] == {"first": 2025, "last": 2025}
    assert p["actual_years"] == [{"fiscal_year": 2025, "stored": 16, "delivered": 16}]
    run = client.post("/api/sync/run", json={"years": {"first": 2025, "last": 2025}})
    assert run.status_code == 200 and run.json()["actual_rows"] == 16
    with engine.connect() as conn:
        actor = conn.execute(
            select(sync_run.c.actor).order_by(sync_run.c.id.desc()).limit(1)
        ).scalar()
    assert actor == ADMIN
    assert _actual_years(engine) == {2025: 16}


def test_a_member_no_longer_delivered_keeps_its_place(
    engine: Engine, client: TestClient, source_schema: str, source: PostgresSource
) -> None:
    _source_sql(
        f"DELETE FROM {source_schema}.v_cost_center_hierarchy WHERE member_code = 'CC2';"
        f"DELETE FROM {source_schema}.v_cost_centers WHERE cost_center_code = 'CC2';"
        f"DELETE FROM {source_schema}.v_gl_actuals_natural WHERE cost_center = 'CC2';"
    )
    p = sync.plan(engine, source)
    assert p.gone == ["cost center CC2 Assembly"]
    sync.run(engine, source, system(engine))
    m = members(client, "cost_centers")["CC2"]
    assert (m["parent"], m["origin"]) == ("DEP", "source")
    assert m["missing_since"] is not None  # the Members page says so
    assert members(client, "cost_centers")["CC1"]["missing_since"] is None
    status = {r["code"]: r for r in client.get("/api/versions/B2026/overview").json()["rows"]}
    assert status["CC2"]["depth"] == 2  # still under DEP


def test_a_dataset_that_delivers_nothing_marks_its_members_missing(
    engine: Engine, client: TestClient, source_schema: str, source: PostgresSource
) -> None:
    query = f"SELECT entity_code, entity_name FROM {source_schema}.v_entities WHERE false"
    fields = {"code": "entity_code", "name": "entity_name"}
    sync.save_mapping(engine, system(engine), sync.Mapping("entities", query, fields))
    assert sync.plan(engine, source).gone == ["entity DE Nordwerk DE"]
    sync.run(engine, source, system(engine))
    assert members(client, "entities")["DE"]["missing_since"] is not None


def test_the_preview_says_what_changed(
    engine: Engine, client: TestClient, source_schema: str, source: PostgresSource
) -> None:
    _source_sql(
        f"UPDATE {source_schema}.v_cost_centers SET valid_to = '2026-12-31' "
        "WHERE cost_center_code = 'CC2'"
    )
    p = sync.plan(engine, source)
    assert p.changed == ["cost center CC2 Assembly: valid to 9999-12-31 → 2026-12-31"]


def test_a_reset_that_would_close_a_circle_is_refused(engine: Engine) -> None:
    """DEP is below NW in the source. Moved to the top, with NW then moved below it, resetting DEP
    to the source's parent would put each below the other."""
    admin = replace(system(engine), is_admin=True)
    masterdata.move(engine, admin, "cost_centers", "DEP", None)
    masterdata.move(engine, admin, "cost_centers", "NW", "DEP")
    with pytest.raises(masterdata.MasterDataError, match="would go in a circle"):
        masterdata.reset(engine, admin, "cost_centers", "DEP")
    with engine.connect() as conn:
        parents = dict(
            conn.execute(
                select(member.c.code, hier_edge.c.parent_id)
                .join(hier_edge, hier_edge.c.member_id == member.c.member_id)
                .where(member.c.code.in_(("NW", "DEP")))
            ).all()
        )
    assert parents["DEP"] is None  # nothing changed
