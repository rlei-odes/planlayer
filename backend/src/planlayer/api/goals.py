"""Goals and strategic initiatives (ADR 0042): a round's board (the goals of its fiscal year,
the initiatives running in it, the round's investments and the goal each serves), and the writes,
each returning the board. Amounts are decimal strings."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from planlayer import goals, goals_carry, goals_export, number_format
from planlayer.access import AccessError
from planlayer.api.auth import CurrentUser, engine_of
from planlayer.api.download import attachment
from planlayer.api.limits import FEW, MANY, Code, LongText, Name, Number
from planlayer.api.planning import HANDLED, Version, _errors, version_out
from planlayer.sheet import EditError, parse_decimal
from planlayer.slides import goals as goal_slides
from planlayer.texts import tr

router = APIRouter(prefix="/api")

ERRORS: dict[int | str, dict[str, Any]] = {
    401: {},
    403: {},
    404: {},
    409: {"description": "changed by someone else since it was read"},
    422: {},
}
CAUGHT = (*HANDLED, goals.GoalError, goals.GoalConflictError)
Year = Annotated[int, Field(ge=1900, le=2999)]


def _http(e: Exception) -> HTTPException:
    match e:
        case goals.GoalError():
            return HTTPException(422, str(e))
        case goals.GoalConflictError():
            return HTTPException(409, str(e))
    return _errors(e)


class PersonOut(BaseModel):
    login: str
    name: str


class InitiativeOut(BaseModel):
    initiative_id: int
    code: str
    name: str
    description: str | None
    owner: PersonOut | None
    first_year: int
    last_year: int | None
    closed: bool
    row_version: int


class ContributionIO(BaseModel):
    weight: Annotated[int, Field(ge=1, le=3)]  # 1 some, 2 much, 3 most
    initiative_id: int | None = None
    parent_goal_id: int | None = None  # an entity goal


class GoalUnitOut(BaseModel):
    code: str
    name: str
    entity_code: str | None
    can_write: bool
    owner: str | None


class KeyResultIO(BaseModel):
    """A key result, measured (start, target and current value) or estimated (its progress
    typed in percent). Values are decimal strings, blank until measured or estimated."""

    key_result_id: int | None = None  # in a change: an existing one's; None adds it
    kind: goals.KeyResultKind = "measured"
    name: Name
    unit: Annotated[str | None, Field(max_length=40)] = None
    start: Number = "0"
    target: Number | None = None  # measured only
    current: Number | None = None
    estimate: Number | None = None  # estimated only: 0 to 100 (percent)
    due_month: date | None = None
    progress: Number | None = None  # read only: 0 to 1


class CheckInOut(BaseModel):
    at: datetime
    actor: str | None
    status: goals.Status | None
    comment: str | None
    progress: str | None  # 0 to 1
    key_results: list[dict[str, str | None]]  # as written: name, unit, value, target, progress


class CheckInIn(BaseModel):
    comment: LongText | None = None


class GoalOut(BaseModel):
    goal_id: int
    level: Literal["entity", "cost_center"]
    entity_code: str
    cost_center_code: str | None
    kind: goals.Kind
    title: str
    description: str | None
    owner: PersonOut | None
    status: goals.Status | None
    row_version: int
    can_write: bool
    can_delete: bool
    changed_by: str | None
    changed_at: datetime
    contributions: list[ContributionIO]
    investments: list[int]
    amount: str  # the investments serving it, declined ones not counted
    confirmed: str
    key_results: list[KeyResultIO]
    progress: str | None  # 0 to 1: the mean of its measured key results
    check_ins: list[CheckInOut]  # newest first


class GoalInvestmentOut(BaseModel):
    item_id: int
    kind: Literal["line", "project"]
    name: str
    cost_center_code: str
    amount: str
    status: str
    goal_id: int | None
    can_write: bool


class TakenOverOut(BaseModel):
    """An open goal of the previous fiscal year, to keep or discard (ADR 0044)."""

    goal_id: int
    level: Literal["entity", "cost_center"]
    entity_code: str
    cost_center_code: str | None
    kind: goals.Kind
    title: str
    owner: PersonOut | None
    status: goals.Status | None
    progress: str | None
    can_decide: bool


class TakeOverIn(BaseModel):
    keep: bool  # False: discard


class GoalBoardOut(BaseModel):
    round: Version
    on: bool  # goals are turned on for the installation
    controller: bool
    initiatives: list[InitiativeOut]
    entities: list[GoalUnitOut]
    cost_centers: list[GoalUnitOut]
    goals: list[GoalOut]
    investments: list[GoalInvestmentOut]
    people: list[PersonOut]
    taken_over: list[TakenOverOut]  # open goals of the year before, not decided yet


class InitiativeIn(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=30)]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    description: LongText | None = None
    owner: Code | None = None  # login
    first_year: Year
    last_year: Year | None = None
    closed: bool = False
    expected: int | None = None  # the row version read


class GoalIn(BaseModel):
    title: Name
    description: LongText | None = None
    owner: Code | None = None  # login
    kind: goals.Kind = "strategic"
    status: goals.Status | None = None
    contributions: Annotated[list[ContributionIO], FEW] = []
    # A new goal's unit: an entity (entity goal) or a cost center; ignored on a change.
    entity: Code | None = None
    cost_center: Code | None = None
    # The key results in order, replacing the goal's own; left out, they stay as they are.
    key_results: Annotated[list[KeyResultIO], FEW] | None = None
    check_in: CheckInIn | None = None  # recorded after the save
    investments: Annotated[list[int], MANY] | None = None  # linked in the same transaction
    expected: int | None = None


class LinksIn(BaseModel):
    item_ids: Annotated[list[int], MANY]


class GoalsSwitchIO(BaseModel):
    on: bool


def _person(p: goals.Person | None) -> PersonOut | None:
    return None if p is None else PersonOut(login=p.login, name=p.name)


def _contribution(c: goals.Contribution) -> ContributionIO:
    return ContributionIO(
        weight=c.weight, initiative_id=c.initiative_id, parent_goal_id=c.parent_goal_id
    )


def _unit(u: goals.Unit) -> GoalUnitOut:
    return GoalUnitOut(
        code=u.code, name=u.name, entity_code=u.entity_code, can_write=u.can_write, owner=u.owner
    )


def _board(request: Request, user: CurrentUser, code: str) -> GoalBoardOut:
    b = goals.board(engine_of(request), user, code)
    return GoalBoardOut(
        round=version_out(b.round),
        on=b.on,
        controller=b.controller,
        initiatives=[
            InitiativeOut(
                initiative_id=i.initiative_id,
                code=i.code,
                name=i.name,
                description=i.description,
                owner=_person(i.owner),
                first_year=i.first_year,
                last_year=i.last_year,
                closed=i.closed,
                row_version=i.row_version,
            )
            for i in b.initiatives
        ],
        entities=[_unit(u) for u in b.entities],
        cost_centers=[_unit(u) for u in b.cost_centers],
        goals=[
            GoalOut(
                goal_id=g.goal_id,
                level=g.level,
                entity_code=g.entity_code,
                cost_center_code=g.cost_center_code,
                kind=g.kind,
                title=g.title,
                description=g.description,
                owner=_person(g.owner),
                status=g.status,
                row_version=g.row_version,
                can_write=g.can_write,
                can_delete=g.can_delete,
                changed_by=g.changed_by,
                changed_at=g.changed_at,
                contributions=[_contribution(c) for c in g.contributions],
                investments=g.investments,
                amount=f"{g.amount:.2f}",
                confirmed=f"{g.confirmed:.2f}",
                key_results=[
                    KeyResultIO(
                        key_result_id=k.key_result_id,
                        name=k.name,
                        unit=k.unit,
                        kind=k.kind,
                        start=_text(k.start) or "0",
                        target=_text(k.target),
                        current=_text(k.current),
                        estimate=None if k.estimate is None else _text(k.estimate * 100),
                        due_month=k.due_month,
                        progress=_text(k.progress),
                    )
                    for k in g.key_results
                ],
                progress=_text(g.progress),
                check_ins=[
                    CheckInOut(
                        at=c.at,
                        actor=c.actor,
                        status=c.status,
                        comment=c.comment,
                        progress=_text(c.progress),
                        key_results=c.key_results,
                    )
                    for c in g.check_ins
                ],
            )
            for g in b.goals
        ],
        investments=[
            GoalInvestmentOut(
                item_id=i.item_id,
                kind=i.kind,
                name=i.name,
                cost_center_code=i.cost_center_code,
                amount=f"{i.amount:.2f}",
                status=i.status,
                goal_id=i.goal_id,
                can_write=i.can_write,
            )
            for i in b.investments
        ],
        people=[PersonOut(login=p.login, name=p.name) for p in b.people],
        taken_over=[
            TakenOverOut(
                goal_id=t.goal_id,
                level=t.level,
                entity_code=t.entity_code,
                cost_center_code=t.cost_center_code,
                kind=t.kind,
                title=t.title,
                owner=_person(t.owner),
                status=t.status,
                progress=_text(t.progress),
                can_decide=t.can_decide,
            )
            for t in b.taken_over
        ],
    )


@router.get("/rounds/{code}/goals", responses=ERRORS)
def goal_board(request: Request, user: CurrentUser, code: str) -> GoalBoardOut:
    try:
        return _board(request, user, code)
    except CAUGHT as e:
        raise _http(e) from None


def _initiative(body: InitiativeIn) -> goals.InitiativeIn:
    return goals.InitiativeIn(
        body.code,
        body.name,
        body.description,
        body.owner,
        body.first_year,
        body.last_year,
        body.closed,
    )


@router.get("/rounds/{code}/goals/export.md", responses=ERRORS)
def goals_markdown(request: Request, user: CurrentUser, code: str) -> Response:
    """The Goals page as the user sees it, as a Markdown document."""
    engine = engine_of(request)
    try:
        board = goals.board(engine, user, code)
        if not board.on:
            raise goals.GoalError(tr("goals are turned off"))
    except CAUGHT as e:
        raise _http(e) from None
    text = goals_export.markdown(
        board, number_format.of_user(engine, user).effective, datetime.now(UTC).date()
    )
    return Response(
        text,
        media_type="text/markdown; charset=utf-8",
        headers=attachment(f"goals-{board.round.fiscal_year}-{code}.md"),
    )


PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


@router.get("/rounds/{code}/goals/export.pptx", responses=ERRORS)
def goals_slides(request: Request, user: CurrentUser, code: str) -> Response:
    """The Goals page as the user sees it, as PowerPoint slides."""
    engine = engine_of(request)
    try:
        board = goals.board(engine, user, code)
        if not board.on:
            raise goals.GoalError(tr("goals are turned off"))
    except CAUGHT as e:
        raise _http(e) from None
    content = goal_slides.slides(
        board, number_format.of_user(engine, user).effective, datetime.now(UTC).date()
    )
    return Response(
        content,
        media_type=PPTX,
        headers=attachment(f"goals-{board.round.fiscal_year}-{code}.pptx"),
    )


@router.post("/rounds/{code}/goals/initiatives", responses=ERRORS)
def add_initiative(
    request: Request, user: CurrentUser, code: str, body: InitiativeIn
) -> GoalBoardOut:
    """Add an initiative (controllers)."""
    try:
        goals.save_initiative(engine_of(request), user, None, _initiative(body))
        return _board(request, user, code)
    except CAUGHT as e:
        raise _http(e) from None


@router.put("/rounds/{code}/goals/initiatives/{initiative_id}", responses=ERRORS)
def change_initiative(
    request: Request, user: CurrentUser, code: str, initiative_id: int, body: InitiativeIn
) -> GoalBoardOut:
    try:
        goals.save_initiative(
            engine_of(request), user, initiative_id, _initiative(body), body.expected
        )
        return _board(request, user, code)
    except CAUGHT as e:
        raise _http(e) from None


@router.delete("/rounds/{code}/goals/initiatives/{initiative_id}", responses=ERRORS)
def delete_initiative(
    request: Request, user: CurrentUser, code: str, initiative_id: int
) -> GoalBoardOut:
    """Delete an initiative no goal contributes to; one with goals is closed instead."""
    try:
        goals.delete_initiative(engine_of(request), user, initiative_id)
        return _board(request, user, code)
    except CAUGHT as e:
        raise _http(e) from None


def _text(value: Decimal | None) -> str | None:
    """A stored value as typed: no trailing zeros after the point."""
    if value is None:
        return None
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _value(value: str | None, what: str) -> Decimal | None:
    return parse_decimal(value, what, precision=18, scale=4)


def _key_result(k: KeyResultIO) -> goals.KeyResultIn:
    if k.kind == "estimated":
        estimate = parse_decimal(
            k.estimate, tr("{name}, progress", name=k.name), precision=5, scale=2, percent=True
        )
        return goals.KeyResultIn(
            k.name,
            None,
            Decimal(0),
            None,
            None,
            k.due_month,
            k.key_result_id,
            "estimated",
            None if estimate is None else estimate / 100,
        )
    target = _value(k.target, tr("{name}, target", name=k.name))
    if target is None:
        raise EditError(tr("{name}: a target is needed", name=k.name))
    return goals.KeyResultIn(
        k.name,
        k.unit,
        _value(k.start, tr("{name}, start", name=k.name)) or Decimal(0),
        target,
        # Translators: the current value of the key result {name}
        _value(k.current, tr("{name}, current value", name=k.name)),
        k.due_month,
        k.key_result_id,
    )


def _goal(body: GoalIn) -> goals.GoalIn:
    return goals.GoalIn(
        body.title,
        body.description,
        body.owner,
        body.kind,
        body.status,
        [
            goals.Contribution(c.weight, c.initiative_id, c.parent_goal_id)
            for c in body.contributions
        ],
        body.entity,
        body.cost_center,
        None if body.key_results is None else [_key_result(k) for k in body.key_results],
        None if body.check_in is None else goals.CheckInIn(body.check_in.comment),
        body.investments,
    )


@router.post("/rounds/{code}/goals", responses=ERRORS)
def add_goal(request: Request, user: CurrentUser, code: str, body: GoalIn) -> GoalBoardOut:
    """Add a goal of the round's fiscal year, on an entity or a cost center."""
    try:
        goals.save_goal(engine_of(request), user, code, None, _goal(body))
        return _board(request, user, code)
    except CAUGHT as e:
        raise _http(e) from None


