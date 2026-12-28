"""Personnel costs (ADR 0022): who reads pay, totals on the cost center, small groups, HR's
review, the rules and the guards on closing and publishing.

The fixture's HR list gives CC1, active in 2026: P001 (EMP, 4000 a month), P002 (EMP, 2000),
P003 (EMP, 3200, leaving end of June) and P004 (a freelancer, 9000). CC2 has P009 (EMP, 3500).
The rules here put employees on 6000, freelancers (typed) on 7000, and raises and
contributions on 6010.
"""

from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, update
from sqlalchemy.exc import DBAPIError

from planlayer import access, rounds
from planlayer.config import Settings
from planlayer.personnel.costs import recompute
from planlayer.rounds import get_round
from planlayer.store import bulk
from planlayer.store.db import create_app_engine
from planlayer.store.schema import (
    ACCOUNT,
    COST_CENTER,
    fact_cost_center,
    member,
    pay_small_group,
    position_pay,
    position_pay_log,
    version,
)
from planlayer.store.uow import system_rights, unit_of_work

from .conftest import BLANK, CONTROLLER, OWNER, VIEWER, login, plan, rows

R = "B2026"
HR = "hr@x.example"
DEPUTY = "dep@x.example"
PAY = f"/api/versions/{R}/personnel"
GRID = f"/api/versions/{R}/cost-centers/CC1/grid"


@pytest.fixture
def engine(migrated: Settings, client: TestClient) -> Iterator[Engine]:
    e = create_app_engine(migrated)
    admin = replace(access.system_user(e), is_admin=True)
    access.create_user(e, admin, HR, "HR", is_hr=True)
    access.create_user(e, admin, DEPUTY, "Deputy")
    access.add_deputy(e, access.system_user(e), "CC1", DEPUTY)
    yield e
    e.dispose()


def rules(**changes: object) -> dict[str, object]:
    return {
        "min_group": 1,
        "review_required": True,
        "bonus_account": None,
        "staff_types": [
            {"code": "EMP", "account": "6000", "typed": False},
            {"code": "FRL", "account": "7000", "typed": True},
        ],
        "rules": [],
        **changes,
    }


def start(client: TestClient, **changes: object) -> dict:  # type: ignore[type-arg]
    """Positions with HR's staff on CC1, personnel costs on, the rules saved by HR."""
    setup = client.get(f"/api/rounds/{R}/setup").json()["setup"]
    body = {**setup, "workforce_mode": "positions", "personnel_costs": True}
    assert client.put(f"/api/rounds/{R}/setup", json=body).status_code == 200
    assert client.post(f"/api/versions/{R}/workforce/CC1/hr").status_code == 200
    login(client, HR)
    response = client.put(f"{PAY}/rules", json=rules(**changes))
    assert response.status_code == 200, response.text
    assert client.put(f"{PAY}/access/release", json={"released": True}).status_code == 200
    for cc in ("CC1", "CC2"):
        body = {"handed_over": True}
        assert client.put(f"{PAY}/{cc}/handover", json=body).status_code == 200
    page = client.get(f"{PAY}/CC1").json()
    login(client, CONTROLLER)
    return page  # type: ignore[no-any-return]


def account(page: dict, code: str) -> list[str | None]:  # type: ignore[type-arg]
    found = [a for a in page["accounts"] if a["code"] == code]
    return found[0]["months"] if found else BLANK


def by_code(page: dict) -> dict[str, dict]:  # type: ignore[type-arg]
    return {p["code"]: p for p in page["positions"]}


