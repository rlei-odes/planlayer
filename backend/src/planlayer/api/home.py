"""The start page's endpoint (ADR 0021): the user's tasks and the cost centers they plan."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from planlayer import capex, checklist, home, jobs, notes, pay_key, workforce
from planlayer.access import AccessError
from planlayer.api.auth import CurrentUser, engine_of, settings_of
from planlayer.api.planning import ReturnedOut, Version, version_out
from planlayer.api.settings import JobRunOut, connections, run_out
from planlayer.api.workforce import TransferOut, transfer_out
from planlayer.domain.workflow import Status

router = APIRouter(prefix="/api")


class MyCostCenterOut(BaseModel):
    code: str
    name: str
    status: Status
    overdue: bool
    sheets: list[Literal["capacity", "workforce", "personnel", "planning"]]
    returned: ReturnedOut | None = None  # rejected or reopened, until the next submit


class MyEntityOut(BaseModel):
    """An entity whose sales the user plans (ADR 0043)."""

    code: str
    name: str
    status: Status
    overdue: bool
    returned: ReturnedOut | None = None


class RoundWorkOut(BaseModel):
    round: Version
    cost_centers: list[MyCostCenterOut]
    to_approve: int  # submitted cost centers the user approves
    counts: dict[Status, int] | None  # controllers and viewers: the round's statuses
    # HR (ADR 0022): cost centers with small groups, and submitted ones waiting for the review.
    small_groups: list[str]
    to_review: list[str]
    # Personnel costs in the round: whether HR released pay to its readers; null without them.
    pay_released: bool | None
    # HR's next step (ADR 0024): release access, then hand pay over; and what is left to hand.
    pay_step: Literal["release", "hand_over"] | None
    to_hand_over: list[str]
    to_confirm: int = 0  # capex: open investments the user confirms (ADR 0028)
    # Controllers (ADR 0044): investments and goals of the year before not settled yet.
    to_settle: int = 0
    goals_to_settle: int = 0
    # Sales (ADR 0043): the entities whose sales the user plans; submitted ones they approve.
    entities: list[MyEntityOut] = []
    sales_to_approve: int = 0


class SetupStepOut(BaseModel):
    step: checklist.Step
    done: bool
    optional: bool  # may wait: the schedules and the pay key
    later: bool  # an optional step the admins put off
    tab: str | None = None  # where Open lands, when that depends on the state


class SetupLaterIn(BaseModel):
    later: bool


class HomeOut(BaseModel):
    # Open note tasks assigned to the user, transfers for them to decide, and rounds with cost
    # centers waiting for their approval: the start page's task list, one entry each.
    tasks: int
    transfers: list[TransferOut]
    rounds: list[RoundWorkOut]
    # Scheduled jobs whose latest run stopped or failed (ADR 0039): admins, and controllers for
    # the sync and the checks.
    jobs: list[JobRunOut] = []
    # Admins: the installation's setup steps while one is open; null once all are done.
    setup: list[SetupStepOut] | None = None
    # HR: the server has a pay key nobody in HR confirmed keeping a copy of (ADR 0029).
    pay_key_copy: bool = False
    # Controllers: the round to set up investment types in, while only the default exists.
    capex_types: str | None = None


@router.get("/home")
def start(request: Request, user: CurrentUser) -> HomeOut:
    engine = engine_of(request)
    transfers = workforce.my_transfers(engine, user)
    note_tasks = notes.my_notes(engine, user).tasks
    decide = sum(1 for t in transfers if t.status == "proposed" and t.can_decide)
    work = home.my_work(engine, user, date.today())
    alerts = jobs.alerts(engine, user)
    setup = None
    if user.is_admin:
        steps = checklist.items(
            engine,
            user,
            settings_of(request),
            lambda: all(c.ok for c in connections(request, user)),
        )
        if any(s.open for s in steps):
            setup = [
                SetupStepOut(
                    step=s.step, done=s.done, optional=s.optional, later=s.later, tab=s.tab
                )
                for s in steps
            ]
    key_copy = False
    if user.is_hr:
        key = pay_key.status(engine, user)
        key_copy = key.set and not key.copied
    capex_types = capex.types_to_set_up(engine, user)
    return HomeOut(
        setup=setup,
        pay_key_copy=key_copy,
        capex_types=capex_types,
        tasks=len(alerts)
        + (setup is not None)
        + key_copy
        + (capex_types is not None)
        + note_tasks
        + decide
        + sum(1 for w in work if w.to_approve)
        + sum(1 for w in work if w.small_groups or w.to_review)
        + sum(1 for w in work if w.pay_step)
        + sum(1 for w in work if w.to_confirm)
        + sum(1 for w in work if w.to_settle or w.goals_to_settle)
        + sum(1 for w in work if w.sales_to_approve),
        transfers=[transfer_out(t) for t in transfers],
        rounds=[
            RoundWorkOut(
                round=version_out(w.round),
                cost_centers=[
                    MyCostCenterOut(
                        code=c.code,
                        name=c.name,
                        status=c.status,
                        overdue=c.overdue,
                        sheets=c.sheets,
                        returned=None
                        if c.returned is None
                        else ReturnedOut(
                            how=c.returned.how,
                            by=c.returned.by,
                            at=c.returned.at,
                            comment=c.returned.comment,
                        ),
                    )
                    for c in w.cost_centers
                ],
                to_approve=w.to_approve,
                counts=w.counts,
                small_groups=w.small_groups,
                to_review=w.to_review,
                pay_released=w.pay_released,
                pay_step=w.pay_step,
                to_hand_over=w.to_hand_over,
                to_confirm=w.to_confirm,
                to_settle=w.to_settle,
                goals_to_settle=w.goals_to_settle,
                entities=[
                    MyEntityOut(
                        code=e.code,
                        name=e.name,
                        status=e.status,
                        overdue=e.overdue,
                        returned=None
                        if e.returned is None
                        else ReturnedOut(
                            how=e.returned.how,
                            by=e.returned.by,
                            at=e.returned.at,
                            comment=e.returned.comment,
                        ),
                    )
                    for e in w.entities
                ],
                sales_to_approve=w.sales_to_approve,
            )
            for w in work
        ],
        jobs=[run_out(a) for a in alerts],
    )


@router.put("/setup/{step}/later", responses={403: {}, 422: {}})
def setup_later(
    request: Request, user: CurrentUser, step: checklist.Step, body: SetupLaterIn
) -> None:
    """Put an optional setup step off, so Home stops asking for it; or ask for it again."""
    try:
        checklist.set_later(engine_of(request), user, step, body.later)
    except AccessError as e:
        raise HTTPException(403, str(e)) from None
    except checklist.ChecklistError as e:
        raise HTTPException(422, str(e)) from None
