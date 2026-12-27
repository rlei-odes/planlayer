"""Capex planning endpoints (ADR 0028): a round's investments as one list, changed all or
nothing; large projects, confirmations, cash out, the overview and investment types. Notes on
investments are line notes (``/api/notes``, module ``capex``).
Amounts are decimal strings; every write returns the whole list."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from planlayer import capex
from planlayer.api.auth import CurrentUser, engine_of
from planlayer.api.download import attachment
from planlayer.api.limits import MANY, Code, Name, Number
from planlayer.api.planning import (
    HANDLED,
    NotesMarkerOut,
    Version,
    _errors,
    _s,
    notes_marker,
    version_out,
)
from planlayer.capex import CapexError
from planlayer.capex import carry as capex_carry
from planlayer.capex import files as capex_files
from planlayer.capex.items import CapexView
from planlayer.capex.overview import Sums
from planlayer.sheet import ConflictError, EditError, parse_amount
from planlayer.texts import tr
from planlayer.words import month_year

router = APIRouter(prefix="/api")

Status = Literal["open", "confirmed", "declined"]
Kind = Literal["line", "project"]
ERRORS: dict[int | str, dict[str, Any]] = {
    401: {},
    403: {},
    404: {},
    409: {"description": "changed by someone else since it was read"},
    422: {},
    423: {},
}


def _http(e: Exception) -> HTTPException:
    match e:
        case CapexError():
            return HTTPException(422, str(e))
        case ConflictError():
            return HTTPException(
                409, tr("an investment was changed by someone else since; the list is reloaded")
            )
    return _errors(e)


CAUGHT = (*HANDLED, CapexError, ConflictError)


def _amount(value: str | None) -> Decimal | None:
    try:
        return parse_amount(value)
    except EditError as e:
        raise CapexError(str(e)) from None


class CapexTypeIO(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=20)]
    name: Annotated[str, Field(min_length=1, max_length=100)]
    asset_account: Annotated[str | None, Field(max_length=40)] = None  # balance sheet account
    useful_life: Annotated[int | None, Field(ge=1, le=100)] = None  # years
    active: bool = True
    used: bool = False  # read only: investments have it


class CapexSettingsIO(BaseModel):
    """A round's capex planning (setup page)."""

    project_threshold: Number | None = None  # above it, plan an investment as a large project
    cash_out: bool = False  # planners schedule when the cash goes out


class CostCenterRefOut(BaseModel):
    code: str
    name: str
    can_write: bool


class CashOutIO(BaseModel):
    period: date
    amount: Number


class CapexGoalOut(BaseModel):
    """The goal an investment serves, and the initiatives behind it (ADR 0042)."""

    title: str
    level: Literal["entity", "cost_center"]
    initiatives: list[str]


class ItemOut(BaseModel):
    item_id: int
    kind: Kind
    project_id: int | None
    cost_center_code: str
    cost_center_name: str
    name: str
    type_code: str | None
    priority: int  # a project's line: its project's
    start_month: date | None  # a project: its lines' earliest
    amount: str | None  # a project: its lines' sum
    status: Status  # a project's line: its project's
    status_by: str | None
    status_at: datetime | None
    row_version: int
    can_write: bool
    can_confirm: bool
    notes: NotesMarkerOut | None  # its notes in the round (ADR 0017)
    cash_out: list[CashOutIO]
    scheduled: str  # cash out scheduled; a project: its lines'
    above_threshold: bool  # a single investment better planned as a large project
    lines: int  # a project's lines
    changed_by: str | None
    changed_at: datetime | None
    goal: CapexGoalOut | None = None  # while goals are on; a project's lines serve its goal


class CapexOut(BaseModel):
    round: Version
    on: bool  # the round plans capex
    settings: CapexSettingsIO
    lock_reason: str | None
    periods: list[date]  # cash-out periods of the fiscal year
    next_year: date  # the period after them
    types: list[CapexTypeIO]
    cost_centers: list[CostCenterRefOut]
    items: list[ItemOut]
    confirms: bool
    created: list[int] = []  # ids of the investments the write added
    batch_id: str | None = None  # the write's change batch, for undo


class NewItemIn(BaseModel):
    kind: Kind = "line"
    project_id: int | None = None
    cost_center: Code | None = None
    name: Name = ""
    type: Code | None = None
    priority: int | None = None
    start_month: date | None = None
    amount: Number | None = None


