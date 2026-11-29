"""An overloaded database refuses a request as busy instead of holding it without end
(store/db.py): a statement past the server's lock timeout is cancelled, rolled back and
answered 503."""

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from planlayer.api.app import BUSY, create_app
from planlayer.config import Settings

from .conftest import BLANK, CONTROLLER, TEST_DATABASE_URL, URL, login, plan, versions_of


def test_an_edit_waiting_past_the_lock_timeout_is_refused_as_busy(
    client: TestClient, migrated: Settings
) -> None:
    edit = {"account_code": "6000", "month": 0, "value": "10", "expected": BLANK}
    grid = client.post(f"{URL}/edits", json={"edits": [edit]}).json()
    again = {
        "account_code": "6000",
        "month": 0,
        "value": "20",
        "expected": versions_of(grid, "6000"),
    }

    quick = migrated.model_copy(update={"db_lock_timeout": 1})
    holder = create_engine(TEST_DATABASE_URL or "")
    with TestClient(create_app(quick)) as busy, holder.connect() as other:
        login(busy, CONTROLLER)
        # Another transaction holds the sheet's cells, as a long save would.
        other.execute(text(f"SELECT 1 FROM {migrated.app_schema}.fact_cost_center FOR UPDATE"))
        response = busy.post(f"{URL}/edits", json={"edits": [again]})
        assert response.status_code == 503
        assert response.json() == {"detail": BUSY}
        other.rollback()
        # Once the lock is gone, the same edit goes through: nothing of the refused one stayed.
        response = busy.post(f"{URL}/edits", json={"edits": [again]})
        assert response.status_code == 200
        assert plan(response.json(), "6000")[0] == "20.00"
    holder.dispose()
