"""Sales planning endpoints (ADR 0043): the entities whose sales the user reads, the sales
sheet of one entity and figure, its edits and undo, the workflow of an entity's sales, and the
Status and Overview pages for sales.

Amounts travel as strings (T-12); ``null`` is a blank cell, distinct from ``"0.00"``.
"""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from planlayer import access, sales
from planlayer.api.auth import CurrentUser, engine_of
from planlayer.api.limits import MANY, Code, LongText, Name, Number
from planlayer.api.planning import (
    HANDLED,
    CellOut,
    ComparisonOut,
    OverviewOut,
    StatusRowOut,
    UndoIn,
    Version,
    _errors,
    _s,
    version_out,
)
from planlayer.domain.totals import deviation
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
    comparisons: list[list[str | None]]  # per comparison column, its months; a group: none
    plan: list[CellOut]
    added: bool = False  # added by a planner: it can be taken off the sheet again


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
    comparisons: list[ComparisonOut]  # the round's sales comparison columns, in order
    rows: list[SalesRowOut]
    can_recall: bool
    # What a typed year or quarter total spreads by; a profile spread names its profile.
    spread: Literal["even", "actuals", "profile"]
    profile_name: str | None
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
        comparisons=[
            ComparisonOut(
                kind=c.kind,
                label=c.label,
                note=c.note,
                actuals_until=c.actuals_until,
                partial=c.partial,
            )
            for c in g.comparisons
        ],
        rows=[
            SalesRowOut(
                kind="group" if r.kind == "group" else "line",
                code=r.code,
                name=r.name,
                inner_code=r.inner_code,
                inner_name=r.inner_name,
                comparisons=[[_s(v) for v in values] for values in r.comparisons],
                plan=[CellOut(value=_s(c.value), row_version=c.row_version) for c in r.plan],
                added=r.added,
            )
            for r in g.rows
        ],
        can_recall=g.can_recall,
        spread=g.spread,
        profile_name=g.profile_name,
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


@router.post("/versions/{version_code}/sales/workflow", responses={403: {}, 404: {}, 422: {}})
def act(request: Request, user: CurrentUser, version_code: str, body: SalesActionIn) -> list[str]:
    """Submit, recall, approve, reject or reopen entities' sales; returns the codes changed."""
    try:
        return sales.act(
            engine_of(request), user, version_code, body.action, body.entities, body.comment
        )
    except HANDLED as e:
        raise _errors(e) from None


class SalesMemberOut(BaseModel):
    code: str
    name: str


class SalesAddableOut(BaseModel):
    """What a line can name: members of the outer dimension, and of the inner one."""

    outer: list[SalesMemberOut]
    inner: list[SalesMemberOut]


class SalesLineIn(BaseModel):
    outer_code: Code
    inner_code: Code | None = None
    figure: Figure | None = None  # the sheet to answer with


class SalesProspectIn(BaseModel):
    name: Name
    # The member of the other dimension, on lines with two.
    other_code: Code | None = None
    figure: Figure | None = None


@router.get("/versions/{version_code}/sales/status", responses={404: {}})
def sales_status(request: Request, user: CurrentUser, version_code: str) -> OverviewOut:
    """The Status page for sales: every entity whose sales the round plans and the user reads."""
    try:
        o = sales.status(engine_of(request), user, version_code, date.today())
    except HANDLED as e:
        raise _errors(e) from None
    return OverviewOut(
        round=version_out(o.round),
        rows=[StatusRowOut.model_validate(r, from_attributes=True) for r in o.rows],
        not_planned=[],
    )


class SalesShareOut(BaseModel):
    code: str
    name: str
    prior: str | None
    plan: str | None
    deviation: str | None


class SalesReviewRowOut(BaseModel):
    code: str
    name: str
    prior: str | None  # last year's actuals, year total
    plan: str | None
    deviation: str | None
    percent: str | None
    shares: list[SalesShareOut]  # the entities behind it


class SalesReviewEntityOut(BaseModel):
    code: str
    name: str
    status: Status
    actions: list[Action]


class SalesOverviewOut(BaseModel):
    round: Version
    figure: Figure
    figures: list[Figure]
    by: Dimension
    dimensions: list[Dimension]
    entity: str | None  # null: every entity the user reads
    entities: list[SalesReviewEntityOut]
    rows: list[SalesReviewRowOut]
    total: SalesReviewRowOut


def _review_row(r: sales.ReviewRow) -> SalesReviewRowOut:
    return SalesReviewRowOut(
        code=r.code,
        name=r.name,
        prior=_s(r.prior),
        plan=_s(r.plan),
        deviation=_s(r.deviation),
        percent=None if r.percent is None else f"{r.percent:.1f}",
        shares=[
            SalesShareOut(
                code=x.code,
                name=x.name,
                prior=_s(x.prior),
                plan=_s(x.plan),
                deviation=_s(deviation(x.plan, x.prior)[0]),
            )
            for x in r.shares
        ],
    )


