"""The API without row-level security (ADR 0009): it answers every user the same.

Row-level security is the database's layer of scoping; the API checks scopes too, never only
through it (T-11). An installation can lose that layer by accident: the app connecting as a
superuser or a role with BYPASSRLS, or a table whose security a DBA switched off. These tests
read every endpoint as each kind of user, switch row-level security off in the test's schema,
and read them again: what a user sees must not change. A new GET endpoint fails
``test_every_read_is_covered`` until it is listed here.

The slice: CC1 (owner Anna, a deputy) and CC2 (no owner) under DEP (an approver). Positions from
HR on both; personnel costs with a minimum group of three, so CC1's freelancer on 7000 and CC2's
assembler on 6000 are small groups (ADR 0022). Plan values, notes, item lists and investments on
both cost centers.
"""

import io
import json
from collections.abc import Iterator
from dataclasses import dataclass, replace
from typing import Any

import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pptx import Presentation
from pydantic import SecretStr
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.exc import OperationalError

from planlayer import access, goals, rounds
from planlayer.api import securitycheck
from planlayer.api.app import create_app
from planlayer.config import Settings
from planlayer.store.db import create_app_engine

from .conftest import (
    APPROVER,
    BLANK,
    CONTROLLER,
    NOBODY,
    OWNER,
    TEST_DATABASE_URL,
    VIEWER,
    login,
)

R = "B2026"
V = f"/api/versions/{R}"
HR = "hr@x.example"
DEPUTY = "dep@x.example"
USERS = (CONTROLLER, OWNER, DEPUTY, APPROVER, VIEWER, NOBODY, HR)
CCS = ("CC1", "CC2")

# GET endpoints these tests don't read, and why.
SKIPPED = {
    "/api/health": "no user data",
    "/api/auth/oidc/login": "redirects to an identity provider",
    "/api/auth/oidc/callback": "an identity provider's answer",
    "/api/settings/login/test-oidc/{state}": "the result of an admin's login test, by its state",
}

Request = tuple[str, str, dict[str, str]]  # the path as the API declares it, as called, query


