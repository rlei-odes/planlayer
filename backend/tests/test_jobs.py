"""Scheduled jobs (ADR 0039): schedules, claiming a due time once, a sync that stops on what a
person would be asked about, failures recorded, and one sync at a time."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine, func, select, text

from planlayer import access, jobs, rounds, sync
from planlayer.access import AccessError, User
from planlayer.adapters.source import PostgresSource, create_source
from planlayer.api.app import create_app
from planlayer.config import Settings
from planlayer.store.db import create_app_engine
from planlayer.store.schema import job_run

from .conftest import TEST_DATABASE_URL, login, run_sync

ADMIN, CONTROLLER, NOBODY = "admin@x.example", "ctrl@x.example", "bob@x.example"
SAVED = datetime(2027, 3, 10, 10, 0, tzinfo=UTC)  # when the schedules are saved
NEXT = datetime(2027, 3, 11, 6, 0, tzinfo=UTC)  # the first due time after that, at 06:00 UTC


class Slice:
    def __init__(self, settings: Settings, engine: Engine, source: PostgresSource) -> None:
        self.settings, self.engine, self.source = settings, engine, source
        system = access.system_user(engine)
        access.create_user(engine, replace(system, is_admin=True), ADMIN, "Admin", is_admin=True)
        access.create_user(
            engine, replace(system, is_admin=True), CONTROLLER, "Ctrl", is_controller=True
        )
        access.create_user(engine, replace(system, is_admin=True), NOBODY, "Bob")
        # The default window is 2025 to 2026, the years round B2026 compares with.
        rounds.create_round(engine, system, "B2026", "Budget 2026", "budget", 2026)
        # The daily checks are on by default; these tests are about the sync and the backup
        # (test_invariants has the checks' job).
        jobs.set_schedule(
            engine, self.user(ADMIN), settings, "check", False, "daily", time(5), "UTC", now=SAVED
        )

    def user(self, login: str) -> User:
        with self.engine.connect() as conn:
            return access.user_by_login(conn, login)

    def schedule(self, job: jobs.Job, settings: Settings | None = None) -> None:
        jobs.set_schedule(
            self.engine,
            self.user(ADMIN),
            settings or self.settings,
            job,
            True,
            "daily",
            time(6),
            "UTC",
            now=SAVED,
        )

    def tick(self, now: datetime, settings: Settings | None = None) -> list[jobs.Job]:
        return jobs.tick(self.engine, settings or self.settings, self.source, now)


@pytest.fixture
def jobs_slice(migrated: Settings, source_schema: str) -> Iterator[Slice]:
    run_sync(migrated, source_schema)
    engine, source = create_app_engine(migrated), create_source(migrated)
    try:
        yield Slice(migrated, engine, source)
    finally:
        engine.dispose()
        source.dispose()


def count(settings: Settings, table: str) -> int:
    """Every row, as the superuser: row-level security keeps actuals from the app's users."""
    assert TEST_DATABASE_URL
    admin = create_engine(TEST_DATABASE_URL)
    try:
        with admin.connect() as conn:
            return int(
                conn.execute(
                    text(f'SELECT count(*) FROM "{settings.app_schema}".{table}')
                ).scalar_one()
            )
    finally:
        admin.dispose()


def test_only_admins_set_schedules(jobs_slice: Slice) -> None:
    s = jobs_slice
    with pytest.raises(AccessError):
        jobs.set_schedule(
            s.engine, s.user(CONTROLLER), s.settings, "sync", True, "daily", time(6), "UTC"
        )
    with pytest.raises(jobs.JobError, match="unknown time zone"):
        jobs.set_schedule(
            s.engine, s.user(ADMIN), s.settings, "sync", True, "daily", time(6), "Nowhere"
        )
    with pytest.raises(jobs.JobError, match="PLANLAYER_BACKUP_DATABASE_URL"):
        s.schedule("backup")  # the test server has no backup role


