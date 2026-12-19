"""Goals and strategic initiatives (ADR 0042).

The slice has entity DE with CC1 (owned by anna) and CC2 (no owner) under DEP, where appr
approves. Controllers write initiatives and entity goals; a cost center's goals are written by
those who plan it; a goal's owner changes it too. Everyone logged in reads goals.
"""

import io
import zipfile
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pptx import Presentation
from sqlalchemy import func, insert, select
from sqlalchemy.exc import DBAPIError

from planlayer import access, goals, goals_export, number_format
from planlayer.config import Settings
from planlayer.domain import goals as rules
from planlayer.rounds import RoundRef
from planlayer.slides import goals as goal_slides
from planlayer.store.db import create_app_engine
from planlayer.store.schema import (
    ENTITY,
    app_user,
    goal,
    goal_check_in,
    goal_key_result,
    goal_log,
    initiative,
    member,
)
from planlayer.store.uow import unit_of_work

from .conftest import APPROVER, CONTROLLER, NOBODY, OWNER, VIEWER, bypassing, login

R = "B2026"
BASE = f"/api/rounds/{R}/goals"


def _switch(settings: Settings, on: bool) -> None:
    engine = create_app_engine(settings)
    goals.switch(engine, replace(access.system_user(engine), is_admin=True), on)
    engine.dispose()


@pytest.fixture
def on(migrated: Settings, client: TestClient) -> TestClient:
    _switch(migrated, True)
    return client


def _ok(response: Any) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _initiative(client: TestClient, code: str = "US", **values: Any) -> int:
    body = {"code": code, "name": f"Initiative {code}", "first_year": 2025} | values
    board = _ok(client.post(f"{BASE}/initiatives", json=body))
    return int(next(i["initiative_id"] for i in board["initiatives"] if i["code"] == code))


def _goal(client: TestClient, **values: Any) -> dict[str, Any]:
    board = _ok(client.post(BASE, json=values))
    return max(board["goals"], key=lambda g: g["goal_id"])  # type: ignore[no-any-return]


def _goal_of(board: dict[str, Any], goal_id: int) -> dict[str, Any]:
    return next(g for g in board["goals"] if g["goal_id"] == goal_id)  # type: ignore[no-any-return]


def _capex(client: TestClient) -> dict[str, int]:
    setup = _ok(client.get(f"/api/rounds/{R}/setup"))["setup"]
    setup["capex"] = {"project_threshold": None, "cash_out": False}
    _ok(client.put(f"/api/rounds/{R}/setup", json=setup))
    items = [
        {"name": "Lathe", "cost_center": "CC1", "amount": "1000"},
        {"name": "Drill", "cost_center": "CC1", "amount": "300"},
        {"name": "Van", "cost_center": "CC2", "amount": "500"},
    ]
    body = _ok(client.post(f"/api/rounds/{R}/capex/changes", json={"create": items}))
    return {i["name"]: i["item_id"] for i in body["items"]}


def test_goals_are_off_until_an_admin_turns_them_on(migrated: Settings, client: TestClient) -> None:
    board = _ok(client.get(BASE))
    assert board["on"] is False and board["goals"] == []
    assert client.get("/api/me").json()["goals"] is False
    response = client.post(
        f"{BASE}/initiatives", json={"code": "X", "name": "X", "first_year": 2026}
    )
    assert response.status_code == 422
    assert client.put("/api/settings/goals", json={"on": True}).status_code == 403
    _switch(migrated, True)
    assert _ok(client.get(BASE))["on"] is True
    assert client.get("/api/me").json()["goals"] is True


def test_controllers_write_initiatives_and_everyone_reads_them(on: TestClient) -> None:
    us = _initiative(on, "US", owner=OWNER, last_year=2027)
    board = _ok(on.get(BASE))
    assert [(i["code"], i["owner"]["login"]) for i in board["initiatives"]] == [("US", OWNER)]
    # Not running in the round's year: not on its board.
    old = {"code": "OLD", "name": "Old", "first_year": 2020, "last_year": 2024}
    _ok(on.post(f"{BASE}/initiatives", json=old))
    assert [i["code"] for i in _ok(on.get(BASE))["initiatives"]] == ["US"]
    assert (
        on.post(
            f"{BASE}/initiatives", json={"code": "US", "name": "Twice", "first_year": 2026}
        ).status_code
        == 422
    )
    login(on, OWNER)
    assert [i["code"] for i in _ok(on.get(BASE))["initiatives"]] == ["US"]
    body = {"code": "X", "name": "X", "first_year": 2026}
    assert on.post(f"{BASE}/initiatives", json=body).status_code == 403
    assert on.delete(f"{BASE}/initiatives/{us}").status_code == 403


