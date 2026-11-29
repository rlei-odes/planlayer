"""Review (ADR 0037): the Overview of a node, a value's breakdown, the Deviations list and its
export. The source is ``conftest.SOURCE``: NW > DEP > CC1, CC2; Actual 2025 on CC1 is 6000
1200, 6010 50, 7000 20, and on CC2 6000 999."""

import io
from typing import Any

import openpyxl
from fastapi.testclient import TestClient

from planlayer.config import Settings

from .conftest import APPROVER, BLANK, OWNER, login, overview_folds_alike

BASE = "/api/versions/B2026/review"


def _year(client: TestClient, cc: str, account: str, value: str) -> None:
    edit = {"account_code": account, "month": None, "value": value, "expected": BLANK}
    url = f"/api/versions/B2026/cost-centers/{cc}/edits"
    response = client.post(url, json={"edits": [edit]})
    assert response.status_code == 200, response.text


def _rows(o: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {r["code"]: r for r in o["rows"]}


def test_overview_sums_the_node_against_the_reference(
    client: TestClient, migrated: Settings
) -> None:
    _year(client, "CC1", "6000", "1320")
    _year(client, "CC2", "6000", "999")
    o = client.get(f"{BASE}/overview").json()
    assert o["node"]["code"] == "DEP"  # the lowest node above every cost center
    assert [n["code"] for n in o["nodes"]] == ["NW", "DEP", "CC1", "CC2"]
    assert o["cost_centers"] == 2 and o["reference"] == 0
    r = _rows(o)
    assert r["6000"]["values"] == ["2199.00", "2319.00"]  # Actual 2025, plan
    assert r["6000"]["deviation"] == "120.00" and r["6000"]["percent"] == "5.5"
    assert r["A"]["values"] == ["2249.00", "2319.00"]  # the group: 6000 and 6010
    assert r["7000"]["values"] == ["20.00", None]
    assert r["7000"]["deviation"] == "-20.00" and r["7000"]["percent"] == "-100.0"
    totals = {t["line"]: t for t in o["totals"]}
    assert list(totals) == ["primary", "total_costs", "balance"]
    assert totals["total_costs"]["values"] == ["2269.00", "2319.00"]
    assert o["by_status"] == {"in_progress": 2}
    overview_folds_alike(migrated)


def test_a_cost_center_as_the_node(client: TestClient) -> None:
    _year(client, "CC2", "6000", "500")
    submitted = {"action": "submit", "cost_centers": ["CC2"]}
    assert client.post("/api/versions/B2026/workflow", json=submitted).status_code == 200
    o = client.get(f"{BASE}/overview", params={"node": "CC2"}).json()
    assert o["cost_centers"] == 1
    assert [r["code"] for r in o["rows"]] == ["A", "6000"]
    assert o["status"] == "submitted" and "approve" in o["actions"]
    assert client.get(f"{BASE}/overview").json()["actions"] == []  # a node: no actions


def test_totals_hold_only_what_the_reader_reads(client: TestClient) -> None:
    login(client, OWNER)  # plans CC1 only
    o = client.get(f"{BASE}/overview").json()
    assert o["node"]["code"] == "CC1" and o["cost_centers"] == 1
    assert _rows(o)["6000"]["values"][0] == "1200.00"
    assert client.get(f"{BASE}/overview", params={"node": "CC2"}).status_code == 404


def test_breakdown_lists_the_cost_centers_largest_first_with_actions(client: TestClient) -> None:
    _year(client, "CC1", "6000", "1320")
    _year(client, "CC2", "6000", "500")
    submitted = {"action": "submit", "cost_centers": ["CC2"]}
    assert client.post("/api/versions/B2026/workflow", json=submitted).status_code == 200
    login(client, APPROVER)
    b = client.get(f"{BASE}/breakdown", params={"what": "account", "code": "6000"}).json()
    assert [(s["code"], s["deviation"]) for s in b["shares"]] == [
        ("CC2", "-499.00"),
        ("CC1", "120.00"),
    ]
    assert b["shares"][0]["actions"] == ["approve", "reject"]  # not submit: the planner's
    assert b["shares"][0]["values"] == ["999.00", "500.00"]
    total = client.get(f"{BASE}/breakdown", params={"what": "total", "code": "balance"}).json()
    assert {s["code"] for s in total["shares"]} == {"CC1", "CC2"}
    missing = client.get(f"{BASE}/breakdown", params={"what": "account", "code": "9999"})
    assert missing.status_code == 404


def test_deviations_largest_first_new_dropped_and_filters(client: TestClient) -> None:
    _year(client, "CC1", "6000", "1320")
    _year(client, "CC2", "6010", "40")  # no actuals: new
    client.post(
        "/api/notes/threads",
        json={
            "version": "B2026",
            "line": {"module": "cost_center", "cost_center": "CC1", "account": "6000"},
            "body": "Why up 10%?",
        },
    )
    d = client.get(f"{BASE}/deviations").json()
    lines = [(x["cost_center_code"], x["code"], x["deviation"], x["flag"]) for x in d["lines"]]
    assert lines == [
        ("CC2", "6000", "-999.00", "dropped"),
        ("CC1", "6000", "120.00", None),
        ("CC1", "6010", "-50.00", "dropped"),
        ("CC2", "6010", "40.00", "new"),
        ("CC1", "7000", "-20.00", "dropped"),
    ]
    first_cc1 = d["lines"][1]
    assert first_cc1["percent"] == "10.0" and first_cc1["notes_open"] == 1
    assert d["lines"][0]["percent"] is None  # dropped: no percentage
    some = client.get(f"{BASE}/deviations", params={"min_amount": "100"}).json()
    assert [x["code"] for x in some["lines"]] == ["6000", "6000"] and some["total"] == 5
    by_percent = client.get(f"{BASE}/deviations", params={"sort": "percent"}).json()
    assert by_percent["lines"][-1]["flag"] is None  # new and dropped first
    groups = client.get(f"{BASE}/deviations", params={"by": "group"}).json()
    assert [(x["cost_center_code"], x["code"]) for x in groups["lines"]][:2] == [
        ("CC2", "A"),
        ("CC1", "A"),
    ]
    bad = client.get(f"{BASE}/deviations", params={"min_amount": "lots"})
    assert bad.status_code == 422


def test_deviations_export_is_the_list_as_shown(client: TestClient) -> None:
    _year(client, "CC1", "6000", "1320")
    response = client.get(f"{BASE}/deviations.xlsx", params={"min_amount": "100"})
    assert response.status_code == 200
    ws = openpyxl.load_workbook(io.BytesIO(response.content)).active
    assert ws is not None
    rows = list(ws.iter_rows(values_only=True))
    assert rows[0][:7] == (
        "Cost center", "Cost center name", "Status", "Account", "Account name", "Actual 2025",
        "Plan",
    )  # fmt: skip
    assert [r[0] for r in rows[1:]] == ["CC2", "CC1"]