def test_totals_from_hrs_salaries(engine: Engine, client: TestClient) -> None:
    page = start(client)
    p = by_code(page)
    assert p["P001"]["hr_salary"] == "4000.00" and p["P001"]["salary"] is None
    assert p["P004"]["typed"] is True
    # Employees on 6000, the planner until June; the freelancer's fee on 7000.
    assert account(page, "6000") == ["9200.00"] * 6 + ["6000.00"] * 6
    assert account(page, "7000") == ["9000.00"] * 12
    assert p["P003"]["year_cost"] == "19200.00"
    # The cost center sheet shows the totals, read only, marked.
    grid = client.get(GRID).json()
    row = rows(grid)["6000"]
    assert row["personnel"] is True and not row["total_editable"]
    assert plan(grid, "6000") == ["9200.00"] * 6 + ["6000.00"] * 6
    edit = {"edits": [{"account_code": "6000", "month": 1, "value": "1", "expected": None}]}
    assert client.post(f"/api/versions/{R}/cost-centers/CC1/edits", json=edit).status_code == 422


def test_who_reads_pay(engine: Engine, client: TestClient) -> None:
    start(client)
    # The controller, the viewer and a deputy read the cost center, not its pay.
    for user in (CONTROLLER, VIEWER, DEPUTY):
        login(client, user)
        assert client.get(f"{PAY}/CC1").status_code == 404, user
        assert client.get(PAY).json()["units"] == []
    # The owner the source names reads their own cost center's; HR reads every one.
    login(client, OWNER)
    assert [u["code"] for u in client.get(PAY).json()["units"]] == ["CC1"]
    assert client.get(f"{PAY}/CC2").status_code == 404
    login(client, HR)
    assert [u["code"] for u in client.get(PAY).json()["units"]] == ["CC1", "CC2"]
    # Row-level security: the controller's own reads of the tables find nothing.
    with engine.connect() as c:
        controller = access.user_by_login(c, CONTROLLER)
    with unit_of_work(engine, controller) as conn:
        assert conn.execute(select(position_pay)).all() == []
        assert conn.execute(select(position_pay_log)).all() == []
    # An owner the controller sets plans the cost center but reads no pay.
    access.set_owner(engine, controller, "CC2", DEPUTY)
    login(client, DEPUTY)
    assert client.get(f"{PAY}/CC2").status_code == 404


def test_planned_salary_bonus_and_rules(engine: Engine, client: TestClient) -> None:
    page = start(
        client,
        bonus_account="6010",
        rules=[
            {"kind": "extra", "name": "13th salary", "account": "6000", "salaries": "1",
             "steps": []},
            {"kind": "raise", "name": "Raise", "account": "6010", "percent": "10",
             "starts": "2026-07-01", "steps": []},
        ],
    )  # fmt: skip
    # Base pay plus a 13th salary on 6000; the raise from July on 6010.
    assert account(page, "6000")[0] == f"{9200 * 13 / 12:.2f}"
    assert account(page, "6010")[6] == f"{6000 * 13 / 12 * 0.1:.2f}"
    p002 = by_code(page)["P002"]
    login(client, OWNER)
    body = {"salary": "2600", "bonus": "1200"}
    page = client.put(f"{PAY}/CC1/positions/{p002['position_id']}", json=body).json()
    assert by_code(page)["P002"]["salary"] == "2600.00"
    assert by_code(page)["P002"]["hr_salary"] == "2000.00"
    assert account(page, "6000")[0] == f"{9800 * 13 / 12:.2f}"
    # The bonus, 100 a month, joins the raise on 6010.
    assert account(page, "6010")[0] == "100.00"
    # The owner can't charge a position elsewhere, nor change HR's salary.
    body = {"salary": "2600", "bonus": "1200", "charged_to": "CC2"}
    assert client.put(f"{PAY}/CC1/positions/{p002['position_id']}", json=body).status_code == 403
    with engine.connect() as c:
        owner = access.user_by_login(c, OWNER)
    with pytest.raises(DBAPIError, match="HR's salary"), unit_of_work(engine, owner) as conn:
        conn.execute(update(position_pay).values(hr_salary=1))


def test_contributions_up_to_the_ceiling(engine: Engine, client: TestClient) -> None:
    page = start(
        client,
        rules=[
            {"kind": "contribution", "name": "Pension", "account": "6010", "percent": "10",
             "ceiling": "3000", "steps": []},
        ],
    )  # fmt: skip
    # P001 is capped at 3000; P002 2000 and P003 3000 of 3200.
    assert account(page, "6010")[0] == "800.00"
    assert account(page, "6010")[6] == "500.00"