def test_the_database_refuses_initiatives_of_others_than_controllers(
    migrated: Settings, on: TestClient
) -> None:
    engine = create_app_engine(migrated)
    with engine.connect() as conn:
        anna = access.user_by_login(conn, OWNER)
    with pytest.raises(DBAPIError, match="row-level security"), unit_of_work(engine, anna) as conn:
        conn.execute(insert(initiative).values(code="X", name="X", first_year=2026))
    engine.dispose()


def test_planners_set_their_cost_centers_goals(on: TestClient) -> None:
    login(on, OWNER)
    mine = _goal(on, title="Faster quotes", cost_center="CC1", owner=OWNER)
    assert (mine["level"], mine["entity_code"], mine["can_write"]) == ("cost_center", "DE", True)
    assert on.post(BASE, json={"title": "Theirs", "cost_center": "CC2"}).status_code == 403
    assert on.post(BASE, json={"title": "Group", "entity": "DE"}).status_code == 403
    # Readers see every goal; only writers change one.
    login(on, NOBODY)
    board = _ok(on.get(BASE))
    assert [(g["title"], g["can_write"]) for g in board["goals"]] == [("Faster quotes", False)]
    body = {"title": "Mine now", "expected": mine["row_version"]}
    assert on.put(f"{BASE}/{mine['goal_id']}", json=body).status_code == 403
    assert on.delete(f"{BASE}/{mine['goal_id']}").status_code == 403
    login(on, CONTROLLER)
    entity = _goal(on, title="Grow DE", entity="DE")
    assert (entity["level"], entity["cost_center_code"]) == ("entity", None)


def test_a_goals_owner_changes_it(on: TestClient) -> None:
    g = _goal(on, title="Certify", cost_center="CC2", owner=APPROVER)
    login(on, APPROVER)
    body = {
        "title": "Certify",
        "owner": APPROVER,
        "status": "at_risk",
        "expected": g["row_version"],
    }
    changed = _goal_of(_ok(on.put(f"{BASE}/{g['goal_id']}", json=body)), g["goal_id"])
    assert (changed["status"], changed["row_version"], changed["changed_by"]) == (
        "at_risk",
        2,
        APPROVER,
    )
    # A stale version is refused.
    assert on.put(f"{BASE}/{g['goal_id']}", json=body).status_code == 409
    # Deleting is for those who plan the cost center.
    assert changed["can_write"] is True and changed["can_delete"] is False
    assert on.delete(f"{BASE}/{g['goal_id']}").status_code == 403
    # Ownership handoff by the owner works, including with key results and a check-in.
    handoff = {
        "title": "Certify",
        "owner": OWNER,
        "status": "on_track",
        "key_results": [{"name": "Staff certified", "target": "10", "current": "5"}],
        "check_in": {"comment": "Handing over to Anna"},
        "expected": changed["row_version"],
    }
    handed = _goal_of(_ok(on.put(f"{BASE}/{g['goal_id']}", json=handoff)), g["goal_id"])
    assert handed["owner"]["login"] == OWNER and len(handed["check_ins"]) == 1


def test_strategic_goals_contribute_with_a_weight(on: TestClient) -> None:
    us = _initiative(on, "US")
    service = _initiative(on, "SRV")
    entity = _goal(
        on, title="Grow DE", entity="DE", contributions=[{"weight": 3, "initiative_id": us}]
    )
    cc = _goal(
        on,
        title="Crew",
        cost_center="CC1",
        contributions=[
            {"weight": 2, "parent_goal_id": entity["goal_id"]},
            {"weight": 1, "initiative_id": service},
        ],
    )
    assert cc["contributions"] == [
        {"weight": 2, "initiative_id": None, "parent_goal_id": entity["goal_id"]},
        {"weight": 1, "initiative_id": service, "parent_goal_id": None},
    ]
    # An entity goal contributes to initiatives only.
    response = on.post(
        BASE,
        json={
            "title": "Bad",
            "entity": "DE",
            "contributions": [{"weight": 1, "parent_goal_id": entity["goal_id"]}],
        },
    )
    assert response.status_code == 422 and "entity goal" in response.json()["detail"]
    # An operative goal contributes to nothing; turning one operative drops its contributions.
    response = on.post(
        BASE,
        json={
            "title": "Switches",
            "cost_center": "CC1",
            "kind": "operative",
            "contributions": [{"weight": 1, "initiative_id": us}],
        },
    )
    assert response.status_code == 422
    body = {"title": "Crew", "kind": "operative", "expected": cc["row_version"]}
    changed = _goal_of(_ok(on.put(f"{BASE}/{cc['goal_id']}", json=body)), cc["goal_id"])
    assert (changed["kind"], changed["contributions"]) == ("operative", [])
    # The same target twice, or a weight outside 1 to 3, is refused.
    twice = [{"weight": 1, "initiative_id": us}, {"weight": 2, "initiative_id": us}]
    assert (
        on.post(BASE, json={"title": "T", "cost_center": "CC1", "contributions": twice}).status_code
        == 422
    )
    heavy = [{"weight": 4, "initiative_id": us}]
    assert (
        on.post(BASE, json={"title": "T", "cost_center": "CC1", "contributions": heavy}).status_code
        == 422
    )