def test_a_due_time_runs_once_never_one_passed_before_saving(jobs_slice: Slice) -> None:
    s = jobs_slice
    s.schedule("sync")
    assert s.tick(SAVED) == []  # 06:00 today had passed when it was saved
    assert s.tick(NEXT - timedelta(seconds=1)) == []
    synced = count(s.settings, "sync_run")
    assert s.tick(NEXT) == ["sync"]
    assert s.tick(NEXT + timedelta(minutes=5)) == []  # claimed already
    assert count(s.settings, "sync_run") == synced + 1
    [run] = jobs.runs(s.engine, s.user(ADMIN))
    assert (run.job, run.due, run.outcome) == ("sync", NEXT, "done")
    assert run.message is not None and "actual cells" in run.message
    # Missed while no server ran: the latest due time runs once at the next check.
    assert s.tick(NEXT + timedelta(days=3, hours=2)) == ["sync"]
    assert s.tick(NEXT + timedelta(days=3, hours=3)) == []
    schedule = next(x for x in jobs.schedules(s.engine, s.user(ADMIN), now=NEXT) if x.job == "sync")
    assert schedule.next_due == NEXT + timedelta(days=1)


def test_a_time_with_seconds_counts_from_its_minute(jobs_slice: Slice) -> None:
    """Saved at 06:00:15 for 06:00:30: stored as 06:00, which had passed, so not due today."""
    s = jobs_slice
    saved = NEXT + timedelta(seconds=15)
    jobs.set_schedule(
        s.engine, s.user(ADMIN), s.settings, "sync", True, "daily", time(6, 0, 30), "UTC",
        now=saved,
    )  # fmt: skip
    assert s.tick(saved + timedelta(seconds=30)) == []


def test_a_scheduled_sync_stops_on_a_year_the_source_no_longer_delivers(
    jobs_slice: Slice, source_schema: str
) -> None:
    s = jobs_slice
    assert TEST_DATABASE_URL
    admin = create_engine(TEST_DATABASE_URL)
    with admin.begin() as conn:
        conn.execute(text(f"DELETE FROM {source_schema}.v_gl_actuals_natural"))
    admin.dispose()
    stored = count(s.settings, "fact_cost_center")
    s.schedule("sync")
    assert s.tick(NEXT) == ["sync"]
    [run] = jobs.runs(s.engine, s.user(ADMIN))
    assert run.outcome == "stopped"
    assert run.message is not None and "no actuals for 2025" in run.message
    assert count(s.settings, "fact_cost_center") == stored  # nothing written
    # Home tells the admin and the controller, nobody else.
    assert [a.outcome for a in jobs.alerts(s.engine, s.user(ADMIN))] == ["stopped"]
    assert [a.job for a in jobs.alerts(s.engine, s.user(CONTROLLER))] == ["sync"]
    assert jobs.alerts(s.engine, s.user(NOBODY)) == []


def test_a_failed_job_is_recorded_and_the_next_one_runs(jobs_slice: Slice, tmp_path: Path) -> None:
    s = jobs_slice
    broken = s.settings.model_copy(
        update={
            "backup_database_url": SecretStr(
                "postgresql+psycopg://nobody:hunter2@127.0.0.1:1/none"
            ),
            "backup_dir": tmp_path,
        }
    )
    s.schedule("backup", broken)
    s.schedule("sync")
    assert sorted(s.tick(NEXT, broken)) == ["backup", "sync"]
    found = {r.job: r for r in jobs.runs(s.engine, s.user(ADMIN))}
    assert found["sync"].outcome == "done"
    assert found["backup"].outcome == "failed"
    assert found["backup"].message and "hunter2" not in found["backup"].message
    assert [a.job for a in jobs.alerts(s.engine, s.user(ADMIN))] == ["backup"]
    assert jobs.alerts(s.engine, s.user(CONTROLLER)) == []  # backups are the admin's


