"""The Checks page (F-07): the latest run of the invariant checks, and a run on request. For
admins and controllers; a run's lines name cost centers by code, never amounts."""

from datetime import datetime

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from planlayer import invariants
from planlayer.access import User
from planlayer.api.auth import CurrentUser, engine_of, settings_of
from planlayer.texts import tr

router = APIRouter(prefix="/api")


class FoundOut(BaseModel):
    name: str
    rule: str
    hint: str
    count: int
    first: list[str]  # the first problems, up to invariants.LIMIT


class CheckRunOut(BaseModel):
    started_at: datetime
    finished_at: datetime
    by_schedule: bool
    actor: str | None  # who ran them; None for the schedule
    found: list[FoundOut]


def _allowed(user: User) -> None:
    if not (user.is_admin or user.is_controller):
        raise HTTPException(403, tr("only admins and controllers check the data"))


def _out(stored: invariants.Stored) -> CheckRunOut:
    scheduled = stored.actor == "system"
    return CheckRunOut(
        started_at=stored.started_at,
        finished_at=stored.finished_at,
        by_schedule=scheduled,
        actor=None if scheduled else stored.actor,
        found=[
            FoundOut(
                name=tr(f.name), rule=tr(f.rule), hint=tr(f.hint), count=f.count, first=f.first
            )
            for f in stored.found
        ],
    )


@router.get("/checks", responses={403: {}})
def latest(request: Request, user: CurrentUser) -> CheckRunOut | None:
    """The latest run, or nothing before the first."""
    _allowed(user)
    stored = invariants.latest(engine_of(request))
    return None if stored is None else _out(stored)


@router.post("/checks/run", responses={403: {}, 409: {}})
def run(request: Request, user: CurrentUser) -> CheckRunOut:
    """Run every check now and keep the run; refused while another run holds the lock."""
    _allowed(user)
    try:
        stored = invariants.run_and_record(
            engine_of(request), settings_of(request).app_schema, user.login
        )
    except invariants.ChecksRunning as e:
        raise HTTPException(409, str(e)) from None
    return _out(stored)
