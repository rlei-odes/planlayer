"""Publishing (ADR 0011): files, preview, run into the output schema, refusal, republish.

The ``client`` fixture's output schema is the test's own; CC1 has synced actuals, the round
B2026 is open and the controller is logged in.
"""

import csv
import io
import zipfile
from collections.abc import Iterator
from dataclasses import replace
from decimal import Decimal

import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, Table, event, select

from planlayer import access, publish
from planlayer.api.download import attachment
from planlayer.config import Settings
from planlayer.store.db import create_app_engine as create_engine_for
from planlayer.store.output import (
    create_output_engine,
    dim_account,
    dim_activity_type,
    dim_business_line,
    dim_capex_type,
    dim_cost_center,
    dim_country,
    dim_customer,
    dim_entity,
    dim_product,
    dim_staff_category,
    dim_staff_type,
    dim_version,
    dim_work_center,
    fact_plan_capacity,
    fact_plan_capex,
    fact_plan_cash_out,
    fact_plan_cost_center,
    fact_plan_workforce,
)

from .conftest import BLANK, CONTROLLER, OWNER, URL, limited_controller, login, versions_of

P = "/api/rounds/B2026"


@pytest.fixture
def output(migrated: Settings) -> Iterator[Engine]:
    e = create_output_engine(migrated)
    yield e
    e.dispose()


def plan_cc1(client: TestClient, value: str = "1200") -> None:
    edit = {"account_code": "6000", "month": None, "value": value, "expected": BLANK}
    assert client.post(f"{URL}/edits", json={"edits": [edit]}).status_code == 200


def act(client: TestClient, action: str, cc: str = "CC1", comment: str | None = None) -> None:
    body = {"action": action, "cost_centers": [cc], "comment": comment}
    assert client.post("/api/versions/B2026/workflow", json=body).status_code == 200


def preview(client: TestClient, scope: str = "approved") -> dict:  # type: ignore[type-arg]
    return client.get(f"{P}/publish/preview", params={"scope": scope}).json()  # type: ignore[no-any-return]


def run(client: TestClient, p: dict, scope: str = "approved") -> object:  # type: ignore[type-arg]
    return client.post(f"{P}/publish", json={"scope": scope, "fingerprint": p["fingerprint"]})


def test_preview_run_and_repeat(client: TestClient, output: Engine) -> None:
    plan_cc1(client)
    assert preview(client)["rows"] == 0  # nothing approved yet
    act(client, "submit")
    act(client, "approve")
    p = preview(client)
    assert (p["rows"], p["added"], p["changed"], p["removed"]) == (12, 12, 0, 0)
    assert p["cost_centers"] == [
        {"code": "CC1", "added": 12, "changed": 0, "removed": 0, "unchanged": 0}
    ]
    done = run(client, p).json()  # type: ignore[attr-defined]
    assert done["added"] == 12
    with output.connect() as conn:
        rows = conn.execute(select(fact_plan_cost_center)).all()
        dims = conn.execute(select(dim_cost_center.c.code, dim_cost_center.c.level_1_code)).all()
    assert len(rows) == 12 and {r.status for r in rows} == {"approved"}
    assert sum(r.amount for r in rows) == Decimal("1200.00")
    assert ("CC1", "NW") in [tuple(d) for d in dims]
    again = preview(client)
    assert (again["added"], again["changed"], again["unchanged"]) == (0, 0, 12)
    history = client.get(f"{P}/publish/runs").json()
    assert history[0]["added"] == 12 and history[0]["finished_at"] is not None


def test_run_refuses_when_something_changed(client: TestClient) -> None:
    plan_cc1(client)
    p = preview(client, "all")
    grid = client.get(f"{URL}/grid").json()
    edit = {"account_code": "6000", "month": 0, "value": "1", "expected": versions_of(grid, "6000")}
    client.post(f"{URL}/edits", json={"edits": [edit]})
    response = run(client, p, "all")
    assert response.status_code == 409  # type: ignore[attr-defined]
    assert "preview again" in response.json()["detail"]  # type: ignore[attr-defined]
    assert run(client, preview(client, "all"), "all").status_code == 200  # type: ignore[attr-defined]


def test_approved_only_removes_reopened_cost_centers(client: TestClient) -> None:
    plan_cc1(client)
    act(client, "submit")
    act(client, "approve")
    run(client, preview(client))
    act(client, "reopen", comment="restated")
    p = preview(client)
    assert (p["removed"], p["rows"]) == (12, 0)
    assert p["changes"][0]["kind"] == "removed" and p["changes"][0]["new"] is None
    whole = preview(client, "all")
    assert (whole["changed"], whole["unchanged"]) == (12, 0)  # the status changed