def _requests(lists: list[int], batches: list[str]) -> list[Request]:
    """Every read, with each cost center, list and change batch the slice has."""
    out: list[Request] = []

    def add(path: str, called: str | None = None, **query: str) -> None:
        out.append((path, called or path, query))

    for path in (
        "/api/me",
        "/api/auth/options",
        "/api/auth/demo-users",
        "/api/settings/login",
        "/api/users",
        "/api/login-events",
        "/api/responsibilities",
        "/api/datasets",
        "/api/source/status",
        "/api/source/tables",
        "/api/sync/years",
        "/api/versions",
        "/api/transfers",
        "/api/home",
        "/api/capex-types",
        "/api/settings/signs",
        "/api/settings/schedules",
        "/api/settings/connections",
        "/api/settings/pay-key",
        "/api/settings/release",
        "/api/actuals/latest",
        "/api/profiles",
        "/api/checks",
    ):
        add(path)
    for dataset in ("cost_centers", "staff_types"):
        add("/api/members/{dataset}", f"/api/members/{dataset}")
    for suffix in (
        "cost-centers",
        "overview",
        "capacity",
        "personnel",
        "personnel/access",
        "personnel/rules",
        "personnel/salaries",
        "forwarding",
    ):
        add(f"/api/versions/{{version_code}}/{suffix}", f"{V}/{suffix}")
    for fmt in ("csv", "xlsx", "parquet"):
        add(
            "/api/versions/{version_code}/personnel/salaries/template.{fmt}",
            f"{V}/personnel/salaries/template.{fmt}",
        )
    for cc in CCS:
        for suffix in (
            "cost-centers/{cc_code}/grid",
            "cost-centers/{cc_code}/accounts",
            "capacity/{cc_code}",
            "capacity/{cc_code}/workforce",
            "workforce/{cc_code}",
            "workforce/{cc_code}/transfer-targets",
            "personnel/{cc_code}",
        ):
            add(f"/api/versions/{{version_code}}/{suffix}", f"{V}/{suffix.format(cc_code=cc)}")
        line = {"version": R, "module": "cost_center", "cost_center": cc}
        add("/api/notes/line", **line, account="6010")
        add("/api/notes/line", **line, account="7000")
        add("/api/notes/people", cost_center=cc, module="cost_center")
        add("/api/item-lists/line", cost_center=cc, account="6010")
        add("/api/versions/{code}/changes", f"{V}/changes", cost_center=cc)
    add("/api/versions/{code}/changes", f"{V}/changes")
    add("/api/versions/{code}/status-changes", f"{V}/status-changes")
    for batch in batches:
        add("/api/versions/{code}/changes/{batch_id}", f"{V}/changes/{batch}")
    review = "/api/versions/{version_code}/review"
    for node in ({}, {"node": "DEP"}):
        add(f"{review}/overview", f"{V}/review/overview", **node)
        add(f"{review}/deviations", f"{V}/review/deviations", **node)
        add(f"{review}/deviations", f"{V}/review/deviations", **node, by="group")
        add(f"{review}/deviations.xlsx", f"{V}/review/deviations.xlsx", **node)
        for code in ("6000", "7000", "6010"):
            add(f"{review}/breakdown", f"{V}/review/breakdown", what="account", code=code, **node)
        add(f"{review}/breakdown", f"{V}/review/breakdown", what="group", code="A", **node)
        add(f"{review}/breakdown", f"{V}/review/breakdown", what="total", code="", **node)
    add(
        "/api/versions/{version_code}/forwarding/account",
        f"{V}/forwarding/account",
        code="6010",
    )
    add("/api/versions/{version_code}/sales/entities", f"{V}/sales/entities")
    add(
        "/api/versions/{version_code}/sales/entities/{entity_code}/addable",
        f"{V}/sales/entities/DE/addable",
    )
    add("/api/responsibilities/sales")
    add("/api/versions/{version_code}/sales/status", f"{V}/sales/status")
    for by in ("customer", "business_line"):
        add("/api/versions/{version_code}/sales/overview", f"{V}/sales/overview", by=by)
    add("/api/versions/{version_code}/sales/overview", f"{V}/sales/overview", entity="DE")
    for figure in ("sales", "order_intake"):
        add(
            "/api/versions/{version_code}/sales/entities/{entity_code}/grid",
            f"{V}/sales/entities/DE/grid",
            figure=figure,
        )
    capex = "/api/rounds/{code}/capex"
    for suffix in ("", "/export.xlsx", "/overview"):
        add(f"{capex}{suffix}", f"/api/rounds/{R}/capex{suffix}")
    add("/api/rounds/{code}/goals", f"/api/rounds/{R}/goals")
    add("/api/rounds/{code}/goals", "/api/rounds/B2027/goals")
    add("/api/rounds/{code}/goals/export.md", f"/api/rounds/{R}/goals/export.md")
    add("/api/rounds/{code}/goals/export.pptx", f"/api/rounds/{R}/goals/export.pptx")
    add("/api/rounds/{code}/capex/taken-over", f"/api/rounds/{R}/capex/taken-over")
    add("/api/rounds/{code}/capex/taken-over", "/api/rounds/B2027/capex/taken-over")
    for suffix in ("setup", "scope", "publish/runs"):
        add(f"/api/rounds/{{code}}/{suffix}", f"/api/rounds/{R}/{suffix}")
    for scope in ("approved", "all"):
        add("/api/rounds/{code}/publish/preview", f"/api/rounds/{R}/publish/preview", scope=scope)
        for table in ("amounts", "hours", "investments", "cash_out"):
            for fmt in ("csv", "parquet"):
                add(
                    "/api/rounds/{code}/export.{fmt}",
                    f"/api/rounds/{R}/export.{fmt}",
                    scope=scope,
                    table=table,
                )
    add("/api/profile-presets/{preset}", "/api/profile-presets/working_days", fiscal_year="2026")
    add("/api/notes/mine")
    add("/api/item-lists")
    add("/api/item-lists", round=R)
    for scope in ("mine", "visible"):
        add("/api/item-lists/export.xlsx", scope=scope)
    for list_id in lists:
        add("/api/item-lists/{list_id}", f"/api/item-lists/{list_id}")
        add("/api/item-lists/{list_id}/owners", f"/api/item-lists/{list_id}/owners")
    return out