def test_closed_or_past_initiatives_take_no_new_contributions(
    migrated: Settings, on: TestClient
) -> None:
    us = _initiative(on, "US", closed=True)
    response = on.post(
        BASE,
        json={
            "title": "Late",
            "cost_center": "CC1",
            "contributions": [{"weight": 1, "initiative_id": us}],
        },
    )
    assert response.status_code == 422 and "closed" in response.json()["detail"]
    # Not running in 2026, it isn't on the round's board.
    body = {"code": "NEXT", "name": "Next", "first_year": 2027}
    assert "NEXT" not in {
        i["code"] for i in _ok(on.post(f"{BASE}/initiatives", json=body))["initiatives"]
    }
    with bypassing(migrated).connect() as conn:
        later = conn.execute(
            select(initiative.c.initiative_id).where(initiative.c.code == "NEXT")
        ).scalar()
    response = on.post(
        BASE,
        json={
            "title": "Early",
            "cost_center": "CC1",
            "contributions": [{"weight": 1, "initiative_id": later}],
        },
    )
    assert response.status_code == 422 and "2026" in response.json()["detail"]
    # Its years can't shrink away from the goals that contribute to it.
    open_one = _initiative(on, "OPEN")
    g = _goal(
        on, title="G", cost_center="CC1", contributions=[{"weight": 2, "initiative_id": open_one}]
    )
    body = {"code": "OPEN", "name": "Open", "first_year": 2027}
    response = on.put(f"{BASE}/initiatives/{open_one}", json=body)
    assert response.status_code == 422
    # Nor is it deleted; it can be closed.
    response = on.delete(f"{BASE}/initiatives/{open_one}")
    assert response.status_code == 422 and "goals contribute" in response.json()["detail"]
    closed = {"code": "OPEN", "name": "Open", "first_year": 2025, "closed": True}
    board = _ok(on.put(f"{BASE}/initiatives/{open_one}", json=closed))
    assert next(i["closed"] for i in board["initiatives"] if i["code"] == "OPEN") is True
    # A goal already contributing to the closed initiative stays editable.
    edit = {
        "title": "G",
        "status": "achieved",
        "contributions": [{"weight": 3, "initiative_id": open_one}],
        "expected": g["row_version"],
    }
    updated = _goal_of(_ok(on.put(f"{BASE}/{g['goal_id']}", json=edit)), g["goal_id"])
    assert updated["status"] == "achieved" and updated["contributions"][0]["weight"] == 3


def test_investments_serve_a_goal_whole(on: TestClient) -> None:
    items = _capex(on)
    entity = _goal(on, title="Grow DE", entity="DE")
    cc1 = _goal(on, title="Tools", cost_center="CC1")
    board = _ok(
        on.put(
            f"{BASE}/{cc1['goal_id']}/investments",
            json={"item_ids": [items["Lathe"], items["Drill"]]},
        )
    )
    g = _goal_of(board, cc1["goal_id"])
    assert (g["amount"], g["confirmed"], sorted(g["investments"])) == (
        "1300.00",
        "0.00",
        sorted([items["Lathe"], items["Drill"]]),
    )
    # A cost center's goal takes only its own investments; an entity goal its entity's.
    response = on.put(f"{BASE}/{cc1['goal_id']}/investments", json={"item_ids": [items["Van"]]})
    assert response.status_code == 422
    # Linked to another goal, an investment moves.
    board = _ok(
        on.put(
            f"{BASE}/{entity['goal_id']}/investments",
            json={"item_ids": [items["Van"], items["Drill"]]},
        )
    )
    assert _goal_of(board, cc1["goal_id"])["amount"] == "1000.00"
    assert _goal_of(board, entity["goal_id"])["amount"] == "800.00"
    # Declined investments don't count; confirmed ones count twice: in the sum and confirmed.
    _ok(
        on.post(
            f"/api/rounds/{R}/capex/status",
            json={"item_ids": [items["Drill"]], "status": "declined", "comment": "No"},
        )
    )
    _ok(
        on.post(
            f"/api/rounds/{R}/capex/status",
            json={"item_ids": [items["Van"]], "status": "confirmed"},
        )
    )
    g = _goal_of(_ok(on.get(BASE)), entity["goal_id"])
    assert (g["amount"], g["confirmed"]) == ("500.00", "500.00")
    # Anna links only what she plans, and sees only what she reads.
    login(on, OWNER)
    response = on.put(f"{BASE}/{cc1['goal_id']}/investments", json={"item_ids": [items["Van"]]})
    assert response.status_code == 403
    login(on, NOBODY)
    board = _ok(on.get(BASE))
    assert board["investments"] == [] and _goal_of(board, entity["goal_id"])["amount"] == "0.00"


