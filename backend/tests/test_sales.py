"""Sales planning's store and sync (ADR 0043): the sales datasets synced into members and
``fact_sales``, the lock and audit triggers on plan values, and who reads an entity's sales."""

from collections.abc import Iterator
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, func, insert, select, text, update
from sqlalchemy.exc import DBAPIError

from planlayer import access, sync
from planlayer.adapters.source import PostgresSource
from planlayer.config import Settings
from planlayer.store.db import create_app_engine
from planlayer.store.schema import (
    AMOUNT,
    BASE_LAYER,
    BUSINESS_LINE,
    CUSTOMER,
    ENTITY,
    H_BUSINESS_LINE,
    MODULE_SALES,
    QUANTITY,
    closure,
    fact_sales,
    member,
    planner_grant,
    planning_round,
    round_member,
    round_module,
    sales_change_log,
    version,
    workflow_event,
    workflow_status,
)
from planlayer.store.uow import unit_of_work
from planlayer.sync.mappings import actuals_version_id

from .conftest import CONTROLLER, NOBODY, OWNER, TEST_DATABASE_URL, VIEWER

R = "B2026"


@pytest.fixture
def engine(migrated: Settings, client: TestClient) -> Iterator[Engine]:
    e = create_app_engine(migrated)
    yield e
    e.dispose()


def system(engine: Engine) -> access.User:
    return access.system_user(engine)


def user(engine: Engine, login: str) -> access.User:
    with unit_of_work(engine, system(engine)) as conn:
        return access.user_by_login(conn, login)


def ids(engine: Engine) -> dict[tuple[int, str], int]:
    with unit_of_work(engine, system(engine)) as conn:
        return {(r.dim_id, r.code): r.member_id for r in conn.execute(select(member))}


def round_id(engine: Engine) -> int:
    with unit_of_work(engine, system(engine)) as conn:
        return conn.execute(select(version.c.version_id).where(version.c.code == R)).scalar_one()


def plan_sales(engine: Engine, *, enabled: bool = True) -> None:
    """Sales planned in the round, entity DE enabled (the setup's part, not built yet)."""
    vid, de = round_id(engine), ids(engine)[(ENTITY, "DE")]
    with unit_of_work(engine, system(engine)) as conn:
        conn.execute(insert(round_module).values(version_id=vid, module=MODULE_SALES))
        conn.execute(
            insert(round_member).values(
                version_id=vid, module=MODULE_SALES, member_id=de, enabled=enabled
            )
        )


def write(engine: Engine, actor: access.User, amount: str, month: int = 1) -> None:
    m = ids(engine)
    with unit_of_work(engine, actor) as conn:
        conn.execute(
            insert(fact_sales).values(
                version_id=round_id(engine),
                layer_id=BASE_LAYER,
                measure_id=AMOUNT,
                figure="sales",
                period=date(2026, month, 1),
                dim_entity=m[(ENTITY, "DE")],
                dim_business_line=m[(BUSINESS_LINE, "NEWP")],
                dim_customer=m[(CUSTOMER, "K1")],
                amount=Decimal(amount),
            )
        )


def status(engine: Engine) -> str | None:
    with unit_of_work(engine, system(engine)) as conn:
        return conn.execute(
            select(workflow_status.c.status).where(
                workflow_status.c.version_id == round_id(engine),
                workflow_status.c.module == MODULE_SALES,
            )
        ).scalar()


# --- Sync -----------------------------------------------------------------------------------------


def test_sync_brings_the_sales_dimensions_and_customer_attributes(engine: Engine) -> None:
    with unit_of_work(engine, system(engine)) as conn:
        k1 = conn.execute(
            select(member).where(member.c.dim_id == CUSTOMER, member.c.code == "K1")
        ).one()
        children = conn.execute(
            select(func.count()).where(
                closure.c.hier_id == H_BUSINESS_LINE,
                closure.c.ancestor_id == ids(engine)[(BUSINESS_LINE, "ALL")],
                closure.c.depth > 0,
            )
        ).scalar_one()
    assert (k1.name, k1.country_code, k1.sales_rep, k1.segment) == (
        "Alder Chemie GmbH",
        "DE",
        "Lena Fischer",
        "Chemicals",
    )
    assert children == 4  # NEW, NEWP, AFT, SPA


def test_sync_writes_sales_and_order_intake_with_quantities(engine: Engine) -> None:
    with unit_of_work(engine, system(engine)) as conn:
        vid = actuals_version_id(conn)
        totals = {
            (figure, measure): total
            for figure, measure, total in conn.execute(
                select(fact_sales.c.figure, fact_sales.c.measure_id, func.sum(fact_sales.c.amount))
                .where(fact_sales.c.version_id == vid)
                .group_by(fact_sales.c.figure, fact_sales.c.measure_id)
            )
        }
        spare_parts = conn.execute(
            select(fact_sales.c.dim_product, fact_sales.c.measure_id).where(
                fact_sales.c.version_id == vid,
                fact_sales.c.dim_customer == ids(engine)[(CUSTOMER, "K2")],
            )
        ).all()
    assert totals == {
        ("sales", AMOUNT): Decimal("12300.00"),
        ("sales", QUANTITY): Decimal("24.00"),
        ("order_intake", AMOUNT): Decimal("12000.00"),
        ("order_intake", QUANTITY): Decimal("24.00"),
    }
    # Without a product and without a quantity: one amount row, the product blank.
    assert [tuple(r) for r in spare_parts] == [(None, AMOUNT)]


