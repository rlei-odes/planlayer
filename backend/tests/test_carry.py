"""Investments and goals into a new round (ADR 0044).

A round of the same fiscal year copies its source's investments but the declined, with cash
out, confirmation, notes and goal. A round of the next year takes over what is open, settled
item by item by those responsible.
"""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.exc import DBAPIError

from planlayer import access, rounds
from planlayer.capex import carry as capex_carry
from planlayer.config import Settings
from planlayer.store.db import create_app_engine
from planlayer.store.schema import (
    COST_CENTER,
    member,
    round_member,
    version,
)
from planlayer.store.schema import capex_carry as capex_carry_table
from planlayer.store.uow import unit_of_work

from .conftest import APPROVER, CONTROLLER, OWNER, bypassing, limited_controller, login
from .test_goals import _goal, _ok, _switch

R = "B2026"
CAPEX = f"/api/rounds/{R}/capex"


def _round(
    settings: Settings, code: str, kind: str, year: int, source: str = R, *, open: bool = False
) -> None:
    engine = create_app_engine(settings)
    with engine.connect() as conn:
        ctrl = access.user_by_login(conn, CONTROLLER)
    rounds.create_round(engine, ctrl, code, code, kind, year, copy_from=source)  # type: ignore[arg-type]
    if open:
        rounds.set_round_status(engine, ctrl, code, "open")
    engine.dispose()


@pytest.fixture
def planned(migrated: Settings, client: TestClient) -> dict[str, Any]:
    """B2026 with capex: a confirmed lathe on CC1 with cash out, a note and a goal; a declined
    drill; a project with two lines on CC2."""
    _switch(migrated, True)
    setup = _ok(client.get(f"/api/rounds/{R}/setup"))["setup"]
    setup["capex"] = {"project_threshold": None, "cash_out": True}
    _ok(client.put(f"/api/rounds/{R}/setup", json=setup))
    create = [
        {"name": "Lathe", "cost_center": "CC1", "amount": "1000", "start_month": "2026-03-01"},
        {"name": "Drill", "cost_center": "CC1", "amount": "300"},
        {"kind": "project", "name": "Hall", "cost_center": "CC2", "priority": 1},
    ]
    body = _ok(client.post(f"{CAPEX}/changes", json={"create": create}))
    ids = {i["name"]: i["item_id"] for i in body["items"]}
    lines = [
        {"project_id": ids["Hall"], "name": "Roof", "amount": "700"},
        {"project_id": ids["Hall"], "name": "Walls", "amount": "900"},
    ]
    body = _ok(client.post(f"{CAPEX}/changes", json={"create": lines}))
    ids |= {i["name"]: i["item_id"] for i in body["items"]}
    schedule = {
        "periods": [
            {"period": "2026-03-01", "amount": "600"},
            {"period": "2027-01-01", "amount": "400"},
        ]
    }
    _ok(client.put(f"{CAPEX}/items/{ids['Lathe']}/cash-out", json=schedule))
    _ok(client.post(f"{CAPEX}/status", json={"item_ids": [ids["Lathe"]], "status": "confirmed"}))
    decline = {"item_ids": [ids["Drill"]], "status": "declined", "comment": "Not now"}
    _ok(client.post(f"{CAPEX}/status", json=decline))
    thread = {
        "version": R,
        "line": {"module": "capex", "investment": ids["Lathe"]},
        "body": "@anna quotes attached",
        "mentions": [OWNER],
    }
    _ok(client.post("/api/notes/threads", json=thread))
    goal = _goal(client, title="Tools", cost_center="CC1")
    _ok(
        client.put(
            f"/api/rounds/{R}/goals/{goal['goal_id']}/investments",
            json={"item_ids": [ids["Lathe"]]},
        )
    )
    return {"ids": ids, "goal": goal["goal_id"]}


def _items(client: TestClient, code: str) -> dict[str, dict[str, Any]]:
    return {i["name"]: i for i in _ok(client.get(f"/api/rounds/{code}/capex"))["items"]}


