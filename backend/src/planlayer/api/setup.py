"""The setup page (E-03, ADR 0007): create rounds, read and save a round's whole setup, and
seasonality profiles. Controllers only."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from planlayer import rounds
from planlayer.access import AccessError
from planlayer.api.auth import CurrentUser, engine_of
from planlayer.api.capex import CapexSettingsIO
from planlayer.api.limits import MANY, Code, Name, Number
from planlayer.api.planning import Version, version_out
from planlayer.capex import CapexSettings
from planlayer.domain.entry_forms import Form
from planlayer.domain.periods import fiscal_year_of
from planlayer.domain.spreading import Profile, SpreadError
from planlayer.domain.totals import Placement
from planlayer.domain.workforce import Mode
from planlayer.sales import SalesSettings
from planlayer.sheet import EditError, parse_amount, parse_decimal
from planlayer.texts import tr

router = APIRouter(prefix="/api")


def _http(e: Exception) -> HTTPException:
    match e:
        case AccessError():
            return HTTPException(403, str(e))
        case rounds.NotFoundError():
            return HTTPException(404, str(e))
        case rounds.RoundError() | SpreadError():
            return HTTPException(422, str(e))
    raise e


HANDLED = (AccessError, rounds.NotFoundError, rounds.RoundError, SpreadError)


class RuleIO(BaseModel):
    account_code: Code
    form: Form
    profile_code: Code | None = None
    reference_version_code: Code | None = None
    even: bool = False  # monthly: a typed year total spreads evenly


class ComparisonIO(BaseModel):
    kind: Literal["prior_year_actuals", "actuals", "version", "projection"]
    version_code: Code | None = None
    # The controller's note to planners, shown with the column.
    note: Annotated[str | None, Field(max_length=200)] = None
    # A projection in a round without closed months: the prior year's last month it counts.
    through: date | None = None


class AccountSetIO(BaseModel):
    """A named list of accounts and account groups, assigned to cost center nodes or cost
    centers; the nearest assignment above a cost center wins (ADR 0014)."""

    name: Name
    accounts: Annotated[list[Code], MANY]
    assigned_to: Annotated[list[Code], MANY] = []


class TotalLineIO(BaseModel):
    """The total line an account group or account is placed in where use doesn't decide
    (ADR 0038); the nearest setting above an account wins."""

    account_code: Code
    line: Placement


class SalesSetupIO(BaseModel):
    """Sales planning in the round (ADR 0043): the entities planned, the dimensions of the
    sheet's lines (outer, optionally inner), the figures and what a typed total spreads by."""

    entities: Annotated[list[Code], MANY]
    outer: Literal["business_line", "customer", "product", "country"]
    inner: Literal["business_line", "customer", "product", "country"] | None = None
    figures: Annotated[list[Literal["sales", "order_intake"]], Field(min_length=1, max_length=2)]
    # Customers planned one by one: a share of last year's sales (percent), the top N, or all.
    detail_rule: Literal["share", "top", "all"] = "share"
    detail_value: Number | None = "80"
    # What a typed year or quarter total spreads by: evenly, like the line's prior-year actuals
    # (evenly where it has none), or by the seasonality profile ``profile_code``.
    spread: Literal["even", "actuals", "profile"] = "even"
    profile_code: Code | None = None
    # The sheet's comparison columns, in order: prior-year actuals, the year's actuals to date,
    # another version (no projection).
    comparisons: Annotated[list[ComparisonIO], MANY] = [ComparisonIO(kind="prior_year_actuals")]