def test_small_groups_hidden_and_resolved(engine: Engine, client: TestClient) -> None:
    start(client, min_group=3)
    # The freelancer alone on 7000: hidden from the controller, shown to the owner and HR.
    grid = client.get(GRID).json()
    assert plan(grid, "6000")[0] == "9200.00"
    assert "7000" not in rows(grid) or plan(grid, "7000") == BLANK
    login(client, OWNER)
    assert plan(client.get(GRID).json(), "7000")[0] == "9000.00"
    login(client, HR)
    page = client.get(f"{PAY}/CC1").json()
    assert next(a for a in page["accounts"] if a["code"] == "7000")["small"] == 1
    assert client.get("/api/home").json()["rounds"][0]["small_groups"] == ["CC1"]
    # Closing and publishing wait for HR.
    login(client, CONTROLLER)
    # Overview and Deviations flag the hidden small-group personnel costs for non-HR readers.
    ov = client.get(f"/api/versions/{R}/review/overview").json()
    assert ov["hidden_small"] == 1
    assert next(t for t in ov["totals"] if t["line"] == "total_costs")["hidden_small"] is True
    devs = client.get(f"/api/versions/{R}/review/deviations", params={"by": "group"}).json()
    assert any(line["hidden_small"] for line in devs["lines"] if line["cost_center_code"] == "CC1")
    # The owner reads CC1's pay, so nothing is hidden on Overview.
    login(client, OWNER)
    ov_owner = client.get(f"/api/versions/{R}/review/overview").json()
    assert ov_owner["hidden_small"] == 0
    assert all(not r["hidden_small"] for r in ov_owner["rows"])
    login(client, CONTROLLER)
    response = client.post(f"/api/versions/{R}/status", json={"status": "closed"})
    assert response.status_code == 422 and "minimum" in response.text
    assert client.get(f"/api/rounds/{R}/publish/preview").status_code == 409
    # HR charges the freelancer to CC2, where the assembler... is alone on 6000 too.
    login(client, HR)
    p004 = by_code(page)["P004"]
    body = {"salary": None, "bonus": None, "charged_to": "CC2"}
    page = client.put(f"{PAY}/CC1/positions/{p004['position_id']}", json=body).json()
    assert by_code(page)["P004"]["charged_to"] == "CC2"
    assert account(page, "7000") == BLANK
    cc2 = client.get(f"{PAY}/CC2").json()
    assert account(cc2, "7000")[0] == "9000.00"
    # Still small on CC2; a minimum of 1 lets them go.
    response = client.put(f"{PAY}/rules", json=rules(min_group=1))
    assert response.status_code == 200
    login(client, CONTROLLER)
    assert client.get(f"/api/rounds/{R}/publish/preview").status_code == 200


def test_approval_waits_for_hrs_review(engine: Engine, client: TestClient) -> None:
    start(client)
    login(client, OWNER)
    act = {"action": "submit", "cost_centers": ["CC1"]}
    assert client.post(f"/api/versions/{R}/workflow", json=act).status_code == 200
    login(client, CONTROLLER)
    act = {"action": "approve", "cost_centers": ["CC1"]}
    response = client.post(f"/api/versions/{R}/workflow", json=act)
    assert response.status_code == 422 and "HR" in response.text
    login(client, HR)
    assert client.get("/api/home").json()["rounds"][0]["to_review"] == ["CC1"]
    review = client.put(f"{PAY}/CC1/review", json={"confirmed": True}).json()
    assert review["review"]["confirmed_by"] == HR
    login(client, CONTROLLER)
    assert client.post(f"/api/versions/{R}/workflow", json=act).status_code == 200
    # Only HR confirms.
    assert client.put(f"{PAY}/CC1/review", json={"confirmed": True}).status_code == 403


