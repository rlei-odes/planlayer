"""Review (ADR 0037): a node's Overview, a value's breakdown by cost center, and the Deviations
list with its Excel export."""

from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel

from planlayer import review, review_files
from planlayer.api.auth import CurrentUser, engine_of
from planlayer.api.download import attachment
from planlayer.api.planning import HANDLED, ComparisonOut, _errors, _s
from planlayer.domain.totals import Placement, Total
from planlayer.domain.workflow import Action, Status
from planlayer.sheet import ComparisonColumn, EditError, parse_decimal
from planlayer.texts import tr

router = APIRouter(prefix="/api/versions/{version_code}/review")

CodeQuery = Annotated[str | None, Query(max_length=100)]
NumberQuery = Annotated[str | None, Query(max_length=40)]
ReferenceQuery = Annotated[int | None, Query(ge=0, le=50)]


def _pct(value: Decimal | None) -> str | None:
    return None if value is None else f"{value:.1f}"


class NodeOut(BaseModel):
    code: str
    name: str
    depth: int
    is_group: bool


class OverviewRowOut(BaseModel):
    kind: Literal["group", "account"]
    code: str
    name: str
    group_code: str
    values: list[str | None]  # per comparison column, the plan last
    deviation: str | None  # plan - reference
    percent: str | None  # of the reference; null without one
    hidden_small: bool = False


class OverviewTotalOut(BaseModel):
    line: Total
    values: list[str | None]
    deviation: str | None
    percent: str | None
    hidden_small: bool = False


class NodeOverviewOut(BaseModel):
    version_code: str
    version_name: str
    fiscal_year: int
    version_kind: str
    node: NodeOut
    nodes: list[NodeOut]  # the cost center tree as far as the user reads it
    cost_centers: int  # below the node, that the user reads
    comparisons: list[ComparisonOut]
    reference: int | None  # the comparison column deviations are measured from
    rows: list[OverviewRowOut]
    totals: list[OverviewTotalOut]
    by_status: dict[Status, int]
    # A single cost center as the node: its status and what the user may do on it now.
    status: Status | None = None
    actions: list[Action] = []
    hr_review: Literal["waiting", "confirmed"] | None = None
    small_groups: int = 0
    hidden_small: int = 0


class ShareOut(BaseModel):
    code: str
    name: str
    status: Status
    values: list[str | None]  # per comparison column, the plan last
    deviation: str | None
    percent: str | None
    actions: list[Action]  # approve, reject or reopen, where the user may
    hr_review: Literal["waiting", "confirmed"] | None = None
    small_groups: int = 0


class BreakdownOut(BaseModel):
    what: Literal["account", "group", "total"]
    code: str
    reference: int | None
    shares: list[ShareOut]


class DeviationOut(BaseModel):
    cost_center_code: str
    cost_center_name: str
    status: Status
    code: str
    name: str
    group_code: str
    group_name: str
    lines: list[Placement]
    plan: str | None
    reference: str | None
    deviation: str | None
    percent: str | None
    flag: Literal["new", "dropped"] | None
    notes_open: int
    notes_resolved: int
    hidden_small: bool = False


class DeviationsOut(BaseModel):
    version_code: str
    node: NodeOut
    nodes: list[NodeOut]
    comparisons: list[ComparisonOut]
    reference: int | None
    by: Literal["account", "group"]
    lines: list[DeviationOut]
    total: int  # lines before the filters


def _node(n: review.Node) -> NodeOut:
    return NodeOut(code=n.code, name=n.name, depth=n.depth, is_group=n.is_group)


def _columns(columns: list[ComparisonColumn]) -> list[ComparisonOut]:
    return [ComparisonOut.model_validate(c, from_attributes=True) for c in columns]


@router.get("/overview", responses={404: {}, 422: {}})
def overview(
    request: Request,
    user: CurrentUser,
    version_code: str,
    node: CodeQuery = None,
    reference: ReferenceQuery = None,
) -> NodeOverviewOut:
    """The node's accounts summed over the cost centers below it that the user reads."""
    try:
        o = review.overview(engine_of(request), user, version_code, node, reference)
    except HANDLED as e:
        raise _errors(e) from None
    return NodeOverviewOut(
        version_code=o.version_code,
        version_name=o.version_name,
        fiscal_year=o.fiscal_year,
        version_kind=o.version_kind,
        node=_node(o.node),
        nodes=[_node(n) for n in o.nodes],
        cost_centers=o.cost_centers,
        comparisons=_columns(o.columns),
        reference=o.reference,
        rows=[
            OverviewRowOut(
                kind=r.kind,
                code=r.code,
                name=r.name,
                group_code=r.group_code,
                values=[_s(v) for v in r.values],
                deviation=_s(r.deviation),
                percent=_pct(r.percent),
                hidden_small=r.hidden_small,
            )
            for r in o.rows
        ],
        totals=[
            OverviewTotalOut(
                line=t.line,
                values=[_s(v) for v in t.values],
                deviation=_s(t.deviation),
                percent=_pct(t.percent),
                hidden_small=t.hidden_small,
            )
            for t in o.totals
        ],
        by_status=o.by_status,
        status=o.status,
        actions=o.actions,
        hr_review=o.hr_review,
        small_groups=o.small_groups,
        hidden_small=o.hidden_small,
    )


