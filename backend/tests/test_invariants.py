"""The invariant suite (F-07): on data the app wrote, every check finds nothing; each check
finds the defect its fixture plants (a must-flag fixture: it proves the check catches it). The
defects are written past the triggers, as only a bug, a failed migration or a hand in the
database could."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, create_engine, text

from planlayer import access, invariants, jobs
from planlayer.adapters.source import create_source
from planlayer.config import Settings
from planlayer.domain.totals import Use, deviation, placement, shown_sign
from planlayer.store.db import create_app_engine

from .conftest import CONTROLLER, OWNER, TEST_DATABASE_URL, login
from .test_capacity import hours, productive
from .test_forwarding import PAGE, enter, forwarding
from .test_goals import BASE as GOALS
from .test_goals import _capex, _goal, _switch
from .test_personnel import HR, start

ADMIN = "admin@x.example"


@pytest.fixture
def planned(migrated: Settings, client: TestClient) -> Settings:
    """B2026 with values, positions and personnel costs, and a full forwarding from CC1."""
    engine = create_app_engine(migrated)
    admin = replace(access.system_user(engine), is_admin=True)
    access.create_user(engine, admin, HR, "HR", is_hr=True)
    engine.dispose()
    start(client)  # positions from HR on CC1, personnel costs on
    login(client, CONTROLLER)
    enter(client, "CC1", "6010", 1, "500")
    assert client.post(PAGE, json=forwarding()).status_code == 200
    return migrated


def found(settings: Settings, name: str) -> list[str]:
    engine = create_app_engine(settings)
    try:
        (result,) = invariants.run(
            engine, settings.app_schema, [c for c in invariants.CHECKS if c.name == name]
        )
    finally:
        engine.dispose()
    return result.violations


@pytest.fixture
def plant(planned: Settings) -> Iterator[Connection]:
    """A superuser connection in the test schema with the triggers off, committing what it
    writes: a defect the app's own writes would never leave."""
    admin = create_engine(TEST_DATABASE_URL or "")
    with admin.connect() as conn:
        conn.execute(text(f"SET search_path TO {planned.app_schema}"))
        conn.execute(text("SET session_replication_role = replica"))
        yield conn
    admin.dispose()


def test_data_the_app_wrote_keeps_every_invariant(planned: Settings) -> None:
    engine = create_app_engine(planned)
    try:
        results = invariants.run(engine, planned.app_schema)
    finally:
        engine.dispose()
    assert {r.check.name: r.violations for r in results} == {c.name: [] for c in invariants.CHECKS}


def test_a_fact_table_without_its_grain(planned: Settings, plant: Connection) -> None:
    plant.execute(text("ALTER TABLE fact_capacity DROP CONSTRAINT pk_fact_capacity"))
    plant.commit()
    assert found(planned, "fact grain") == [
        "fact_capacity: primary key missing, the grain is "
        "['version_id', 'layer_id', 'measure_id', 'period', 'dim_entity', 'dim_cost_center', "
        "'dim_work_center', 'dim_activity_type']"
    ]


def test_row_level_security_switched_off(planned: Settings, plant: Connection) -> None:
    plant.execute(text("ALTER TABLE note DISABLE ROW LEVEL SECURITY"))
    plant.execute(text("ALTER TABLE item_list NO FORCE ROW LEVEL SECURITY"))
    plant.execute(text("DROP POLICY read ON hr_pay"))
    plant.commit()
    assert found(planned, "row-level security") == [
        "hr_pay has no read policy",
        "row-level security isn't forced on item_list, so its owner (the app) skips it",
        "row-level security is off on note",
    ]


def test_a_member_left_out_of_a_hierarchy(planned: Settings, plant: Connection) -> None:
    plant.execute(
        text(
            "DELETE FROM hier_edge WHERE member_id = (SELECT member_id FROM member "
            "WHERE code = 'CC2' AND dim_id = 2)"
        )
    )
    plant.commit()
    assert found(planned, "placed") == ["CC2 is not placed in the hierarchy cost_center"]


def test_parents_in_a_circle(planned: Settings, plant: Connection) -> None:
    # DEP's parent becomes CC1, below DEP: DEP, CC1 and CC2 no longer reach the root NW.
    plant.execute(
        text(
            "UPDATE hier_edge SET parent_id = (SELECT member_id FROM member "
            "WHERE code = 'CC1' AND dim_id = 2) WHERE member_id = (SELECT member_id "
            "FROM member WHERE code = 'DEP' AND dim_id = 2)"
        )
    )
    plant.commit()
    assert {v.split(" ")[0] for v in found(planned, "no circles")} == {"CC1", "CC2", "DEP"}