def _body(content: bytes, media: str) -> Any:
    """An answer comparable across calls: files as their cells or rows, not their bytes."""
    if "json" in media:
        return json.loads(content) if content else None
    if "spreadsheetml" in media:
        book = load_workbook(io.BytesIO(content), read_only=True)
        return {ws.title: [list(row) for row in ws.iter_rows(values_only=True)] for ws in book}
    if "presentationml" in media:
        deck = Presentation(io.BytesIO(content))
        return [[sh.text_frame.text for sh in s.shapes if sh.has_text_frame] for s in deck.slides]
    if "parquet" in media or content[:4] == b"PAR1":
        return pq.read_table(io.BytesIO(content)).to_pylist()
    return content.decode()


def _read_all(client: TestClient, requests: list[Request]) -> dict[tuple[str, str, str], Any]:
    seen: dict[tuple[str, str, str], Any] = {}
    for user in USERS:
        login(client, user)
        for _, called, query in requests:
            r = client.get(called, params=query)
            key = (user, called, json.dumps(query, sort_keys=True))
            seen[key] = (r.status_code, _body(r.content, r.headers.get("content-type", "")))
    return seen


def _rls(settings: Settings, on: bool) -> None:
    """Row-level security on or off for every table of the test's app schema, as a DBA's
    ``ALTER TABLE`` would; a superuser connection, since the app role mustn't do it."""
    assert TEST_DATABASE_URL
    admin = create_engine(TEST_DATABASE_URL)
    with admin.begin() as conn:
        tables = conn.execute(
            text(
                "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = :s AND c.relkind = 'r' AND c.relrowsecurity = :was"
            ),
            {"s": settings.app_schema, "was": not on},
        ).scalars()
        for t in tables:
            switch = "ENABLE" if on else "DISABLE"
            conn.execute(
                text(f'ALTER TABLE "{settings.app_schema}"."{t}" {switch} ROW LEVEL SECURITY')
            )
    admin.dispose()


def _ok(response: Any) -> Any:
    assert response.status_code == 200, response.text
    return response.json()