def test_status_and_overview_show_hr_review_and_small_groups(
    engine: Engine, client: TestClient
) -> None:
    start(client, min_group=3, review_required=True)

    def cc1_status() -> dict[str, Any]:
        rows = client.get(f"/api/versions/{R}/overview").json()["rows"]
        return next(r for r in rows if r["kind"] == "cost_center" and r["code"] == "CC1")

    # Small group shows on Status even before submission.
    row = cc1_status()
    assert row["small_groups"] == 1 and row["hr_review"] is None

    login(client, OWNER)
    assert (
        client.post(
            f"/api/versions/{R}/workflow", json={"action": "submit", "cost_centers": ["CC1"]}
        ).status_code
        == 200
    )

    login(client, CONTROLLER)
    row = cc1_status()
    assert row["hr_review"] == "waiting" and row["small_groups"] == 1
    assert "approve" not in row["actions"] and "reject" in row["actions"]
    ov = client.get(f"/api/versions/{R}/review/overview", params={"node": "CC1"}).json()
    assert ov["hr_review"] == "waiting" and ov["small_groups"] == 1
    assert "approve" not in ov["actions"] and "reject" in ov["actions"]
    assert client.get("/api/home").json()["rounds"][0]["to_approve"] == 0

    # Once HR confirms pay, HR's review turns confirmed, but the small group still blocks approval.
    login(client, HR)
    assert client.put(f"{PAY}/CC1/review", json={"confirmed": True}).status_code == 200

    login(client, CONTROLLER)
    row = cc1_status()
    assert row["hr_review"] == "confirmed" and row["small_groups"] == 1
    assert "approve" not in row["actions"] and "reject" in row["actions"]
    blocked = client.post(
        f"/api/versions/{R}/workflow", json={"action": "approve", "cost_centers": ["CC1"]}
    )
    assert blocked.status_code == 422 and "minimum" in blocked.text
    # Bulk approve by node skips cost centers with small groups.
    root = next(
        r["code"]
        for r in client.get(f"/api/versions/{R}/overview").json()["rows"]
        if r["kind"] == "node"
    )
    bulk_blocked = client.post(
        f"/api/versions/{R}/workflow", json={"action": "approve", "node": root}
    )
    assert bulk_blocked.status_code == 422

    # Resolving the small group unlocks approval on Status, Overview and Home.
    login(client, HR)
    assert client.put(f"{PAY}/rules", json=rules(min_group=1)).status_code == 200
    login(client, CONTROLLER)
    row = cc1_status()
    assert row["hr_review"] == "confirmed" and row["small_groups"] == 0
    assert "approve" in row["actions"]
    assert client.get("/api/home").json()["rounds"][0]["to_approve"] == 1
    assert (
        client.post(
            f"/api/versions/{R}/workflow", json={"action": "approve", "cost_centers": ["CC1"]}
        ).status_code
        == 200
    )


def test_review_follows_the_submission(engine: Engine, client: TestClient) -> None:
    start(client)
    login(client, HR)
    # HR reviews what is submitted, not before.
    assert client.put(f"{PAY}/CC1/review", json={"confirmed": True}).status_code == 422
    login(client, OWNER)
    act = {"action": "submit", "cost_centers": ["CC1"]}
    assert client.post(f"/api/versions/{R}/workflow", json=act).status_code == 200
    login(client, HR)
    assert client.put(f"{PAY}/CC1/review", json={"confirmed": True}).status_code == 200
    # Sent back to the planner, the confirmation goes with it.
    login(client, CONTROLLER)
    act = {"action": "reject", "cost_centers": ["CC1"], "comment": "check the bonus"}
    assert client.post(f"/api/versions/{R}/workflow", json=act).status_code == 200
    login(client, HR)
    assert client.get(f"{PAY}/CC1").json()["review"] is None


