"""Users (admin) and responsibilities (controller): owners, overrides, deputies, approvers."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from planlayer import access
from planlayer.api.auth import CurrentUser, client_of, engine_of
from planlayer.api.limits import Code, Email, Name, Password
from planlayer.login import events

router = APIRouter(prefix="/api")


def _http(e: Exception) -> HTTPException:
    match e:
        case access.AccessError():
            return HTTPException(403, str(e))
        case access.UserError():
            return HTTPException(422, str(e))
    raise e


HANDLED = (access.AccessError, access.UserError)


class UserOut(BaseModel):
    login: str
    display_name: str
    email: str | None
    is_admin: bool
    is_controller: bool
    is_viewer: bool
    is_hr: bool
    disabled: bool
    owns: int  # cost centers the user owns, so plans (ADR 0009)
    deputy: int  # cost centers and nodes the user is deputy on
    local: bool  # logs in with a local password (ADR 0030)
    provider: Literal["oidc", "ldap"] | None  # has logged in through the login provider


class UserIn(BaseModel):
    login: Code
    display_name: Name
    email: Email | None = None
    is_admin: bool = False
    is_controller: bool = False
    is_viewer: bool = False
    is_hr: bool = False
    password: Password | None = None  # a local account's first password; the user changes it


class PasswordIn(BaseModel):
    password: Password


class UserChange(BaseModel):
    """Only the given keys change; ``email: null`` removes the e-mail."""

    display_name: Name | None = None
    email: Email | None = None
    is_admin: bool | None = None
    is_controller: bool | None = None
    is_viewer: bool | None = None
    is_hr: bool | None = None
    disabled: bool | None = None


class ResponsibilityOut(BaseModel):
    kind: Literal["node", "cost_center"]
    code: str
    name: str
    depth: int
    owner: str | None
    matched: str | None
    planner: str | None
    overridden: bool
    deputies: list[str]
    capacity_planners: list[str]
    approvers: list[str]


class ResponsibilitiesOut(BaseModel):
    rows: list[ResponsibilityOut]
    unmatched_owners: list[str]
    users: list[str]  # active logins, for choosing


class OwnerIn(BaseModel):
    login: Code | None  # None: no owner


class LoginIn(BaseModel):
    login: Code


class LoginEventOut(BaseModel):
    event_id: int
    at: datetime
    login: str
    display_name: str | None
    method: events.Method
    outcome: events.Outcome
    address: str | None
    user_agent: str | None
    detail: str | None


class RepeatedFailureOut(BaseModel):
    login: str
    failures: int
    last_at: datetime
    addresses: int


class LoginLogOut(BaseModel):
    events: list[LoginEventOut]
    repeated_failures: list[RepeatedFailureOut]


OutcomeFilter = Literal[
    "failures", "sessions", "success", "failed", "refused", "blocked", "error", "logout", "ended"
]


@router.get("/login-events", responses={403: {}})
def login_events(
    request: Request,
    user: CurrentUser,
    login: Annotated[str | None, Query(max_length=200)] = None,
    outcome: OutcomeFilter | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> LoginLogOut:
    """Recent login and session events for admins (E-15), with repeated failures highlighted."""
    try:
        user.require_admin()
    except HANDLED as e:
        raise _http(e) from None
    result = events.read_log(engine_of(request), login=login, outcome=outcome, limit=limit)
    return LoginLogOut(
        events=[LoginEventOut.model_validate(ev, from_attributes=True) for ev in result.events],
        repeated_failures=[
            RepeatedFailureOut.model_validate(f, from_attributes=True)
            for f in result.repeated_failures
        ],
    )


@router.get("/users", responses={403: {}})
def users(request: Request, user: CurrentUser) -> list[UserOut]:
    try:
        user.require_admin()
    except HANDLED as e:
        raise _http(e) from None
    return [
        UserOut.model_validate(u, from_attributes=True) for u in access.users(engine_of(request))
    ]


@router.post("/users", responses={403: {}, 422: {}})
def create_user(request: Request, user: CurrentUser, body: UserIn) -> None:
    try:
        access.create_user(
            engine_of(request),
            user,
            body.login,
            body.display_name,
            body.email,
            is_admin=body.is_admin,
            is_controller=body.is_controller,
            is_viewer=body.is_viewer,
            is_hr=body.is_hr,
            password=body.password or None,
        )
    except HANDLED as e:
        raise _http(e) from None


@router.put("/users/{login}/password", responses={403: {}, 422: {}})
def set_password(request: Request, user: CurrentUser, login: str, body: PasswordIn) -> None:
    """A local password for the user, set by an admin; the user's sessions end."""
    try:
        access.set_password(
            engine_of(request), user, login, body.password, client=client_of(request)
        )
    except HANDLED as e:
        raise _http(e) from None


