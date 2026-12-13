"""Development data (TD-19, TD-25, TD-31): plans, positions and sales near last year's actuals."""

from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select

from planlayer import access, devdata
from planlayer.config import Settings
from planlayer.domain.workflow import Status
from planlayer.store.db import create_app_engine
from planlayer.store.schema import change_log, workforce_position_log
from planlayer.store.uow import unit_of_work

from .conftest import CONTROLLER, OWNER, URL, bypassing, plan, rows


def test_seed_plans_once_per_cost_center(migrated: Settings, client: TestClient) -> None:
    engine = create_app_engine(migrated)
    try:
        # Only CC1 has an owner with a user (anna); CC2 has none.
        assert devdata.seed_plans(engine, "B2026") == [("CC1", "anna", "in_progress")]
        assert devdata.seed_plans(engine, "B2026") == []  # it has values now
        with unit_of_work(engine, access.system_user(engine)) as conn:
            actors = set(conn.execute(select(change_log.c.actor)).scalars())
    finally:
        engine.dispose()
    assert actors == {"anna"}
    grid = client.get(f"{URL}/grid").json()
    # Last year 1,200 on 6000: this year 6% below to 9% above, in hundreds.
    total = sum(float(v) for v in plan(grid, "6000") if v)
    assert 1100 <= total <= 1300 and total % 100 == 0
    assert rows(grid)["6000"]["plan"][0]["value"] is not None


def test_seed_workforce(migrated: Settings, client: TestClient) -> None:
    """TD-25: HR's people as positions, and a replacement for the announced leaver (CC1's planner
    leaves at the end of June 2026), entered by the owner."""
    engine = create_app_engine(migrated)
    try:
        assert devdata.seed_workforce(engine, "B2026") == (5, 1, 0)
        assert devdata.seed_workforce(engine, "B2026") == (0, 0, 0)  # nothing new
        logs = bypassing(migrated)  # written by its trigger only, read past row-level security
        with logs.connect() as conn:
            actors = set(conn.execute(select(workforce_position_log.c.actor)).scalars())
        logs.dispose()
    finally:
        engine.dispose()
    # Without the test company's controller the system user takes HR's people; the owner
    # enters the replacement.
    assert actors == {"system", "anna"}
    sheet = client.get("/api/versions/B2026/workforce/CC1").json()
    replacement = next(p for p in sheet["positions"] if p["is_replacement"])
    assert (replacement["entry_date"], replacement["title"]) == ("2026-07-01", "Planner")
    assert sheet["build_up"]["replacements"][6] == 1


def test_seed_sales(migrated: Settings, client: TestClient) -> None:
    """TD-31: sales on in a round that plans none, the planner's year totals on the lines that had
    sales last year and a prospect, once."""
    engine = create_app_engine(migrated)
    stages: tuple[tuple[str, str, Status], ...] = (("DE", OWNER, "in_progress"),)
    prospect = ("Kestrel Foods", "SPA", Decimal(5000))
    try:
        assert devdata.seed_sales(engine, "B2026", stages, CONTROLLER, prospect) == [
            ("DE", "in_progress")
        ]
        assert (
            devdata.seed_sales(engine, "B2026", stages, CONTROLLER, prospect) == []
        )  # nothing new
    finally:
        engine.dispose()
    setup = client.get("/api/rounds/B2026/setup").json()["setup"]["sales"]
    assert (setup["entities"], setup["outer"], setup["inner"]) == (
        ["DE"],
        "customer",
        "business_line",
    )
    grid = client.get("/api/versions/B2026/sales/entities/DE/grid").json()
    planned = {
        (r["name"], r["inner_code"]): sum(float(c["value"]) for c in r["plan"] if c["value"])
        for r in grid["rows"]
        if r["kind"] == "line" and any(c["value"] for c in r["plan"])
    }
    # Last year 12,000 on K1/NEWP: this year 5% below to 10% above, in hundreds.
    k1 = next(
        v for (name, line), v in planned.items() if line == "NEWP" and name != "Kestrel Foods"
    )
    assert 11400 <= k1 <= 13200 and k1 % 100 == 0
    assert planned[("Kestrel Foods", "SPA")] == 5000
    assert grid["status"] == "in_progress"