def test_rules_for_hr_and_controllers_only(engine: Engine, client: TestClient) -> None:
    start(client)
    assert client.get(f"{PAY}/rules").status_code == 200
    login(client, OWNER)
    assert client.get(f"{PAY}/rules").status_code == 403
    login(client, HR)
    bad = rules(staff_types=[{"code": "EMP", "account": "4900", "typed": False}])
    assert client.put(f"{PAY}/rules", json=bad).status_code == 422  # a capacity credit account
    raise_ = {
        "kind": "raise",
        "name": "R",
        "account": "6010",
        "percent": "2",
        "starts": "2027-01-01",
        "steps": [],
    }
    assert client.put(f"{PAY}/rules", json=rules(rules=[raise_])).status_code == 422
    # Dropping an account from the rules removes the totals it held.
    page = client.put(f"{PAY}/rules", json=rules(staff_types=[])).json()
    assert page["rules"]["staff_types"][0]["account"] is None
    assert account(client.get(f"{PAY}/CC1").json(), "6000") == BLANK


def test_a_staff_type_without_the_external_flag_is_listed(
    engine: Engine, client: TestClient
) -> None:
    """A source that leaves out the optional external flag delivers its staff types without it:
    they count as employed and get an account like the others."""
    start(client)
    with unit_of_work(engine, access.system_user(engine)) as conn, system_rights(conn):
        conn.execute(update(member).where(member.c.code == "EMP").values(external=None))
    login(client, HR)
    listed = {t["code"]: t for t in client.get(f"{PAY}/rules").json()["rules"]["staff_types"]}
    assert listed["EMP"]["external"] is False and listed["EMP"]["typed"] is False


def test_module_off_in_an_open_round_with_values_is_refused(
    engine: Engine, client: TestClient
) -> None:
    start(client)
    setup = client.get(f"/api/rounds/{R}/setup").json()["setup"]
    assert setup["personnel_costs"] is True
    off = {**setup, "personnel_costs": False}
    response = client.put(f"/api/rounds/{R}/setup", json=off)
    assert response.status_code == 422 and "only in setup" in response.text
    # Workforce can't leave positions while personnel costs are on.
    response = client.put(f"/api/rounds/{R}/setup", json={**setup, "workforce_mode": "fte"})
    assert response.status_code == 422


def test_values_of_cost_centers_not_planned_stay(engine: Engine, client: TestClient) -> None:
    # CC2 planned 6000 by hand, then left the round; personnel costs then write 6000.
    edit = {"edits": [{"account_code": "6000", "month": 0, "value": "100", "expected": BLANK}]}
    response = client.post(f"/api/versions/{R}/cost-centers/CC2/edits", json=edit)
    assert response.status_code == 200, response.text
    setup = client.get(f"/api/rounds/{R}/setup").json()["setup"]
    body = {**setup, "planned_cost_centers": ["CC1"], "workforce_mode": "positions",
            "personnel_costs": True}  # fmt: skip
    assert client.put(f"/api/rounds/{R}/setup", json=body).status_code == 200
    assert client.post(f"/api/versions/{R}/workforce/CC1/hr").status_code == 200
    login(client, HR)
    response = client.put(f"{PAY}/rules", json=rules())
    assert response.status_code == 200, response.text
    assert account(client.get(f"{PAY}/CC1").json(), "6000")[0] == "9200.00"
    # Employees move to 6010: 6000 stops being a personnel account, and CC1's costs leave it.
    moved = rules(staff_types=[{"code": "EMP", "account": "6010", "typed": False},
                               {"code": "FRL", "account": "7000", "typed": True}])  # fmt: skip
    response = client.put(f"{PAY}/rules", json=moved)
    assert response.status_code == 200, response.text
    page = client.get(f"{PAY}/CC1").json()
    assert account(page, "6000") == BLANK and account(page, "6010")[0] == "9200.00"
    # CC2's value is kept, read only, as every value of a cost center the round doesn't plan.
    with unit_of_work(engine, access.system_user(engine)) as conn:
        f, m = fact_cost_center, member
        cc2 = select(m.c.member_id).where(m.c.dim_id == COST_CENTER, m.c.code == "CC2")
        acc = select(m.c.member_id).where(m.c.dim_id == ACCOUNT, m.c.code == "6000")
        kept = conn.execute(
            select(f.c.amount).where(
                f.c.version_id
                == select(version.c.version_id).where(version.c.code == R).scalar_subquery(),
                f.c.dim_cost_center == cc2.scalar_subquery(),
                f.c.dim_account == acc.scalar_subquery(),
                f.c.amount.is_not(None),
            )
        ).scalars()
        assert [str(v) for v in kept] == ["100.00"]