@router.put("/rounds/{code}/goals/{goal_id}", responses=ERRORS)
def change_goal(
    request: Request, user: CurrentUser, code: str, goal_id: int, body: GoalIn
) -> GoalBoardOut:
    """Change a goal and replace its contributions."""
    try:
        goals.save_goal(engine_of(request), user, code, goal_id, _goal(body), body.expected)
        return _board(request, user, code)
    except CAUGHT as e:
        raise _http(e) from None


@router.delete("/rounds/{code}/goals/{goal_id}", responses=ERRORS)
def delete_goal(request: Request, user: CurrentUser, code: str, goal_id: int) -> GoalBoardOut:
    try:
        goals.delete_goal(engine_of(request), user, goal_id)
        return _board(request, user, code)
    except CAUGHT as e:
        raise _http(e) from None


@router.put("/rounds/{code}/goals/{goal_id}/investments", responses=ERRORS)
def link_investments(
    request: Request, user: CurrentUser, code: str, goal_id: int, body: LinksIn
) -> GoalBoardOut:
    """The round's investments serving the goal, replacing those the user writes."""
    try:
        goals.link_investments(engine_of(request), user, code, goal_id, body.item_ids)
        return _board(request, user, code)
    except CAUGHT as e:
        raise _http(e) from None


@router.post("/rounds/{code}/goals/{goal_id}/take-over", responses=ERRORS)
def take_over(
    request: Request, user: CurrentUser, code: str, goal_id: int, body: TakeOverIn
) -> GoalBoardOut:
    """Keep an open goal of the year before into the round's year, or discard it."""
    try:
        goals_carry.settle(engine_of(request), user, code, goal_id, body.keep)
        return _board(request, user, code)
    except CAUGHT as e:
        raise _http(e) from None


@router.put("/settings/goals", responses={403: {}})
def put_goals_switch(request: Request, user: CurrentUser, body: GoalsSwitchIO) -> GoalsSwitchIO:
    """Goals on or off for the installation (admins)."""
    try:
        goals.switch(engine_of(request), user, body.on)
    except AccessError as e:
        raise HTTPException(403, str(e)) from None
    return GoalsSwitchIO(on=goals.is_on(engine_of(request)))