def test_a_projects_lines_serve_its_goal(on: TestClient) -> None:
    _capex(on)
    capex = f"/api/rounds/{R}/capex"
    project = _ok(
        on.post(
            f"{capex}/changes",
            json={
                "create": [{"kind": "project", "name": "Hall", "cost_center": "CC1", "priority": 1}]
            },
        )
    )
    pid = project["created"][0]
    body = _ok(
        on.post(
            f"{capex}/changes",
            json={
                "create": [
                    {"project_id": pid, "name": "Roof", "amount": "700"},
                    {"project_id": pid, "name": "Walls", "amount": "900"},
                ]
            },
        )
    )
    line = body["created"][0]
    g = _goal(on, title="Space", cost_center="CC1")
    board = _ok(on.put(f"{BASE}/{g['goal_id']}/investments", json={"item_ids": [pid]}))
    assert _goal_of(board, g["goal_id"])["amount"] == "1600.00"
    assert line not in {i["item_id"] for i in board["investments"]}
    response = on.put(f"{BASE}/{g['goal_id']}/investments", json={"item_ids": [line]})
    assert response.status_code == 403  # not among the round's investments to link


def test_promoting_or_moving_an_investment_maintains_its_goal_link(on: TestClient) -> None:
    items = _capex(on)
    capex = f"/api/rounds/{R}/capex"
    g = _goal(on, title="Tools", cost_center="CC1")
    _ok(
        on.put(
            f"{BASE}/{g['goal_id']}/investments",
            json={"item_ids": [items["Lathe"], items["Drill"]]},
        )
    )
    # Promoting a linked single investment moves its goal link to the new project.
    promoted = _ok(on.post(f"{capex}/items/{items['Lathe']}/make-project"))
    project_id = promoted["created"][0]
    board = _ok(on.get(BASE))
    assert sorted(_goal_of(board, g["goal_id"])["investments"]) == sorted(
        [project_id, items["Drill"]]
    )
    # Moving another linked investment into the project drops its standalone link.
    _ok(on.post(f"{capex}/items/{items['Drill']}/move", json={"project_id": project_id}))
    board = _ok(on.get(BASE))
    assert _goal_of(board, g["goal_id"])["investments"] == [project_id]
    # Moving the project to another cost center drops a link that no longer fits.
    _ok(
        on.post(
            f"{capex}/changes",
            json={
                "change": [
                    {
                        "item_id": project_id,
                        "expected": next(
                            i["row_version"]
                            for i in _ok(on.get(capex))["items"]
                            if i["item_id"] == project_id
                        ),
                        "values": {"cost_center": "CC2"},
                    }
                ]
            },
        )
    )
    assert _goal_of(_ok(on.get(BASE)), g["goal_id"])["investments"] == []


def test_goal_changes_are_logged(migrated: Settings, on: TestClient) -> None:
    us = _initiative(on, "US")
    g = _goal(on, title="G", cost_center="CC1", contributions=[{"weight": 3, "initiative_id": us}])
    _ok(on.delete(f"{BASE}/{g['goal_id']}"))
    with bypassing(migrated).connect() as conn:
        logged = conn.execute(
            select(goal_log.c.target, goal_log.c.op, goal_log.c.actor).order_by(goal_log.c.id)
        ).all()
        left = conn.execute(select(func.count()).select_from(goal)).scalar_one()
    assert logged == [
        ("initiative", "INSERT", CONTROLLER),
        ("goal", "INSERT", CONTROLLER),
        ("goal_contribution", "INSERT", CONTROLLER),
        # The goal's contributions go with it.
        ("goal", "DELETE", CONTROLLER),
        ("goal_contribution", "DELETE", CONTROLLER),
    ]
    assert left == 0


def test_a_viewer_reads_and_writes_nothing(on: TestClient) -> None:
    _goal(on, title="Grow DE", entity="DE")
    login(on, VIEWER)
    board = _ok(on.get(BASE))
    assert [g["can_write"] for g in board["goals"]] == [False]
    assert [u["can_write"] for u in board["cost_centers"]] == [False, False]
    assert on.post(BASE, json={"title": "V", "cost_center": "CC1"}).status_code == 403