class SetupIO(BaseModel):
    default_form: Form
    # The default form's basis, as a rule's (ADR 0007): a profile for Year · season, or Monthly
    # spreading by one; a version for Year · reference or Monthly; even for Monthly; none of
    # them: prior-year actuals.
    default_profile_code: Code | None = None
    default_reference_version_code: Code | None = None
    default_even: bool = False
    entry_forms: Annotated[list[RuleIO], MANY]
    comparisons: Annotated[list[ComparisonIO], MANY]
    not_planned_accounts: Annotated[list[Code], MANY]
    deadline: date | None
    # Productive cost centers (ADR 0013): hours typed per work center line, and hours from
    # positions (ADR 0027); either makes a cost center productive.
    capacity_work_centers: Annotated[list[Code], MANY] = []
    capacity_workforce: Annotated[list[Code], MANY] = []
    # Capacity planning is on, also before a cost center is productive; a productive one turns
    # it on.
    capacity: bool = False
    fte_hours: Number | None = None  # hours a full-time position works in the year
    # Cost centers planned in the round; null leaves them as they are.
    planned_cost_centers: Annotated[list[Code], MANY] | None = None
    account_sets: Annotated[list[AccountSetIO], MANY] = []
    grain: Literal["month", "quarter"] = "month"  # ADR 0015
    actuals_through: date | None = None  # forecasts: the last closed month
    # Workforce planning's mode (ADR 0020); null: the round doesn't plan its workforce.
    workforce_mode: Mode | None = None
    personnel_costs: bool = False  # costs from positions (ADR 0022)
    capex: CapexSettingsIO | None = None  # capex planning (ADR 0028); null: off
    sales: SalesSetupIO | None = None  # sales planning (ADR 0043); null: off
    # The account groups (or accounts) cost center planning plans (ADR 0038); empty: all.
    module_accounts: Annotated[list[Code], MANY] = []
    total_lines: Annotated[list[TotalLineIO], MANY] = []


class ClearedCostCenterOut(BaseModel):
    code: str
    name: str
    cells: int
    # Workflow status, or "disabled": not planned in the round. Values on a cost center that
    # isn't not_started or in_progress are locked: reopen it first.
    status: str


class ClearingOut(BaseModel):
    """A save in an open round that clears plan values: what it clears (409)."""

    detail: str
    cells: int
    cost_centers: list[ClearedCostCenterOut]


class CarryOverIn(BaseModel):
    """What a new round takes from the round it is set up like (ADR 0014)."""

    setup: bool = True
    compare_with_source: bool = True
    scope: bool = True
    accounts: bool = True
    capacity: bool = True
    sheets: bool = True
    forwarding: bool = True  # cost forwardings (ADR 0018)
    workforce: bool = True  # lines added to workforce sheets, positions (ADR 0020)
    values: bool = False
    uplift: Annotated[Decimal, Field(ge=-100, le=1000)] = Decimal(0)  # percent


class CreatedOut(BaseModel):
    """How the round was created; ``carried`` is null for a round set up from the defaults."""

    by: str | None
    at: datetime
    carried: CarryOverIn | None
    cells: int | None  # plan values copied; null: none were carried
    hours: int | None = None  # planned hour cells copied with them (ADR 0016)
    sales: int | None = None  # sales plan values copied with them (ADR 0043)
    investments: int | None = None  # investments copied from a round of the same year (ADR 0044)


class SetupOut(BaseModel):
    round: Version
    copied_from: str | None
    created: CreatedOut | None  # null: created before rounds kept a record
    setup: SetupIO
    actuals_available: bool
    enabled_cost_centers: int
    sample_cost_center: str | None
    periods: list[date]
    latest_actuals: date | None  # the latest month with synced actuals
    # A round planning positions: per planned cost center, the people in HR's staff list that
    # Add staff from HR would add; null when the saved setup doesn't plan positions.
    staff_to_add: dict[str, int] | None = None


class RoundIn(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=20)]
    name: Annotated[Name, Field(min_length=1)]
    kind: Literal["budget", "forecast"]
    fiscal_year: Annotated[int, Field(ge=2000, le=2100)]
    deadline: date | None = None
    copy_from: Code | None = None
    carry: CarryOverIn = CarryOverIn()
    grain: Literal["month", "quarter"] = "month"
    actuals_through: date | None = None  # forecasts: the last closed month (ADR 0015)