def test_cost_centers_not_planned_are_not_published(client: TestClient) -> None:
    # Their values stay, read only, but leave the output: approved before or not.
    plan_cc1(client)
    act(client, "submit")
    act(client, "approve")
    assert preview(client)["rows"] == 12
    off = client.post("/api/versions/B2026/cost-centers/CC1/enabled", json={"enabled": False})
    assert off.status_code == 200
    assert (preview(client)["rows"], preview(client, "all")["rows"]) == (0, 0)


def test_files(client: TestClient) -> None:
    plan_cc1(client, "12")
    text = client.get(f"{P}/export.csv", params={"scope": "all"})
    assert text.headers["content-disposition"] == 'attachment; filename="B2026-all.csv"'
    rows = list(csv.DictReader(io.StringIO(text.text)))
    assert len(rows) == 12 and rows[0]["amount"] == "1.00" and rows[0]["status"] == "in_progress"
    table = pq.read_table(io.BytesIO(client.get(f"{P}/export.parquet?scope=all").content))
    assert table.num_rows == 12 and str(table.schema.field("amount").type) == "decimal128(18, 2)"
    assert client.get(f"{P}/export.csv").text.strip().count("\n") == 0  # approved only: header


def test_downloads_hold_what_a_publish_writes(client: TestClient, output: Engine) -> None:
    """Every published table but the amounts (test_files) as a download: the same rows as the
    output, but the run's time and id."""
    from .test_workforce import mode

    assert mode(client, "positions") == 200
    assert client.post("/api/versions/B2026/workforce/CC1/hr").status_code == 200
    plan_cc1(client)
    assert run(client, preview(client, "all"), "all").status_code == 200  # type: ignore[attr-defined]

    def rows(table: Table, records: list[dict]) -> list[tuple]:  # type: ignore[type-arg]
        names = [c.name for c in table.columns if c.name not in publish.RUN_COLUMNS]
        return sorted(tuple(str(r[n]) for n in names) for r in records)

    def published(table: Table) -> list[dict]:  # type: ignore[type-arg]
        with output.connect() as conn:
            return [dict(r._mapping) for r in conn.execute(select(table))]

    for name, table in (
        ("workforce", fact_plan_workforce),
        ("hours", fact_plan_capacity),
        ("investments", fact_plan_capex),
        ("cash_out", fact_plan_cash_out),
    ):
        file = client.get(f"{P}/export.parquet", params={"scope": "all", "table": name})
        assert file.status_code == 200, name
        got = pq.read_table(io.BytesIO(file.content)).to_pylist()
        assert rows(table, got) == rows(table, published(table)), name
    assert published(fact_plan_workforce)  # the comparison above compared rows

    zipped = client.get(f"{P}/export.csv", params={"scope": "all", "table": "master_data"})
    assert zipped.headers["content-disposition"] == (
        'attachment; filename="B2026-master-data-csv.zip"'
    )
    with zipfile.ZipFile(io.BytesIO(zipped.content)) as z:
        files = {n: list(csv.DictReader(io.StringIO(z.read(n).decode()))) for n in z.namelist()}
    dims = (dim_version, dim_cost_center, dim_account, dim_work_center, dim_activity_type,
            dim_staff_type, dim_staff_category, dim_capex_type, dim_entity, dim_business_line,
            dim_customer, dim_product, dim_country)  # fmt: skip
    assert sorted(files) == sorted(f"{t.name}.csv" for t in dims)
    for table in dims:
        # CSV holds text; a blank is an empty string, a flag True or False.
        expected = [{k: "" if v is None else v for k, v in r.items()} for r in published(table)]
        assert rows(table, files[f"{table.name}.csv"]) == rows(table, expected), table.name
    zipped = client.get(f"{P}/export.parquet", params={"scope": "all", "table": "master_data"})
    with zipfile.ZipFile(io.BytesIO(zipped.content)) as z:
        for table in dims:
            got = pq.read_table(io.BytesIO(z.read(f"{table.name}.parquet"))).to_pylist()
            assert rows(table, got) == rows(table, published(table)), table.name