def test_a_goal_keeps_its_unit_and_year(migrated: Settings, on: TestClient) -> None:
    g = _goal(on, title="Grow DE", entity="DE")
    engine = create_app_engine(migrated)
    with engine.connect() as conn:
        ctrl = access.user_by_login(conn, CONTROLLER)
        cc2 = conn.execute(select(member.c.member_id).where(member.c.code == "CC2")).scalar()
        de = conn.execute(
            select(member.c.member_id).where(member.c.dim_id == ENTITY, member.c.code == "DE")
        ).scalar()
    with (
        pytest.raises(DBAPIError, match="keeps its fiscal year"),
        unit_of_work(engine, ctrl) as conn,
    ):
        conn.execute(
            goal.update()
            .where(goal.c.goal_id == g["goal_id"])
            .values(entity_id=None, cost_center_id=cc2)
        )
    with (
        pytest.raises(DBAPIError, match="belongs to an entity"),
        unit_of_work(engine, ctrl) as conn,
    ):
        conn.execute(
            insert(goal).values(fiscal_year=2026, entity_id=cc2, kind="strategic", title="X")
        )
    assert de is not None
    engine.dispose()


def test_an_entitys_approvers_set_its_goals(migrated: Settings, on: TestClient) -> None:
    # appr approves DEP, so every cost center of DE (CC1, CC2): DE's goals are theirs too.
    login(on, APPROVER)
    board = _ok(on.get(BASE))
    assert [(e["code"], e["can_write"]) for e in board["entities"]] == [("DE", True)]
    entity = _goal(on, title="Grow DE", entity="DE")
    assert entity["can_write"] is True
    body = {"title": "Grow DE faster", "expected": entity["row_version"]}
    _ok(on.put(f"{BASE}/{entity['goal_id']}", json=body))
    # Not a cost center's goals: approving isn't planning.
    assert on.post(BASE, json={"title": "Theirs", "cost_center": "CC1"}).status_code == 403
    login(on, OWNER)
    assert on.post(BASE, json={"title": "Mine", "entity": "DE"}).status_code == 403
    # A cost center of DE outside DEP: appr no longer approves all of DE.
    with bypassing(migrated).begin() as conn:
        conn.execute(
            insert(member).values(
                dim_id=2, code="CC3", name="Paint", is_group=False, entity_code="DE"
            )
        )
    login(on, APPROVER)
    assert [e["can_write"] for e in _ok(on.get(BASE))["entities"]] == [False]
    assert on.delete(f"{BASE}/{entity['goal_id']}").status_code == 403
    engine = create_app_engine(migrated)
    with engine.connect() as conn:
        appr = access.user_by_login(conn, APPROVER)
        de = conn.execute(
            select(member.c.member_id).where(member.c.dim_id == ENTITY, member.c.code == "DE")
        ).scalar()
    with (
        pytest.raises(DBAPIError, match="row-level security"),
        unit_of_work(engine, appr) as conn,
    ):
        conn.execute(
            insert(goal).values(fiscal_year=2026, entity_id=de, kind="strategic", title="X")
        )
    engine.dispose()


# --- Key results and check-ins -------------------------------------------------------------------


def test_progress_runs_from_start_to_target_held_between_0_and_1() -> None:
    d = Decimal
    assert rules.progress(d(0), d(2), d(1)) == d("0.5")
    assert rules.progress(d(40), d(120), d(98)) == d("0.725")
    assert rules.progress(d(10), d(2), d(4)) == d("0.75")  # a target below the start counts down
    assert rules.progress(d(0), d(2), d(5)) == 1 and rules.progress(d(0), d(2), d(-1)) == 0
    assert rules.progress(d(0), d(2), None) is None
    assert rules.mean([d("0.5"), None, d("0.25")]) == d("0.375")
    assert rules.mean([None]) is None and rules.mean([]) is None


def _krs(*krs: dict[str, Any]) -> list[dict[str, Any]]:
    return list(krs)