class LatestActualsOut(BaseModel):
    """What a new forecast proposes (ADR 0015), and the fiscal calendar to list its months."""

    month: date | None  # the latest month holding synced actuals; null: none
    fiscal_year: int | None  # the fiscal year of that month
    start_month: int  # the installation's first fiscal month (T-18)


class ScopeRowOut(BaseModel):
    code: str
    name: str
    depth: int
    is_group: bool
    parent: str | None
    planned: bool | None  # leaves only
    new: bool  # a cost center the source round didn't have
    missing: bool  # no longer delivered by the source
    prior_actuals: Decimal | None
    source_plan: Decimal | None
    work_centers: bool = False  # cost centers: owns a work center in the master data


class ScopeOut(BaseModel):
    source_round: str | None
    cost_centers: list[ScopeRowOut]
    accounts: list[ScopeRowOut]


class ProfileIO(BaseModel):
    code: Annotated[Code, Field(min_length=1)]
    name: Annotated[Name, Field(min_length=1)]
    entered_as: Literal["percent", "relative"]
    values: Annotated[list[Decimal], Field(min_length=12, max_length=12)]


@router.post("/rounds", responses={403: {}, 404: {}, 422: {}})
def create_round(request: Request, user: CurrentUser, body: RoundIn) -> Version:
    engine = engine_of(request)
    try:
        rounds.create_round(
            engine,
            user,
            body.code,
            body.name,
            body.kind,
            body.fiscal_year,
            deadline=body.deadline,
            copy_from=body.copy_from,
            carry=rounds.CarryOver(**body.carry.model_dump()),
            grain=body.grain,
            actuals_through=body.actuals_through,
        )
        with engine.connect() as conn:
            r = rounds.get_round(conn, body.code)
    except HANDLED as e:
        raise _http(e) from None
    return version_out(r)


@router.get("/actuals/latest", responses={403: {}})
def latest_actuals(request: Request, user: CurrentUser) -> LatestActualsOut:
    """What a new forecast proposes as its actuals through (ADR 0015)."""
    try:
        user.require_controller()
        engine = engine_of(request)
        month = rounds.latest_actuals(engine, user)
        start = rounds.start_month(engine)
        return LatestActualsOut(
            month=month,
            fiscal_year=None if month is None else fiscal_year_of(month, start),
            start_month=start,
        )
    except HANDLED as e:
        raise _http(e) from None