class ItemValuesIn(BaseModel):
    """The fields to change; a field left out stays, null clears it."""

    name: Name | None = None
    cost_center: Code | None = None
    type: Code | None = None
    priority: int | None = None
    start_month: date | None = None
    amount: Number | None = None


class ItemChangeIn(BaseModel):
    item_id: int
    expected: int | None = None  # the row version read
    values: ItemValuesIn


class ChangesIn(BaseModel):
    create: Annotated[list[NewItemIn], MANY] = []
    update: Annotated[list[ItemChangeIn], MANY] = []


class IdsIn(BaseModel):
    item_ids: Annotated[list[int], Field(min_length=1), MANY]


class StatusIn(BaseModel):
    item_ids: Annotated[list[int], Field(min_length=1), MANY]
    status: Status
    comment: Annotated[str | None, Field(max_length=2000)] = None


class MoveIn(BaseModel):
    project_id: int | None  # null: out of its project


class CashOutIn(BaseModel):
    periods: Annotated[list[CashOutIO], MANY]


class StatusSumsOut(BaseModel):
    open: str
    confirmed: str
    declined: str


class SumsOut(BaseModel):
    by_priority: list[StatusSumsOut]  # priorities 1, 2, 3
    count: int


class AreaRowOut(BaseModel):
    kind: Literal["node", "cost_center"]
    code: str
    name: str
    depth: int
    sums: SumsOut


class TypeRowOut(BaseModel):
    code: str | None
    name: str
    sums: SumsOut


class CashOutRowOut(BaseModel):
    period: date | None  # null: not scheduled yet
    open: str
    confirmed: str
    declined: str


class CapexOverviewOut(BaseModel):
    round: Version
    on: bool
    cash_out: bool
    areas: list[AreaRowOut]
    types: list[TypeRowOut]
    total: SumsOut
    schedule: list[CashOutRowOut]
    next_year: date
    waiting: int  # open investments the user confirms


def _money(value: Decimal | None) -> str:
    return f"{value or Decimal(0):.2f}"


def _out(v: CapexView, created: list[int] | None = None) -> CapexOut:
    s = v.settings
    return CapexOut(
        round=version_out(v.round),
        on=s is not None,
        settings=CapexSettingsIO(
            project_threshold=_s(s.threshold) if s else None, cash_out=bool(s and s.cash_out)
        ),
        lock_reason=v.lock_reason,
        periods=v.periods,
        next_year=v.next_year,
        types=[CapexTypeIO.model_validate(t, from_attributes=True) for t in v.types],
        cost_centers=[
            CostCenterRefOut.model_validate(c, from_attributes=True) for c in v.cost_centers
        ],
        items=[
            ItemOut(
                **{
                    k: getattr(i, k)
                    for k in ItemOut.model_fields
                    if k not in ("amount", "cash_out", "scheduled", "notes", "goal")
                },
                goal=None
                if i.goal is None
                else CapexGoalOut(
                    title=i.goal.title, level=i.goal.level, initiatives=i.goal.initiatives
                ),
                notes=notes_marker(i.notes),
                amount=_s(i.amount),
                cash_out=[
                    CashOutIO(period=p, amount=_money(a)) for p, a in sorted(i.cash_out.items())
                ],
                scheduled=_money(i.scheduled),
            )
            for i in v.items
        ],
        confirms=v.confirms,
        created=created or [],
    )


def _view(
    request: Request,
    user: CurrentUser,
    code: str,
    created: list[int] | None = None,
    batch_id: str | None = None,
) -> CapexOut:
    out = _out(capex.view_of(engine_of(request), user, code), created)
    out.batch_id = batch_id
    return out


def _batch() -> str:
    """A new change batch for a write, returned with the list so the client can undo it."""
    return uuid.uuid4().hex


@router.get("/rounds/{code}/capex", responses=ERRORS)
def capex_list(request: Request, user: CurrentUser, code: str) -> CapexOut:
    try:
        return _view(request, user, code)
    except CAUGHT as e:
        raise _http(e) from None


@router.get("/rounds/{code}/capex/export.xlsx", responses=ERRORS)
def capex_export(request: Request, user: CurrentUser, code: str) -> Response:
    """The round's investments the user sees as an Excel workbook: the list, with large projects
    and their lines, then the cash-out schedules."""
    try:
        view = capex.view_of(engine_of(request), user, code)
    except CAUGHT as e:
        raise _http(e) from None
    return Response(
        capex_files.workbook(view),
        media_type=capex_files.MEDIA,
        headers=attachment(f"investments-{code}.xlsx"),
    )