def test_sales_actuals_sync_respects_window_and_normalizes_dates(
    migrated: Settings, engine: Engine, source_schema: str
) -> None:
    assert TEST_DATABASE_URL
    admin = create_engine(TEST_DATABASE_URL)
    try:
        with admin.begin() as conn:
            conn.execute(
                text(
                    f"INSERT INTO {source_schema}.v_sales_figures VALUES "
                    "('2024-06-15', 'DE', 'sales', 'K1', 'NEWP', 'P1-1', 'DE', 1, 500.00), "
                    "('2025-03-17', 'DE', 'sales', 'K2', 'SPA', NULL, 'AT', NULL, 200.00)"
                )
            )
    finally:
        admin.dispose()
    source = PostgresSource(migrated.source_url)
    try:
        # Recurring windowed syncs never re-insert out-of-window years and collapse mid-month dates.
        sync.run(engine, source, system(engine), years=(2025, 2025))
        sync.run(engine, source, system(engine), years=(2025, 2025))
    finally:
        source.dispose()
    with unit_of_work(engine, system(engine)) as conn:
        vid = actuals_version_id(conn)
        periods = set(
            conn.execute(
                select(fact_sales.c.period).where(fact_sales.c.version_id == vid)
            ).scalars()
        )
        march_k2 = conn.execute(
            select(fact_sales.c.amount).where(
                fact_sales.c.version_id == vid,
                fact_sales.c.dim_customer == ids(engine)[(CUSTOMER, "K2")],
                fact_sales.c.period == date(2025, 3, 1),
            )
        ).scalar_one()
    assert all(p.year == 2025 and p.day == 1 for p in periods)
    assert march_k2 == Decimal("500.00")


def test_actuals_read_by_entity(engine: Engine) -> None:
    """Controllers and viewers read every entity's sales; a user without a grant none."""

    def count(login: str) -> int:
        with unit_of_work(engine, user(engine, login)) as conn:
            return conn.execute(select(func.count()).select_from(fact_sales)).scalar_one()

    assert count(CONTROLLER) == count(VIEWER) > 0
    assert count(NOBODY) == count(OWNER) == 0
    de = ids(engine)[(ENTITY, "DE")]
    with unit_of_work(engine, system(engine)) as conn:
        conn.execute(
            insert(planner_grant).values(
                module=MODULE_SALES, member_id=de, user_id=user(engine, NOBODY).user_id
            )
        )
    assert count(NOBODY) == count(CONTROLLER)
    assert count(OWNER) == 0  # a cost center owner reads no sales


# --- Plan values ----------------------------------------------------------------------------------


def test_plan_values_need_sales_in_the_round(engine: Engine) -> None:
    with pytest.raises(DBAPIError, match="the round doesn't plan sales"):
        write(engine, user(engine, CONTROLLER), "100")


def test_plan_values_need_the_entity_enabled(engine: Engine) -> None:
    plan_sales(engine, enabled=False)
    with pytest.raises(DBAPIError, match="the entity is not enabled in the round"):
        write(engine, user(engine, CONTROLLER), "100")


def test_a_first_value_starts_the_entity_and_is_logged(engine: Engine) -> None:
    plan_sales(engine)
    assert status(engine) is None
    write(engine, user(engine, CONTROLLER), "100")
    assert status(engine) == "in_progress"
    with unit_of_work(engine, system(engine)) as conn:
        events = conn.execute(
            select(workflow_event.c.module, workflow_event.c.to_status, workflow_event.c.actor)
        ).all()
        logged = conn.execute(
            select(sales_change_log.c.op, sales_change_log.c.new_amount, sales_change_log.c.actor)
        ).all()
    assert [tuple(e) for e in events] == [(MODULE_SALES, "in_progress", CONTROLLER)]
    assert [tuple(r) for r in logged] == [("INSERT", Decimal("100.00"), CONTROLLER)]


def test_a_planner_writes_only_the_entities_granted(engine: Engine) -> None:
    plan_sales(engine)
    with pytest.raises(DBAPIError, match="row-level security"):
        write(engine, user(engine, NOBODY), "100")
    with unit_of_work(engine, system(engine)) as conn:
        conn.execute(
            insert(planner_grant).values(
                module=MODULE_SALES,
                member_id=ids(engine)[(ENTITY, "DE")],
                user_id=user(engine, NOBODY).user_id,
            )
        )
    write(engine, user(engine, NOBODY), "100")
    assert status(engine) == "in_progress"


def test_a_submitted_entity_takes_no_values(engine: Engine) -> None:
    plan_sales(engine)
    write(engine, user(engine, CONTROLLER), "100")
    with unit_of_work(engine, system(engine)) as conn:
        conn.execute(
            update(workflow_status)
            .where(workflow_status.c.module == MODULE_SALES)
            .values(status="submitted")
        )
    with pytest.raises(DBAPIError, match="the entity's sales are submitted"):
        write(engine, user(engine, CONTROLLER), "50", month=2)


def test_closed_months_take_no_sales(engine: Engine) -> None:
    plan_sales(engine)
    with unit_of_work(engine, system(engine)) as conn:
        conn.execute(
            update(planning_round)
            .where(planning_round.c.version_id == round_id(engine))
            .values(actuals_through=date(2026, 3, 1))
        )
    with pytest.raises(DBAPIError, match="the month is closed"):
        write(engine, user(engine, CONTROLLER), "100", month=2)
    write(engine, user(engine, CONTROLLER), "100", month=4)


def test_one_value_per_cell_with_blank_dimensions(engine: Engine) -> None:
    """The grain treats a blank dimension as a value: a second row for the same cell is refused."""
    plan_sales(engine)
    write(engine, user(engine, CONTROLLER), "100")
    with pytest.raises(DBAPIError, match="uq_fact_sales_grain"):
        write(engine, user(engine, CONTROLLER), "200")


# --- The sheet through the API --------------------------------------------------------------------

SETUP = "/api/rounds/B2026/setup"
SHEET = "/api/versions/B2026/sales/entities/DE"


def sales_on(client: TestClient, **settings: object) -> None:
    setup = client.get(SETUP).json()["setup"]
    setup["sales"] = {
        "entities": ["DE"],
        "outer": "customer",
        "inner": "business_line",
        "figures": ["sales", "order_intake"],
        **settings,
    }
    response = client.put(SETUP, json=setup)
    assert response.status_code == 200, response.text


def lines(grid: dict[str, object]) -> dict[str, dict[str, object]]:
    return {
        f"{r['code']}/{r['inner_code']}": r
        for r in grid["rows"]  # type: ignore[attr-defined]
        if r["kind"] == "line"
    }


def edit(client: TestClient, figure: str, *edits: dict[str, object]) -> dict[str, object]:
    response = client.post(f"{SHEET}/edits", json={"figure": figure, "edits": list(edits)})
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