def _world(client: TestClient) -> tuple[list[int], list[str]]:
    """The slice filled: what each scope could leak. Returns the item lists and change batches."""
    setup = _ok(client.get(f"/api/rounds/{R}/setup"))["setup"]
    setup |= {
        "workforce_mode": "positions",
        "personnel_costs": True,
        "capex": {"project_threshold": None, "cash_out": True},
        "sales": {
            "entities": ["DE"],
            "outer": "customer",
            "inner": "business_line",
            "figures": ["sales", "order_intake"],
        },
    }
    _ok(client.put(f"/api/rounds/{R}/setup", json=setup))
    blank = [None] * 12
    _ok(
        client.post(
            f"{V}/sales/entities/DE/edits",
            json={
                "figure": "sales",
                "edits": [
                    {"outer_code": "K1", "inner_code": "NEWP", "value": "1200", "expected": blank}
                ],
            },
        )
    )
    _ok(client.put("/api/capex-types", json=[{"code": "IT", "name": "IT", "useful_life": 3}]))
    _ok(client.post(f"{V}/workforce/hr"))
    login(client, HR)
    pay = f"{V}/personnel"
    rules = {
        "min_group": 3,
        "review_required": True,
        "bonus_account": None,
        "staff_types": [
            {"code": "EMP", "account": "6000", "typed": False},
            {"code": "FRL", "account": "7000", "typed": True},
        ],
        "rules": [],
    }
    _ok(client.put(f"{pay}/rules", json=rules))
    _ok(client.put(f"{pay}/access/release", json={"released": True}))
    for cc in CCS:
        _ok(client.put(f"{pay}/{cc}/handover", json={"handed_over": True}))
    lists: list[int] = []
    for user, ccs in ((CONTROLLER, CCS), (OWNER, ("CC1",))):
        login(client, user)
        for cc in ccs:
            month = 1 if user == OWNER else 0
            edit = {"account_code": "6010", "month": month, "value": "10", "expected": BLANK}
            _ok(client.post(f"{V}/cost-centers/{cc}/edits", json={"edits": [edit]}))
            line = {"module": "cost_center", "cost_center": cc, "account": "6010"}
            body = {"version": R, "line": line, "body": f"{user} on {cc}"}
            _ok(client.post("/api/notes/threads", json=body))
            visibility = "private" if user == OWNER else "cost_center"
            item = {"kind": "item", "name": "Licence", "quantity": "2", "unit_price": "50"}
            body = {"cost_center": cc, "account": "6010", "visibility": visibility, "items": [item]}
            if user == CONTROLLER and cc == "CC1":
                body["account"] = "7000"
            lists.append(int(_ok(client.post("/api/item-lists", json=body))["list_id"]))
            new = {"name": f"Laptop {cc}", "cost_center": cc, "type": "IT", "amount": "1500"}
            _ok(client.post(f"/api/rounds/{R}/capex/changes", json={"create": [new]}))
    # A thread whose author no longer reads its cost center: not among their notes.
    login(client, DEPUTY)
    line = {"module": "cost_center", "cost_center": "CC1", "account": "6010"}
    _ok(client.post("/api/notes/threads", json={"version": R, "line": line, "body": "deputy"}))
    login(client, CONTROLLER)
    _ok(client.delete(f"/api/responsibilities/CC1/deputies/{DEPUTY}"))
    # Goals (ADR 0042): an initiative, an entity goal served by CC2's investment, CC1's and CC2's
    # goals.
    board_url = f"/api/rounds/{R}/goals"
    _ok(
        client.post(
            f"{board_url}/initiatives", json={"code": "US", "name": "US", "first_year": 2025}
        )
    )
    board = _ok(client.post(board_url, json={"title": "Grow DE", "entity": "DE"}))
    entity_goal = board["goals"][0]["goal_id"]
    body = {"title": "CC1 tools", "cost_center": "CC1",
            "contributions": [{"weight": 2, "parent_goal_id": entity_goal}]}  # fmt: skip
    board = _ok(client.post(board_url, json=body))
    board = _ok(client.post(board_url, json={"title": "CC2 paint", "cost_center": "CC2"}))
    cc_goal = next(g["goal_id"] for g in board["goals"] if g["cost_center_code"] == "CC1")
    item = {i["cost_center_code"]: i["item_id"] for i in board["investments"]}
    _ok(client.put(f"{board_url}/{entity_goal}/investments", json={"item_ids": [item["CC2"]]}))
    _ok(client.put(f"{board_url}/{cc_goal}/investments", json={"item_ids": [item["CC1"]]}))
    kr = {"name": "Tools in use", "target": "4", "current": "1"}
    body = {"title": "CC1 tools", "key_results": [kr], "check_in": {"comment": "First tool"}}
    _ok(client.put(f"{board_url}/{cc_goal}", json=body))
    batches = [b["batch_id"] for b in _ok(client.get(f"{V}/changes"))["batches"]]
    return lists, batches


@dataclass
class World:
    client: TestClient
    requests: list[Request]
    lists: list[int]  # the controller's on CC1 (7000) and CC2, Anna's private one on CC1


@pytest.fixture
def world(migrated: Settings, client: TestClient) -> Iterator[World]:
    engine: Engine = create_app_engine(migrated)
    admin = replace(access.system_user(engine), is_admin=True)
    access.create_user(engine, admin, HR, "HR", is_hr=True)
    access.create_user(engine, admin, DEPUTY, "Deputy")
    access.add_deputy(engine, access.system_user(engine), "CC1", DEPUTY)
    goals.switch(engine, admin, True)
    engine.dispose()
    lists, batches = _world(client)
    # Next-year round copied from B2026 so carry-over reads and writes have real items to check.
    engine = create_app_engine(migrated)
    with engine.connect() as conn:
        ctrl = access.user_by_login(conn, CONTROLLER)
    rounds.create_round(engine, ctrl, "B2027", "Budget 2027", "budget", 2027, copy_from=R)
    rounds.set_round_status(engine, ctrl, "B2027", "open")
    engine.dispose()
    yield World(client, _requests(lists, batches), lists)
    _rls(migrated, on=True)


def test_reads_are_the_same_without_rls(migrated: Settings, world: World) -> None:
    with_rls = _read_all(world.client, world.requests)
    _rls(migrated, on=False)
    without = _read_all(world.client, world.requests)
    differ = [
        f"{user} GET {called} {query}: {with_rls[k][0]} -> {without[k][0]}"
        for k in with_rls
        for user, called, query in [k]
        if with_rls[k] != without[k]
    ]
    assert not differ, "answers that change without row-level security:\n" + "\n".join(differ)


