"""Users, sessions and who may do what (ADR 0009).

Roles are three flags on a user: admin (users, connections, syncs), controller (rounds, setup,
workflow, responsibilities; reads and writes every cost center) and viewer (reads every cost
center). Planning and approval rights come from data:

- **planner:** the cost center's owner, matched from the synced owner by e-mail or login, or
  set by the controller instead (override); plus deputies granted on a cost center or a node;
- **approver:** assigned to a node; approves the cost centers whose nearest assigned node it is,
  and reads every cost center below it.

Reads and writes of plan values and actuals are enforced by row-level security over the view
``cost_center_access``; the checks here give clear errors and filter lists.
"""

import hashlib
import logging
import secrets
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import (
    ColumnElement,
    Connection,
    Engine,
    Integer,
    Table,
    and_,
    cast,
    delete,
    exists,
    func,
    insert,
    or_,
    select,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert

from planlayer.login import events, passwords
from planlayer.store.schema import (
    COST_CENTER,
    ENTITY,
    H_COST_CENTER,
    MODULE_COST_CENTER,
    MODULE_SALES,
    app_user,
    approver_assignment,
    capacity_access,
    capacity_grant,
    closure,
    cost_center_access,
    cost_center_owner,
    member,
    owner_override,
    pay_access,
    pay_reader,
    pay_small_group,
    planner_grant,
    sales_access,
    user_session,
)
from planlayer.store.tree import children_of
from planlayer.store.uow import SYSTEM_LOGIN as SYSTEM_LOGIN
from planlayer.store.uow import Actor, unit_of_work
from planlayer.texts import tr

log = logging.getLogger("planlayer.access")


class AccessError(PermissionError):
    """The user may not do this."""


class UserError(ValueError):
    """A user or responsibility change that can't be made as asked."""


@dataclass(frozen=True)
class User(Actor):
    display_name: str
    email: str | None = None
    is_admin: bool = False
    is_controller: bool = False
    is_viewer: bool = False
    is_hr: bool = False  # reads and writes pay (ADR 0022)

    def require_controller(self) -> None:
        if not self.is_controller:
            raise AccessError(tr("only a controller may do this"))

    def require_admin(self) -> None:
        if not self.is_admin:
            raise AccessError(tr("only an admin may do this"))

    def require_hr(self) -> None:
        if not self.is_hr:
            raise AccessError(tr("only HR may do this"))


_USER_COLUMNS = (
    app_user.c.user_id,
    app_user.c.login,
    app_user.c.display_name,
    app_user.c.email,
    app_user.c.is_admin,
    app_user.c.is_controller,
    app_user.c.is_viewer,
    app_user.c.is_hr,
)


def _user(row: object) -> User:
    return User(**row._mapping)  # type: ignore[attr-defined]


def system_user(engine: Engine) -> User:
    """The actor of syncs, CLI commands and other jobs."""
    with engine.connect() as conn:
        return _user(
            conn.execute(select(*_USER_COLUMNS).where(app_user.c.login == SYSTEM_LOGIN)).one()
        )


def user_by_login(conn: Connection, login: str) -> User:
    row = conn.execute(
        select(*_USER_COLUMNS).where(
            app_user.c.login == login.lower(),
            app_user.c.disabled.is_(False),
            app_user.c.is_system.is_(False),
        )
    ).first()
    if row is None:
        raise UserError(tr("no active user {login}", login=login))
    return _user(row)


@dataclass
class UserRow:
    login: str
    display_name: str
    email: str | None
    is_admin: bool
    is_controller: bool
    is_viewer: bool
    is_hr: bool
    disabled: bool
    owns: int = 0  # cost centers the user owns: matched from the source, or set instead
    deputy: int = 0  # cost centers and nodes the user is deputy on
    local: bool = False  # has a local password (ADR 0030)
    provider: str | None = None  # logged in through it: oidc or ldap


def users(engine: Engine, *, active_only: bool = False) -> list[UserRow]:
    owns = (
        select(func.count())
        .where(cost_center_owner.c.user_id == app_user.c.user_id)
        .scalar_subquery()
    )
    deputy = (
        select(func.count())
        .where(
            planner_grant.c.user_id == app_user.c.user_id,
            planner_grant.c.module == MODULE_COST_CENTER,
        )
        .scalar_subquery()
    )
    query = (
        select(
            app_user.c.login,
            app_user.c.display_name,
            app_user.c.email,
            app_user.c.is_admin,
            app_user.c.is_controller,
            app_user.c.is_viewer,
            app_user.c.is_hr,
            app_user.c.disabled,
            owns.label("owns"),
            deputy.label("deputy"),
            and_(app_user.c.password_hash.is_not(None), app_user.c.identity.is_(None)).label(
                "local"
            ),
            func.split_part(app_user.c.identity, ":", 1).label("provider"),
        )
        .where(app_user.c.is_system.is_(False))
        .order_by(app_user.c.login)
    )
    if active_only:
        query = query.where(app_user.c.disabled.is_(False))
    with engine.connect() as conn:
        return [UserRow(**r._mapping) for r in conn.execute(query)]


def create_user(
    engine: Engine,
    actor: User,
    login: str,
    display_name: str,
    email: str | None = None,
    *,
    is_admin: bool = False,
    is_controller: bool = False,
    is_viewer: bool = False,
    is_hr: bool = False,
    password: str | None = None,
) -> None:
    """A new user; with ``password`` a local account, which the user can change later."""
    actor.require_admin()
    login = login.strip().lower()
    if not login or login == SYSTEM_LOGIN:
        raise UserError(tr("login {login} is not allowed", login=repr(login)))
    password_hash = _new_hash(password) if password else None
    with unit_of_work(engine, actor) as conn:
        found = conn.execute(select(app_user.c.user_id).where(app_user.c.login == login)).first()
        if found is not None:
            raise UserError(tr("user {login} exists", login=login))
        conn.execute(
            insert(app_user).values(
                login=login,
                display_name=display_name,
                email=email,
                is_admin=is_admin,
                is_controller=is_controller,
                is_viewer=is_viewer,
                is_hr=is_hr,
                password_hash=password_hash,
            )
        )
    if password_hash:
        log.warning("local account %s created by %s", login, actor.login)


def _new_hash(password: str) -> str:
    try:
        passwords.check_new(password)
    except passwords.PasswordError as e:
        raise UserError(str(e)) from None
    return passwords.hash_password(password)


def set_password(
    engine: Engine,
    actor: User,
    login: str,
    password: str,
    *,
    client: events.Client | None = None,
) -> None:
    """An admin sets a user's local password, e.g. a new one for a forgotten one. The user's
    sessions end; they log in with it and change it themselves."""
    actor.require_admin()
    password_hash = _new_hash(password)
    ended = 0
    with unit_of_work(engine, actor) as conn:
        found = conn.execute(
            select(app_user.c.identity).where(
                app_user.c.login == login.lower(), app_user.c.is_system.is_(False)
            )
        ).first()
        if found is None:
            raise UserError(tr("no user {login}", login=login))
        if found.identity is not None:
            raise UserError(
                tr("{login} logs in through the login provider, without a password", login=login)
            )
        user_id = conn.execute(
            update(app_user)
            .where(app_user.c.login == login.lower(), app_user.c.is_system.is_(False))
            .values(password_hash=password_hash)
            .returning(app_user.c.user_id)
        ).scalar_one()
        if user_id != actor.user_id:
            ended = conn.execute(
                delete(user_session).where(user_session.c.user_id == user_id)
            ).rowcount
    if ended:
        events.record(
            engine,
            client or events.Client(None, None),
            login=login.lower(),
            method="session",
            outcome="ended",
            detail=f"password set by {actor.login}",
            user_id=user_id,
        )
    log.warning("password of %s set by %s", login.lower(), actor.login)


def has_local_password(engine: Engine, user: User) -> bool:
    with engine.connect() as conn:
        return bool(
            conn.execute(
                select(app_user.c.password_hash.is_not(None)).where(
                    app_user.c.user_id == user.user_id, app_user.c.identity.is_(None)
                )
            ).scalar()
        )


class WrongPasswordError(UserError):
    """The current password given for a change is wrong."""


def change_own_password(
    engine: Engine,
    user: User,
    current: str,
    new: str,
    keep_token: str | None = None,
    *,
    client: events.Client | None = None,
) -> None:
    """A user changes their own local password, giving the current one. Their other sessions end,
    so a session someone else holds doesn't outlast it; ``keep_token`` is the one in use."""
    with engine.connect() as conn:
        stored = conn.execute(
            select(app_user.c.password_hash).where(
                app_user.c.user_id == user.user_id, app_user.c.identity.is_(None)
            )
        ).scalar()
    if stored is None:
        raise UserError(tr("you have no local password; you log in through the login provider"))
    if not passwords.verify(current, stored):
        raise WrongPasswordError(tr("the current password is wrong"))
    password_hash = _new_hash(new)
    with unit_of_work(engine, user) as conn:
        conn.execute(
            update(app_user)
            .where(app_user.c.user_id == user.user_id)
            .values(password_hash=password_hash)
        )
        others = delete(user_session).where(user_session.c.user_id == user.user_id)
        if keep_token is not None:
            others = others.where(user_session.c.token_hash != _hash(keep_token))
        ended = conn.execute(others).rowcount
    if ended:
        events.record(
            engine,
            client or events.Client(None, None),
            login=user.login,
            method="session",
            outcome="ended",
            detail="password changed",
            user_id=user.user_id,
        )
    log.warning("password of %s changed by its user", user.login)


def update_user(
    engine: Engine,
    actor: User,
    login: str,
    *,
    client: events.Client | None = None,
    **changes: bool | str | None,
) -> None:
    """Change a user's roles (``is_admin``, ``is_controller``, ``is_viewer``, ``is_hr``),
    ``disabled``, ``display_name`` or ``email``. Disabling ends the user's sessions."""
    actor.require_admin()
    allowed = {
        "is_admin",
        "is_controller",
        "is_viewer",
        "is_hr",
        "disabled",
        "display_name",
        "email",
    }
    if not changes or set(changes) - allowed:
        raise UserError(tr("can change only {allowed}", allowed=", ".join(sorted(allowed))))
    if login.lower() == actor.login and (
        changes.get("disabled") or changes.get("is_admin") is False
    ):
        raise UserError(tr("you can't disable yourself or remove your own admin role"))
    ended = 0
    with unit_of_work(engine, actor) as conn:
        user_id = conn.execute(
            update(app_user)
            .where(app_user.c.login == login.lower(), app_user.c.is_system.is_(False))
            .values(**changes)
            .returning(app_user.c.user_id)
        ).scalar()
        if user_id is None:
            raise UserError(tr("no user {login}", login=login))
        if changes.get("disabled"):
            ended = conn.execute(
                delete(user_session).where(user_session.c.user_id == user_id)
            ).rowcount
    if ended:
        events.record(
            engine,
            client or events.Client(None, None),
            login=login.lower(),
            method="session",
            outcome="ended",
            detail=f"disabled by {actor.login}",
            user_id=user_id,
        )


# --- Sessions -------------------------------------------------------------------------------------


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(engine: Engine, login: str, hours: int) -> str:
    """A new session token for an active user; only its hash is stored."""
    token = "pl_" + secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    with engine.begin() as conn:
        user = user_by_login(conn, login)
        conn.execute(delete(user_session).where(user_session.c.expires_at < now))
        conn.execute(
            insert(user_session).values(
                token_hash=_hash(token),
                user_id=user.user_id,
                expires_at=now + timedelta(hours=hours),
            )
        )
    return token


def session_user(engine: Engine, token: str) -> User | None:
    """The active user of an unexpired session, or None."""
    with engine.connect() as conn:
        row = conn.execute(
            select(*_USER_COLUMNS)
            .join(user_session, user_session.c.user_id == app_user.c.user_id)
            .where(
                user_session.c.token_hash == _hash(token),
                user_session.c.expires_at > func.now(),
                app_user.c.disabled.is_(False),
            )
        ).first()
    return None if row is None else _user(row)


def end_session(engine: Engine, token: str) -> None:
    with engine.begin() as conn:
        conn.execute(delete(user_session).where(user_session.c.token_hash == _hash(token)))


# --- Access ---------------------------------------------------------------------------------------


def cost_center_rights(conn: Connection, user: User) -> dict[int, bool]:
    """Cost centers the user may read, and whether they may write them."""
    rights: dict[int, bool] = {}
    for cc, can_write in conn.execute(
        select(cost_center_access.c.cost_center_id, cost_center_access.c.can_write).where(
            cost_center_access.c.user_id == user.user_id
        )
    ):
        rights[cc] = rights.get(cc, False) or can_write
    return rights


def sales_rights(conn: Connection, user: User) -> dict[int, bool]:
    """Entities whose sales the user may read, and whether they may write them (ADR 0043)."""
    rights: dict[int, bool] = {}
    for entity, can_write in conn.execute(
        select(sales_access.c.entity_id, sales_access.c.can_write).where(
            sales_access.c.user_id == user.user_id
        )
    ):
        rights[entity] = rights.get(entity, False) or can_write
    return rights


def reads_sales(engine: Engine, user: User) -> bool:
    """Whether the user may read any entity's sales: a role, a sales grant or a sales approver
    assignment (ADR 0043)."""
    with unit_of_work(engine, user) as conn:
        found = conn.execute(
            select(exists().where(sales_access.c.user_id == user.user_id))
        ).scalar()
    return bool(found)


def reads_cost_centers(engine: Engine, user: User) -> bool:
    """Whether the user may read any cost center: through a role, ownership, a deputy grant or
    an approver assignment. The admin role alone gives none (ADR 0009)."""
    with unit_of_work(engine, user) as conn:
        found = conn.execute(
            select(exists().where(cost_center_access.c.user_id == user.user_id))
        ).scalar()
    return bool(found)


# --- The read policies' rules in queries -------------------------------------------------------
#
# Row-level security is one layer; queries repeat its read rules, so a database whose security is
# off (the app connected as a superuser or a role with BYPASSRLS, a policy dropped) still shows
# each user only theirs (T-11). Like the policies, they read the user from the transaction's
# context (store/uow.py): under ``system_rights`` that is the system user, who sees every row.

CONTEXT_USER = cast(func.nullif(func.current_setting("app.user_id", True), ""), Integer)


def reads_cost_center(cost_center: ColumnElement[int]) -> ColumnElement[bool]:
    """The context user reads the cost center."""
    mine = select(cost_center_access.c.cost_center_id).where(
        cost_center_access.c.user_id == CONTEXT_USER
    )
    return cost_center.in_(mine)


def reads_capacity(cost_center: ColumnElement[int]) -> ColumnElement[bool]:
    """The context user reads the cost center's capacity: as a cost center, or as a capacity
    planner (ADR 0013)."""
    mine = select(capacity_access.c.cost_center_id).where(capacity_access.c.user_id == CONTEXT_USER)
    return cost_center.in_(mine)


def plans_cost_center(cost_center: ColumnElement[int]) -> ColumnElement[bool]:
    """The context user plans (writes) the cost center."""
    mine = select(cost_center_access.c.cost_center_id).where(
        cost_center_access.c.user_id == CONTEXT_USER, cost_center_access.c.can_write
    )
    return cost_center.in_(mine)


def shows_pay_total(
    version_id: ColumnElement[int], cost_center: ColumnElement[int], account: ColumnElement[int]
) -> ColumnElement[bool]:
    """Not the personnel costs of a small group, unless the context user reads the cost center's
    pay (ADR 0022): a total over fewer people than the minimum would show their pay."""
    small = select(
        pay_small_group.c.version_id, pay_small_group.c.cost_center_id, pay_small_group.c.account_id
    )
    reads_pay = select(pay_access.c.version_id, pay_access.c.cost_center_id).where(
        pay_access.c.user_id == CONTEXT_USER
    )
    return or_(
        tuple_(version_id, cost_center, account).not_in(small),
        tuple_(version_id, cost_center).in_(reads_pay),
    )


def shows_item_list(lists: Table) -> ColumnElement[bool]:
    """The context user's own lists, those shared with the planners of a cost center they plan,
    public ones on a cost center they read, and for a controller the lists of a disabled owner,
    to take over (ADR 0017)."""
    owner = app_user.alias("list_owner")
    me = app_user.alias("me")
    return or_(
        lists.c.owner_id == CONTEXT_USER,
        and_(lists.c.visibility == "cost_center", plans_cost_center(lists.c.cost_center_id)),
        and_(lists.c.visibility == "public", reads_cost_center(lists.c.cost_center_id)),
        and_(
            exists().where(me.c.user_id == CONTEXT_USER, me.c.is_controller),
            exists().where(owner.c.user_id == lists.c.owner_id, owner.c.disabled),
        ),
    )


def writes_item_list(lists: Table) -> ColumnElement[bool]:
    """The context user's own lists, shared or public ones on a cost center they plan, and for a
    controller the lists of a disabled owner (ADR 0017)."""
    owner = app_user.alias("list_owner")
    me = app_user.alias("me")
    return or_(
        lists.c.owner_id == CONTEXT_USER,
        and_(
            lists.c.visibility.in_(("cost_center", "public")),
            plans_cost_center(lists.c.cost_center_id),
        ),
        and_(
            exists().where(me.c.user_id == CONTEXT_USER, me.c.is_controller),
            exists().where(owner.c.user_id == lists.c.owner_id, owner.c.disabled),
        ),
    )


def pay_cost_centers(conn: Connection, user: User, version_id: int) -> set[int]:
    """The cost centers whose pay the user reads in a round (ADR 0023): every one for HR, those
    HR lists them for once HR has released the round."""
    return set(
        conn.execute(
            select(pay_access.c.cost_center_id).where(
                pay_access.c.user_id == user.user_id, pay_access.c.version_id == version_id
            )
        ).scalars()
    )


def reads_pay(engine: Engine, user: User) -> bool:
    """HR, or listed as a reader of pay in any round, released or not: the personnel costs page
    is offered to them."""
    if user.is_hr:
        return True
    with unit_of_work(engine, user) as conn:
        found = conn.execute(select(exists().where(pay_reader.c.user_id == user.user_id))).scalar()
    return bool(found)


def plans(conn: Connection, user: User, cc_ids: list[int]) -> set[int]:
    """The cost centers among ``cc_ids`` the user plans as owner or deputy (not as controller):
    those they can't approve."""
    owned = set(
        conn.execute(
            select(cost_center_owner.c.cost_center_id).where(
                cost_center_owner.c.user_id == user.user_id,
                cost_center_owner.c.cost_center_id.in_(cc_ids),
            )
        ).scalars()
    )
    granted = set(
        conn.execute(
            select(closure.c.descendant_id)
            .join(planner_grant, planner_grant.c.member_id == closure.c.ancestor_id)
            .where(
                closure.c.hier_id == H_COST_CENTER,
                planner_grant.c.module == MODULE_COST_CENTER,
                planner_grant.c.user_id == user.user_id,
                closure.c.descendant_id.in_(cc_ids),
            )
        ).scalars()
    )
    return owned | granted


def without_approver(
    conn: Connection, cc_ids: list[int], assigned: dict[int, list[tuple[int, str]]]
) -> set[int]:
    """The cost centers among ``cc_ids`` nobody may approve (ADR 0008): their assigned approvers
    and the controllers all plan them, as owner or deputy. ``assigned``: ``approvers()``."""
    planners: dict[int, set[int]] = defaultdict(set)
    for cc, user_id in conn.execute(
        select(cost_center_owner.c.cost_center_id, cost_center_owner.c.user_id).where(
            cost_center_owner.c.cost_center_id.in_(cc_ids)
        )
    ):
        planners[cc].add(user_id)
    for cc, user_id in conn.execute(
        select(closure.c.descendant_id, planner_grant.c.user_id)
        .join(planner_grant, planner_grant.c.member_id == closure.c.ancestor_id)
        .where(
            closure.c.hier_id == H_COST_CENTER,
            planner_grant.c.module == MODULE_COST_CENTER,
            closure.c.descendant_id.in_(cc_ids),
        )
    ):
        planners[cc].add(user_id)
    controllers = set(
        conn.execute(
            select(app_user.c.user_id).where(
                app_user.c.is_controller,
                app_user.c.disabled.is_(False),
                app_user.c.is_system.is_(False),
            )
        ).scalars()
    )
    return {
        cc for cc in cc_ids if (controllers | {u for u, _ in assigned.get(cc, [])}) <= planners[cc]
    }


def approvers(conn: Connection, cc_ids: list[int]) -> dict[int, list[tuple[int, str]]]:
    """(user id, login) of the users assigned to the nearest node above each cost center;
    missing: the controller approves."""
    rows = conn.execute(
        select(closure.c.descendant_id, closure.c.depth, app_user.c.user_id, app_user.c.login)
        .join(approver_assignment, approver_assignment.c.member_id == closure.c.ancestor_id)
        .join(app_user, app_user.c.user_id == approver_assignment.c.user_id)
        .where(
            closure.c.hier_id == H_COST_CENTER,
            approver_assignment.c.module == MODULE_COST_CENTER,
            closure.c.depth >= 1,
            closure.c.descendant_id.in_(cc_ids),
            app_user.c.disabled.is_(False),
        )
        .order_by(closure.c.descendant_id, closure.c.depth, app_user.c.login)
    ).all()
    nearest: dict[int, int] = {}
    found: dict[int, list[tuple[int, str]]] = defaultdict(list)
    for cc, depth, user_id, login in rows:
        if nearest.setdefault(cc, depth) == depth:
            found[cc].append((user_id, login))
    return dict(found)


# --- Responsibilities page ------------------------------------------------------------------------


@dataclass
class ResponsibilityRow:
    kind: str  # node / cost_center
    code: str
    name: str
    depth: int
    owner: str | None = None  # synced owner value
    matched: str | None = None  # login matched from it
    planner: str | None = None  # effective owner-planner (login)
    overridden: bool = False
    deputies: list[str] = field(default_factory=list)  # granted here
    capacity_planners: list[str] = field(default_factory=list)  # granted here (ADR 0013)
    approvers: list[str] = field(default_factory=list)  # assigned here (nodes)


@dataclass
class Responsibilities:
    rows: list[ResponsibilityRow]
    unmatched_owners: list[str]  # synced owner values that match no active user


def responsibilities(engine: Engine, user: User) -> Responsibilities:
    user.require_controller()
    with engine.connect() as conn:
        logins = dict(conn.execute(select(app_user.c.user_id, app_user.c.login)).all())
        info = {
            r.member_id: r
            for r in conn.execute(
                select(
                    member.c.member_id,
                    member.c.code,
                    member.c.name,
                    member.c.owner,
                    member.c.is_group,
                ).where(member.c.dim_id == COST_CENTER)
            )
        }
        owners = {r.cost_center_id: r for r in conn.execute(select(cost_center_owner))}
        deputies: dict[int, list[str]] = defaultdict(list)
        for m, u in conn.execute(
            select(planner_grant.c.member_id, planner_grant.c.user_id)
            .where(planner_grant.c.module == MODULE_COST_CENTER)
            .order_by(planner_grant.c.user_id)
        ):
            deputies[m].append(logins[u])
        capacity: dict[int, list[str]] = defaultdict(list)
        for m, u in conn.execute(select(capacity_grant.c.member_id, capacity_grant.c.user_id)):
            capacity[m].append(logins[u])
        assigned: dict[int, list[str]] = defaultdict(list)
        for m, u in conn.execute(
            select(approver_assignment.c.member_id, approver_assignment.c.user_id).where(
                approver_assignment.c.module == MODULE_COST_CENTER
            )
        ):
            assigned[m].append(logins[u])
        children = children_of(conn, H_COST_CENTER)

    rows: list[ResponsibilityRow] = []

    def visit(node: int, depth: int) -> None:
        m = info[node]
        if m.is_group:  # a group without cost centers below it too
            rows.append(
                ResponsibilityRow(
                    "node",
                    m.code,
                    m.name,
                    depth,
                    deputies=sorted(deputies[node]),
                    capacity_planners=sorted(capacity[node]),
                    approvers=sorted(assigned[node]),
                )
            )
            for child in children.get(node, ()):
                visit(child, depth + 1)
            return
        o = owners.get(node)
        rows.append(
            ResponsibilityRow(
                "cost_center",
                m.code,
                m.name,
                depth,
                owner=m.owner,
                matched=logins.get(o.matched_user_id) if o and o.matched_user_id else None,
                planner=logins.get(o.user_id) if o and o.user_id else None,
                overridden=bool(o and o.overridden),
                deputies=sorted(deputies[node]),
                capacity_planners=sorted(capacity[node]),
            )
        )

    for root in children[None]:
        visit(root, 0)
    unmatched = sorted(
        {
            info[cc].owner
            for cc, o in owners.items()
            if info[cc].owner is not None and o.matched_user_id is None
        }
    )
    return Responsibilities(rows, unmatched)


def _member(conn: Connection, code: str, *, leaf: bool | None = None) -> int:
    query = select(member.c.member_id).where(member.c.dim_id == COST_CENTER, member.c.code == code)
    if leaf is not None:
        query = query.where(member.c.is_group.is_(not leaf))
    found = conn.execute(query).scalar()
    if found is None:
        raise UserError(
            tr("cost center {code} not found", code=code)
            if leaf
            else tr("node or cost center {code} not found", code=code)
        )
    return int(found)


def set_owner(engine: Engine, actor: User, cc_code: str, login: str | None) -> None:
    """Override the matched owner: another user, or ``None`` for no owner."""
    actor.require_controller()
    with unit_of_work(engine, actor) as conn:
        cc = _member(conn, cc_code, leaf=True)
        user_id = user_by_login(conn, login).user_id if login is not None else None
        stmt = pg_insert(owner_override).values(
            cost_center_id=cc, user_id=user_id, set_by=actor.login
        )
        conn.execute(
            stmt.on_conflict_do_update(
                index_elements=[owner_override.c.cost_center_id],
                set_={"user_id": user_id, "set_by": actor.login, "set_at": func.now()},
            )
        )


def clear_owner(engine: Engine, actor: User, cc_code: str) -> None:
    """Back to the owner matched from the source."""
    actor.require_controller()
    with unit_of_work(engine, actor) as conn:
        cc = _member(conn, cc_code, leaf=True)
        conn.execute(delete(owner_override).where(owner_override.c.cost_center_id == cc))


def _assignment(
    engine: Engine, actor: User, table: Table, code: str, login: str, add: bool, node_only: bool
) -> None:
    """Add or remove a deputy (``planner_grant``), a capacity planner (``capacity_grant``) or an
    approver (``approver_assignment``), the grant and the approver in the cost center module."""
    actor.require_controller()
    with unit_of_work(engine, actor) as conn:
        member_id = _member(conn, code, leaf=False if node_only else None)
        user_id = user_by_login(conn, login).user_id
        if add:
            values: dict[str, object] = {"member_id": member_id, "user_id": user_id}
            if "module" in table.c:
                values["module"] = MODULE_COST_CENTER
            if table is planner_grant or table is capacity_grant:
                values["granted_by"] = actor.login
            conn.execute(pg_insert(table).values(**values).on_conflict_do_nothing())
        else:
            where = [table.c.member_id == member_id, table.c.user_id == user_id]
            if "module" in table.c:
                where.append(table.c.module == MODULE_COST_CENTER)
            conn.execute(delete(table).where(*where))


def add_deputy(engine: Engine, actor: User, code: str, login: str) -> None:
    """Planning rights for ``login`` on a cost center, or every cost center below a node."""
    _assignment(engine, actor, planner_grant, code, login, add=True, node_only=False)


def remove_deputy(engine: Engine, actor: User, code: str, login: str) -> None:
    _assignment(engine, actor, planner_grant, code, login, add=False, node_only=False)


def add_capacity_planner(engine: Engine, actor: User, code: str, login: str) -> None:
    """Capacity planning rights for ``login`` on a cost center, or every one below a node: they
    read its sheets and write its capacity (ADR 0013)."""
    _assignment(engine, actor, capacity_grant, code, login, add=True, node_only=False)


def remove_capacity_planner(engine: Engine, actor: User, code: str, login: str) -> None:
    _assignment(engine, actor, capacity_grant, code, login, add=False, node_only=False)


def capacity_rights(conn: Connection, user: User) -> dict[int, bool]:
    """Cost centers whose capacity the user may read, and whether they may write it."""
    rights: dict[int, bool] = {}
    for cc, can_write in conn.execute(
        select(capacity_access.c.cost_center_id, capacity_access.c.can_write).where(
            capacity_access.c.user_id == user.user_id
        )
    ):
        rights[cc] = rights.get(cc, False) or can_write
    return rights


def add_approver(engine: Engine, actor: User, node_code: str, login: str) -> None:
    _assignment(engine, actor, approver_assignment, node_code, login, add=True, node_only=True)


def remove_approver(engine: Engine, actor: User, node_code: str, login: str) -> None:
    _assignment(engine, actor, approver_assignment, node_code, login, add=False, node_only=True)


# --- Sales planners and approvers (ADR 0043) -----------------------------------------------------


@dataclass
class SalesResponsibility:
    code: str
    name: str
    planners: list[str]  # logins
    approvers: list[str]


def sales_responsibilities(engine: Engine, actor: User) -> list[SalesResponsibility]:
    """Every entity with its sales planners and approvers (controllers)."""
    actor.require_controller()
    with unit_of_work(engine, actor) as conn:
        entities = conn.execute(
            select(member.c.member_id, member.c.code, member.c.name)
            .where(member.c.dim_id == ENTITY, member.c.is_group.is_(False), member.c.code != "-")
            .order_by(member.c.code)
        ).all()
        found: dict[tuple[str, int], list[str]] = defaultdict(list)
        for kind, table in (("planners", planner_grant), ("approvers", approver_assignment)):
            for m, login in conn.execute(
                select(table.c.member_id, app_user.c.login)
                .join(app_user, app_user.c.user_id == table.c.user_id)
                .where(table.c.module == MODULE_SALES)
                .order_by(app_user.c.login)
            ):
                found[(kind, m)].append(login)
    return [
        SalesResponsibility(
            e.code, e.name, found[("planners", e.member_id)], found[("approvers", e.member_id)]
        )
        for e in entities
    ]


def set_sales_responsibility(
    engine: Engine,
    actor: User,
    kind: Literal["planners", "approvers"],
    entity_code: str,
    login: str,
    *,
    add: bool,
) -> None:
    """Add or remove a sales planner or approver of an entity's sales."""
    actor.require_controller()
    table = planner_grant if kind == "planners" else approver_assignment
    with unit_of_work(engine, actor) as conn:
        entity = conn.execute(
            select(member.c.member_id).where(
                member.c.dim_id == ENTITY,
                member.c.code == entity_code,
                member.c.is_group.is_(False),
            )
        ).scalar()
        if entity is None:
            raise UserError(tr("entity {code} not found", code=entity_code))
        user_id = user_by_login(conn, login).user_id
        if add:
            values: dict[str, object] = {
                "module": MODULE_SALES,
                "member_id": entity,
                "user_id": user_id,
            }
            if table is planner_grant:
                values["granted_by"] = actor.login
            conn.execute(pg_insert(table).values(**values).on_conflict_do_nothing())
        else:
            conn.execute(
                delete(table).where(
                    table.c.module == MODULE_SALES,
                    table.c.member_id == entity,
                    table.c.user_id == user_id,
                )
            )