def test_the_setup_turns_sales_on_with_its_entities(client: TestClient) -> None:
    assert client.get("/api/versions/B2026/sales/entities").json() == []
    sales_on(client)
    assert client.get(SETUP).json()["setup"]["sales"] == {
        "entities": ["DE"],
        "outer": "customer",
        "inner": "business_line",
        "figures": ["sales", "order_intake"],
        "detail_rule": "share",
        "detail_value": "80.00",
        "spread": "even",
        "profile_code": None,
        "comparisons": [
            {"kind": "prior_year_actuals", "version_code": None, "note": None, "through": None}
        ],
    }
    assert client.get("/api/versions/B2026/sales/entities").json() == [
        {"code": "DE", "name": "Nordwerk DE", "status": "not_started", "can_write": True}
    ]


def test_the_sheet_shows_customers_with_their_business_lines(client: TestClient) -> None:
    sales_on(client, detail_rule="all", detail_value=None)
    grid = client.get(f"{SHEET}/grid").json()
    assert (grid["figure"], grid["outer"], grid["inner"]) == ("sales", "customer", "business_line")
    # Customers by prior-year sales, the largest first, each with its business lines.
    assert [(r["kind"], r["code"], r["inner_code"]) for r in grid["rows"]] == [
        ("group", "K1", None),
        ("line", "K1", "NEWP"),
        ("group", "K2", None),
        ("line", "K2", "SPA"),
        ("group", "-NEW", None),
        ("line", "-NEW", "NEWP"),
        ("line", "-NEW", "SPA"),
    ]
    assert lines(grid)["K1/NEWP"]["comparisons"] == [["1000.00"] * 12]
    intake = client.get(f"{SHEET}/grid?figure=order_intake").json()
    assert lines(intake)["K1/NEWP"]["comparisons"] == [["12000.00"] + [None] * 11]


def test_a_year_total_spreads_evenly_and_undo_restores(client: TestClient) -> None:
    sales_on(client)
    blank = [None] * 12
    grid = edit(
        client,
        "sales",
        {"outer_code": "K2", "inner_code": "SPA", "value": "600", "expected": blank},
        {"outer_code": "K1", "inner_code": "NEWP", "month": 0, "value": "500", "expected": blank},
    )
    assert (grid["spread"], grid["profile_name"]) == ("even", None)
    assert [c["value"] for c in lines(grid)["K2/SPA"]["plan"]] == ["50.00"] * 12
    assert lines(grid)["K1/NEWP"]["plan"][0]["value"] == "500.00"
    assert grid["status"] == "in_progress"
    undone = client.post(f"{SHEET}/undo", json={"figure": "sales", "batch_id": grid["batch_id"]})
    assert undone.status_code == 200, undone.text
    assert all(c["value"] is None for r in lines(undone.json()).values() for c in r["plan"])


def test_a_year_total_spreads_like_last_year_evenly_without_actuals(client: TestClient) -> None:
    sales_on(client, spread="actuals")
    blank = [None] * 12
    grid = edit(
        client,
        "sales",
        {"outer_code": "K2", "inner_code": "SPA", "value": "600", "expected": blank},
        {"outer_code": "-NEW", "inner_code": "SPA", "value": "1200", "expected": blank},
    )
    # All in March, as last year; the other months take 0, as a spread on any sheet does.
    assert [c["value"] for c in lines(grid)["K2/SPA"]["plan"]] == (
        ["0.00", "0.00", "600.00"] + ["0.00"] * 9
    )
    assert [c["value"] for c in lines(grid)["-NEW/SPA"]["plan"]] == ["100.00"] * 12


def test_a_year_total_spreads_by_a_profile_kept_while_used(client: TestClient) -> None:
    profile = {
        "code": "Q4",
        "name": "Q4 peak",
        "entered_as": "relative",
        "values": [0] * 9 + [1] * 3,
    }
    assert client.post("/api/profiles", json=profile).status_code == 200
    setup = client.get(SETUP).json()["setup"]
    setup["sales"] = {"entities": ["DE"], "outer": "customer", "figures": ["sales"]}
    setup["sales"]["spread"] = "profile"
    assert client.put(SETUP, json=setup).status_code == 422  # without a profile
    sales_on(client, spread="profile", profile_code="Q4")
    grid = edit(
        client,
        "sales",
        {"outer_code": "K2", "inner_code": "SPA", "value": "600", "expected": [None] * 12},
    )
    assert (grid["spread"], grid["profile_name"]) == ("profile", "Q4 peak")
    assert [c["value"] for c in lines(grid)["K2/SPA"]["plan"]] == ["0.00"] * 9 + ["200.00"] * 3
    response = client.delete("/api/profiles/Q4")
    assert response.status_code == 422 and "used by round B2026" in response.text


def test_a_stale_cell_is_a_conflict(client: TestClient) -> None:
    sales_on(client)
    blank = [None] * 12
    edit(
        client,
        "sales",
        {"outer_code": "K1", "inner_code": "NEWP", "month": 0, "value": "1", "expected": blank},
    )
    response = client.post(
        f"{SHEET}/edits",
        json={
            "figure": "sales",
            "edits": [
                {
                    "outer_code": "K1",
                    "inner_code": "NEWP",
                    "month": 0,
                    "value": "2",
                    "expected": blank,
                }
            ],
        },
    )
    assert response.status_code == 409
    assert response.json() == [{"line": "K1/NEWP", "month": 0}]


def test_submit_locks_the_sheet_and_approve_follows(client: TestClient, engine: Engine) -> None:
    sales_on(client)
    de = ids(engine)[(ENTITY, "DE")]
    with unit_of_work(engine, system(engine)) as conn:
        conn.execute(
            insert(planner_grant).values(
                module=MODULE_SALES, member_id=de, user_id=user(engine, NOBODY).user_id
            )
        )
    from .conftest import login

    login(client, NOBODY)
    act = client.post(
        "/api/versions/B2026/sales/workflow", json={"action": "submit", "entities": ["DE"]}
    )
    assert act.json() == ["DE"]
    grid = client.get(f"{SHEET}/grid").json()
    assert (grid["status"], grid["lock_reason"], grid["can_recall"]) == (
        "submitted",
        "the entity's sales are submitted",
        True,
    )
    refused = client.post(
        "/api/versions/B2026/sales/workflow", json={"action": "approve", "entities": ["DE"]}
    )
    assert refused.status_code == 403 and "sales you plan" in refused.text
    login(client, CONTROLLER)
    approved = client.post(
        "/api/versions/B2026/sales/workflow", json={"action": "approve", "entities": ["DE"]}
    )
    assert approved.json() == ["DE"]