def test_a_closure_row_missing(planned: Settings, plant: Connection) -> None:
    plant.execute(text("DELETE FROM closure WHERE depth = 2 AND hier_id = 1"))
    plant.commit()
    missing = found(planned, "closure")
    assert missing and all(v.startswith("closure missing") for v in missing)


def test_a_plan_value_outside_the_fiscal_year(planned: Settings, plant: Connection) -> None:
    plant.execute(
        text(
            "INSERT INTO fact_cost_center (version_id, layer_id, measure_id, period, "
            "dim_entity, dim_cost_center, dim_account, amount) "
            "SELECT version_id, layer_id, measure_id, DATE '2025-12-01', dim_entity, "
            "dim_cost_center, dim_account, amount FROM fact_cost_center "
            "WHERE version_id = (SELECT version_id FROM version WHERE code = 'B2026') LIMIT 1"
        )
    )
    plant.commit()
    assert found(planned, "open periods") == [
        "B2026: 1 fact_cost_center value(s) in 2025-12, not an open month"
    ]


def test_personnel_costs_that_are_not_current(planned: Settings, plant: Connection) -> None:
    plant.execute(
        text(
            "UPDATE fact_cost_center SET amount = amount + 1 WHERE dim_account = "
            "(SELECT member_id FROM member WHERE code = '6000' AND dim_id = 3) "
            "AND version_id = (SELECT version_id FROM version WHERE code = 'B2026')"
        )
    )
    plant.commit()
    assert found(planned, "personnel costs") == ["B2026: personnel costs of CC1 are not current"]


def test_forwarded_values_that_are_not_current(planned: Settings, plant: Connection) -> None:
    plant.execute(
        text(
            "UPDATE fact_cost_center SET amount = amount + 1 WHERE dim_account = "
            "(SELECT member_id FROM member WHERE code = '9000' AND dim_id = 3)"
        )
    )
    plant.commit()
    assert found(planned, "forwardings") == ["B2026: forwarded values on CC2 are not current"]


def test_capacity_credits_that_are_not_current(
    planned: Settings, client: TestClient, plant: Connection
) -> None:
    assert productive(client, "CC1") == 200
    assert hours(client, "WC1", "MH", 1, "100").status_code == 200  # type: ignore[attr-defined]
    assert found(planned, "capacity credits") == []
    plant.execute(
        text(
            "UPDATE fact_cost_center SET amount = amount + 1 WHERE dim_account = "
            "(SELECT member_id FROM member WHERE code = '4900' AND dim_id = 3)"
        )
    )
    plant.commit()
    assert found(planned, "capacity credits") == ["B2026: capacity credits of CC1 are not current"]


def test_workforce_figures_that_are_not_current(planned: Settings, plant: Connection) -> None:
    plant.execute(text("UPDATE fact_workforce SET amount = amount + 1"))
    plant.commit()
    assert found(planned, "workforce from positions") == [
        "B2026: FTE and headcount of CC1 are not current"
    ]


def test_revenue_above_plan_is_favourable() -> None:
    """Natural-positive values (T-7), compared in the sheet's signs: revenue is shown negative,
    so more revenue than the reference gives a negative deviation, which the review pages show
    as favourable, as for less cost (ADR 0037)."""
    revenue = placement(Use("revenue"))
    plan, reference = Decimal(120) * shown_sign(revenue), Decimal(100) * shown_sign(revenue)
    assert deviation(plan, reference)[0] == Decimal(-20)
    cost = placement(Use("cost"))
    assert deviation(Decimal(80) * shown_sign(cost), Decimal(100) * shown_sign(cost))[0] < 0


def test_the_report_lists_each_check_and_its_violations() -> None:
    check = invariants.CHECKS[1]
    many = [f"M{i} is not placed" for i in range(invariants.LIMIT + 2)]
    text = invariants.report(
        [invariants.Result(invariants.CHECKS[0], []), invariants.Result(check, many)]
    )
    lines = text.splitlines()
    assert lines[0] == f"ok     {invariants.CHECKS[0].name}: {invariants.CHECKS[0].rule}"
    assert lines[1] == f"FAILED {check.name}: {check.rule}"
    assert lines[-2] == "         ... and 2 more"
    assert lines[-1] == "1 of 2 checks hold"


# --- The Checks page and the daily job ------------------------------------------------------------