def test_one_sync_at_a_time(jobs_slice: Slice) -> None:
    s = jobs_slice
    with s.engine.connect() as other, other.begin():
        other.execute(select(func.pg_advisory_xact_lock(*sync.sync_lock(other))))
        with pytest.raises(sync.SyncError, match="another sync is running"):
            sync.run(s.engine, s.source, access.system_user(s.engine))
        # Scheduled, it stops and says why.
        s.schedule("sync")
        assert s.tick(NEXT) == ["sync"]
    [run] = jobs.runs(s.engine, s.user(ADMIN))
    assert (run.outcome, run.message) == (
        "stopped",
        "another sync is running; try again when it is done",
    )


def test_an_unfinished_run_is_marked_failed(jobs_slice: Slice) -> None:
    s = jobs_slice
    with jobs_slice.engine.begin() as conn:
        conn.execute(
            job_run.insert().values(job="backup", due=SAVED, started_at=SAVED - timedelta(days=1))
        )
    s.tick(SAVED)
    [run] = jobs.runs(s.engine, s.user(ADMIN))
    assert (run.outcome, run.message) == ("failed", "did not finish")


def test_schedules_api(jobs_slice: Slice) -> None:
    with TestClient(create_app(jobs_slice.settings)) as c:
        login(c, CONTROLLER)
        assert c.get("/api/settings/schedules").status_code == 403
        login(c, ADMIN)
        body = c.get("/api/settings/schedules").json()
        assert [x["job"] for x in body["schedules"]] == ["sync", "check", "backup"]
        assert body["backup_configured"] is False and body["runs"] == []
        put = {"enabled": True, "days": "weekdays", "at": "05:30", "time_zone": "Europe/Zurich"}
        saved = c.put("/api/settings/schedules/sync", json=put)
        assert saved.status_code == 200, saved.text
        sync_row = saved.json()["schedules"][0]
        assert (sync_row["enabled"], sync_row["at"], sync_row["changed_by"]) == (
            True,
            "05:30:00",
            ADMIN,
        )
        assert sync_row["next_due"] is not None
        refused = c.put("/api/settings/schedules/backup", json=put)
        assert refused.status_code == 422
        assert c.put("/api/settings/schedules/nope", json=put).status_code == 422
        assert c.get("/api/home").json()["jobs"] == []


def test_actuals_in_ledger_signs_are_flagged_and_stop_a_scheduled_sync(
    jobs_slice: Slice, source_schema: str
) -> None:
    s = jobs_slice
    assert sync.plan(s.engine, s.source).warnings == []
    assert TEST_DATABASE_URL
    admin = create_engine(TEST_DATABASE_URL)
    with admin.begin() as conn:  # 7000 as a revenue account, delivered debit positive
        conn.execute(
            text(
                f"UPDATE {source_schema}.v_accounts SET account_type = 'revenue' "
                "WHERE account_code = '7000'"
            )
        )
        conn.execute(
            text(
                f"UPDATE {source_schema}.v_gl_actuals_natural SET amount_eur = -amount_eur "
                "WHERE gl_account = '7000'"
            )
        )
    admin.dispose()
    [warning] = sync.plan(s.engine, s.source).warnings
    assert warning.startswith("Actuals look like ledger signs: the revenue accounts total -20.00.")
    s.schedule("sync")
    assert s.tick(NEXT) == ["sync"]
    [run] = jobs.runs(s.engine, s.user(ADMIN))
    assert run.outcome == "stopped" and run.message and "ledger signs" in run.message


def test_a_sync_run_says_what_changed() -> None:
    unchanged = sync.SyncResult(300, 71077, [], 3.6)
    assert jobs.sync_message(unchanged) == (
        "300 members (none new or changed); 71077 actual cells replaced in 4 s"
    )
    changed = sync.SyncResult(302, 71100, [], 0.2, new=2, changed=1)
    assert jobs.sync_message(changed) == (
        "302 members (2 new, 1 changed); 71100 actual cells replaced in 1 s"
    )