def test_lines_change_only_without_plan_values(client: TestClient) -> None:
    sales_on(client)
    edit(
        client,
        "sales",
        {
            "outer_code": "K1",
            "inner_code": "NEWP",
            "month": 0,
            "value": "1",
            "expected": [None] * 12,
        },
    )
    setup = client.get(SETUP).json()["setup"]
    setup["sales"]["inner"] = None
    response = client.put(SETUP, json=setup)
    assert response.status_code == 422 and "clear them before changing" in response.text


# --- Customers in detail, added lines, prospects ------------------------------------------------


def shape(grid: dict[str, object]) -> list[tuple[str, str, str | None]]:
    return [(r["kind"], r["code"], r["inner_code"]) for r in grid["rows"]]  # type: ignore[attr-defined]


def test_customers_outside_the_detail_rule_are_summed_on_other_customers(
    client: TestClient,
) -> None:
    sales_on(client)  # 80 % of last year's sales: K1 (12,000 of 12,300) alone
    grid = client.get(f"{SHEET}/grid").json()
    assert shape(grid) == [
        ("group", "K1", None),
        ("line", "K1", "NEWP"),
        ("group", "-OTHER", None),
        ("line", "-OTHER", "SPA"),
        ("group", "-NEW", None),
        ("line", "-NEW", "NEWP"),
        ("line", "-NEW", "SPA"),
    ]
    assert lines(grid)["-OTHER/SPA"]["comparisons"][0][2] == "300.00"  # K2's March


def test_every_customer_in_detail(client: TestClient) -> None:
    sales_on(client, detail_rule="all", detail_value=None)
    codes = {r["code"] for r in client.get(f"{SHEET}/grid").json()["rows"]}
    assert codes == {"K1", "K2", "-NEW"}


def test_a_lifted_customer_leaves_other_customers(client: TestClient) -> None:
    sales_on(client)
    lifted = client.post(f"{SHEET}/lines", json={"outer_code": "K2", "inner_code": "SPA"})
    assert lifted.status_code == 200, lifted.text
    assert ("line", "K2", "SPA") in shape(lifted.json())
    assert "-OTHER" not in {r["code"] for r in lifted.json()["rows"]}
    removed = client.post(f"{SHEET}/lines/remove", json={"outer_code": "K2", "inner_code": "SPA"})
    assert ("line", "-OTHER", "SPA") in shape(removed.json())


def test_a_prospect_is_a_new_customer_on_its_own_line(client: TestClient) -> None:
    sales_on(client)
    response = client.post(
        f"{SHEET}/prospects", json={"name": "Kestrel Foods", "other_code": "NEWP"}
    )
    assert response.status_code == 200, response.text
    grid = response.json()
    prospect = next(r for r in grid["rows"] if r["kind"] == "group" and r["code"].startswith("P-"))
    assert (prospect["code"], prospect["name"]) == ("P-0001", "Kestrel Foods")
    assert ("line", "P-0001", "NEWP") in shape(grid)
    refused = client.post(f"{SHEET}/prospects", json={"name": "No line"})
    assert refused.status_code == 422 and "business line" in refused.text


def test_a_forecast_carries_the_lines_and_the_open_months_values(client: TestClient) -> None:
    sales_on(client)
    blank = [None] * 12
    client.post(f"{SHEET}/prospects", json={"name": "Kestrel Foods", "other_code": "NEWP"})
    edit(
        client,
        "sales",
        {"outer_code": "K1", "inner_code": "NEWP", "value": "1200", "expected": blank},
        {"outer_code": "P-0001", "inner_code": "NEWP", "value": "600", "expected": blank},
    )
    forecast = {
        "name": "Forecast 2026",
        "kind": "forecast",
        "fiscal_year": 2026,
        "copy_from": R,
        "actuals_through": "2026-06-01",
    }
    made = client.post(
        "/api/rounds",
        json={**forecast, "code": "F2026", "carry": {"values": True, "uplift": "10"}},
    )
    assert made.status_code == 200, made.text
    grid = client.get("/api/versions/F2026/sales/entities/DE/grid").json()
    # Closed months are actuals; the open ones carry the budget's values, raised by 10 %.
    carried = lines(grid)
    assert [c["value"] for c in carried["K1/NEWP"]["plan"]][6:] == ["110.00"] * 6
    assert [c["value"] for c in carried["P-0001/NEWP"]["plan"]][6:] == ["55.00"] * 6
    assert carried["P-0001/NEWP"]["added"] is True
    created = client.get("/api/rounds/F2026/setup").json()["created"]
    assert created["sales"] == 12
    # Without the sheets and the values, the prospect's line and the values stay behind.
    made = client.post(
        "/api/rounds", json={**forecast, "code": "F2026B", "carry": {"sheets": False}}
    )
    assert made.status_code == 200, made.text
    grid = client.get("/api/versions/F2026B/sales/entities/DE/grid").json()
    assert "P-0001/NEWP" not in lines(grid)
    assert all(c["value"] is None for r in lines(grid).values() for c in r["plan"][6:])