def test_republish_all(client: TestClient, migrated: Settings, output: Engine) -> None:
    from planlayer.store.db import create_app_engine

    plan_cc1(client)
    run(client, preview(client, "all"), "all")
    with output.begin() as conn:
        conn.execute(fact_plan_cost_center.delete())
    engine = create_app_engine(migrated)
    codes = publish.republish_all(
        engine, output, migrated.output_schema, access.system_user(engine)
    )
    engine.dispose()
    assert codes == ["B2026"]
    with output.connect() as conn:
        assert len(conn.execute(select(fact_plan_cost_center)).all()) == 12


def test_only_controllers(client: TestClient) -> None:
    login(client, OWNER)
    assert client.get(f"{P}/publish/preview").status_code == 403
    assert client.get(f"{P}/export.csv").status_code == 403


def test_published_signs_follow_the_convention(
    client: TestClient, migrated: Settings, output: Engine
) -> None:
    """ADR 0019: amount stays natural-positive; amount_signed follows the convention by role."""
    plan_cc1(client)
    p = preview(client, "all")
    assert run(client, p, "all").status_code == 200  # type: ignore[attr-defined]
    with output.connect() as conn:
        t = fact_plan_cost_center
        amount, sign = conn.execute(
            select(t.c.amount, t.c.amount_signed).where(t.c.account_code == "6000")
        ).first()  # type: ignore[misc]
        roles = dict(conn.execute(select(dim_account.c.code, dim_account.c.role)).all())
    assert (amount, sign) == (Decimal("100.00"), Decimal("100.00"))  # ledger: costs debit +
    assert (roles["6000"], roles["4900"], roles["A"]) == ("cost", "credit", None)

    # Only an admin sets the convention; it applies from the next run, which the preview shows.
    assert client.put("/api/settings/signs", json={"convention": "result"}).status_code == 403
    engine = create_engine_for(migrated)
    system = access.system_user(engine)
    access.create_user(
        engine, replace(system, is_admin=True), "adm@x.example", "Adm", is_admin=True
    )
    engine.dispose()
    login(client, "adm@x.example")
    settings = client.get("/api/settings/signs").json()
    assert (settings["convention"], settings["credit_accounts"]) == ("ledger", 1)
    assert [c["code"] for c in settings["credits"]] == ["4900"]
    response = client.put("/api/settings/signs", json={"convention": "result"})
    assert response.status_code == 200 and response.json()["convention"] == "result"
    login(client, CONTROLLER)
    p = preview(client, "all")
    assert (p["changed"], p["unchanged"]) == (12, 0)
    assert run(client, p, "all").status_code == 200  # type: ignore[attr-defined]
    with output.connect() as conn:
        sign = conn.execute(select(t.c.amount_signed).where(t.c.account_code == "6000")).scalar()
    assert sign == Decimal("-100.00")  # result: costs reduce the result


def test_a_controller_limited_to_a_division_publishes_the_whole_round(
    client: TestClient, migrated: Settings, output: Engine
) -> None:
    """Publishing replaces the round's rows in the output: it reads every cost center, not only
    those the controller's own rights reach."""
    plan_cc1(client)
    engine = create_engine_for(migrated)
    limited = limited_controller(engine)
    done = publish.run(engine, output, migrated.output_schema, limited, "B2026", "all", None)
    engine.dispose()
    assert done.rows == 12
    with output.connect() as conn:
        assert len(conn.execute(select(fact_plan_cost_center)).all()) == 12


def test_a_preview_of_a_current_output_changes_nothing_there(
    client: TestClient, migrated: Settings, output: Engine
) -> None:
    """DDL takes locks that wait on BI queries: once the output is as this release has it, a
    preview only reads."""
    plan_cc1(client)
    run(client, preview(client, "all"), "all")
    statements: list[str] = []

    def seen(_c: object, _cur: object, statement: str, *_: object) -> None:
        statements.append(statement.lstrip().split()[0].upper())

    event.listen(output, "before_cursor_execute", seen)
    try:
        engine = create_engine_for(migrated)
        controller = replace(access.system_user(engine), is_controller=True)
        publish.preview(engine, output, migrated.output_schema, controller, "B2026", "all")
        engine.dispose()
    finally:
        event.remove(output, "before_cursor_execute", seen)
    assert statements and not {"ALTER", "CREATE", "DROP"} & set(statements)


def test_a_download_name_with_any_character() -> None:
    assert attachment('Ü "x"\r\n.csv') == {
        "Content-Disposition": 'attachment; filename="___x___.csv"; '
        "filename*=UTF-8''%C3%9C%20%22x%22%0D%0A.csv"
    }