@router.get("/rounds/{code}/setup", responses={403: {}, 404: {}})
def setup(request: Request, user: CurrentUser, code: str) -> SetupOut:
    try:
        v = rounds.setup_of(engine_of(request), user, code)
    except HANDLED as e:
        raise _http(e) from None
    r, s = v.round, v.setup
    return SetupOut(
        round=version_out(r),
        copied_from=v.copied_from,
        created=None
        if v.created is None or v.created.at is None
        else CreatedOut(
            by=v.created.by,
            at=v.created.at,
            carried=None
            if v.created.carried is None
            else CarryOverIn.model_validate(v.created.carried, from_attributes=True),
            cells=v.created.cells,
            hours=v.created.hours,
            sales=v.created.sales,
            investments=v.created.investments,
        ),
        setup=SetupIO(
            default_form=s.default_form,
            default_profile_code=s.default_profile_code,
            default_reference_version_code=s.default_reference_version_code,
            default_even=s.default_even,
            entry_forms=[
                RuleIO.model_validate(rule, from_attributes=True) for rule in s.entry_forms
            ],
            comparisons=[
                ComparisonIO(
                    kind=c.kind, version_code=c.version_code, note=c.note, through=c.through
                )
                for c in s.comparisons
            ],
            not_planned_accounts=s.not_planned_accounts,
            deadline=s.deadline,
            capacity_work_centers=s.capacity_work_centers,
            capacity_workforce=s.capacity_workforce,
            capacity=s.capacity,
            fte_hours=None if s.fte_hours is None else f"{s.fte_hours:f}",
            planned_cost_centers=s.planned_cost_centers,
            account_sets=[
                AccountSetIO(name=a.name, accounts=a.accounts, assigned_to=a.assigned_to)
                for a in s.account_sets
            ],
            grain=s.grain,
            actuals_through=s.actuals_through,
            workforce_mode=s.workforce_mode,
            personnel_costs=s.personnel_costs,
            capex=None
            if s.capex is None
            else CapexSettingsIO(
                project_threshold=None if s.capex.threshold is None else f"{s.capex.threshold:.2f}",
                cash_out=s.capex.cash_out,
            ),
            sales=None
            if s.sales is None
            else SalesSetupIO(
                entities=s.sales.entities,
                outer=s.sales.outer,
                inner=s.sales.inner,
                figures=s.sales.figures,
                detail_rule=s.sales.detail_rule,
                detail_value=None if s.sales.detail_value is None else f"{s.sales.detail_value:f}",
                spread=s.sales.spread,
                profile_code=s.sales.profile_code,
                comparisons=[
                    ComparisonIO(kind=c.kind, version_code=c.version_code, note=c.note)
                    for c in s.sales.comparisons
                ],
            ),
            module_accounts=s.module_accounts,
            total_lines=[
                TotalLineIO(account_code=t.account_code, line=t.line) for t in s.total_lines
            ],
        ),
        latest_actuals=v.latest_actuals,
        staff_to_add=v.staff_to_add,
        actuals_available=v.actuals_available,
        enabled_cost_centers=v.enabled_cost_centers,
        sample_cost_center=v.sample_cost_center,
        periods=v.periods,
    )


def _threshold(value: str | None) -> Decimal | None:
    try:
        return parse_amount(value.strip() or None if value is not None else None)
    except EditError as e:
        raise rounds.RoundError(tr("threshold for large projects: {reason}", reason=e)) from None


def _detail(value: str | None) -> Decimal | None:
    try:
        return parse_decimal(value, tr("customers planned one by one"), precision=6, scale=2)
    except EditError as e:
        raise rounds.RoundError(str(e)) from None


def _hours(value: str | None) -> Decimal | None:
    try:
        return parse_amount(value)
    except EditError as e:
        raise rounds.RoundError(tr("hours per FTE a year: {reason}", reason=e)) from None


@router.put(
    "/rounds/{code}/setup",
    responses={403: {}, 404: {}, 409: {"model": ClearingOut}, 422: {}},
    response_model=None,
)
def save_setup(
    request: Request, user: CurrentUser, code: str, body: SetupIO, clear_values: bool = False
) -> JSONResponse | None:
    """Replace the round's setup; all or nothing. In an open round, a setup that clears plan
    values (accounts not planned, account sets, closed months) is saved only with
    ``clear_values``; without it, or with values on locked cost centers, 409 says what it
    clears."""
    try:
        rounds.save_setup(
            engine_of(request),
            user,
            code,
            rounds.Setup(
                default_form=body.default_form,
                default_profile_code=body.default_profile_code,
                default_reference_version_code=body.default_reference_version_code,
                default_even=body.default_even,
                entry_forms=[
                    rounds.EntryFormRule(
                        r.account_code, r.form, r.profile_code, r.reference_version_code, r.even
                    )
                    for r in body.entry_forms
                ],
                comparisons=[
                    rounds.Comparison(c.kind, c.version_code, c.note, c.through)
                    for c in body.comparisons
                ],
                not_planned_accounts=body.not_planned_accounts,
                deadline=body.deadline,
                capacity_work_centers=body.capacity_work_centers,
                capacity_workforce=body.capacity_workforce,
                capacity=body.capacity,
                fte_hours=_hours(body.fte_hours),
                planned_cost_centers=body.planned_cost_centers,
                account_sets=[
                    rounds.AccountSet(a.name, a.accounts, a.assigned_to) for a in body.account_sets
                ],
                grain=body.grain,
                actuals_through=body.actuals_through,
                workforce_mode=body.workforce_mode,
                personnel_costs=body.personnel_costs,
                capex=None
                if body.capex is None
                else CapexSettings(_threshold(body.capex.project_threshold), body.capex.cash_out),
                sales=None
                if body.sales is None
                else SalesSettings(
                    body.sales.entities,
                    body.sales.outer,
                    body.sales.inner,
                    body.sales.figures,
                    body.sales.detail_rule,
                    _detail(body.sales.detail_value),
                    body.sales.spread,
                    body.sales.profile_code,
                    [
                        rounds.Comparison(c.kind, c.version_code, c.note, c.through)
                        for c in body.sales.comparisons
                    ],
                ),
                module_accounts=body.module_accounts,
                total_lines=[
                    rounds.TotalLineRule(t.account_code, t.line) for t in body.total_lines
                ],
            ),
            clear_values=clear_values,
        )
    except rounds.ClearingError as e:
        out = ClearingOut(
            detail=str(e),
            cells=e.cells,
            cost_centers=[
                ClearedCostCenterOut.model_validate(c, from_attributes=True) for c in e.cost_centers
            ],
        )
        return JSONResponse(status_code=409, content=out.model_dump())
    except HANDLED as e:
        raise _http(e) from None
    return None