def test_the_sheet_compares_with_other_rounds_and_the_year_to_date(
    client: TestClient, engine: Engine
) -> None:
    sales_on(client)
    blank = [None] * 12
    edit(
        client,
        "sales",
        {"outer_code": "K1", "inner_code": "NEWP", "value": "1200", "expected": blank},
    )
    m = ids(engine)
    with unit_of_work(engine, system(engine)) as conn:
        conn.execute(
            insert(fact_sales).values(
                version_id=actuals_version_id(conn),
                layer_id=BASE_LAYER,
                measure_id=AMOUNT,
                figure="sales",
                period=date(2026, 1, 1),
                dim_entity=m[(ENTITY, "DE")],
                dim_business_line=m[(BUSINESS_LINE, "NEWP")],
                dim_customer=m[(CUSTOMER, "K1")],
                amount=Decimal(70),
            )
        )
    forecast = {"code": "F2026", "name": "Forecast 2026", "kind": "forecast", "fiscal_year": 2026}
    made = client.post(
        "/api/rounds",
        json={
            **forecast,
            "copy_from": R,
            "carry": {"values": True},
            "actuals_through": "2026-06-01",
        },
    )
    assert made.status_code == 200, made.text
    # Set up like the budget: its columns, and the budget as one more.
    grid = client.get("/api/versions/F2026/sales/entities/DE/grid").json()
    assert [c["kind"] for c in grid["comparisons"]] == ["prior_year_actuals", "version"]
    assert lines(grid)["K1/NEWP"]["comparisons"][1] == ["100.00"] * 12

    f_setup = client.get("/api/rounds/F2026/setup").json()["setup"]
    f_setup["sales"]["comparisons"] = [
        {"kind": "actuals", "note": "Booked through June"},
        {"kind": "version", "version_code": R},
    ]
    assert client.put("/api/rounds/F2026/setup", json=f_setup).status_code == 200
    grid = client.get("/api/versions/F2026/sales/entities/DE/grid").json()
    ytd = grid["comparisons"][0]
    assert (ytd["label"], ytd["note"], ytd["actuals_until"], ytd["partial"]) == (
        "YTD Jun 2026",
        "Booked through June",
        "2026-01-01",
        True,
    )
    assert lines(grid)["K1/NEWP"]["comparisons"][0] == ["70.00"] + [None] * 11

    # A forecast compared reads as its year: actuals in its closed months, then its own values.
    b_setup = client.get(SETUP).json()["setup"]
    b_setup["sales"]["comparisons"] = [{"kind": "version", "version_code": "F2026"}]
    assert client.put(SETUP, json=b_setup).status_code == 200
    grid = client.get(f"{SHEET}/grid").json()
    assert grid["comparisons"][0]["label"] == "Forecast 2026"
    assert lines(grid)["K1/NEWP"]["comparisons"][0] == ["70.00"] + [None] * 5 + ["100.00"] * 6
    # No projection on the sales sheet.
    b_setup["sales"]["comparisons"] = [{"kind": "projection"}]
    refused = client.put(SETUP, json=b_setup)
    assert refused.status_code != 200 and "projection" in refused.text


def test_the_sheet_compares_with_last_years_plan(client: TestClient) -> None:
    sales_on(client)
    blank = [None] * 12
    edit(
        client,
        "sales",
        {"outer_code": "K1", "inner_code": "NEWP", "value": "1200", "expected": blank},
    )
    made = client.post(
        "/api/rounds",
        json={
            "code": "B2027",
            "name": "Budget 2027",
            "kind": "budget",
            "fiscal_year": 2027,
            "copy_from": R,
        },
    )
    assert made.status_code == 200, made.text
    # Last year's budget, month by month on this year's months, beside last year's actuals.
    grid = client.get("/api/versions/B2027/sales/entities/DE/grid").json()
    assert [(c["kind"], c["label"]) for c in grid["comparisons"]] == [
        ("prior_year_actuals", "Actual 2026"),
        ("version", "Budget 2026"),
    ]
    assert grid["periods"][0] == "2027-01-01"
    # No 2026 actuals here, so no customer is planned one by one in 2027: K1's budget is on
    # Other customers.
    assert lines(grid)["-OTHER/NEWP"]["comparisons"][1] == ["100.00"] * 12


def test_controllers_name_an_entitys_sales_planners(client: TestClient) -> None:
    sales_on(client)
    added = client.post("/api/responsibilities/sales/DE/planners", json={"login": NOBODY})
    assert added.status_code == 200, added.text
    found = {r["code"]: r for r in client.get("/api/responsibilities/sales").json()}
    assert found["DE"]["planners"] == [NOBODY]
    from .conftest import login

    login(client, NOBODY)
    assert [u["code"] for u in client.get("/api/versions/B2026/sales/entities").json()] == ["DE"]
    assert client.get("/api/me").json()["reads_sales"] is True
    assert client.get("/api/responsibilities/sales").status_code == 403
    login(client, CONTROLLER)
    client.delete(f"/api/responsibilities/sales/DE/planners/{NOBODY}")
    login(client, NOBODY)
    assert client.get("/api/versions/B2026/sales/entities").json() == []


# --- Status and Overview -------------------------------------------------------------------------


def test_status_lists_each_entitys_sales(client: TestClient) -> None:
    sales_on(client)
    edit(
        client,
        "sales",
        {
            "outer_code": "K1",
            "inner_code": "NEWP",
            "month": 0,
            "value": "1",
            "expected": [None] * 12,
        },
    )
    rows = client.get("/api/versions/B2026/sales/status").json()["rows"]
    assert [(r["kind"], r["code"], r["status"], r["actions"]) for r in rows] == [
        ("entity", "DE", "in_progress", ["submit"])
    ]
    assert rows[0]["history"][0]["kind"] == "start"
    assert rows[0]["no_approver"] is False


def test_the_overview_sums_the_sheets_against_last_year(client: TestClient) -> None:
    sales_on(client, detail_rule="all", detail_value=None)
    edit(
        client,
        "sales",
        {"outer_code": "K1", "inner_code": "NEWP", "value": "15000", "expected": [None] * 12},
    )
    o = client.get("/api/versions/B2026/sales/overview").json()
    assert (o["figure"], o["by"], o["dimensions"]) == (
        "sales",
        "customer",
        ["customer", "business_line"],
    )
    k1 = next(r for r in o["rows"] if r["code"] == "K1")
    assert (k1["prior"], k1["plan"], k1["deviation"], k1["percent"]) == (
        "12000.00",
        "15000.00",
        "3000.00",
        "25.0",
    )
    assert k1["shares"] == [
        {
            "code": "DE",
            "name": "Nordwerk DE",
            "prior": "12000.00",
            "plan": "15000.00",
            "deviation": "3000.00",
        }
    ]
    assert o["entities"] == [
        {"code": "DE", "name": "Nordwerk DE", "status": "in_progress", "actions": ["submit"]}
    ]
    by_line = client.get("/api/versions/B2026/sales/overview?by=business_line&entity=DE").json()
    assert by_line["rows"][0]["code"] == "NEWP" and by_line["total"]["plan"] == "15000.00"
    assert client.get("/api/versions/B2026/sales/overview?by=product").status_code == 404
    assert client.get("/api/versions/B2026/sales/overview?entity=CH").status_code == 404