def test_a_new_round_carries_rules_and_pay(engine: Engine, client: TestClient) -> None:
    page = start(
        client,
        rules=[
            {"kind": "raise", "name": "Raise", "account": "6010", "percent": "2",
             "starts": "2026-04-01", "steps": []},
        ],
    )  # fmt: skip
    p002 = by_code(page)["P002"]
    login(client, OWNER)
    client.put(f"{PAY}/CC1/positions/{p002['position_id']}", json={"salary": "2500"})
    system = access.system_user(engine)
    rounds.create_round(engine, system, "B2027", "Budget 2027", "budget", 2027, copy_from=R)
    rounds.set_round_status(engine, system, "B2027", "open")
    login(client, HR)
    rules_2027 = client.get("/api/versions/B2027/personnel/rules").json()["rules"]
    assert rules_2027["rules"][0]["starts"] == "2027-04-01"
    # Readers come along; the new round waits for HR's release.
    rights_2027 = client.get("/api/versions/B2027/personnel/access").json()
    assert rights_2027["released_by"] is None
    assert [p["login"] for p in rights_2027["rows"][0]["readers"]] == [OWNER]
    page = client.get("/api/versions/B2027/personnel/CC1").json()
    p = by_code(page)
    # The planner left in 2026; the others keep their planned salary and HR's.
    assert "P003" not in p
    assert p["P002"]["salary"] == "2500.00" and p["P002"]["hr_salary"] == "2000.00"
    assert account(page, "6000")[0] == "6500.00"


def test_hr_releases_and_controls_who_reads_pay(engine: Engine, client: TestClient) -> None:
    start(client)
    login(client, HR)
    access = client.get(f"{PAY}/access").json()
    cc1 = next(r for r in access["rows"] if r["code"] == "CC1")
    # The source owner is proposed and decided on; the deputy is suggested, not a reader.
    assert [p["login"] for p in cc1["readers"]] == [OWNER]
    assert not cc1["proposal"] and DEPUTY in cc1["suggested"]
    # Before the release (taken back here), only HR reads pay.
    client.put(f"{PAY}/access/release", json={"released": False})
    login(client, OWNER)
    assert client.get(f"{PAY}/CC1").status_code == 404
    assert client.get(PAY).json() == {"released": False, "units": []}
    # HR adds the deputy and takes the owner off, then releases again.
    login(client, HR)
    body = {"readers": [DEPUTY]}
    assert client.put(f"{PAY}/access/CC1", json=body).status_code == 200
    client.put(f"{PAY}/access/release", json={"released": True})
    login(client, DEPUTY)
    assert client.get(f"{PAY}/CC1").status_code == 200
    login(client, OWNER)
    assert client.get(f"{PAY}/CC1").status_code == 404
    # Only HR changes the lists; every change is in the log HR reads.
    assert client.put(f"{PAY}/access/CC1", json={"readers": [OWNER]}).status_code == 403
    login(client, HR)
    log = client.get(f"{PAY}/access").json()["log"]
    actions = [(e["action"], e["user"]) for e in log]
    assert ("reader_added", DEPUTY) in actions and ("reader_removed", OWNER) in actions
    assert ("released", None) in actions and ("release_withdrawn", None) in actions
    assert ("hr_granted", HR) in actions