Write = tuple[str, str, str, dict[str, Any] | None]  # user, method, path, body


def _writes(client: TestClient, lists: list[int]) -> list[Write]:
    """Writes each user may not make: on a cost center they don't plan, pay they don't read,
    another user's list or note. A list is saved with its visibility as it is, which only row
    rules refuse (the database's guard refuses a changed visibility by itself)."""
    login(client, CONTROLLER)
    capex = f"/api/rounds/{R}/capex"
    item = {i["cost_center_code"]: i["item_id"] for i in _ok(client.get(capex))["items"]}
    goal_board = _ok(client.get(f"/api/rounds/{R}/goals"))
    ini_id = goal_board["initiatives"][0]["initiative_id"]
    cc1_goal = next(g["goal_id"] for g in goal_board["goals"] if g["cost_center_code"] == "CC1")
    cc2_goal = next(g["goal_id"] for g in goal_board["goals"] if g["cost_center_code"] == "CC2")
    ent_goal = next(g["goal_id"] for g in goal_board["goals"] if g["level"] == "entity")
    thread: dict[str, int] = {}
    note: dict[str, int] = {}
    for cc in CCS:
        line = {"version": R, "module": "cost_center", "cost_center": cc, "account": "6010"}
        found = _ok(client.get("/api/notes/line", params=line))["threads"]
        mine = next(t for t in found if t["notes"][0]["mine"])
        thread[cc], note[cc] = mine["thread_id"], mine["notes"][0]["note_id"]
    login(client, HR)
    pay = {cc: _ok(client.get(f"{V}/personnel/{cc}"))["positions"][0]["position_id"] for cc in CCS}
    rent_list, cc2_list, private_list = lists

    def edit(cc: str) -> tuple[str, str, dict[str, Any]]:
        cell = {"account_code": "6010", "month": 5, "value": "1", "expected": BLANK}
        return ("POST", f"{V}/cost-centers/{cc}/edits", {"edits": [cell]})

    def save(visibility: str) -> dict[str, Any]:
        chair = {"kind": "item", "name": "Chair", "quantity": "1", "unit_price": "10"}
        return {"visibility": visibility, "items": [chair]}

    line1 = {"module": "cost_center", "cost_center": "CC1", "account": "6010"}
    line2 = {**line1, "cost_center": "CC2"}
    desk = {"name": "Desk", "cost_center": "CC1", "type": "IT", "amount": "1"}
    hours = {"work_center_code": "WC9", "activity_type_code": "MH", "month": 0, "value": "1",
             "expected": None}  # fmt: skip
    sales_e = f"{V}/sales/entities/DE"
    sales_edit = {"figure": "sales", "edits": [{"outer_code": "K1", "inner_code": "NEWP",
                  "month": 0, "value": "1", "expected": [None] * 12}]}  # fmt: skip
    sales_line_body = {"figure": "sales", "outer_code": "K2", "inner_code": "SPA"}
    sales_writes = [
        ("POST", f"{sales_e}/edits", sales_edit),
        ("POST", f"{sales_e}/undo", {"figure": "sales", "batch_id": "nonexistent"}),
        ("POST", f"{sales_e}/lines", sales_line_body),
        ("POST", f"{sales_e}/lines/remove", sales_line_body),
        ("POST", f"{sales_e}/prospects", {"figure": "sales", "name": "X", "other_code": "SPA"}),
        ("POST", f"{V}/sales/workflow", {"action": "submit", "entities": ["DE"]}),
        ("POST", "/api/responsibilities/sales/DE/planners", {"login": NOBODY}),
        ("DELETE", f"/api/responsibilities/sales/DE/planners/{NOBODY}", None),
    ]
    goals_url = f"/api/rounds/{R}/goals"
    ini_body = {"code": "X", "name": "X", "first_year": 2026}
    goal_common = [
        ("POST", f"{goals_url}/initiatives", ini_body),
        ("PUT", f"{goals_url}/initiatives/{ini_id}", ini_body),
        ("DELETE", f"{goals_url}/initiatives/{ini_id}", None),
        ("PUT", "/api/settings/goals", {"on": False}),
    ]
    by_user: dict[str, list[tuple[str, str, dict[str, Any] | None]]] = {
        OWNER: [
            edit("CC2"),
            *sales_writes,
            *goal_common,
            ("POST", goals_url, {"title": "Theirs", "cost_center": "CC2"}),
            ("POST", goals_url, {"title": "Group", "entity": "DE"}),
            ("PUT", f"{goals_url}/{cc2_goal}", {"title": "Edited"}),
            ("DELETE", f"{goals_url}/{cc2_goal}", None),
            ("PUT", f"{goals_url}/{ent_goal}/investments", {"item_ids": [item["CC2"]]}),
            ("POST", f"/api/rounds/B2027/goals/{cc2_goal}/take-over", {"keep": False}),
            ("POST", f"/api/rounds/B2027/capex/taken-over/{item['CC2']}", {"decision": "realized"}),
            ("POST", f"{V}/capacity/CC2/edits", {"edits": [hours]}),
            ("DELETE", f"{V}/workforce/CC2/positions/{pay['CC2']}", None),
            ("PUT", f"{V}/personnel/CC2/positions/{pay['CC2']}", {"salary": "1"}),
            ("POST", f"{capex}/changes", {"create": [{**desk, "cost_center": "CC2"}]}),
            ("POST", f"{capex}/changes",
             {"update": [{"item_id": item["CC2"], "values": {"amount": "1"}}]}),
            ("POST", f"{capex}/delete", {"item_ids": [item["CC2"]]}),
            ("PUT", f"{capex}/items/{item['CC2']}/cash-out",
             {"periods": [{"period": "2026-01-01", "amount": "1"}]}),
            ("PUT", f"/api/item-lists/{cc2_list}", save("cost_center")),
            ("DELETE", f"/api/item-lists/{cc2_list}", None),
            ("POST", f"/api/item-lists/{private_list}/move",
             {"cost_center": "CC2", "account": "7000"}),
            ("POST", "/api/notes/threads", {"version": R, "line": line2, "body": "x"}),
            ("POST", f"/api/notes/threads/{thread['CC2']}/replies", {"version": R, "body": "x"}),
            ("POST", f"/api/notes/threads/{thread['CC2']}/resolved",
             {"version": R, "resolved": True}),
            ("PUT", f"/api/notes/{note['CC1']}", {"version": R, "body": "x"}),
            ("DELETE", f"/api/notes/{note['CC1']}", None),
        ],
        DEPUTY: [
            ("PUT", f"{V}/personnel/CC1/positions/{pay['CC1']}", {"salary": "1"}),
            ("PUT", f"/api/item-lists/{private_list}", save("private")),
            ("DELETE", f"/api/item-lists/{private_list}", None),
        ],
        NOBODY: [
            edit("CC1"),
            *sales_writes,
            *goal_common,
            ("POST", goals_url, {"title": "No", "cost_center": "CC1"}),
            ("PUT", f"{goals_url}/{cc1_goal}", {"title": "No"}),
            ("DELETE", f"{goals_url}/{cc1_goal}", None),
            ("PUT", f"{goals_url}/{cc1_goal}/investments", {"item_ids": [item["CC1"]]}),
            ("POST", f"/api/rounds/B2027/goals/{cc1_goal}/take-over", {"keep": False}),
            ("POST", f"/api/rounds/B2027/capex/taken-over/{item['CC1']}", {"decision": "realized"}),
            ("POST", f"{capex}/changes", {"create": [desk]}),
            ("POST", "/api/item-lists",
             {"cost_center": "CC1", "account": "6000", "visibility": "private", "items": []}),
            ("PUT", f"/api/item-lists/{rent_list}", save("cost_center")),
            ("POST", "/api/notes/threads", {"version": R, "line": line1, "body": "x"}),
            ("POST", f"/api/notes/threads/{thread['CC1']}/replies", {"version": R, "body": "x"}),
        ],
    }  # fmt: skip
    for reader in (VIEWER, APPROVER):
        by_user[reader] = [
            edit("CC1"),
            *sales_writes,
            *goal_common,
            ("POST", goals_url, {"title": "No", "cost_center": "CC1"}),
            ("PUT", f"{goals_url}/{cc1_goal}", {"title": "No"}),
            ("DELETE", f"{goals_url}/{cc1_goal}", None),
            ("PUT", f"{goals_url}/{cc1_goal}/investments", {"item_ids": [item["CC1"]]}),
            ("POST", f"/api/rounds/B2027/goals/{cc1_goal}/take-over", {"keep": False}),
            ("POST", f"/api/rounds/B2027/capex/taken-over/{item['CC1']}", {"decision": "realized"}),
            ("POST", f"{capex}/changes", {"create": [desk]}),
            ("PUT", f"/api/item-lists/{rent_list}", save("cost_center")),
        ]
    return [(user, *w) for user, ws in by_user.items() for w in ws]