def test_closing_and_back_to_setup_count_the_sales(client: TestClient) -> None:
    sales_on(client)
    edit(
        client,
        "sales",
        {
            "outer_code": "K1",
            "inner_code": "NEWP",
            "month": 0,
            "value": "1",
            "expected": [None] * 12,
        },
    )
    back = client.post("/api/versions/B2026/status", json={"status": "setup"})
    assert back.status_code == 422 and "the sales of DE are already being planned" in back.text
    closed = client.post("/api/versions/B2026/status", json={"status": "closed"})
    assert closed.status_code == 409 and "the sales of DE aren't approved" in closed.text


# --- Publishing -----------------------------------------------------------------------------------


def test_a_publish_writes_the_sales_and_their_dimensions(
    client: TestClient, migrated: Settings
) -> None:
    from planlayer.store.output import (
        create_output_engine,
        dim_customer,
        dim_entity,
        fact_plan_sales,
    )

    from .test_publish import P, preview, run

    sales_on(client, detail_rule="all", detail_value=None)
    edit(
        client,
        "sales",
        {"outer_code": "K1", "inner_code": "NEWP", "value": "1200", "expected": [None] * 12},
    )
    assert preview(client, "approved")["sales_rows"] == 0  # DE's sales aren't approved
    p = preview(client, "all")
    assert p["sales_rows"] == 12
    assert p["sales_changed"] is True
    assert run(client, p, "all").status_code == 200  # type: ignore[attr-defined]
    assert preview(client, "all")["sales_changed"] is False

    output = create_output_engine(migrated)
    with output.connect() as conn:
        rows = conn.execute(select(fact_plan_sales).order_by(fact_plan_sales.c.period)).all()
        assert len(rows) == 12
        first = rows[0]._mapping
        assert (
            first["entity_code"],
            first["figure"],
            first["customer_code"],
            first["business_line_code"],
            first["product_code"],
            first["country_code"],
            first["amount"],
            first["status"],
            first["origin"],
        ) == ("DE", "sales", "K1", "NEWP", "-", "-", Decimal("100.00"), "in_progress", "plan")
        assert (
            conn.execute(
                select(dim_customer.c.name).where(dim_customer.c.code == "-OTHER")
            ).scalar()
            == "Other customers"
        )
        assert conn.execute(select(dim_entity.c.name).where(dim_entity.c.code == "DE")).scalar()
        view = conn.exec_driver_sql(
            f"SELECT entity_name, business_line_name FROM {migrated.output_schema}.v_plan_sales"
            " LIMIT 1"
        ).one()
        assert view[0] == "Nordwerk DE" and view[1]
    output.dispose()
    file = client.get(f"{P}/export.csv", params={"scope": "all", "table": "sales"})
    assert file.status_code == 200 and file.text.count("\n") == 13  # a header and 12 rows


def test_a_forecasts_closed_months_publish_the_actuals(client: TestClient, engine: Engine) -> None:
    from dataclasses import replace

    from planlayer.rounds import get_round
    from planlayer.sales.published import sales_rows

    sales_on(client)
    m = ids(engine)
    with unit_of_work(engine, system(engine)) as conn:
        for customer, amount in (("K1", "70"), ("K2", "30")):
            conn.execute(
                insert(fact_sales).values(
                    version_id=actuals_version_id(conn),
                    layer_id=BASE_LAYER,
                    measure_id=AMOUNT,
                    figure="sales",
                    period=date(2026, 1, 1),
                    dim_entity=m[(ENTITY, "DE")],
                    dim_business_line=m[(BUSINESS_LINE, "SPA")],
                    dim_customer=m[(CUSTOMER, customer)],
                    dim_product=None,
                    amount=Decimal(amount),
                )
            )
        r = replace(get_round(conn, R), actuals_through=date(2026, 1, 1))
        rows = [row for row in sales_rows(conn, r, "all") if row.origin == "actual"]
    assert [(row.key[4], row.key[3], row.amount) for row in rows] == [
        ("K1", "SPA", Decimal("70.00")),
        ("K2", "SPA", Decimal("30.00")),
    ]


# --- Home -----------------------------------------------------------------------------------------


def test_home_lists_the_sales_planned_and_to_approve(client: TestClient, engine: Engine) -> None:
    from .conftest import login

    sales_on(client)
    de = ids(engine)[(ENTITY, "DE")]
    with unit_of_work(engine, system(engine)) as conn:
        conn.execute(
            insert(planner_grant).values(
                module=MODULE_SALES, member_id=de, user_id=user(engine, NOBODY).user_id
            )
        )
    login(client, NOBODY)
    work = client.get("/api/home").json()["rounds"]
    assert [(w["round"]["code"], [e["code"] for e in w["entities"]]) for w in work] == [
        ("B2026", ["DE"])
    ]
    act = {"action": "submit", "entities": ["DE"]}
    assert client.post("/api/versions/B2026/sales/workflow", json=act).status_code == 200

    login(client, CONTROLLER)
    home = client.get("/api/home").json()
    assert home["rounds"][0]["sales_to_approve"] == 1
    assert home["rounds"][0]["entities"] == []  # a controller plans no entity's sales
    reject = {"action": "reject", "entities": ["DE"], "comment": "Too low"}
    assert client.post("/api/versions/B2026/sales/workflow", json=reject).status_code == 200

    login(client, NOBODY)
    entity = client.get("/api/home").json()["rounds"][0]["entities"][0]
    assert (entity["status"], entity["returned"]["how"], entity["returned"]["comment"]) == (
        "in_progress",
        "rejected",
        "Too low",
    )