def test_a_round_of_the_same_year_takes_the_investments(
    migrated: Settings, client: TestClient, planned: dict[str, Any]
) -> None:
    _round(migrated, "F2026", "forecast", 2026)
    items = _items(client, "F2026")
    assert set(items) == {"Lathe", "Hall", "Roof", "Walls"}  # the declined drill stays behind
    lathe = items["Lathe"]
    assert (lathe["status"], lathe["status_by"], lathe["amount"], lathe["start_month"]) == (
        "confirmed",
        CONTROLLER,
        "1000.00",
        "2026-03-01",
    )
    assert [(c["period"], c["amount"]) for c in lathe["cash_out"]] == [
        ("2026-03-01", "600.00"),
        ("2027-01-01", "400.00"),
    ]
    assert items["Roof"]["project_id"] == items["Hall"]["item_id"]
    assert lathe["item_id"] != planned["ids"]["Lathe"]
    # Its note, as written, with its mention.
    notes = _ok(
        client.get(
            "/api/notes/line",
            params={"version": "F2026", "module": "capex", "investment": lathe["item_id"]},
        )
    )
    (thread,) = notes["threads"]
    (first,) = thread["notes"]
    assert (first["body"], first["author"]["login"], [m["login"] for m in first["mentions"]]) == (
        "@anna quotes attached",
        CONTROLLER,
        [OWNER],
    )
    # Its goal: the same, the fiscal year is.
    board = _ok(client.get("/api/rounds/F2026/goals"))
    (tools,) = board["goals"]
    assert tools["investments"] == [lathe["item_id"]] and tools["amount"] == "1000.00"
    # The round records what it copied.
    created = _ok(client.get("/api/rounds/F2026/setup"))["created"]
    assert created["investments"] == 4
    # The source keeps its own.
    assert _items(client, R)["Lathe"]["item_id"] == planned["ids"]["Lathe"]


def test_capex_off_or_another_year_copies_nothing(
    migrated: Settings, client: TestClient, planned: dict[str, Any]
) -> None:
    _round(migrated, "B2027", "budget", 2027)
    assert _items(client, "B2027") == {}
    assert _ok(client.get("/api/rounds/B2027/setup"))["created"]["investments"] is None


def test_a_planner_reads_the_copied_note(
    migrated: Settings, client: TestClient, planned: dict[str, Any]
) -> None:
    _round(migrated, "F2026", "forecast", 2026)
    login(client, OWNER)
    lathe = _items(client, "F2026")["Lathe"]
    assert lathe["notes"] is not None


# --- Goals into the next year ---------------------------------------------------------------------


def _taken(client: TestClient, code: str) -> dict[str, dict[str, Any]]:
    return {t["title"]: t for t in _ok(client.get(f"/api/rounds/{code}/goals"))["taken_over"]}


def _decide(client: TestClient, code: str, goal_id: int, keep: bool) -> Any:
    return client.post(f"/api/rounds/{code}/goals/{goal_id}/take-over", json={"keep": keep})


def test_open_goals_are_taken_over_by_those_responsible(
    migrated: Settings, client: TestClient
) -> None:
    _switch(migrated, True)
    base = f"/api/rounds/{R}/goals"
    us = {"code": "US", "name": "US", "first_year": 2025, "last_year": 2028}
    old = {"code": "OLD", "name": "Old", "first_year": 2025, "last_year": 2026}
    board = _ok(client.post(f"{base}/initiatives", json=us))
    board = _ok(client.post(f"{base}/initiatives", json=old))
    ini = {i["code"]: i["initiative_id"] for i in board["initiatives"]}
    entity = _goal(
        client,
        title="Grow DE",
        entity="DE",
        contributions=[{"weight": 3, "initiative_id": ini["US"]}],
    )
    tools = _goal(
        client,
        title="Tools",
        cost_center="CC1",
        owner=OWNER,
        contributions=[
            {"weight": 2, "parent_goal_id": entity["goal_id"]},
            {"weight": 1, "initiative_id": ini["OLD"]},
        ],
        key_results=[{"name": "Tools in use", "target": "4", "current": "3"}],
        check_in={"comment": "Three of four"},
    )
    _goal(client, title="Done", cost_center="CC1", status="achieved")
    paint = _goal(client, title="Paint", cost_center="CC2", owner=APPROVER)
    _round(migrated, "B2027", "budget", 2027)
    taken = _taken(client, "B2027")
    assert set(taken) == {"Grow DE", "Tools", "Paint"}  # the achieved one ends
    assert (taken["Tools"]["progress"], taken["Tools"]["can_decide"]) == ("0.75", True)
    # Anna keeps her cost center's goal before the entity goal is kept.
    login(client, OWNER)
    assert _decide(client, "B2027", tools["goal_id"], True).status_code == 200
    board = _ok(client.get("/api/rounds/B2027/goals"))
    (kept,) = board["goals"]
    assert (kept["title"], kept["owner"]["login"], kept["contributions"]) == ("Tools", OWNER, [])
    assert [(k["name"], k["current"]) for k in kept["key_results"]] == [("Tools in use", "3")]
    assert kept["check_ins"] == []
    # Nobody else decides on it; it isn't offered twice.
    assert _decide(client, "B2027", paint["goal_id"], False).status_code == 403
    assert _decide(client, "B2027", tools["goal_id"], False).status_code == 422
    # The controller keeps the entity goal: Anna's copy follows it; the ended initiative doesn't.
    login(client, CONTROLLER)
    board = _ok(_decide(client, "B2027", entity["goal_id"], True))
    copies = {g["title"]: g for g in board["goals"]}
    assert copies["Grow DE"]["contributions"] == [
        {"weight": 3, "initiative_id": ini["US"], "parent_goal_id": None}
    ]
    assert copies["Tools"]["contributions"] == [
        {"weight": 2, "initiative_id": None, "parent_goal_id": copies["Grow DE"]["goal_id"]}
    ]
    # Paint's owner discards it.
    login(client, APPROVER)
    board = _ok(_decide(client, "B2027", paint["goal_id"], False))
    assert board["taken_over"] == [] and "Paint" not in {g["title"] for g in board["goals"]}
    # The year before keeps its goals as they were.
    assert len(_ok(client.get(base))["goals"]) == 4


