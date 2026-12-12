"""Sales planning endpoints (ADR 0043): the entities whose sales the user reads, the sales
sheet of one entity and figure, its edits and undo, and the workflow of an entity's sales.

Amounts travel as strings (T-12); ``null`` is a blank cell, distinct from ``"0.00"``.
"""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from planlayer import sales
from planlayer.api.auth import CurrentUser, engine_of
from planlayer.api.limits import MANY, Code, LongText, Number
from planlayer.api.planning import HANDLED, CellOut, UndoIn, Version, _errors, _s, version_out
from planlayer.domain.workflow import Action, Status
from planlayer.sheet import ConflictError

router = APIRouter(prefix="/api")

Figure = Literal["sales", "order_intake"]
Dimension = Literal["business_line", "customer", "product", "country"]


class SalesUnitOut(BaseModel):
    code: str
    name: str
    status: Status
    can_write: bool


class SalesRowOut(BaseModel):
    kind: Literal["group", "line"]
    code: str  # a group's member; a line's outer member
    name: str
    inner_code: str | None
    inner_name: str | None
    comparison: list[str | None]  # prior-year actuals per month
    plan: list[CellOut]


class SalesGridOut(BaseModel):
    round: Version
    entity_code: str
    entity_name: str
    figure: Figure
    figures: list[Figure]
    outer: Dimension
    inner: Dimension | None
    status: Status
    lock_reason: str | None
    periods: list[date]
    # A forecast's closed months: the first ``closed_months`` plan cells hold actuals, read only.
    closed_months: int
    rows: list[SalesRowOut]
    can_recall: bool
    batch_id: str | None = None  # the change batch a save or undo wrote


class SalesEditIn(BaseModel):
    """One edit: a month, a quarter (rounds planned by quarter), or neither for the year."""

    outer_code: Code
    inner_code: Code | None = None
    month: Annotated[int, Field(ge=0, le=11)] | None = None
    quarter: Annotated[int, Field(ge=0, le=3)] | None = None
    value: Number | None
    expected: Annotated[list[int | None], Field(min_length=12, max_length=12)]


class SalesEditsIn(BaseModel):
    figure: Figure
    edits: Annotated[list[SalesEditIn], Field(min_length=1, max_length=20_000)]


class SalesUndoIn(UndoIn):
    figure: Figure


class SalesConflictOut(BaseModel):
    line: str
    month: int


class SalesActionIn(BaseModel):
    action: Action
    entities: Annotated[list[Code], MANY]
    comment: LongText | None = None


def _grid_out(g: sales.SalesGrid, batch_id: str | None = None) -> SalesGridOut:
    return SalesGridOut(
        round=version_out(g.round),
        entity_code=g.entity_code,
        entity_name=g.entity_name,
        figure=g.figure,
        figures=g.figures,
        outer=g.outer,
        inner=g.inner,
        status=g.status,
        lock_reason=g.lock_reason,
        periods=g.periods,
        closed_months=g.closed,
        rows=[
            SalesRowOut(
                kind="group" if r.kind == "group" else "line",
                code=r.code,
                name=r.name,
                inner_code=r.inner_code,
                inner_name=r.inner_name,
                comparison=[_s(v) for v in r.comparison],
                plan=[CellOut(value=_s(c.value), row_version=c.row_version) for c in r.plan],
            )
            for r in g.rows
        ],
        can_recall=g.can_recall,
        batch_id=batch_id,
    )


def _conflict(e: ConflictError) -> JSONResponse:
    return JSONResponse(
        status_code=409,
        content=[{"line": c.account_code, "month": c.month} for c in e.conflicts],
    )


@router.get("/versions/{version_code}/sales/entities")
def entities(request: Request, user: CurrentUser, version_code: str) -> list[SalesUnitOut]:
    """The entities whose sales the round plans and the user reads; empty when it plans none."""
    try:
        units = sales.planning_units(engine_of(request), user, version_code)
    except HANDLED as e:
        raise _errors(e) from None
    return [
        SalesUnitOut(code=u.code, name=u.name, status=u.status, can_write=u.can_write)
        for u in units
    ]


@router.get("/versions/{version_code}/sales/entities/{entity_code}/grid", responses={404: {}})
def grid(
    request: Request,
    user: CurrentUser,
    version_code: str,
    entity_code: str,
    figure: Figure | None = None,
) -> SalesGridOut:
    try:
        return _grid_out(
            sales.read_grid(engine_of(request), user, version_code, entity_code, figure)
        )
    except HANDLED as e:
        raise _errors(e) from None


@router.post(
    "/versions/{version_code}/sales/entities/{entity_code}/edits",
    responses={409: {"model": list[SalesConflictOut]}, 404: {}, 422: {}, 423: {}},
)
def edit(
    request: Request, user: CurrentUser, version_code: str, entity_code: str, body: SalesEditsIn
) -> SalesGridOut:
    """Apply edits atomically; returns the updated sheet with the change batch it wrote, or 409
    with the conflicting cells."""
    engine = engine_of(request)
    edits = [
        sales.SalesEdit(e.outer_code, e.inner_code, e.month, e.quarter, e.value, e.expected)
        for e in body.edits
    ]
    try:
        batch = sales.apply_edits(engine, user, version_code, entity_code, body.figure, edits)
    except ConflictError as e:
        return _conflict(e)  # type: ignore[return-value]
    except HANDLED as e:
        raise _errors(e) from None
    return _grid_out(sales.read_grid(engine, user, version_code, entity_code, body.figure), batch)


@router.post(
    "/versions/{version_code}/sales/entities/{entity_code}/undo",
    responses={404: {}, 409: {"model": list[SalesConflictOut]}, 423: {}},
)
def undo(
    request: Request, user: CurrentUser, version_code: str, entity_code: str, body: SalesUndoIn
) -> SalesGridOut:
    """Revert one of the user's change batches; returns the sheet with the undo's own batch."""
    engine = engine_of(request)
    try:
        batch = sales.undo_batch(
            engine, user, version_code, entity_code, body.figure, body.batch_id
        )
    except ConflictError as e:
        return _conflict(e)  # type: ignore[return-value]
    except HANDLED as e:
        raise _errors(e) from None
    return _grid_out(sales.read_grid(engine, user, version_code, entity_code, body.figure), batch)


@router.post("/versions/{version_code}/sales/workflow", responses={404: {}, 422: {}})
def act(request: Request, user: CurrentUser, version_code: str, body: SalesActionIn) -> list[str]:
    """Submit, recall, approve, reject or reopen entities' sales; returns the codes changed."""
    try:
        return sales.act(
            engine_of(request), user, version_code, body.action, body.entities, body.comment
        )
    except HANDLED as e:
        raise _errors(e) from None