def test_two_dim_sheet_handles_empty_entity_null_inner_actuals_and_one_dim_comparison(
    client: TestClient, engine: Engine
) -> None:
    from .conftest import login

    login(client, CONTROLLER)
    # 1) Synced sales_actuals has K2/SPA with product=NULL: drops NULL inner on 2D sheet.
    sales_on(client, outer="business_line", inner="product")
    r = client.get("/api/versions/B2026/sales/entities/DE/grid")
    assert r.status_code == 200
    assert all(row["inner_code"] is not None for row in r.json()["rows"] if row["kind"] == "line")

    # 2) Empty entity on 2D sheet with outer="customer" must not emit (New customers, None).
    with unit_of_work(engine, system(engine)) as conn:
        conn.execute(
            insert(member).values(dim_id=ENTITY, code="CH", name="Nordwerk CH", is_group=False)
        )
    sales_on(client, outer="customer", inner="business_line", entities=["DE", "CH"])
    r = client.get("/api/versions/B2026/sales/entities/CH/grid")
    assert r.status_code == 200 and r.json()["rows"] == []

    # 3) Comparing a 2D round against a 1D round skips the 1D round's NULL-inner rows cleanly.
    sales_on(client, outer="business_line", inner=None, entities=["DE"])
    e = {"outer_code": "NEWP", "month": 0, "value": "500", "expected": [None] * 12}
    assert (
        client.post(
            "/api/versions/B2026/sales/entities/DE/edits",
            json={"figure": "sales", "edits": [e]},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/rounds",
            json={"code": "B2027", "name": "Budget 2027", "kind": "budget", "fiscal_year": 2027},
        ).status_code
        == 200
    )
    setup27 = client.get("/api/rounds/B2027/setup").json()["setup"]
    setup27["sales"] = {
        "entities": ["DE"],
        "outer": "business_line",
        "inner": "product",
        "figures": ["sales"],
        "comparisons": [{"kind": "version", "version_code": "B2026"}],
    }
    assert client.put("/api/rounds/B2027/setup", json=setup27).status_code == 200
    r = client.get("/api/versions/B2027/sales/entities/DE/grid")
    assert r.status_code == 200


def test_other_customers_forecast_total_and_prior_year_spread(
    client: TestClient, engine: Engine
) -> None:
    from .conftest import login

    login(client, CONTROLLER)
    # K1 has 12,000 in 2025, K2 has 300 in March 2025 only -> top 1 puts K2 under -OTHER.
    # 1) spread="actuals": typing 600 on -OTHER/SPA puts all 600 in March (K2's only prior month).
    sales_on(
        client,
        outer="customer",
        inner="business_line",
        detail_rule="top",
        detail_value="1",
        spread="actuals",
    )
    e = {"outer_code": "-OTHER", "inner_code": "SPA", "value": "600", "expected": [None] * 12}
    grid = edit(client, "sales", e)
    months = [c["value"] for c in lines(grid)["-OTHER/SPA"]["plan"]]  # type: ignore[index]
    assert months[2] == "600.00" and all(m == "0.00" for i, m in enumerate(months) if i != 2)

    # 2) Forecast with Jan closed and 100 actual on K2/SPA in Jan 2026:
    # typing year total 1200 on -OTHER/SPA spreads 1100 across the 11 open months.
    m = ids(engine)
    with unit_of_work(engine, system(engine)) as conn:
        conn.execute(
            insert(fact_sales).values(
                version_id=actuals_version_id(conn),
                layer_id=BASE_LAYER,
                measure_id=AMOUNT,
                figure="sales",
                period=date(2026, 1, 1),
                dim_entity=m[(ENTITY, "DE")],
                dim_business_line=m[(BUSINESS_LINE, "SPA")],
                dim_customer=m[(CUSTOMER, "K2")],
                amount=Decimal("100.00"),
            )
        )
    assert (
        client.post(
            "/api/rounds",
            json={
                "code": "F2026",
                "name": "Forecast 2026",
                "kind": "forecast",
                "fiscal_year": 2026,
            },
        ).status_code
        == 200
    )
    setup = client.get("/api/rounds/F2026/setup").json()["setup"]
    setup["actuals_through"] = "2026-01-01"
    setup["sales"] = {
        "entities": ["DE"],
        "outer": "customer",
        "inner": "business_line",
        "figures": ["sales"],
        "detail_rule": "top",
        "detail_value": "1",
        "spread": "even",
    }
    assert client.put("/api/rounds/F2026/setup", json=setup).status_code == 200
    res = client.post(
        "/api/versions/F2026/sales/entities/DE/edits",
        json={"figure": "sales", "edits": [{**e, "value": "1200"}]},
    )
    assert res.status_code == 200, res.text
    f_months = [c["value"] for c in lines(res.json())["-OTHER/SPA"]["plan"]]  # type: ignore[index]
    assert f_months[0] == "100.00"
    assert sum(Decimal(v) for v in f_months[1:] if v is not None) == Decimal("1100.00")


def test_changing_sales_dimensions_or_turning_sales_off_clears_added_lines(
    client: TestClient,
) -> None:
    from .conftest import login

    login(client, CONTROLLER)
    # 1) Add a 1D line, then switch to 2D: orphaned (outer, None) line is cleared, sheet loads.
    sales_on(client, outer="business_line", inner=None)
    add = client.post(f"{SHEET}/lines", json={"figure": "sales", "outer_code": "SPA"})
    assert add.status_code == 200, add.text
    sales_on(client, outer="business_line", inner="product")
    r = client.get(f"{SHEET}/grid")
    assert r.status_code == 200
    assert all(row["inner_code"] is not None for row in r.json()["rows"] if row["kind"] == "line")

    # 2) Add a 2D line, disable the entity, then turn sales off cleanly.
    add2 = client.post(
        f"{SHEET}/lines", json={"figure": "sales", "outer_code": "SPA", "inner_code": "P1-1"}
    )
    assert add2.status_code == 200, add2.text
    sales_on(client, outer="business_line", inner="product", entities=[])
    setup = client.get(SETUP).json()["setup"]
    setup["sales"] = None
    assert client.put(SETUP, json=setup).status_code == 200