@router.patch("/users/{login}", responses={403: {}, 422: {}})
def change_user(request: Request, user: CurrentUser, login: str, body: UserChange) -> None:
    try:
        given = body.model_dump(include=body.model_fields_set)
        # Only the e-mail can be removed (null); a null name or role means no change.
        changes = {k: v for k, v in given.items() if v is not None or k == "email"}
        access.update_user(engine_of(request), user, login, client=client_of(request), **changes)
    except HANDLED as e:
        raise _http(e) from None


@router.get("/responsibilities", responses={403: {}})
def responsibilities(request: Request, user: CurrentUser) -> ResponsibilitiesOut:
    engine = engine_of(request)
    try:
        r = access.responsibilities(engine, user)
    except HANDLED as e:
        raise _http(e) from None
    return ResponsibilitiesOut(
        rows=[ResponsibilityOut.model_validate(row, from_attributes=True) for row in r.rows],
        unmatched_owners=r.unmatched_owners,
        users=[u.login for u in access.users(engine, active_only=True)],
    )


@router.put("/responsibilities/{cc_code}/owner", responses={403: {}, 422: {}})
def set_owner(request: Request, user: CurrentUser, cc_code: str, body: OwnerIn) -> None:
    """Override the owner matched from the source."""
    try:
        access.set_owner(engine_of(request), user, cc_code, body.login)
    except HANDLED as e:
        raise _http(e) from None


@router.delete("/responsibilities/{cc_code}/owner", responses={403: {}, 422: {}})
def clear_owner(request: Request, user: CurrentUser, cc_code: str) -> None:
    """Back to the owner matched from the source."""
    try:
        access.clear_owner(engine_of(request), user, cc_code)
    except HANDLED as e:
        raise _http(e) from None


@router.post("/responsibilities/{code}/deputies", responses={403: {}, 422: {}})
def add_deputy(request: Request, user: CurrentUser, code: str, body: LoginIn) -> None:
    try:
        access.add_deputy(engine_of(request), user, code, body.login)
    except HANDLED as e:
        raise _http(e) from None


@router.delete("/responsibilities/{code}/deputies/{login}", responses={403: {}, 422: {}})
def remove_deputy(request: Request, user: CurrentUser, code: str, login: str) -> None:
    try:
        access.remove_deputy(engine_of(request), user, code, login)
    except HANDLED as e:
        raise _http(e) from None


@router.post("/responsibilities/{code}/capacity-planners", responses={403: {}, 422: {}})
def add_capacity_planner(request: Request, user: CurrentUser, code: str, body: LoginIn) -> None:
    try:
        access.add_capacity_planner(engine_of(request), user, code, body.login)
    except HANDLED as e:
        raise _http(e) from None


@router.delete("/responsibilities/{code}/capacity-planners/{login}", responses={403: {}, 422: {}})
def remove_capacity_planner(request: Request, user: CurrentUser, code: str, login: str) -> None:
    try:
        access.remove_capacity_planner(engine_of(request), user, code, login)
    except HANDLED as e:
        raise _http(e) from None


@router.post("/responsibilities/{code}/approvers", responses={403: {}, 422: {}})
def add_approver(request: Request, user: CurrentUser, code: str, body: LoginIn) -> None:
    try:
        access.add_approver(engine_of(request), user, code, body.login)
    except HANDLED as e:
        raise _http(e) from None


@router.delete("/responsibilities/{code}/approvers/{login}", responses={403: {}, 422: {}})
def remove_approver(request: Request, user: CurrentUser, code: str, login: str) -> None:
    try:
        access.remove_approver(engine_of(request), user, code, login)
    except HANDLED as e:
        raise _http(e) from None
