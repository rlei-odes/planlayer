"""The login and session log (ADR 0030, E-15): every login attempt, logout and ended session,
in ``login_event`` and the server log, plus the limit on failed password logins."""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, cast

from sqlalchemy import Engine, func, insert, or_, select

from planlayer.store.schema import app_user, login_event

log = logging.getLogger("planlayer.login")

WINDOW = timedelta(minutes=15)
MAX_FAILURES_PER_LOGIN = 5
MAX_FAILURES_PER_ADDRESS = 20

# Summary window on the Users page's Login log tab: logins with repeated recent failures.
FAILURE_WINDOW = timedelta(hours=24)
FAILURE_THRESHOLD = 3
FAILURE_OUTCOMES = ("failed", "refused", "blocked")

Method = Literal["demo", "password", "oidc", "setup", "session"]
Outcome = Literal["success", "failed", "refused", "blocked", "error", "logout", "ended"]


@dataclass(frozen=True)
class Client:
    """Where an attempt or session action comes from."""

    address: str | None
    user_agent: str | None


@dataclass(frozen=True)
class LoginEvent:
    event_id: int
    at: datetime
    login: str
    display_name: str | None
    method: Method
    outcome: Outcome
    address: str | None
    user_agent: str | None
    detail: str | None


@dataclass(frozen=True)
class RepeatedFailure:
    login: str
    failures: int
    last_at: datetime
    addresses: int


@dataclass(frozen=True)
class LoginLog:
    events: list[LoginEvent]
    repeated_failures: list[RepeatedFailure]


def record(
    engine: Engine,
    client: Client,
    *,
    login: str,
    method: str,
    outcome: str,
    detail: str | None = None,
    user_id: int | None = None,
) -> None:
    login = login.strip().lower()[:200]
    with engine.begin() as conn:
        conn.execute(
            insert(login_event).values(
                login=login,
                method=method,
                outcome=outcome,
                address=client.address,
                user_agent=(client.user_agent or "")[:500] or None,
                detail=detail,
                user_id=user_id,
            )
        )
    level = logging.INFO if outcome in ("success", "logout", "ended") else logging.WARNING
    log.log(
        level,
        "login %s: %s by %s from %s%s",
        outcome,
        method,
        login or "-",
        client.address or "-",
        f" ({detail})" if detail else "",
    )


def blocked(engine: Engine, client: Client, login: str) -> bool:
    """Whether password logins for this login, or from this address, are refused for now."""
    login = login.strip().lower()[:200]
    failed = login_event.c.outcome.in_(("failed", "refused"))
    recent = login_event.c.at > func.now() - WINDOW
    with engine.connect() as conn:
        by_login = conn.execute(
            select(func.count()).where(
                login_event.c.login == login, login_event.c.method == "password", failed, recent
            )
        ).scalar_one()
        by_address = 0
        if client.address:
            by_address = conn.execute(
                select(func.count()).where(
                    login_event.c.address == client.address,
                    or_(login_event.c.method == "password", login_event.c.method == "setup"),
                    failed,
                    recent,
                )
            ).scalar_one()
    return by_login >= MAX_FAILURES_PER_LOGIN or by_address >= MAX_FAILURES_PER_ADDRESS


def read_log(
    engine: Engine,
    *,
    login: str | None = None,
    outcome: str | None = None,
    limit: int = 200,
) -> LoginLog:
    """Recent login and session events for admins, newest first, plus logins with repeated
    failures in the last 24 hours."""
    e = login_event
    q = (
        select(
            e.c.event_id,
            e.c.at,
            e.c.login,
            app_user.c.display_name,
            e.c.method,
            e.c.outcome,
            e.c.address,
            e.c.user_agent,
            e.c.detail,
        )
        .outerjoin(app_user, app_user.c.user_id == e.c.user_id)
        .order_by(e.c.at.desc(), e.c.event_id.desc())
        .limit(limit)
    )
    if login and login.strip():
        needle = login.strip().lower()
        q = q.where(e.c.login.contains(needle, autoescape=True))
    if outcome == "failures":
        q = q.where(e.c.outcome.in_(("failed", "refused", "blocked", "error")))
    elif outcome == "sessions":
        q = q.where(e.c.outcome.in_(("logout", "ended")))
    elif outcome:
        q = q.where(e.c.outcome == outcome)

    repeated_q = (
        select(
            e.c.login,
            func.count().label("failures"),
            func.max(e.c.at).label("last_at"),
            func.count(func.distinct(e.c.address)).label("addresses"),
        )
        .where(
            e.c.outcome.in_(FAILURE_OUTCOMES),
            e.c.at > func.now() - FAILURE_WINDOW,
            e.c.login != "",
        )
        .group_by(e.c.login)
        .having(func.count() >= FAILURE_THRESHOLD)
        .order_by(func.count().desc(), func.max(e.c.at).desc())
        .limit(20)
    )

    with engine.connect() as conn:
        rows = conn.execute(q).all()
        repeated = conn.execute(repeated_q).all()

    return LoginLog(
        events=[
            LoginEvent(
                event_id=r.event_id,
                at=r.at,
                login=r.login,
                display_name=r.display_name,
                method=cast(Method, r.method),
                outcome=cast(Outcome, r.outcome),
                address=r.address,
                user_agent=r.user_agent,
                detail=r.detail,
            )
            for r in rows
        ],
        repeated_failures=[
            RepeatedFailure(
                login=r.login,
                failures=int(r.failures),
                last_at=r.last_at,
                addresses=int(r.addresses),
            )
            for r in repeated
        ],
    )