@router.post("/rounds/{code}/capex/changes", responses=ERRORS)
def capex_changes(request: Request, user: CurrentUser, code: str, body: ChangesIn) -> CapexOut:
    """Add and change investments, all or nothing (a paste is one request)."""
    try:
        creates = [
            capex.NewItem(
                kind=n.kind,
                project_id=n.project_id,
                cost_center=n.cost_center,
                name=n.name,
                type=n.type,
                priority=n.priority,
                start_month=n.start_month,
                amount=_amount(n.amount),
            )
            for n in body.create
        ]
        changes = []
        for c in body.update:
            values: dict[str, object] = {}
            for key in c.values.model_fields_set:
                value = getattr(c.values, key)
                values[key] = _amount(value) if key == "amount" else value
            changes.append(capex.ItemChange(c.item_id, c.expected, values))
        batch = _batch()
        created = capex.apply(engine_of(request), user, code, creates, changes, batch_id=batch)
        return _view(request, user, code, created, batch)
    except CAUGHT as e:
        raise _http(e) from None


@router.post("/rounds/{code}/capex/delete", responses=ERRORS)
def capex_delete(request: Request, user: CurrentUser, code: str, body: IdsIn) -> CapexOut:
    """Delete investments; a large project goes with its lines."""
    try:
        batch = _batch()
        capex.delete_items(engine_of(request), user, code, body.item_ids, batch_id=batch)
        return _view(request, user, code, batch_id=batch)
    except CAUGHT as e:
        raise _http(e) from None


@router.post("/rounds/{code}/capex/items/{item_id}/project", responses=ERRORS)
def capex_make_project(request: Request, user: CurrentUser, code: str, item_id: int) -> CapexOut:
    """Turn a single investment into a large project, the investment its first line."""
    try:
        batch = _batch()
        project = capex.make_project(engine_of(request), user, code, item_id, batch_id=batch)
        return _view(request, user, code, [project], batch)
    except CAUGHT as e:
        raise _http(e) from None


@router.put("/rounds/{code}/capex/items/{item_id}/project", responses=ERRORS)
def capex_move(
    request: Request, user: CurrentUser, code: str, item_id: int, body: MoveIn
) -> CapexOut:
    """Move an investment into a large project, or out of its project."""
    try:
        batch = _batch()
        capex.move(engine_of(request), user, code, item_id, body.project_id, batch_id=batch)
        return _view(request, user, code, batch_id=batch)
    except CAUGHT as e:
        raise _http(e) from None


@router.post("/rounds/{code}/capex/status", responses=ERRORS)
def capex_status(request: Request, user: CurrentUser, code: str, body: StatusIn) -> CapexOut:
    """Confirm, decline or reopen investments and large projects; declining needs a comment."""
    try:
        batch = _batch()
        capex.set_status(
            engine_of(request), user, code, body.item_ids, body.status, body.comment, batch_id=batch
        )
        return _view(request, user, code, batch_id=batch)
    except CAUGHT as e:
        raise _http(e) from None


class UndoIn(BaseModel):
    batch_id: Annotated[str, Field(min_length=1, max_length=64)]


@router.post("/rounds/{code}/capex/undo", responses=ERRORS)
def capex_undo(request: Request, user: CurrentUser, code: str, body: UndoIn) -> CapexOut:
    """Take back one of the user's own changes; the response's batch redoes it when undone."""
    try:
        batch = _batch()
        capex.undo(engine_of(request), user, code, body.batch_id, batch)
        return _view(request, user, code, batch_id=batch)
    except CAUGHT as e:
        raise _http(e) from None


@router.put("/rounds/{code}/capex/items/{item_id}/cash-out", responses=ERRORS)
def capex_cash_out(
    request: Request, user: CurrentUser, code: str, item_id: int, body: CashOutIn
) -> CapexOut:
    """Replace an investment's cash-out schedule; it never exceeds the amount."""
    try:
        schedule: dict[date, Decimal] = {}
        for p in body.periods:
            amount = _amount(p.amount)
            if amount is None or p.period in schedule:
                raise CapexError(tr("one amount per period: {period}", period=month_year(p.period)))
            schedule[p.period] = amount
        batch = _batch()
        capex.set_cash_out(engine_of(request), user, code, item_id, schedule, batch_id=batch)
        return _view(request, user, code, batch_id=batch)
    except CAUGHT as e:
        raise _http(e) from None


def _sums(s: Sums) -> SumsOut:
    return SumsOut(
        by_priority=[
            StatusSumsOut(
                open=_money(s.get(p, "open")),
                confirmed=_money(s.get(p, "confirmed")),
                declined=_money(s.get(p, "declined")),
            )
            for p in (1, 2, 3)
        ],
        count=s.count,
    )