def test_key_results_measure_a_goal(on: TestClient) -> None:
    g = _goal(on, title="Routes", cost_center="CC1")
    assert (g["key_results"], g["progress"], g["check_ins"]) == ([], None, [])
    body = {
        "title": "Routes",
        "expected": g["row_version"],
        "key_results": _krs(
            {
                "name": "Routes running",
                "unit": "routes",
                "target": "2",
                "current": "1",
                "due_month": "2026-06-15",
            },
            {"name": "Orders a month", "start": "40", "target": "120", "current": "98"},
            {"name": "Crews trained", "target": "4"},
        ),
    }
    g = _goal_of(_ok(on.put(f"{BASE}/{g['goal_id']}", json=body)), g["goal_id"])
    routes, orders, crews = g["key_results"]
    assert (routes["progress"], routes["due_month"], routes["unit"]) == (
        "0.5",
        "2026-06-01",
        "routes",
    )
    assert (orders["start"], orders["current"], orders["progress"]) == ("40", "98", "0.725")
    assert (crews["current"], crews["progress"]) == (None, None)
    assert g["progress"] == "0.6125"  # the measured ones' mean
    # Changing only a key result bumps row_version so stale saves conflict.
    before = g["row_version"]
    body = {
        "title": "Routes",
        "expected": before,
        "key_results": [{**orders, "current": "120"}, {**routes, "name": "Routes live"}],
    }
    g = _goal_of(_ok(on.put(f"{BASE}/{g['goal_id']}", json=body)), g["goal_id"])
    assert g["row_version"] == before + 1
    assert on.put(f"{BASE}/{g['goal_id']}", json=body).status_code == 409
    assert [(k["key_result_id"], k["name"], k["progress"]) for k in g["key_results"]] == [
        (orders["key_result_id"], "Orders a month", "1"),
        (routes["key_result_id"], "Routes live", "0.5"),
    ]
    # Left out of a save, they stay.
    g = _goal_of(_ok(on.put(f"{BASE}/{g['goal_id']}", json={"title": "Routes"})), g["goal_id"])
    assert len(g["key_results"]) == 2
    for bad in (
        {"name": "Flat", "start": "1", "target": "1"},
        {"name": "X", "target": "abc"},
        {"name": "Tiny", "target": "0.00001"},
        {"name": " ", "target": "1"},
    ):
        body = {"title": "Routes", "key_results": [bad]}
        assert on.put(f"{BASE}/{g['goal_id']}", json=body).status_code == 422, bad


def test_a_check_in_keeps_the_goal_as_it_stood(on: TestClient) -> None:
    g = _goal(
        on,
        title="Routes",
        cost_center="CC2",
        owner=APPROVER,
        key_results=_krs({"name": "Routes running", "target": "2", "current": "0"}),
    )
    login(on, APPROVER)  # the owner checks in
    kr = g["key_results"][0]
    body = {
        "title": "Routes",
        "owner": APPROVER,
        "status": "at_risk",
        "key_results": [{**kr, "current": "1"}],
        "check_in": {"comment": "Hiring late"},
    }
    g = _goal_of(_ok(on.put(f"{BASE}/{g['goal_id']}", json=body)), g["goal_id"])
    body |= {
        "status": "on_track",
        "key_results": [{**kr, "current": "2"}],
        "check_in": {"comment": "Second van delivered"},
    }
    g = _goal_of(_ok(on.put(f"{BASE}/{g['goal_id']}", json=body)), g["goal_id"])
    newest, first = g["check_ins"]
    assert (newest["status"], newest["progress"], newest["comment"], newest["actor"]) == (
        "on_track",
        "1",
        "Second van delivered",
        APPROVER,
    )
    assert (first["status"], first["progress"]) == ("at_risk", "0.5")
    assert first["key_results"] == [
        {
            "name": "Routes running",
            "unit": None,
            "value": "1.0000",
            "target": "2.0000",
            "progress": "0.5000",
        }
    ]
    # Readers see the history; they don't check in.
    login(on, NOBODY)
    assert len(_goal_of(_ok(on.get(BASE)), g["goal_id"])["check_ins"]) == 2
    body = {"title": "Routes", "check_in": {"comment": "Mine"}}
    assert on.put(f"{BASE}/{g['goal_id']}", json=body).status_code == 403
    # Deleted with their goal.
    login(on, CONTROLLER)
    board = _ok(on.delete(f"{BASE}/{g['goal_id']}"))
    assert board["goals"] == []


def test_the_database_refuses_key_results_of_others(migrated: Settings, on: TestClient) -> None:
    g = _goal(on, title="Routes", cost_center="CC2")
    engine = create_app_engine(migrated)
    with engine.connect() as conn:
        anna = access.user_by_login(conn, OWNER)
    with (
        pytest.raises(DBAPIError, match="row-level security"),
        unit_of_work(engine, anna) as conn,
    ):
        conn.execute(
            insert(goal_key_result).values(
                goal_id=g["goal_id"], position=0, name="X", target_value=1
            )
        )
    with (
        pytest.raises(DBAPIError, match="row-level security"),
        unit_of_work(engine, anna) as conn,
    ):
        conn.execute(insert(goal_check_in).values(goal_id=g["goal_id"], comment="X"))
    engine.dispose()