def test_the_checks_page_runs_them_and_keeps_the_run(planned: Settings, client: TestClient) -> None:
    assert client.get("/api/checks").json() is None  # no run yet
    ran = client.post("/api/checks/run")
    assert ran.status_code == 200, ran.text
    body = ran.json()
    assert (body["by_schedule"], body["actor"]) == (False, CONTROLLER)
    assert [(f["name"], f["count"]) for f in body["found"]] == [
        (c.name, 0) for c in invariants.CHECKS
    ]
    assert all(f["hint"] for f in body["found"])
    assert client.get("/api/checks").json() == body
    login(client, OWNER)  # a planner: not theirs to check
    assert client.get("/api/checks").status_code == 403
    assert client.post("/api/checks/run").status_code == 403


def test_one_run_of_the_checks_at_a_time(planned: Settings, client: TestClient) -> None:
    admin = create_engine(TEST_DATABASE_URL or "")
    with admin.connect() as conn:
        lock = {"k": invariants.CHECK_LOCK, "s": planned.app_schema}
        conn.execute(text("SELECT pg_advisory_lock(:k, hashtext(:s))"), lock)
        refused = client.post("/api/checks/run")
        conn.execute(text("SELECT pg_advisory_unlock(:k, hashtext(:s))"), lock)
    admin.dispose()
    assert refused.status_code == 409 and "running" in refused.json()["detail"]
    assert client.post("/api/checks/run").status_code == 200


def test_the_daily_checks_stop_on_a_problem_and_tell_home(
    planned: Settings, client: TestClient, plant: Connection
) -> None:
    engine = create_app_engine(planned)
    system = access.system_user(engine)
    access.create_user(engine, replace(system, is_admin=True), ADMIN, "Admin", is_admin=True)
    with engine.connect() as conn:
        admin = access.user_by_login(conn, ADMIN)
    saved = datetime(2027, 3, 10, 10, 0, tzinfo=UTC)
    jobs.set_schedule(engine, admin, planned, "check", True, "daily", time(5), "UTC", now=saved)
    personnel = text(
        "UPDATE fact_cost_center SET amount = amount + :d WHERE dim_account = "
        "(SELECT member_id FROM member WHERE code = '6000' AND dim_id = 3) "
        "AND version_id = (SELECT version_id FROM version WHERE code = 'B2026')"
    )
    plant.execute(personnel, {"d": 1})
    plant.commit()
    source = create_source(planned)
    try:
        assert jobs.tick(engine, planned, source, saved + timedelta(days=1)) == ["check"]
    finally:
        source.dispose()
    (run,) = jobs.runs(engine, admin)
    # CC1 is the full forwarding's source: its forwarded values (on CC1 and CC2) are off too.
    assert (run.job, run.outcome, run.message) == (
        "check",
        "stopped",
        "problems: personnel costs (1), forwardings (2)",
    )
    assert [j["job"] for j in client.get("/api/home").json()["jobs"]] == ["check"]
    # Put right, and checked from the page: the task leaves Home.
    plant.execute(personnel, {"d": -1})
    plant.commit()
    assert client.post("/api/checks/run").status_code == 200
    assert client.get("/api/home").json()["jobs"] == []
    engine.dispose()


def test_goal_links_a_sync_left_behind(
    planned: Settings, client: TestClient, plant: Connection
) -> None:
    _switch(planned, True)
    items = _capex(client)
    entity = _goal(client, title="Grow DE", entity="DE")
    contributions = [{"weight": 2, "parent_goal_id": entity["goal_id"]}]
    tools = _goal(client, title="Tools", cost_center="CC1", contributions=contributions)
    url = f"{GOALS}/{tools['goal_id']}/investments"
    assert client.put(url, json={"item_ids": [items["Lathe"]]}).status_code == 200
    assert found(planned, "goal links") == []
    # The sync moves CC1 out of DE, and the lathe to CC2.
    plant.execute(text("UPDATE member SET entity_code = '-' WHERE code = 'CC1'"))
    plant.execute(
        text(
            "UPDATE capex_item SET cost_center_id = (SELECT member_id FROM member "
            "WHERE code = 'CC2' AND dim_id = 2) WHERE name = 'Lathe'"
        )
    )
    plant.commit()
    assert found(planned, "goal links") == [
        "2026 CC1: “Tools” contributes to “Grow DE” of entity DE",
        "B2026: investment “Lathe” of CC2 serves “Tools” of CC1",
    ]