@router.get("/rounds/{code}/capex/overview", responses=ERRORS)
def capex_overview(request: Request, user: CurrentUser, code: str) -> CapexOverviewOut:
    """Amounts by priority and confirmation per area and per type; cash out per period."""
    try:
        o = capex.overview(engine_of(request), user, code)
    except CAUGHT as e:
        raise _http(e) from None
    return CapexOverviewOut(
        round=version_out(o.round),
        on=o.on,
        cash_out=o.cash_out,
        areas=[
            AreaRowOut(kind=a.kind, code=a.code, name=a.name, depth=a.depth, sums=_sums(a.sums))  # type: ignore[arg-type]
            for a in o.areas
        ],
        types=[TypeRowOut(code=t.code, name=t.name, sums=_sums(t.sums)) for t in o.types],
        total=_sums(o.total),
        schedule=[
            CashOutRowOut(
                period=c.period,
                open=_money(c.by_status["open"]),
                confirmed=_money(c.by_status["confirmed"]),
                declined=_money(c.by_status["declined"]),
            )
            for c in o.schedule
        ],
        next_year=o.next_year,
        waiting=o.waiting,
    )


@router.get("/capex-types", responses={401: {}})
def capex_types(request: Request, user: CurrentUser) -> list[CapexTypeIO]:
    return [
        CapexTypeIO.model_validate(t, from_attributes=True)
        for t in capex.types(engine_of(request), user)
    ]


@router.put("/capex-types", responses=ERRORS)
def save_capex_types(
    request: Request, user: CurrentUser, body: Annotated[list[CapexTypeIO], MANY]
) -> list[CapexTypeIO]:
    """Replace the installation's investment types (controllers); a used one can't be removed."""
    try:
        saved = capex.save_types(
            engine_of(request),
            user,
            [
                capex.CapexType(t.code, t.name, t.asset_account, t.useful_life, t.active)
                for t in body
            ],
        )
    except CAUGHT as e:
        raise _http(e) from None
    return [CapexTypeIO.model_validate(t, from_attributes=True) for t in saved]


# --- Taken over from the year before (ADR 0044) --------------------------------------------------


class CapexTakenOverItemOut(BaseModel):
    item_id: int
    kind: Kind
    name: str
    cost_center_code: str
    cost_center_name: str
    status: Status
    amount: str | None  # as planned in the year before; a project: its lines'
    left: str | None  # what is left for the new year: the amount if kept
    lines: int  # a project's lines with something left
    goal: str | None  # the goal it served
    can_decide: bool


class CapexTakenOverOut(BaseModel):
    source: str | None  # the round of the year before they come from; null: none
    items: list[CapexTakenOverItemOut]


class CapexSettleIn(BaseModel):
    decision: Literal["realized", "obsolete", "kept"]


def _taken(request: Request, user: CurrentUser, code: str) -> CapexTakenOverOut:
    v = capex_carry.taken_over(engine_of(request), user, code)
    return CapexTakenOverOut(
        source=v.source,
        items=[
            CapexTakenOverItemOut(
                item_id=i.item_id,
                kind=i.kind,  # type: ignore[arg-type]
                name=i.name,
                cost_center_code=i.cost_center_code,
                cost_center_name=i.cost_center_name,
                status=i.status,  # type: ignore[arg-type]
                amount=_s(i.amount),
                left=_s(i.left),
                lines=i.lines,
                goal=i.goal,
                can_decide=i.can_decide,
            )
            for i in v.items
        ],
    )


@router.get("/rounds/{code}/capex/taken-over", responses=ERRORS)
def capex_taken_over(request: Request, user: CurrentUser, code: str) -> CapexTakenOverOut:
    """The investments and large projects of the year before not yet settled for the round."""
    try:
        return _taken(request, user, code)
    except CAUGHT as e:
        raise _http(e) from None


@router.post("/rounds/{code}/capex/taken-over/{item_id}", responses=ERRORS)
def capex_settle(
    request: Request, user: CurrentUser, code: str, item_id: int, body: CapexSettleIn
) -> CapexTakenOverOut:
    """Settle one: realized or obsolete, it ends; kept, it becomes an investment of the round with
    what is left for the new year."""
    try:
        capex_carry.settle(engine_of(request), user, code, item_id, body.decision)
        return _taken(request, user, code)
    except CAUGHT as e:
        raise _http(e) from None