def test_an_estimated_key_result_takes_its_progress_as_typed(on: TestClient) -> None:
    krs = [
        {"name": "Orders a month", "start": "40", "target": "120", "current": "98"},
        {
            "kind": "estimated",
            "name": "Partner contracts",
            "estimate": "60",
            "due_month": "2026-06-01",
        },
    ]
    g = _goal(on, title="Routes", cost_center="CC1", key_results=krs)
    orders, partners = g["key_results"]
    assert (partners["kind"], partners["estimate"], partners["progress"]) == (
        "estimated",
        "60",
        "0.6",
    )
    assert (partners["target"], partners["unit"], orders["kind"]) == (None, None, "measured")
    assert g["progress"] == "0.6625"  # the mean of 72.5 % and 60 %
    body = {
        "title": "Routes",
        "key_results": [{**partners, "estimate": "75"}],
        "check_in": {"comment": "Two more signed"},
    }
    g = _goal_of(_ok(on.put(f"{BASE}/{g['goal_id']}", json=body)), g["goal_id"])
    assert g["check_ins"][0]["key_results"] == [
        {
            "name": "Partner contracts",
            "unit": "%",
            "value": "75.0000",
            "target": None,
            "progress": "0.7500",
        }
    ]
    # Not yet estimated: blank; over 100 % or not a number: refused.
    body = {"title": "Routes", "key_results": [{**partners, "estimate": None}]}
    assert (
        _goal_of(_ok(on.put(f"{BASE}/{g['goal_id']}", json=body)), g["goal_id"])["progress"] is None
    )
    for bad in ("120", "-5", "abc", "12.345"):
        body = {"title": "Routes", "key_results": [{**partners, "estimate": bad}]}
        assert on.put(f"{BASE}/{g['goal_id']}", json=body).status_code == 422, bad


def test_the_investments_list_marks_what_serves_a_goal(migrated: Settings, on: TestClient) -> None:
    items = _capex(on)
    us = _initiative(on, "US")
    srv = _initiative(on, "SRV")
    entity = _goal(
        on, title="Grow DE", entity="DE", contributions=[{"weight": 3, "initiative_id": us}]
    )
    tools = _goal(
        on,
        title="Tools",
        cost_center="CC1",
        contributions=[
            {"weight": 2, "parent_goal_id": entity["goal_id"]},
            {"weight": 1, "initiative_id": srv},
        ],
    )
    _ok(on.put(f"{BASE}/{tools['goal_id']}/investments", json={"item_ids": [items["Lathe"]]}))
    listed = {i["name"]: i for i in _ok(on.get(f"/api/rounds/{R}/capex"))["items"]}
    assert listed["Lathe"]["goal"] == {
        "title": "Tools",
        "level": "cost_center",
        "initiatives": ["SRV", "US"],
    }
    assert listed["Drill"]["goal"] is None
    # Off, the list shows none.
    _switch(migrated, False)
    assert _ok(on.get(f"/api/rounds/{R}/capex"))["items"][0]["goal"] is None


def test_the_board_exports_as_markdown(migrated: Settings, on: TestClient) -> None:
    items = _capex(on)
    us = _initiative(on, "US", owner=OWNER, last_year=2027)
    entity = _goal(
        on, title="Grow DE", entity="DE", contributions=[{"weight": 3, "initiative_id": us}]
    )
    tools = _goal(
        on,
        title="Tools | parts",
        cost_center="CC1",
        status="at_risk",
        contributions=[{"weight": 2, "parent_goal_id": entity["goal_id"]}],
        key_results=[
            {"name": "Tools in use", "unit": "tools", "target": "4", "current": "3"},
            {
                "kind": "estimated",
                "name": "Supplier chosen",
                "estimate": "50",
                "due_month": "2026-06-01",
            },
        ],
    )
    _goal(on, title="Switches", cost_center="CC2", kind="operative")
    _ok(on.put(f"{BASE}/{tools['goal_id']}/investments", json={"item_ids": [items["Lathe"]]}))
    response = on.get(f"{BASE}/export.md")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert 'filename="goals-2026-B2026.md"' in response.headers["content-disposition"]
    text = response.text
    for line in (
        "# Goals 2026",
        "| **US** Initiative US | Anna | 2025\u20132027 | 2 | 1,000 |",
        "## Nordwerk DE (DE)",
        "### Grow DE",
        "Entity goal · No status · 1,000 (own 0)",
        "Contributes to US (high).",
        "#### Tools \\| parts",
        "CC1 Machining · At risk · 63 % · 1,000",
        "Contributes to Grow DE (medium).",
        "| Tools in use | 0 tools | 4 tools | 3 tools | \u2013 | 75 % |",
        "| Supplier chosen | | | | Jun 2026 | 50 % |",
        "### Other goals",
        "CC2 Assembly · No status",
        "Operative.",
    ):
        assert line in text.splitlines(), line
    _switch(migrated, False)
    assert on.get(f"{BASE}/export.md").status_code == 422