# --- Investments into the next year ---------------------------------------------------------------


def _taken_items(client: TestClient, code: str) -> dict[str, dict[str, Any]]:
    body = _ok(client.get(f"/api/rounds/{code}/capex/taken-over"))
    return {i["name"]: i for i in body["items"]}


def _settle(client: TestClient, code: str, item_id: int, decision: str) -> Any:
    url = f"/api/rounds/{code}/capex/taken-over/{item_id}"
    return client.post(url, json={"decision": decision})


def test_open_investments_are_taken_over_with_what_is_left(
    migrated: Settings, client: TestClient, planned: dict[str, Any]
) -> None:
    ids = planned["ids"]
    van = {"name": "Van", "cost_center": "CC2", "amount": "500"}
    ids["Van"] = _ok(client.post(f"{CAPEX}/changes", json={"create": [van]}))["created"][0]
    _round(migrated, "B2027", "budget", 2027, open=True)
    taken = _taken_items(client, "B2027")
    assert set(taken) == {"Lathe", "Hall", "Van"}  # the declined drill ends
    assert (taken["Lathe"]["amount"], taken["Lathe"]["left"], taken["Lathe"]["goal"]) == (
        "1000.00",
        "400.00",
        "Tools",
    )
    assert (taken["Hall"]["left"], taken["Hall"]["lines"]) == ("1600.00", 2)
    # Nothing counts until decided.
    assert _items(client, "B2027") == {}
    # Anna keeps her lathe: open, what is left, its start month in the year before dropped.
    login(client, OWNER)
    assert set(_taken_items(client, "B2027")) == {"Lathe"}  # she reads CC1 only
    _ok(_settle(client, "B2027", ids["Lathe"], "kept"))
    lathe = _items(client, "B2027")["Lathe"]
    assert (lathe["status"], lathe["amount"], lathe["start_month"]) == ("open", "400.00", None)
    # Not hers to read: not hers to settle. An approver reads it, but doesn't plan it.
    assert _settle(client, "B2027", ids["Hall"], "kept").status_code == 422
    login(client, APPROVER)
    assert _settle(client, "B2027", ids["Hall"], "kept").status_code == 403
    login(client, OWNER)
    assert _settle(client, "B2027", ids["Lathe"], "obsolete").status_code == 422
    # Her goal kept after it: the lathe serves the goal's copy.
    _ok(client.post(f"/api/rounds/B2027/goals/{planned['goal']}/take-over", json={"keep": True}))
    (tools,) = _ok(client.get("/api/rounds/B2027/goals"))["goals"]
    assert tools["investments"] == [lathe["item_id"]] and tools["amount"] == "400.00"
    # The controller keeps the hall with its lines and marks the van realized.
    login(client, CONTROLLER)
    _ok(_settle(client, "B2027", ids["Hall"], "kept"))
    body = _ok(_settle(client, "B2027", ids["Van"], "realized"))
    assert body["items"] == []
    items = _items(client, "B2027")
    assert set(items) == {"Lathe", "Hall", "Roof", "Walls"}
    assert (items["Roof"]["amount"], items["Roof"]["project_id"]) == (
        "700.00",
        items["Hall"]["item_id"],
    )
    # The year before keeps its own.
    assert _items(client, R)["Van"]["amount"] == "500.00"


def test_a_goal_kept_first_takes_the_investment_kept_later(
    migrated: Settings, client: TestClient, planned: dict[str, Any]
) -> None:
    _round(migrated, "B2027", "budget", 2027, open=True)
    _ok(client.post(f"/api/rounds/B2027/goals/{planned['goal']}/take-over", json={"keep": True}))
    _ok(_settle(client, "B2027", planned["ids"]["Lathe"], "kept"))
    (tools,) = _ok(client.get("/api/rounds/B2027/goals"))["goals"]
    assert tools["investments"] == [_items(client, "B2027")["Lathe"]["item_id"]]