def test_advancing_actuals_through_clears_sales_values(client: TestClient, engine: Engine) -> None:
    from .conftest import login

    login(client, CONTROLLER)
    assert (
        client.post(
            "/api/rounds",
            json={
                "code": "F2026",
                "name": "Forecast 2026",
                "kind": "forecast",
                "fiscal_year": 2026,
            },
        ).status_code
        == 200
    )
    setup = client.get("/api/rounds/F2026/setup").json()["setup"]
    setup["sales"] = {
        "entities": ["DE"],
        "outer": "business_line",
        "inner": None,
        "figures": ["sales"],
    }
    assert client.put("/api/rounds/F2026/setup", json=setup).status_code == 200
    assert client.post("/api/versions/F2026/status", json={"status": "open"}).status_code == 200
    edits = [
        {"outer_code": "NEWP", "month": 0, "value": "100", "expected": [None] * 12},
        {"outer_code": "NEWP", "month": 1, "value": "200", "expected": [None] * 12},
    ]
    assert (
        client.post(
            "/api/versions/F2026/sales/entities/DE/edits", json={"figure": "sales", "edits": edits}
        ).status_code
        == 200
    )
    # Closing Jan on an open round asks to clear DE's Jan sales cell first.
    setup = client.get("/api/rounds/F2026/setup").json()["setup"]
    setup["actuals_through"] = "2026-01-01"
    ask = client.put("/api/rounds/F2026/setup", json=setup)
    assert ask.status_code == 409 and ask.json()["cells"] == 1
    assert ask.json()["cost_centers"][0]["code"] == "DE"
    # Confirming clears Jan in fact_sales while keeping Feb.
    ok = client.put("/api/rounds/F2026/setup", params={"clear_values": "true"}, json=setup)
    assert ok.status_code == 200, ok.text
    with unit_of_work(engine, system(engine)) as conn:
        vid = conn.execute(select(version.c.version_id).where(version.c.code == "F2026")).scalar()
        periods = list(
            conn.execute(
                select(fact_sales.c.period).where(fact_sales.c.version_id == vid)
            ).scalars()
        )
    assert periods == [date(2026, 2, 1)]


def test_undo_after_dimension_change_is_refused(client: TestClient) -> None:
    from .conftest import login

    login(client, CONTROLLER)
    sales_on(client, outer="business_line", inner=None)
    added = edit(
        client,
        "sales",
        {"outer_code": "NEWP", "month": 0, "value": "100", "expected": [None] * 12},
    )
    ver = lines(added)["NEWP/None"]["plan"][0]["row_version"]  # type: ignore[index]
    cleared = edit(
        client,
        "sales",
        {"outer_code": "NEWP", "month": 0, "value": None, "expected": [ver] + [None] * 11},
    )
    sales_on(client, outer="business_line", inner="product")
    undone = client.post(f"{SHEET}/undo", json={"figure": "sales", "batch_id": cleared["batch_id"]})
    assert undone.status_code == 422
    assert client.get(f"{SHEET}/grid").status_code == 200


def test_sales_setting_rejects_null_detail_value_for_share_and_top(
    client: TestClient, engine: Engine
) -> None:
    from planlayer.store.schema import sales_setting

    sales_on(client)
    with (
        pytest.raises(DBAPIError, match="ck_sales_setting_detail"),
        unit_of_work(engine, system(engine)) as conn,
    ):
        conn.execute(
            update(sales_setting)
            .where(sales_setting.c.version_id == round_id(engine))
            .values(detail_rule="share", detail_value=None)
        )


def test_sales_validation_rejects_empty_workflow_oversized_top_and_unplanned_figure(
    client: TestClient, engine: Engine
) -> None:
    from .conftest import login

    login(client, CONTROLLER)
    sales_on(client, figures=["sales"], outer="customer", inner="business_line")
    # 1) Empty workflow entities returns 422 instead of 500.
    empty = client.post(
        "/api/versions/B2026/sales/workflow", json={"action": "submit", "entities": []}
    )
    assert empty.status_code == 422

    # 2) detail_value past numeric(6, 2) for "top" returns 422 instead of 500.
    setup = client.get(SETUP).json()["setup"]
    setup["sales"]["detail_rule"] = "top"
    setup["sales"]["detail_value"] = "10000"
    assert client.put(SETUP, json=setup).status_code == 422

    # 3) Unplanned figure on add_prospect returns 404 without creating the prospect.
    bad = client.post(
        f"{SHEET}/prospects",
        json={"figure": "order_intake", "name": "Ghost Co", "other_code": "SPA"},
    )
    assert bad.status_code == 404
    with unit_of_work(engine, system(engine)) as conn:
        prospects = conn.execute(
            select(func.count()).where(member.c.dim_id == CUSTOMER, member.c.name == "Ghost Co")
        ).scalar_one()
    assert prospects == 0


def test_disabled_approvers_excluded_and_closed_round_disallows_recall(
    client: TestClient, engine: Engine
) -> None:
    from planlayer.store.schema import app_user, approver_assignment

    from .conftest import APPROVER, login

    login(client, CONTROLLER)
    sales_on(client)
    de = ids(engine)[(ENTITY, "DE")]
    with unit_of_work(engine, system(engine)) as conn:
        conn.execute(
            insert(planner_grant).values(
                module=MODULE_SALES, member_id=de, user_id=user(engine, CONTROLLER).user_id
            )
        )
        conn.execute(
            insert(planner_grant).values(
                module=MODULE_SALES, member_id=de, user_id=user(engine, NOBODY).user_id
            )
        )
        conn.execute(
            insert(approver_assignment).values(
                module=MODULE_SALES, member_id=de, user_id=user(engine, APPROVER).user_id
            )
        )
        conn.execute(update(app_user).where(app_user.c.login == APPROVER).values(disabled=True))
    # Disabled approver must not appear in approvers or clear no_approver.
    row = client.get("/api/versions/B2026/sales/status").json()["rows"][0]
    assert row["approvers"] == [] and row["no_approver"] is True

    # Submitted entity on a closed round cannot be recalled.
    login(client, NOBODY)
    assert (
        client.post(
            "/api/versions/B2026/sales/workflow", json={"action": "submit", "entities": ["DE"]}
        ).status_code
        == 200
    )
    login(client, CONTROLLER)
    assert (
        client.post(
            "/api/versions/B2026/status", json={"status": "closed", "unapproved_ok": True}
        ).status_code
        == 200
    )
    login(client, NOBODY)
    assert client.get(f"{SHEET}/grid").json()["can_recall"] is False