def test_the_board_exports_as_slides(on: TestClient) -> None:
    us = _initiative(on, "US")
    _goal(on, title="Grow DE", entity="DE", contributions=[{"weight": 3, "initiative_id": us}])
    response = on.get(f"{BASE}/export.pptx")
    assert response.status_code == 200
    deck = Presentation(io.BytesIO(response.content))
    texts = [
        [sh.text_frame.text for sh in s.shapes if sh.has_text_frame and sh.text_frame.text]
        for s in deck.slides
    ]
    assert len(texts) == 3  # title, initiatives, DE
    assert "Goals 2026" in texts[0] and "Initiative US" in texts[1] and "Grow DE" in texts[2]
    # Plus Jakarta Sans embedded whole, as PowerPoint keeps it: Embedded OpenType.
    with zipfile.ZipFile(io.BytesIO(response.content)) as z:
        fonts = [z.read(n) for n in z.namelist() if n.startswith("ppt/fonts/")]
    assert len(fonts) == 2 and all(f[34:36] == b"\x4c\x50" and len(f) > 100_000 for f in fonts)


def test_exports_keep_goals_without_an_entity_or_with_a_moved_parent() -> None:
    now = datetime(2026, 6, 1, tzinfo=UTC)
    ref = RoundRef(1, "B2026", "Budget 2026", "budget", 2026, "open", "month", None, None)
    entity_de = goals.Goal(
        1, "entity", "DE", None, "strategic", "Grow DE", None, None, None, 1, True, True, None, now
    )
    moved = goals.Goal(
        2,
        "cost_center",
        "US",
        "US10",
        "strategic",
        "Moved team goal",
        None,
        None,
        None,
        1,
        True,
        True,
        None,
        now,
        contributions=[goals.Contribution(2, parent_goal_id=1)],
    )
    orphan = goals.Goal(
        3,
        "cost_center",
        "-",
        "CC0",
        "operative",
        "Unassigned cost center goal",
        None,
        None,
        None,
        1,
        True,
        True,
        None,
        now,
    )
    board = goals.Board(
        True,
        ref,
        True,
        [],
        [goals.Unit("DE", "Nordwerk DE", None, True), goals.Unit("US", "Nordwerk US", None, True)],
        [
            goals.Unit("US10", "Sales US", "US", True),
            goals.Unit("CC0", "Shared", "-", True),
        ],
        [entity_de, moved, orphan],
        [],
        [],
    )
    fmt = number_format.NumberFormat("comma_dot", False, "full", False)
    md = goals_export.markdown(board, fmt, date(2026, 6, 1))
    assert "#### Moved team goal" in md
    assert "## Without entity" in md
    assert "#### Unassigned cost center goal" in md
    deck = Presentation(io.BytesIO(goal_slides.slides(board, fmt, date(2026, 6, 1))))
    texts = [
        "\n".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame) for s in deck.slides
    ]
    joined = "\n".join(texts)
    assert "Moved team goal" in joined
    assert "Without entity" in joined
    assert "Unassigned cost center goal" in joined


def test_disabled_owner_stays_visible_and_cannot_write_goals(
    migrated: Settings, on: TestClient
) -> None:
    g = _goal(on, title="Retained", cost_center="CC2", owner=APPROVER)
    engine = create_app_engine(migrated)
    with engine.connect() as conn:
        appr = access.user_by_login(conn, APPROVER)
    with bypassing(migrated).begin() as conn:
        conn.execute(
            app_user.update().where(app_user.c.user_id == appr.user_id).values(disabled=True)
        )
    # Disabled owner stays visible on the board and is preserved on edits, but not in picker list.
    board = _ok(on.get(BASE))
    assert APPROVER not in {p["login"] for p in board["people"]}
    assert _goal_of(board, g["goal_id"])["owner"]["login"] == APPROVER
    edited = _goal_of(
        _ok(
            on.put(
                f"{BASE}/{g['goal_id']}",
                json={
                    "title": "Retained",
                    "owner": APPROVER,
                    "status": "on_track",
                    "expected": g["row_version"],
                },
            )
        ),
        g["goal_id"],
    )
    assert edited["owner"]["login"] == APPROVER
    # At the DB layer, a disabled user sees no goals and cannot update goals they owned.
    with unit_of_work(engine, appr) as conn:
        assert conn.execute(select(goal)).all() == []
        res = conn.execute(
            goal.update().where(goal.c.goal_id == g["goal_id"]).values(title="Stolen")
        )
        assert res.rowcount == 0
    engine.dispose()