@router.get("/breakdown", responses={404: {}, 422: {}})
def breakdown(
    request: Request,
    user: CurrentUser,
    version_code: str,
    what: Literal["account", "group", "total"],
    code: Annotated[str, Query(max_length=100)],
    node: CodeQuery = None,
    reference: ReferenceQuery = None,
) -> BreakdownOut:
    """The cost centers that make up one Overview value, largest deviation first."""
    try:
        b = review.breakdown(engine_of(request), user, version_code, node, reference, what, code)
    except HANDLED as e:
        raise _errors(e) from None
    return BreakdownOut(
        what=b.what,
        code=b.code,
        reference=b.reference,
        shares=[
            ShareOut(
                code=s.code,
                name=s.name,
                status=s.status,
                values=[_s(v) for v in s.values],
                deviation=_s(s.deviation),
                percent=_pct(s.percent),
                actions=s.actions,
                hr_review=s.hr_review,
                small_groups=s.small_groups,
            )
            for s in b.shares
        ],
    )


def _number(value: str | None, what: str) -> Decimal | None:
    try:
        return parse_decimal(value, what, places=False, minimum=Decimal(0))
    except EditError as e:
        raise HTTPException(422, str(e)) from None


def _deviations(
    request: Request,
    user: CurrentUser,
    version_code: str,
    node: str | None,
    reference: int | None,
    by: Literal["account", "group"],
    min_amount: str | None,
    min_percent: str | None,
    line: Placement | None,
    group: str | None,
    status: Status | None,
    sort: Literal["amount", "percent"],
) -> review.Deviations:
    filters = review.Filters(
        _number(min_amount, tr("minimum deviation")),
        _number(min_percent, tr("minimum percentage")),
        line,
        group,
        status,
        sort,
    )
    try:
        return review.deviations(
            engine_of(request), user, version_code, node, reference, by, filters
        )
    except HANDLED as e:
        raise _errors(e) from None


@router.get("/deviations", responses={404: {}, 422: {}})
def deviations(
    request: Request,
    user: CurrentUser,
    version_code: str,
    node: CodeQuery = None,
    reference: ReferenceQuery = None,
    by: Literal["account", "group"] = "account",
    min_amount: NumberQuery = None,
    min_percent: NumberQuery = None,
    line: Placement | None = None,
    group: CodeQuery = None,
    status: Status | None = None,
    sort: Literal["amount", "percent"] = "amount",
) -> DeviationsOut:
    """The node's cost center x account (or account group) lines against the reference,
    filtered and sorted by the size of their deviation."""
    d = _deviations(
        request, user, version_code, node, reference, by, min_amount, min_percent, line, group,
        status, sort,
    )  # fmt: skip
    return DeviationsOut(
        version_code=d.version_code,
        node=_node(d.node),
        nodes=[_node(n) for n in d.nodes],
        comparisons=_columns(d.columns),
        reference=d.reference,
        by=d.by,
        lines=[
            DeviationOut(
                cost_center_code=x.cost_center_code,
                cost_center_name=x.cost_center_name,
                status=x.status,
                code=x.code,
                name=x.name,
                group_code=x.group_code,
                group_name=x.group_name,
                lines=x.lines,
                plan=_s(x.plan),
                reference=_s(x.reference),
                deviation=_s(x.deviation),
                percent=_pct(x.percent),
                flag=x.flag,
                notes_open=x.notes_open,
                notes_resolved=x.notes_resolved,
                hidden_small=x.hidden_small,
            )
            for x in d.lines
        ],
        total=d.total,
    )


@router.get("/deviations.xlsx", responses={404: {}, 422: {}})
def deviations_file(
    request: Request,
    user: CurrentUser,
    version_code: str,
    node: CodeQuery = None,
    reference: ReferenceQuery = None,
    by: Literal["account", "group"] = "account",
    min_amount: NumberQuery = None,
    min_percent: NumberQuery = None,
    line: Placement | None = None,
    group: CodeQuery = None,
    status: Status | None = None,
    sort: Literal["amount", "percent"] = "amount",
) -> Response:
    """The Deviations list as shown, as an Excel workbook."""
    d = _deviations(
        request, user, version_code, node, reference, by, min_amount, min_percent, line, group,
        status, sort,
    )  # fmt: skip
    name = f"deviations-{d.version_code}-{d.node.code}.xlsx"
    return Response(
        review_files.workbook(d),
        media_type=review_files.MEDIA,
        headers=attachment(name),
    )
