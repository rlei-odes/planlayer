"""Scheduled jobs (ADR 0039): the sync, the backup and the invariant checks (F-07) at a time of
day, run by the server.

A thread in the server process checks every ``TICK_SECONDS`` which enabled job is due. It claims
a due time by moving the schedule's ``last_due`` forward in its own transaction, so of several
servers (or a restart mid-check) exactly one runs it; a due time missed while no server ran is
run once at the next check. Every run is recorded with its outcome: done, stopped (a sync with
something a person would be asked about, written nothing) or failed (an error, also in the
server log); the checks stop when one finds a problem. Jobs write as the system user (ADR 0009).
"""

import logging
import threading
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any, Literal, cast

from sqlalchemy import Connection, Engine, Row, func, insert, select, update

from planlayer import backup, invariants, sync
from planlayer.access import User, system_user
from planlayer.adapters.source import SourceAdapter
from planlayer.config import Settings
from planlayer.domain.schedule import Days, ScheduleError, last_due, next_due, zone
from planlayer.store.db import create_app_engine
from planlayer.store.schema import check_run, job_run, job_schedule, sync_run
from planlayer.store.uow import unit_of_work
from planlayer.texts import tr

log = logging.getLogger(__name__)

Job = Literal["sync", "backup", "check"]
Outcome = Literal["done", "stopped", "failed"]
JOBS: tuple[Job, ...] = ("sync", "backup", "check")
TICK_SECONDS = 30
# A run without an outcome after this long did not finish: its server stopped mid-run.
UNFINISHED = timedelta(hours=12)
MESSAGE_LENGTH = 2000


class JobError(ValueError):
    """A schedule that can't be saved as it is."""


@dataclass(frozen=True)
class Schedule:
    job: Job
    enabled: bool
    days: Days
    at: time
    time_zone: str
    changed_by: str | None
    changed_at: datetime | None
    next_due: datetime | None  # None while disabled


@dataclass(frozen=True)
class Run:
    job: Job
    due: datetime
    started_at: datetime
    finished_at: datetime | None
    outcome: Outcome | None  # None while it runs
    message: str | None


def backup_configured(settings: Settings) -> bool:
    return settings.backup_database_url is not None and settings.backup_dir is not None


def schedules(engine: Engine, user: User, now: datetime | None = None) -> list[Schedule]:
    user.require_admin()
    now = now or datetime.now(UTC)
    with unit_of_work(engine, user) as conn:
        rows = conn.execute(select(job_schedule).order_by(job_schedule.c.job.desc())).all()
    return [
        Schedule(
            job=cast(Job, r.job),
            enabled=r.enabled,
            days=cast(Days, r.days),
            at=r.at,
            time_zone=r.time_zone,
            changed_by=r.changed_by,
            changed_at=r.changed_at,
            next_due=next_due(now, cast(Days, r.days), r.at, zone(r.time_zone))
            if r.enabled
            else None,
        )
        for r in rows
    ]


def set_schedule(
    engine: Engine,
    user: User,
    settings: Settings,
    job: Job,
    enabled: bool,
    days: Days,
    at: time,
    time_zone: str,
    now: datetime | None = None,
) -> None:
    """Save a job's schedule. Its first run is the next due time after saving, never one that
    has passed already."""
    user.require_admin()
    now = now or datetime.now(UTC)
    try:
        tz = zone(time_zone)
    except ScheduleError as e:
        raise JobError(str(e)) from None
    if job == "backup" and enabled and not backup_configured(settings):
        raise JobError(
            tr("backups need PLANLAYER_BACKUP_DATABASE_URL and PLANLAYER_BACKUP_DIR at the server")
        )
    at = at.replace(second=0, microsecond=0)  # stored and computed with, both to the minute
    with unit_of_work(engine, user) as conn:
        conn.execute(
            update(job_schedule)
            .where(job_schedule.c.job == job)
            .values(
                enabled=enabled,
                days=days,
                at=at,
                time_zone=time_zone,
                last_due=last_due(now, days, at, tz),
                changed_by=user.login,
                changed_at=func.now(),
            )
        )


def _run(r: Row[Any]) -> Run:
    return Run(
        job=cast(Job, r.job),
        due=r.due,
        started_at=r.started_at,
        finished_at=r.finished_at,
        outcome=cast(Outcome | None, r.outcome),
        message=r.message,
    )


def runs(engine: Engine, user: User, limit: int = 20) -> list[Run]:
    """The latest scheduled runs, newest first."""
    user.require_admin()
    with unit_of_work(engine, user) as conn:
        rows = conn.execute(
            select(job_run).order_by(job_run.c.started_at.desc(), job_run.c.id.desc()).limit(limit)
        ).all()
    return [_run(r) for r in rows]


def alerts(engine: Engine, user: User) -> list[Run]:
    """For Home: an enabled job whose latest scheduled run stopped or failed, until a later run
    is done. Admins see every job; controllers, who sync and fix what the checks find, the sync
    and the checks. A sync run by hand after the stopped one also ends it, and so does a run of
    the checks from the Checks page that finds nothing."""
    jobs = [j for j in JOBS if user.is_admin or (j != "backup" and user.is_controller)]
    if not jobs:
        return []
    found = []
    with unit_of_work(engine, user) as conn:
        enabled = set(
            conn.execute(
                select(job_schedule.c.job).where(
                    job_schedule.c.enabled, job_schedule.c.job.in_(jobs)
                )
            ).scalars()
        )
        for job in [j for j in jobs if j in enabled]:
            r = conn.execute(
                select(job_run)
                .where(job_run.c.job == job, job_run.c.outcome.is_not(None))
                .order_by(job_run.c.started_at.desc(), job_run.c.id.desc())
                .limit(1)
            ).first()
            if r is None or r.outcome == "done":
                continue
            if job == "sync":
                synced_since = conn.execute(
                    select(func.count()).where(sync_run.c.finished_at > r.started_at)
                ).scalar_one()
                if synced_since:
                    continue
            if job == "check" and _checked_clean_since(conn, r.started_at):
                continue
            found.append(_run(r))
    return found


