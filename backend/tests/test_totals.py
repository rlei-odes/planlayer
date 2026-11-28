"""Total lines (ADR 0037) and the chart of accounts per module (ADR 0038): the domain rules, then
the sheet, the setup and the lock trigger. The source is ``conftest.SOURCE``."""

from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select

from planlayer import access
from planlayer.config import Settings
from planlayer.domain.totals import Use, deviation, placement, shown_lines, totals
from planlayer.store.db import create_app_engine
from planlayer.store.schema import fact_cost_center, member, version
from planlayer.store.uow import system_rights, unit_of_work

from .conftest import BLANK, URL, plan, rows

D = Decimal


# --- Domain ---------------------------------------------------------------------------------------


def test_placement_by_use_then_setting_then_type() -> None:
    assert placement(Use("cost", credited=True, setting="primary")) == "credits"
    assert placement(Use("cost", forwarded="charge", setting="credits")) == "forwarded_in"
    assert placement(Use("cost", forwarded="credit")) == "forwarded_out"
    assert placement(Use("cost", setting="credits")) == "credits"
    assert placement(Use("revenue")) == "revenue"
    assert placement(Use(None)) == "primary"


def test_totals_add_up_to_the_balance() -> None:
    result = totals(
        [
            ("primary", [D(100), None]),
            ("forwarded_in", [D(20), None]),
            ("forwarded_out", [D(30), None]),  # stored natural-positive, shown negative
            ("credits", [D(50), None]),
            ("revenue", [D(5), None]),
            # booked both sides on one account: the sender's minus is forwarded out
            ("forwarding", [D(-40), D(7)]),
        ],
        2,
    )
    assert result["primary"] == [D(100), None]
    assert result["forwarded_in"] == [D(20), D(7)]
    assert result["total_costs"] == [D(120), D(7)]
    assert result["forwarded_out"] == [D(-70), None]
    assert result["credits"] == [D(-50), None]
    assert result["revenue"] == [D(-5), None]
    assert result["balance"] == [D(-5), D(7)]


def test_empty_lines_are_left_out_but_total_costs_and_balance_stay() -> None:
    result = totals([("primary", [None, None])], 2)
    assert result["total_costs"] == [None, None]  # blank, not 0
    assert shown_lines(result) == ["total_costs", "balance"]


def test_deviation_new_dropped_and_percent() -> None:
    assert deviation(D(110), D(100)) == (D(10), D(10))
    assert deviation(D(50), None) == (D(50), None)  # new: no percentage
    assert deviation(D(50), D(0)) == (D(50), None)
    assert deviation(None, D(80)) == (D(-80), D(-100))  # dropped
    assert deviation(None, None) == (None, None)


# --- The sheet ------------------------------------------------------------------------------------


def _setup(client: TestClient, **changes: Any) -> Any:
    body = client.get("/api/rounds/B2026/setup").json()["setup"]
    response = client.put("/api/rounds/B2026/setup", json={**body, **changes})
    return response


def _totals(grid: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {t["line"]: t for t in grid["totals"]}


def test_sheet_shows_total_lines_for_every_column(client: TestClient) -> None:
    edit = {"account_code": "6000", "month": 0, "value": "10", "expected": BLANK}
    grid = client.post(f"{URL}/edits", json={"edits": [edit]}).json()
    t = _totals(grid)
    assert list(t) == ["primary", "total_costs", "balance"]
    # Actual 2025: 6000 1200 + 6010 50 + 7000 20.
    assert sum(D(v or 0) for v in t["total_costs"]["comparisons"][0]) == D("1270.00")
    assert t["balance"]["plan"][0] == "10.00" and t["balance"]["plan"][1] is None


def test_a_group_placed_in_activity_credits_is_shown_and_typed_negative(
    client: TestClient, migrated: Settings
) -> None:
    # 4900 is an activity type's credit account, but CC1 isn't productive: by use a cost.
    assert _setup(client, total_lines=[{"account_code": "C", "line": "credits"}]).status_code == 200
    edit = {"account_code": "4900", "month": 0, "value": "-25", "expected": BLANK}
    grid = client.post(f"{URL}/edits", json={"edits": [edit]}).json()
    r = rows(grid)["4900"]
    assert r["line"] == "credits" and r["credit"]
    assert plan(grid, "4900")[0] == "-25.00"
    assert _totals(grid)["credits"]["plan"][0] == "-25.00"
    engine = create_app_engine(migrated)
    with unit_of_work(engine, access.system_user(engine)) as conn, system_rights(conn):
        stored = conn.execute(
            select(fact_cost_center.c.amount)
            .join(member, member.c.member_id == fact_cost_center.c.dim_account)
            .where(member.c.code == "4900")
        ).scalar_one()
    engine.dispose()
    assert stored == D("25.00")  # natural-positive (T-7)


def test_forwarding_placed_by_sign(client: TestClient) -> None:
    _setup(client, total_lines=[{"account_code": "7000", "line": "forwarding"}])
    grid = client.get(f"{URL}/grid").json()
    t = _totals(grid)
    # Actual 2025 on 7000: -10 in February (out), 30 in March (in).
    assert t["forwarded_out"]["comparisons"][0][1] == "-10.00"
    assert t["forwarded_in"]["comparisons"][0][2] == "30.00"
    assert rows(grid)["7000"]["comparisons"][0][1] == "-10.00"  # as booked


def test_module_groups_narrow_the_sheet_and_refuse_values_outside(
    client: TestClient, migrated: Settings
) -> None:
    assert _setup(client, module_accounts=["A"]).status_code == 200
    grid = client.get(f"{URL}/grid").json()
    assert [r["code"] for r in grid["rows"]] == ["A", "6000", "6010"]  # 7000's actuals left out
    edit = {"account_code": "7000", "month": 0, "value": "1", "expected": BLANK}
    response = client.post(f"{URL}/edits", json={"edits": [edit]})
    assert response.status_code == 422 and "module's accounts" in response.text
    assert "7000" not in {a["code"] for a in client.get(f"{URL}/accounts").json()}
    # The lock trigger refuses it too, whatever the API checks.
    engine = create_app_engine(migrated)
    with (
        pytest.raises(Exception, match="not in the module's accounts"),
        unit_of_work(engine, access.system_user(engine)) as conn,
    ):
        ids = dict(conn.execute(select(member.c.code, member.c.member_id)).all())
        vid = conn.execute(select(version.c.version_id).where(version.c.code == "B2026")).scalar()
        conn.execute(
            insert(fact_cost_center).values(
                version_id=vid,
                layer_id=1,
                measure_id=1,
                period="2026-01-01",
                dim_entity=ids["DE"],
                dim_cost_center=ids["CC1"],
                dim_account=ids["7000"],
                amount=1,
            )
        )
    engine.dispose()


def test_values_outside_new_module_groups_need_confirming_in_an_open_round(
    client: TestClient,
) -> None:
    edit = {"account_code": "7000", "month": 0, "value": "1", "expected": BLANK}
    client.post(f"{URL}/edits", json={"edits": [edit]})
    response = _setup(client, module_accounts=["A"])
    assert response.status_code == 409 and "CC1" in response.text
    assert client.get("/api/rounds/B2026/setup").json()["setup"]["module_accounts"] == []