@router.get("/rounds/{code}/scope", responses={403: {}, 404: {}})
def scope(request: Request, user: CurrentUser, code: str) -> ScopeOut:
    """The cost center and account trees as the round's scope (ADR 0014)."""
    try:
        sc = rounds.scope_of(engine_of(request), user, code)
    except HANDLED as e:
        raise _http(e) from None
    return ScopeOut(
        source_round=sc.source_round,
        cost_centers=[ScopeRowOut.model_validate(r, from_attributes=True) for r in sc.cost_centers],
        accounts=[ScopeRowOut.model_validate(r, from_attributes=True) for r in sc.accounts],
    )


@router.get("/profiles")
def profiles(request: Request, user: CurrentUser) -> list[ProfileIO]:
    return [
        ProfileIO.model_validate(
            {"code": p.code, "name": p.name, "entered_as": p.entered_as, "values": p.values}
        )
        for p in rounds.profiles(engine_of(request))
    ]


@router.post("/profiles", responses={403: {}, 422: {}})
def add_profile(request: Request, user: CurrentUser, body: ProfileIO) -> None:
    try:
        profile = Profile(tuple(body.values), body.entered_as)
        rounds.add_profile(engine_of(request), user, body.code, body.name, profile)
    except HANDLED as e:
        raise _http(e) from None


@router.put("/profiles/{code}", responses={403: {}, 404: {}, 422: {}})
def update_profile(request: Request, user: CurrentUser, code: str, body: ProfileIO) -> None:
    """Applies to the next spread; months already stored keep their values. The code stays."""
    try:
        if body.code != code:
            raise rounds.RoundError(tr("a profile's code can't change"))
        profile = Profile(tuple(body.values), body.entered_as)
        rounds.update_profile(engine_of(request), user, code, body.name, profile)
    except HANDLED as e:
        raise _http(e) from None


@router.delete("/profiles/{code}", responses={403: {}, 404: {}, 422: {}})
def delete_profile(request: Request, user: CurrentUser, code: str) -> None:
    try:
        rounds.delete_profile(engine_of(request), user, code)
    except HANDLED as e:
        raise _http(e) from None


@router.get("/profile-presets/{preset}", responses={403: {}})
def profile_preset(
    request: Request,
    user: CurrentUser,
    preset: rounds.Preset,
    fiscal_year: Annotated[int, Query(ge=1900, le=2200)],
) -> list[Decimal]:
    """Starting values for a new profile, one per fiscal month of ``fiscal_year``."""
    try:
        return rounds.profile_preset(engine_of(request), user, preset, fiscal_year)
    except HANDLED as e:
        raise _http(e) from None