def test_a_new_source_owner_is_a_proposal(engine: Engine, client: TestClient) -> None:
    start(client)
    # The source owner of CC2 is none; a controller's override isn't a source owner either,
    # so the source's owner of CC1 changing is what HR is asked about.
    with engine.begin() as conn:
        from planlayer.store.schema import member

        conn.execute(update(member).where(member.c.code == "CC1").values(owner=DEPUTY))
    login(client, HR)
    cc1 = next(r for r in client.get(f"{PAY}/access").json()["rows"] if r["code"] == "CC1")
    assert cc1["proposal"] and cc1["source_owner"]["login"] == DEPUTY
    # Keeping the list as it is decides on the new owner too.
    body = {"readers": [OWNER], "owner_decided": True}
    cc1 = next(
        r for r in client.put(f"{PAY}/access/CC1", json=body).json()["rows"] if r["code"] == "CC1"
    )
    assert not cc1["proposal"] and [p["login"] for p in cc1["readers"]] == [OWNER]


def test_hr_corrects_hrs_salary(engine: Engine, client: TestClient) -> None:
    page = start(client)
    p001 = by_code(page)["P001"]
    url = f"{PAY}/CC1/positions/{p001['position_id']}"
    login(client, OWNER)
    assert client.put(url, json={"hr_salary": "4100"}).status_code == 403
    # Left out, HR's salary stays; the owner's planned salary is theirs.
    page = client.put(url, json={"salary": "4200"}).json()
    assert by_code(page)["P001"]["hr_salary"] == "4000.00"
    login(client, HR)
    page = client.put(url, json={"salary": "4200", "hr_salary": "4100"}).json()
    assert by_code(page)["P001"]["hr_salary"] == "4100.00"
    assert by_code(page)["P001"]["salary"] == "4200.00"


def test_the_order_of_a_personnel_costs_round(engine: Engine, client: TestClient) -> None:
    """Prepare in setup; release once the controller opened the round; hand over per cost
    center; then the owner edits pay (ADR 0024)."""
    system = access.system_user(engine)
    rounds.create_round(engine, system, "S2026", "Setup 2026", "budget", 2026)
    url = "/api/rounds/S2026/setup"
    body = {
        **client.get(url).json()["setup"],
        "workforce_mode": "positions",
        "personnel_costs": True,
    }
    assert client.put(url, json=body).status_code == 200
    assert client.post("/api/versions/S2026/workforce/CC1/hr").status_code == 200
    pay = "/api/versions/S2026/personnel"
    login(client, HR)
    # In setup HR prepares: rules and salaries yes, release and confirmations no.
    assert client.put(f"{pay}/rules", json=rules()).status_code == 200
    page = client.get(f"{pay}/CC1").json()
    p001 = by_code(page)["P001"]
    url_p = f"{pay}/CC1/positions/{p001['position_id']}"
    assert client.put(url_p, json={"hr_salary": "4100"}).status_code == 200
    assert client.put(f"{pay}/access/release", json={"released": True}).status_code == 422
    assert client.put(f"{pay}/CC1/review", json={"confirmed": True}).status_code == 422
    assert client.put(f"{pay}/CC1/handover", json={"handed_over": True}).status_code == 422
    rounds.set_round_status(engine, system, "S2026", "open")
    # Open: hand over waits for the release.
    assert client.put(f"{pay}/CC1/handover", json={"handed_over": True}).status_code == 422
    assert client.get("/api/home").json()["rounds"][-1]["pay_step"] in ("release", None)
    assert client.put(f"{pay}/access/release", json={"released": True}).status_code == 200
    # Released: the owner reads, but edits only after the handover.
    login(client, OWNER)
    page = client.get(f"{pay}/CC1").json()
    assert page["lock_reason"] == "HR hasn't handed this cost center's pay over yet"
    assert client.put(url_p, json={"salary": "4200"}).status_code == 423
    login(client, HR)
    work = next(
        w for w in client.get("/api/home").json()["rounds"] if w["round"]["code"] == "S2026"
    )
    assert work["pay_step"] == "hand_over" and work["to_hand_over"] == ["CC1"]
    page = client.put(f"{pay}/CC1/handover", json={"handed_over": True}).json()
    assert page["handover"]["confirmed_by"] == HR
    login(client, OWNER)
    assert client.put(url_p, json={"salary": "4200"}).status_code == 200