def _try_all(client: TestClient, writes: list[Write]) -> list[tuple[str, str, str, int]]:
    out = []
    for user, method, path, body in writes:
        login(client, user)
        out.append((user, method, path, client.request(method, path, json=body).status_code))
    return out


def test_writes_are_refused_without_rls(migrated: Settings, world: World) -> None:
    writes = _writes(world.client, world.lists)
    before = _read_all(world.client, world.requests)
    with_rls = _try_all(world.client, writes)
    assert [w for w in with_rls if w[3] < 400] == []
    _rls(migrated, on=False)
    without = _try_all(world.client, writes)
    differ = [
        f"{a[0]} {a[1]} {a[2]}: {a[3]} -> {b[3]}"
        for a, b in zip(with_rls, without, strict=True)
        if a != b
    ]
    assert not differ, "writes answered differently without row-level security:\n" + "\n".join(
        differ
    )
    assert _read_all(world.client, world.requests) == before


def test_every_read_is_covered(migrated: Settings) -> None:
    """Each GET endpoint is read above or skipped with its reason."""
    app = create_app(migrated)
    declared = {p for p, ops in app.openapi()["paths"].items() if "get" in ops}
    read = {path for path, _, _ in _requests([1], ["b"])}
    assert declared - read - SKIPPED.keys() == set()
    assert read - declared == set()