def _checked_clean_since(conn: Connection, since: datetime) -> bool:
    """A run of the checks after ``since`` found nothing (the Checks page's, or a later one)."""
    latest = conn.execute(
        select(check_run.c.results)
        .where(check_run.c.started_at > since)
        .order_by(check_run.c.id.desc())
        .limit(1)
    ).scalar()
    return latest is not None and all(found["count"] == 0 for found in latest)


def check_message(stored: invariants.Stored) -> str:
    """What a run of the checks found: the checks with problems, or that every one holds."""
    broken = [f"{f.name} ({f.count})" for f in stored.found if f.count]
    if not broken:
        return f"all {len(stored.found)} checks hold"
    return "problems: " + ", ".join(broken)


def _short(e: BaseException) -> str:
    """An error as a run's message: its type and first line, without the traceback."""
    first = (str(e).strip().splitlines() or [""])[0]
    return f"{type(e).__name__}: {first}"[:MESSAGE_LENGTH]


def sync_message(done: sync.SyncResult) -> str:
    """What a sync wrote: members are all written again and the window's actual cells replaced,
    so what changed is the members' count of new, changed and gone."""
    counts = [(done.new, "new"), (done.changed, "changed"), (done.gone, "no longer delivered")]
    news = ", ".join(f"{n} {what}" for n, what in counts if n) or "none new or changed"
    return (
        f"{done.members} members ({news}); {done.actual_rows} actual cells replaced"
        f" in {max(1, round(done.seconds))} s"
    )


def _execute(
    job: Job, engine: Engine, settings: Settings, adapter: SourceAdapter
) -> tuple[Outcome, str]:
    system = system_user(engine)
    try:
        match job:
            case "sync":
                done = sync.run_unattended(engine, adapter, system)
                return "done", sync_message(done)
            case "backup":
                return "done", backup.backup(settings, engine).name
            case "check":
                stored = invariants.run_and_record(engine, settings.app_schema, system.login)
                return ("stopped" if stored.problems else "done"), check_message(stored)
    except invariants.ChecksRunning as e:  # someone runs them from the Checks page right now
        return "stopped", str(e)
    except sync.SyncError as e:  # stopped before writing, or another sync was running
        log.warning("scheduled %s stopped: %s", job, e)
        return "stopped", "; ".join(e.problems)[:MESSAGE_LENGTH]
    except Exception as e:  # recorded for the admin and logged with its traceback
        log.exception("scheduled %s failed", job)
        return "failed", _short(e)


def tick(
    engine: Engine, settings: Settings, adapter: SourceAdapter, now: datetime | None = None
) -> list[Job]:
    """Run every enabled job that is due and not claimed yet. Returns the jobs run."""
    now = now or datetime.now(UTC)
    system = system_user(engine)
    ran: list[Job] = []
    with unit_of_work(engine, system) as conn:
        conn.execute(
            update(job_run)
            .where(job_run.c.outcome.is_(None), job_run.c.started_at < now - UNFINISHED)
            .values(outcome="failed", message="did not finish", finished_at=func.now())
        )
        enabled = conn.execute(select(job_schedule).where(job_schedule.c.enabled)).all()
    for s in enabled:
        due = last_due(now, cast(Days, s.days), s.at, zone(s.time_zone))
        if s.last_due is not None and due <= s.last_due:
            continue
        with unit_of_work(engine, system) as conn:
            claimed = conn.execute(
                update(job_schedule)
                .where(
                    job_schedule.c.job == s.job,
                    job_schedule.c.enabled,
                    job_schedule.c.last_due.is_not_distinct_from(s.last_due),
                )
                .values(last_due=due)
                .returning(job_schedule.c.job)
            ).first()
            if claimed is None:  # another server took it, or the schedule changed
                continue
            run_id = conn.execute(
                insert(job_run).values(job=s.job, due=due).returning(job_run.c.id)
            ).scalar_one()
        log.info("scheduled %s due %s: starting", s.job, due.isoformat())
        outcome, message = _execute(cast(Job, s.job), engine, settings, adapter)
        with unit_of_work(engine, system) as conn:
            conn.execute(
                update(job_run)
                .where(job_run.c.id == run_id)
                .values(outcome=outcome, message=message, finished_at=func.clock_timestamp())
            )
        log.info("scheduled %s: %s, %s", s.job, outcome, message)
        ran.append(cast(Job, s.job))
    return ran


class Scheduler:
    """The thread that runs ``tick`` every ``TICK_SECONDS`` while the server runs. An error in
    a check is logged with its traceback and the next check runs as usual. Its engine is its
    own, without the statement timeout of the server's requests: a sync or publish nobody
    waits for may take longer."""

    def __init__(self, settings: Settings, adapter: SourceAdapter) -> None:
        self._engine = create_app_engine(settings)
        self._settings, self._adapter = settings, adapter
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="planlayer-jobs", daemon=True)

    def start(self) -> None:
        self._thread.start()
        log.info("scheduler: checking for due jobs every %d s", TICK_SECONDS)

    def stop(self) -> None:
        """Ends the loop; a job still running is left to finish or to die with the process,
        rolling its transaction back."""
        self._stop.set()
        self._thread.join(timeout=5)
        self._engine.dispose()

    def _loop(self) -> None:
        while not self._stop.wait(TICK_SECONDS):
            try:
                tick(self._engine, self._settings, self._adapter)
            except Exception:
                log.exception("scheduler: the check for due jobs failed")