@router.get("/versions/{version_code}/sales/overview", responses={404: {}})
def sales_overview(
    request: Request,
    user: CurrentUser,
    version_code: str,
    entity: Code | None = None,
    figure: Figure | None = None,
    by: Dimension | None = None,
) -> SalesOverviewOut:
    """One figure's year totals by a dimension of the lines, against last year's actuals: of
    every entity the user reads, or of ``entity``."""
    try:
        o = sales.overview(
            engine_of(request),
            user,
            version_code,
            entity=entity,
            figure=figure,
            by=by,
            today=date.today(),
        )
    except HANDLED as e:
        raise _errors(e) from None
    return SalesOverviewOut(
        round=version_out(o.round),
        figure=o.figure,
        figures=o.figures,
        by=o.by,
        dimensions=o.dimensions,
        entity=o.entity,
        entities=[
            SalesReviewEntityOut(code=e.code, name=e.name, status=e.status, actions=e.actions)
            for e in o.entities
        ],
        rows=[_review_row(r) for r in o.rows],
        total=_review_row(o.total),
    )


@router.get("/versions/{version_code}/sales/entities/{entity_code}/addable", responses={404: {}})
def addable(
    request: Request, user: CurrentUser, version_code: str, entity_code: str
) -> SalesAddableOut:
    try:
        outer, inner = sales.addable(engine_of(request), user, version_code, entity_code)
    except HANDLED as e:
        raise _errors(e) from None
    return SalesAddableOut(
        outer=[SalesMemberOut(code=c, name=n) for c, n in outer],
        inner=[SalesMemberOut(code=c, name=n) for c, n in inner],
    )


@router.post(
    "/versions/{version_code}/sales/entities/{entity_code}/lines",
    responses={404: {}, 422: {}, 423: {}},
)
def add_line(
    request: Request, user: CurrentUser, version_code: str, entity_code: str, body: SalesLineIn
) -> SalesGridOut:
    """A line on the sheet, e.g. a customer lifted out of Other customers."""
    engine = engine_of(request)
    try:
        sales.add_line(
            engine, user, version_code, entity_code, body.outer_code, body.inner_code, body.figure
        )
        return _grid_out(sales.read_grid(engine, user, version_code, entity_code, body.figure))
    except HANDLED as e:
        raise _errors(e) from None


@router.post(
    "/versions/{version_code}/sales/entities/{entity_code}/lines/remove",
    responses={404: {}, 422: {}, 423: {}},
)
def remove_line(
    request: Request, user: CurrentUser, version_code: str, entity_code: str, body: SalesLineIn
) -> SalesGridOut:
    """Take an added line off the sheet."""
    engine = engine_of(request)
    try:
        sales.remove_line(
            engine, user, version_code, entity_code, body.outer_code, body.inner_code, body.figure
        )
        return _grid_out(sales.read_grid(engine, user, version_code, entity_code, body.figure))
    except HANDLED as e:
        raise _errors(e) from None


@router.post(
    "/versions/{version_code}/sales/entities/{entity_code}/prospects",
    responses={404: {}, 422: {}, 423: {}},
)
def add_prospect(
    request: Request, user: CurrentUser, version_code: str, entity_code: str, body: SalesProspectIn
) -> SalesGridOut:
    """A customer not yet won, by name, on a line of the sheet."""
    engine = engine_of(request)
    try:
        sales.add_prospect(
            engine, user, version_code, entity_code, body.name, body.other_code, body.figure
        )
        return _grid_out(sales.read_grid(engine, user, version_code, entity_code, body.figure))
    except HANDLED as e:
        raise _errors(e) from None


class SalesResponsibilityOut(BaseModel):
    code: str
    name: str
    planners: list[str]
    approvers: list[str]


class ResponsibleIn(BaseModel):
    login: Code


@router.get("/responsibilities/sales", responses={403: {}})
def responsibilities(request: Request, user: CurrentUser) -> list[SalesResponsibilityOut]:
    """Every entity's sales planners and approvers (controllers)."""
    try:
        found = access.sales_responsibilities(engine_of(request), user)
    except HANDLED as e:
        raise _errors(e) from None
    return [
        SalesResponsibilityOut(code=r.code, name=r.name, planners=r.planners, approvers=r.approvers)
        for r in found
    ]


@router.post("/responsibilities/sales/{entity_code}/{kind}", responses={403: {}, 422: {}})
def add_responsible(
    request: Request,
    user: CurrentUser,
    entity_code: str,
    kind: Literal["planners", "approvers"],
    body: ResponsibleIn,
) -> None:
    try:
        access.set_sales_responsibility(
            engine_of(request), user, kind, entity_code, body.login, add=True
        )
    except (access.UserError, *HANDLED) as e:
        raise _responsibility_error(e) from None


@router.delete("/responsibilities/sales/{entity_code}/{kind}/{login}", responses={403: {}, 422: {}})
def remove_responsible(
    request: Request,
    user: CurrentUser,
    entity_code: str,
    kind: Literal["planners", "approvers"],
    login: str,
) -> None:
    try:
        access.set_sales_responsibility(
            engine_of(request), user, kind, entity_code, login, add=False
        )
    except (access.UserError, *HANDLED) as e:
        raise _responsibility_error(e) from None


def _responsibility_error(e: Exception) -> HTTPException:
    if isinstance(e, access.UserError):
        return HTTPException(422, str(e))
    return _errors(e)