def test_a_round_of_the_same_year_takes_nothing_over(
    migrated: Settings, client: TestClient, planned: dict[str, Any]
) -> None:
    _round(migrated, "F2026", "forecast", 2026)
    assert _ok(client.get("/api/rounds/F2026/capex/taken-over")) == {"source": None, "items": []}
    url = f"/api/rounds/F2026/capex/taken-over/{planned['ids']['Lathe']}"
    assert client.post(url, json={"decision": "kept"}).status_code == 422


def test_a_closed_round_takes_nothing_over(
    migrated: Settings, client: TestClient, planned: dict[str, Any]
) -> None:
    _round(migrated, "B2027", "budget", 2027, open=True)
    engine = create_app_engine(migrated)
    system = access.system_user(engine)
    rounds.set_round_status(engine, system, "B2027", "closed", unapproved_ok=True)
    engine.dispose()
    assert _settle(client, "B2027", planned["ids"]["Lathe"], "kept").status_code == 423


def test_home_tells_controllers_what_is_left_to_settle(
    migrated: Settings, client: TestClient, planned: dict[str, Any]
) -> None:
    _round(migrated, "B2027", "budget", 2027, open=True)
    work = {w["round"]["code"]: w for w in _ok(client.get("/api/home"))["rounds"]}
    assert (work["B2027"]["to_settle"], work["B2027"]["goals_to_settle"]) == (2, 1)
    _ok(_settle(client, "B2027", planned["ids"]["Lathe"], "realized"))
    work = {w["round"]["code"]: w for w in _ok(client.get("/api/home"))["rounds"]}
    assert work["B2027"]["to_settle"] == 1
    login(client, OWNER)  # planners settle from their pages; Home counts for controllers
    work = {w["round"]["code"]: w for w in _ok(client.get("/api/home"))["rounds"]}
    assert work["B2027"]["to_settle"] == 0


def test_capex_carry_db_locks_and_on_delete_set_null(
    migrated: Settings, client: TestClient, planned: dict[str, Any]
) -> None:
    _round(migrated, "B2027", "budget", 2027, open=True)
    _ok(_settle(client, "B2027", planned["ids"]["Lathe"], "kept"))
    kept_id = _items(client, "B2027")["Lathe"]["item_id"]
    # Even if the previous year's investment is later declined, deleting the kept copy succeeds.
    _ok(
        client.post(
            f"{CAPEX}/status",
            json={"item_ids": [planned["ids"]["Lathe"]], "status": "declined", "comment": "Late"},
        )
    )
    _ok(client.post("/api/rounds/B2027/capex/delete", json={"item_ids": [kept_id]}))
    assert "Lathe" not in _items(client, "B2027")
    # Closing the target round blocks deleting capex_carry rows even at the database layer.
    engine = create_app_engine(migrated)
    system = access.system_user(engine)
    rounds.set_round_status(engine, system, "B2027", "closed", unapproved_ok=True)
    with engine.connect() as conn:
        anna = access.user_by_login(conn, OWNER)
    with unit_of_work(engine, anna) as conn:
        # Regular users have no DELETE policy on capex_carry: 0 rows affected.
        res = conn.execute(
            delete(capex_carry_table).where(capex_carry_table.c.item_id == planned["ids"]["Lathe"])
        )
        assert res.rowcount == 0
    # Even bypassing RLS, the BEFORE DELETE trigger refuses deleting from a closed round.
    super_engine = bypassing(migrated)
    try:
        with (
            pytest.raises(DBAPIError, match="plan values are locked"),
            super_engine.begin() as conn,
        ):
            conn.execute(
                delete(capex_carry_table).where(
                    capex_carry_table.c.item_id == planned["ids"]["Lathe"]
                )
            )
    finally:
        super_engine.dispose()
    engine.dispose()


def test_limited_controller_carry_over_and_unplanned_scope(
    migrated: Settings, client: TestClient, planned: dict[str, Any]
) -> None:
    _round(migrated, "B2027", "budget", 2027, open=True)
    # Disabling CC2 in B2027 drops its investments from B2027's taken-over list.
    engine = create_app_engine(migrated)
    with engine.begin() as conn:
        vid = conn.execute(
            select(version.c.version_id).where(version.c.code == "B2027")
        ).scalar_one()
        cc2 = conn.execute(
            select(member.c.member_id).where(member.c.dim_id == COST_CENTER, member.c.code == "CC2")
        ).scalar_one()
        conn.execute(
            update(round_member)
            .where(round_member.c.version_id == vid, round_member.c.member_id == cc2)
            .values(enabled=False)
        )
    assert set(_taken_items(client, "B2027")) == {"Lathe"}
    # A limited controller with no cost-center rights sees nothing to settle in capex_carry.
    limited = limited_controller(engine)
    assert capex_carry.taken_over(engine, limited, "B2027").items == []
    with engine.connect() as conn:
        assert conn.execute(select(capex_carry_table)).all() == []
    engine.dispose()