def test_the_app_refuses_to_start_without_rls(migrated: Settings) -> None:
    _rls(migrated, on=False)
    try:
        with (
            pytest.raises(RuntimeError, match="row-level security is off on fact_cost_center"),
            TestClient(create_app(migrated)),
        ):
            pass
    finally:
        _rls(migrated, on=True)
    with TestClient(create_app(migrated)) as c:
        assert c.get("/api/health").json()["status"] == "ok"


def test_an_app_store_not_reachable_at_start_is_checked_before_serving(
    migrated: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    real, calls = securitycheck.security_problems, []

    def down_at_start(conn: Connection, schema: str) -> list[str]:
        calls.append(schema)
        if len(calls) == 1:
            raise OperationalError("SELECT", {}, Exception("connection refused"))
        return real(conn, schema)

    monkeypatch.setattr(securitycheck, "security_problems", down_at_start)
    _rls(migrated, on=False)
    try:
        with TestClient(create_app(migrated)) as c:  # starts
            refused = c.get("/api/me")
            assert refused.status_code == 503
            assert "row-level security is off on fact_cost_center" in refused.json()["detail"]
    finally:
        _rls(migrated, on=True)


def test_an_app_store_before_its_migrations_is_checked_later(migrated: Settings) -> None:
    """No tables yet means nothing to find: not a pass for good."""
    engine = create_app_engine(migrated)
    try:
        latch = securitycheck.SecurityLatch(
            engine, migrated.model_copy(update={"app_schema": "not_migrated_yet"})
        )
        latch.check()
        assert not latch.checked
        migrated_latch = securitycheck.SecurityLatch(engine, migrated)
        migrated_latch.check()
        assert migrated_latch.checked
    finally:
        engine.dispose()


def test_the_app_refuses_a_role_past_rls(migrated: Settings) -> None:
    """The superuser in the app's database URL: every policy skipped."""
    assert TEST_DATABASE_URL
    as_superuser = Settings(
        _env_file=None,  # type: ignore[call-arg]
        **{**migrated.model_dump(), "app_database_url": SecretStr(TEST_DATABASE_URL)},
    )
    with pytest.raises(RuntimeError, match="is a superuser"), TestClient(create_app(as_superuser)):
        pass