def test_hr_can_switch_the_review_off(engine: Engine, client: TestClient) -> None:
    start(client, review_required=False)
    login(client, OWNER)
    act = {"action": "submit", "cost_centers": ["CC1"]}
    assert client.post(f"/api/versions/{R}/workflow", json=act).status_code == 200
    login(client, CONTROLLER)
    act = {"action": "approve", "cost_centers": ["CC1"]}
    assert client.post(f"/api/versions/{R}/workflow", json=act).status_code == 200
    # Only HR switches it.
    rules_now = client.get(f"{PAY}/rules").json()["rules"]
    response = client.put(f"{PAY}/rules", json={**rules_now, "review_required": True})
    assert response.status_code == 403


# Round-wide writes in many statements, as a large installation needs (store.bulk.chunked): a
# limit of two rows per statement gives the same personnel costs.
@pytest.mark.parametrize(
    "scenario", [test_planned_salary_bonus_and_rules, test_the_order_of_a_personnel_costs_round]
)
def test_round_wide_writes_in_small_statements(
    engine: Engine, client: TestClient, monkeypatch: pytest.MonkeyPatch, scenario: Any
) -> None:
    monkeypatch.setattr(bulk, "MAX_PARAMETERS", 16)
    scenario(engine, client)


def full_recompute_changes_nothing(engine: Engine) -> None:
    """What the saves' recomputes of the cost centers they touch left behind is what a recompute
    of the whole round writes: the same totals and the same small groups."""
    g = pay_small_group
    with unit_of_work(engine, access.system_user(engine)) as conn:
        r = get_round(conn, R)
        with system_rights(conn):
            before = set(conn.execute(select(g.c.cost_center_id, g.c.account_id, g.c.positions)))
        changed = recompute(conn, r, "system", by_hr=True)
        with system_rights(conn):
            after = set(conn.execute(select(g.c.cost_center_id, g.c.account_id, g.c.positions)))
        conn.rollback()
    assert changed == set()
    assert before == after


def test_a_save_recomputes_the_cost_centers_it_touches(engine: Engine, client: TestClient) -> None:
    page = start(client, min_group=3)
    full_recompute_changes_nothing(engine)
    p004 = by_code(page)["P004"]["position_id"]
    login(client, HR)
    # Charged to CC2: its costs move there; then back; then charged away and removed.
    for target in ("CC2", None, "CC2"):
        body = {"salary": None, "bonus": "600", "charged_to": target}
        assert client.put(f"{PAY}/CC1/positions/{p004}", json=body).status_code == 200
        full_recompute_changes_nothing(engine)
    assert account(client.get(f"{PAY}/CC2").json(), "7000")[0] == "9000.00"
    # The owner, who reads no pay elsewhere, changes the position HR charged to CC2.
    login(client, OWNER)
    wf = f"/api/versions/{R}/workforce/CC1"
    x = next(p for p in client.get(wf).json()["positions"] if p["position_id"] == p004)
    keys = ("title", "staff_type_code", "staff_category_code", "person_name", "entry_date",
            "leave_date", "is_plan", "is_replacement", "description")  # fmt: skip
    body = {**{k: x[k] for k in keys}, "contract_percent": "50"}
    response = client.put(f"{wf}/positions/{p004}", json=body)
    assert response.status_code == 200, response.text
    full_recompute_changes_nothing(engine)
    login(client, CONTROLLER)
    response = client.delete(f"/api/versions/{R}/workforce/CC1/positions/{p004}")
    assert response.status_code == 200, response.text
    full_recompute_changes_nothing(engine)
    login(client, HR)
    assert account(client.get(f"{PAY}/CC2").json(), "7000") == BLANK
