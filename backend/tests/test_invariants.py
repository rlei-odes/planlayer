"""The invariant suite (F-07): on data the app wrote, every check finds nothing; each check
finds the defect its fixture plants (a must-flag fixture: it proves the check catches it). The
defects are written past the triggers, as only a bug, a failed migration or a hand in the
database could."""

from collections.abc import Iterator
from dataclasses import replace
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, create_engine, text

from planlayer import access, invariants
from planlayer.config import Settings
from planlayer.domain.totals import Use, deviation, placement, shown_sign
from planlayer.store.db import create_app_engine

from .conftest import CONTROLLER, TEST_DATABASE_URL, login
from .test_forwarding import PAGE, enter, forwarding
from .test_personnel import HR, start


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
