"""Goals and strategic initiatives (ADR 0042).

Initiatives are installation-wide and span fiscal years. Goals belong to one fiscal year and to
an entity (entity goals) or a cost center. A strategic goal contributes to initiatives, and a
cost center's goal to its entity's goals, each with a weight of 1 to 3; an operative goal
contributes to nothing. Investments and large projects of a round serve at most one goal of the
round's fiscal year, linked whole. Key results measure a goal; a check-in records its status,
a comment and its key results' values at a moment.

The database enforces the rules (migrations 0023, 0024); the checks here name the problem first and
keep the API's answers the same without row-level security (T-11)."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import Connection, Engine, and_, delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import DBAPIError, IntegrityError

from planlayer.access import AccessError, User, cost_center_rights, reads_cost_center
from planlayer.database_texts import from_database
from planlayer.domain.goals import mean, progress
from planlayer.rounds import RoundRef, get_round
from planlayer.store.schema import (
    COST_CENTER,
    ENTITY,
    NO_ENTITY,
    app_user,
    capex_item,
    cost_center_owner,
    entity_approver,
    goal,
    goal_check_in,
    goal_contribution,
    goal_investment,
    goal_key_result,
    initiative,
    installation,
    member,
    planning_round,
)
from planlayer.store.uow import unit_of_work
from planlayer.texts import tr

RULE_SQLSTATE = "PL004"  # raised by the goals' rules triggers
RLS_SQLSTATE = "42501"
CARRY_LOCK = 2047  # advisory lock class: carry-over decisions per fiscal year (ADR 0044)

Kind = Literal["strategic", "operative"]
Status = Literal["on_track", "at_risk", "off_track", "achieved", "missed", "dropped"]
DONE = ("achieved", "missed", "dropped")  # a goal's end: not taken over into the next year


class GoalError(ValueError):
    """A goal or initiative change that can't be made as asked."""


class GoalConflictError(Exception):
    """Changed by someone else since it was read."""


# --- The switch -----------------------------------------------------------------------------------


def enabled(conn: Connection) -> bool:
    return bool(conn.execute(select(installation.c.goals)).scalar())


def is_on(engine: Engine) -> bool:
    with engine.connect() as conn:
        return enabled(conn)


def switch(engine: Engine, user: User, on: bool) -> None:
    """Goals on or off for the installation (admins). Off hides them; their data stays."""
    user.require_admin()
    with unit_of_work(engine, user) as conn:
        conn.execute(update(installation).values(goals=on))


def _require_on(conn: Connection) -> None:
    if not enabled(conn):
        raise GoalError(tr("goals are turned off"))


# --- The board ------------------------------------------------------------------------------------


@dataclass
class Person:
    login: str
    name: str


@dataclass
class Initiative:
    initiative_id: int
    code: str
    name: str
    description: str | None
    owner: Person | None
    first_year: int
    last_year: int | None
    closed: bool
    row_version: int


@dataclass
class Contribution:
    weight: int
    initiative_id: int | None = None
    parent_goal_id: int | None = None


KeyResultKind = Literal["measured", "estimated"]


@dataclass
class KeyResult:
    key_result_id: int
    kind: KeyResultKind
    name: str
    unit: str | None
    start: Decimal
    target: Decimal | None  # measured only
    current: Decimal | None
    estimate: Decimal | None  # estimated only: the typed progress, 0 to 1
    due_month: date | None
    progress: Decimal | None  # 0 to 1; blank until measured or estimated


@dataclass
class CheckIn:
    at: datetime
    actor: str | None
    status: Status | None
    comment: str | None
    progress: Decimal | None
    key_results: list[dict[str, str | None]]  # as written: name, unit, value, target, progress


@dataclass
class Unit:
    code: str
    name: str
    entity_code: str | None  # a cost center's entity
    can_write: bool
    owner: str | None = None  # a cost center's owner's login


@dataclass
class Goal:
    goal_id: int
    level: Literal["entity", "cost_center"]
    entity_code: str
    cost_center_code: str | None
    kind: Kind
    title: str
    description: str | None
    owner: Person | None
    status: Status | None
    row_version: int
    can_write: bool
    can_delete: bool
    changed_by: str | None
    changed_at: datetime
    contributions: list[Contribution] = field(default_factory=list)
    investments: list[int] = field(default_factory=list)
    amount: Decimal = Decimal(0)  # of the investments, declined ones not counted
    confirmed: Decimal = Decimal(0)
    key_results: list[KeyResult] = field(default_factory=list)
    check_ins: list[CheckIn] = field(default_factory=list)  # newest first

    @property
    def progress(self) -> Decimal | None:
        return mean(k.progress for k in self.key_results)


@dataclass
class Investment:
    item_id: int
    kind: Literal["line", "project"]
    name: str
    cost_center_code: str
    amount: Decimal  # a project: its lines'
    status: str
    goal_id: int | None
    can_write: bool


@dataclass
class Board:
    on: bool
    round: RoundRef
    controller: bool
    initiatives: list[Initiative]
    entities: list[Unit]
    cost_centers: list[Unit]
    goals: list[Goal]
    investments: list[Investment]
    people: list[Person]
    # Open goals of the year before, not decided yet (ADR 0044); planlayer.goals_carry.
    taken_over: list[Any] = field(default_factory=list)


def _people(conn: Connection) -> tuple[dict[int, Person], dict[int, Person]]:
    """Active users (for pickers) and all non-system users (for displaying existing owners)."""
    rows = conn.execute(
        select(
            app_user.c.user_id, app_user.c.login, app_user.c.display_name, app_user.c.disabled
        ).where(app_user.c.is_system.is_(False))
    )
    active: dict[int, Person] = {}
    everyone: dict[int, Person] = {}
    for r in rows:
        person = Person(r.login, r.display_name)
        everyone[r.user_id] = person
        if not r.disabled:
            active[r.user_id] = person
    return active, everyone


def _initiatives(conn: Connection, people: dict[int, Person], year: int) -> list[Initiative]:
    """The initiatives running in the year, closed ones included."""
    rows = conn.execute(
        select(initiative)
        .where(
            initiative.c.first_year <= year,
            func.coalesce(initiative.c.last_year, year) >= year,
        )
        .order_by(initiative.c.code)
    )
    return [
        Initiative(
            r.initiative_id,
            r.code,
            r.name,
            r.description,
            people.get(r.owner_id) if r.owner_id else None,
            r.first_year,
            r.last_year,
            r.closed,
            r.row_version,
        )
        for r in rows
    ]


def approved_entities(conn: Connection, user: User) -> set[int]:
    """The entities the user approves: every cost center of each is below a node they approve."""
    return set(
        conn.execute(
            select(entity_approver.c.entity_id).where(entity_approver.c.user_id == user.user_id)
        ).scalars()
    )


@dataclass(frozen=True)
class Rights:
    """What the user writes: cost centers they plan, entities they approve, or all as controller."""

    controller: bool
    cost_centers: dict[int, bool]
    entities: set[int]

    def unit(self, entity_id: int | None, cost_center_id: int | None) -> bool:
        """Whether the user adds, changes and deletes goals of the unit."""
        if self.controller:
            return True
        if cost_center_id is not None:
            return self.cost_centers.get(cost_center_id, False)
        return entity_id in self.entities


def _rights(conn: Connection, user: User) -> Rights:
    return Rights(user.is_controller, cost_center_rights(conn, user), approved_entities(conn, user))


def _units(conn: Connection, rights: Rights) -> tuple[list[Unit], list[Unit]]:
    owners = dict(
        conn.execute(
            select(cost_center_owner.c.cost_center_id, app_user.c.login).join(
                app_user, app_user.c.user_id == cost_center_owner.c.user_id
            )
        ).all()
    )
    entities: list[Unit] = []
    cost_centers: list[Unit] = []
    rows = conn.execute(
        select(
            member.c.member_id, member.c.dim_id, member.c.code, member.c.name, member.c.entity_code
        )
        .where(
            member.c.dim_id.in_((ENTITY, COST_CENTER)),
            member.c.is_group.is_(False),
            # Cost centers without an entity: no entity to set goals for.
            ~((member.c.dim_id == ENTITY) & (member.c.code == NO_ENTITY)),
        )
        .order_by(member.c.code)
    )
    for r in rows:
        if r.dim_id == ENTITY:
            entities.append(Unit(r.code, r.name, None, rights.unit(r.member_id, None)))
        else:
            cost_centers.append(
                Unit(
                    r.code,
                    r.name,
                    r.entity_code,
                    rights.unit(None, r.member_id),
                    owners.get(r.member_id),
                )
            )
    return entities, cost_centers


def board(engine: Engine, user: User, round_code: str) -> Board:
    """The goals of the round's fiscal year, the initiatives running in it, and the round's
    investments the user reads, with the goal each serves."""
    with unit_of_work(engine, user) as conn:
        r = get_round(conn, round_code)
        if not enabled(conn):
            return Board(False, r, user.is_controller, [], [], [], [], [], [])
        active, people = _people(conn)
        rights = _rights(conn, user)
        entities, cost_centers = _units(conn, rights)
        entity_code = {
            m.member_id: m.code
            for m in conn.execute(
                select(member.c.member_id, member.c.code).where(member.c.dim_id == ENTITY)
            )
        }
        cc = {
            m.member_id: (m.code, m.entity_code)
            for m in conn.execute(
                select(member.c.member_id, member.c.code, member.c.entity_code).where(
                    member.c.dim_id == COST_CENTER
                )
            )
        }
        goals: dict[int, Goal] = {}
        for g in conn.execute(
            select(goal).where(goal.c.fiscal_year == r.fiscal_year).order_by(goal.c.goal_id)
        ):
            code, entity = cc.get(g.cost_center_id, (None, None))
            unit_write = rights.unit(g.entity_id, g.cost_center_id)
            writes = unit_write or g.owner_id == user.user_id
            goals[g.goal_id] = Goal(
                g.goal_id,
                "entity" if g.entity_id is not None else "cost_center",
                entity_code.get(g.entity_id, "") if g.entity_id is not None else entity or "",
                code,
                g.kind,
                g.title,
                g.description,
                people.get(g.owner_id) if g.owner_id else None,
                g.status,
                g.row_version,
                writes,
                unit_write,
                g.changed_by,
                g.changed_at,
            )
        for c in conn.execute(
            select(goal_contribution)
            .where(goal_contribution.c.goal_id.in_(list(goals)))
            .order_by(goal_contribution.c.weight.desc(), goal_contribution.c.id)
        ):
            goals[c.goal_id].contributions.append(
                Contribution(c.weight, c.initiative_id, c.parent_goal_id)
            )
        for k in conn.execute(
            select(goal_key_result)
            .where(goal_key_result.c.goal_id.in_(list(goals)))
            .order_by(goal_key_result.c.goal_id, goal_key_result.c.position)
        ):
            goals[k.goal_id].key_results.append(_key_result(k))
        for c in conn.execute(
            select(goal_check_in)
            .where(goal_check_in.c.goal_id.in_(list(goals)))
            .order_by(goal_check_in.c.at.desc(), goal_check_in.c.id.desc())
        ):
            goals[c.goal_id].check_ins.append(
                CheckIn(c.at, c.actor, c.status, c.comment, c.progress, c.key_results)
            )
        investments = _investments(conn, r, rights.cost_centers)
        for i in investments:
            if i.goal_id in goals:
                served = goals[i.goal_id]
                served.investments.append(i.item_id)
                if i.status != "declined":
                    served.amount += i.amount
                if i.status == "confirmed":
                    served.confirmed += i.amount
        # Imported here: taking goals over builds on this module.
        from planlayer.goals_carry import taken_over

        return Board(
            True,
            r,
            user.is_controller,
            _initiatives(conn, people, r.fiscal_year),
            entities,
            cost_centers,
            list(goals.values()),
            investments,
            sorted(active.values(), key=lambda p: p.name.lower()),
            taken_over(conn, user, rights, people, r.fiscal_year),
        )


def _key_result(k: object) -> KeyResult:
    row = k._mapping  # type: ignore[attr-defined]
    measured = row["kind"] == "measured"
    return KeyResult(
        row["id"],
        row["kind"],
        row["name"],
        row["unit"],
        row["start_value"],
        row["target_value"],
        row["current_value"],
        row["estimate"],
        row["due_month"],
        progress(row["start_value"], row["target_value"], row["current_value"])
        if measured
        else row["estimate"],
    )


def _investments(conn: Connection, r: RoundRef, rights: dict[int, bool]) -> list[Investment]:
    """The round's single investments and large projects the user reads; a project's amount is
    its lines'. Lines of a project serve the project's goal and aren't listed."""
    lines = capex_item.alias("lines")
    project_sum = (
        select(func.coalesce(func.sum(lines.c.amount), 0))
        .where(lines.c.project_id == capex_item.c.item_id)
        .scalar_subquery()
    )
    rows = conn.execute(
        select(
            capex_item.c.item_id,
            capex_item.c.kind,
            capex_item.c.name,
            capex_item.c.cost_center_id,
            member.c.code,
            capex_item.c.amount,
            capex_item.c.status,
            project_sum.label("project_amount"),
            goal_investment.c.goal_id,
        )
        .join(member, member.c.member_id == capex_item.c.cost_center_id)
        .outerjoin(goal_investment, goal_investment.c.item_id == capex_item.c.item_id)
        .where(
            capex_item.c.version_id == r.version_id,
            capex_item.c.project_id.is_(None),
            reads_cost_center(capex_item.c.cost_center_id),
        )
        .order_by(member.c.code, capex_item.c.name)
    )
    return [
        Investment(
            i.item_id,
            i.kind,
            i.name,
            i.code,
            (i.project_amount if i.kind == "project" else i.amount) or Decimal(0),
            i.status,
            i.goal_id,
            rights.get(i.cost_center_id, False),
        )
        for i in rows
    ]


# --- Writes ---------------------------------------------------------------------------------------


def _refusal(e: DBAPIError) -> Exception:
    state = getattr(e.orig, "sqlstate", None)
    first = str(e.orig).splitlines()[0]
    if state == RULE_SQLSTATE:
        return GoalError(from_database(e.orig))
    if state == RLS_SQLSTATE:
        return AccessError(tr("you may not change this goal"))
    if isinstance(e, IntegrityError):
        if "uq_initiative_code" in first:
            return GoalError(tr("another initiative has this code"))
        if "fk_goal_contribution_initiative_id" in first:
            return GoalError(tr("goals contribute to the initiative"))
        return GoalError(first)
    return e


def _user_id(conn: Connection, login: str | None, keep: int | None = None) -> int | None:
    """Resolve an active user login, or keep an unchanged disabled owner on edit."""
    if not login:
        return None
    found = conn.execute(
        select(app_user.c.user_id, app_user.c.disabled).where(app_user.c.login == login.lower())
    ).first()
    if found is None or (found.disabled and found.user_id != keep):
        raise GoalError(tr("no active user {login}", login=login))
    return int(found.user_id)


def _text(value: str | None) -> str | None:
    return (value or "").strip() or None


@dataclass
class InitiativeIn:
    code: str
    name: str
    description: str | None
    owner: str | None  # login
    first_year: int
    last_year: int | None
    closed: bool


def save_initiative(
    engine: Engine,
    user: User,
    initiative_id: int | None,
    values: InitiativeIn,
    expected: int | None = None,
) -> int:
    """Add an initiative, or change one (controllers)."""
    user.require_controller()
    code, name = values.code.strip(), values.name.strip()
    if not code or not name:
        raise GoalError(tr("an initiative needs a code and a name"))
    if values.last_year is not None and values.last_year < values.first_year:
        raise GoalError(tr("the last year is the first year or later"))
    try:
        with unit_of_work(engine, user) as conn:
            _require_on(conn)
            current_owner: int | None = None
            if initiative_id is not None:
                current_owner = conn.execute(
                    select(initiative.c.owner_id).where(initiative.c.initiative_id == initiative_id)
                ).scalar()
            row = {
                "code": code,
                "name": name,
                "description": _text(values.description),
                "owner_id": _user_id(conn, values.owner, keep=current_owner),
                "first_year": values.first_year,
                "last_year": values.last_year,
                "closed": values.closed,
            }
            if initiative_id is None:
                return int(
                    conn.execute(
                        insert(initiative).values(**row).returning(initiative.c.initiative_id)
                    ).scalar_one()
                )
            where = [initiative.c.initiative_id == initiative_id]
            if expected is not None:
                where.append(initiative.c.row_version == expected)
            if conn.execute(update(initiative).where(*where).values(**row)).rowcount == 0:
                raise _missing_or_changed(
                    conn, initiative.c.initiative_id == initiative_id, "initiative"
                )
            return initiative_id
    except DBAPIError as e:
        raise _refusal(e) from None


def delete_initiative(engine: Engine, user: User, initiative_id: int) -> None:
    """Delete an initiative no goal contributes to (controllers); one with goals is closed."""
    user.require_controller()
    try:
        with unit_of_work(engine, user) as conn:
            _require_on(conn)
            conn.execute(delete(initiative).where(initiative.c.initiative_id == initiative_id))
    except DBAPIError as e:
        raise _refusal(e) from None


def _missing_or_changed(conn: Connection, where: object, what: str) -> Exception:
    table = initiative if what == "initiative" else goal
    if conn.execute(select(func.count()).select_from(table).where(where)).scalar():  # type: ignore[arg-type]
        return GoalConflictError(
            tr("the initiative was changed by someone else since; reload it")
            if table is initiative
            else tr("the goal was changed by someone else since; reload it")
        )
    return GoalError(
        tr("the initiative no longer exists")
        if table is initiative
        else tr("the goal no longer exists")
    )


@dataclass
class KeyResultIn:
    name: str
    unit: str | None
    start: Decimal
    target: Decimal | None  # measured only
    current: Decimal | None
    due_month: date | None
    key_result_id: int | None = None  # an existing one's; None adds it
    kind: KeyResultKind = "measured"
    estimate: Decimal | None = None  # estimated only: 0 to 1


@dataclass
class CheckInIn:
    comment: str | None
    at: datetime | None = None  # now; the demo's history sets it


@dataclass
class GoalIn:
    title: str
    description: str | None
    owner: str | None  # login
    kind: Kind
    status: Status | None
    contributions: list[Contribution]
    # A new goal's unit: an entity's code for an entity goal, else a cost center's.
    entity: str | None = None
    cost_center: str | None = None
    # The goal's key results in order, replacing its own; None leaves them as they are.
    key_results: list[KeyResultIn] | None = None
    # Recorded after the save: the status, the comment and the key results' values.
    check_in: CheckInIn | None = None
    # The round's investments serving this goal, replacing those the user writes; None leaves them.
    investments: list[int] | None = None


def _member_id(conn: Connection, dim_id: int, code: str) -> int:
    found = conn.execute(
        select(member.c.member_id).where(
            member.c.dim_id == dim_id, member.c.code == code, member.c.is_group.is_(False)
        )
    ).scalar()
    if found is None:
        raise GoalError(
            tr("entity {code} not found", code=code)
            if dim_id == ENTITY
            else tr("cost center {code} not found", code=code)
        )
    return int(found)


def _check_contributions(contributions: list[Contribution], kind: Kind) -> None:
    if kind == "operative" and contributions:
        raise GoalError(tr("an operative goal contributes to nothing"))
    seen: set[tuple[int | None, int | None]] = set()
    for c in contributions:
        if (c.initiative_id is None) == (c.parent_goal_id is None):
            raise GoalError(tr("a contribution goes to an initiative or an entity goal"))
        if not 1 <= c.weight <= 3:
            raise GoalError(tr("a contribution weighs 1 to 3"))
        key = (c.initiative_id, c.parent_goal_id)
        if key in seen:
            raise GoalError(tr("a goal contributes to each initiative or goal once"))
        seen.add(key)


def _sync_contributions(
    conn: Connection,
    goal_id: int,
    wanted: list[Contribution],
    existing: dict[tuple[int | None, int | None], tuple[int, int]],
) -> bool:
    """Apply added and re-weighted contributions in place; removed ones are deleted beforehand so
    turning a goal operative succeeds and unchanged links to closed initiatives stay intact."""
    changed = False
    added: list[dict[str, object]] = []
    for c in wanted:
        key = (c.initiative_id, c.parent_goal_id)
        if key in existing:
            cid, old_weight = existing[key]
            if old_weight != c.weight:
                conn.execute(
                    update(goal_contribution)
                    .where(goal_contribution.c.id == cid)
                    .values(weight=c.weight)
                )
                changed = True
        else:
            added.append(
                {
                    "goal_id": goal_id,
                    "initiative_id": c.initiative_id,
                    "parent_goal_id": c.parent_goal_id,
                    "weight": c.weight,
                }
            )
    if added:
        conn.execute(insert(goal_contribution), added)
        changed = True
    return changed


def _check_key_results(key_results: list[KeyResultIn]) -> None:
    for k in key_results:
        k.name = k.name.strip()
        k.unit = (k.unit or "").strip() or None
        if not k.name:
            raise GoalError(tr("a key result needs a name"))
        if k.kind == "estimated":
            if k.estimate is not None and not 0 <= k.estimate <= 1:
                raise GoalError(tr("{name}: progress is 0 to 100 %", name=k.name))
            k.unit, k.start, k.target, k.current = None, Decimal(0), None, None
        elif k.target is None:
            raise GoalError(tr("{name}: a target is needed", name=k.name))
        elif k.target == k.start:
            raise GoalError(tr("{name}: the target differs from the start", name=k.name))
        else:
            k.estimate = None
        if k.due_month is not None:
            k.due_month = k.due_month.replace(day=1)


def _save_key_results(conn: Connection, goal_id: int, wanted: list[KeyResultIn]) -> bool:
    """The goal's key results as given, in order: those left out deleted, the rest changed or
    added. Returns whether anything changed."""
    existing_rows = {
        r.id: r
        for r in conn.execute(select(goal_key_result).where(goal_key_result.c.goal_id == goal_id))
    }
    own = set(existing_rows)
    seen_ids: set[int] = set()
    for k in wanted:
        if k.key_result_id is not None:
            if k.key_result_id in seen_ids:
                raise GoalError(tr("a key result was sent twice"))
            seen_ids.add(k.key_result_id)
    if seen_ids - own:
        raise GoalError(tr("a key result of another goal"))
    changed = bool(own - seen_ids)
    if own - seen_ids:
        conn.execute(delete(goal_key_result).where(goal_key_result.c.id.in_(own - seen_ids)))
    for position, k in enumerate(wanted):
        values = {
            "position": position,
            "kind": k.kind,
            "estimate": k.estimate,
            "name": k.name,
            "unit": k.unit,
            "start_value": k.start,
            "target_value": k.target,
            "current_value": k.current,
            "due_month": k.due_month,
        }
        if k.key_result_id is None:
            conn.execute(insert(goal_key_result).values(goal_id=goal_id, **values))
            changed = True
        else:
            prev = existing_rows[k.key_result_id]._mapping
            if any(prev[col] != val for col, val in values.items()):
                conn.execute(
                    update(goal_key_result)
                    .where(goal_key_result.c.id == k.key_result_id)
                    .values(**values)
                )
                changed = True
    return changed


def _check_in(conn: Connection, goal_id: int, check_in: CheckInIn) -> None:
    """A check-in of the goal as it now stands."""
    status = conn.execute(select(goal.c.status).where(goal.c.goal_id == goal_id)).scalar()
    results = [
        _key_result(k)
        for k in conn.execute(
            select(goal_key_result)
            .where(goal_key_result.c.goal_id == goal_id)
            .order_by(goal_key_result.c.position)
        )
    ]

    def text(value: Decimal | None) -> str | None:
        return None if value is None else str(value)

    values: dict[str, object] = {
        "goal_id": goal_id,
        "status": status,
        "comment": _text(check_in.comment),
        "progress": mean(k.progress for k in results),
        "key_results": [
            {
                "name": k.name,
                "unit": k.unit if k.kind == "measured" else "%",
                "value": text(k.current)
                if k.kind == "measured"
                else text(None if k.estimate is None else k.estimate * 100),
                "target": text(k.target),
                "progress": text(k.progress),
            }
            for k in results
        ],
    }
    if check_in.at is not None:
        values["at"] = check_in.at
    conn.execute(insert(goal_check_in).values(**values))


def save_goal(
    engine: Engine,
    user: User,
    round_code: str,
    goal_id: int | None,
    values: GoalIn,
    expected: int | None = None,
) -> int:
    """Add a goal to the round's fiscal year, or change one, with its contributions and key
    results, and record a check-in when one is given. Entity
    goals are their approvers' and controllers'; a cost center's goals are its planners' and
    controllers'; a goal's owner changes it too."""
    title = values.title.strip()
    if not title:
        raise GoalError(tr("a goal needs a title"))
    _check_contributions(values.contributions, values.kind)
    if values.key_results is not None:
        _check_key_results(values.key_results)
    try:
        with unit_of_work(engine, user) as conn:
            _require_on(conn)
            r = get_round(conn, round_code)
            row: dict[str, object] = {
                "title": title,
                "description": _text(values.description),
                "kind": values.kind,
                "status": values.status,
            }
            rights = _rights(conn, user)
            existing_contributions: dict[tuple[int | None, int | None], tuple[int, int]] = {}
            removed: list[int] = []
            handoff_owner: int | None = None
            handoff = False
            before_version: int | None = None
            if goal_id is None:
                row["owner_id"] = _user_id(conn, values.owner)
                if values.entity:
                    if values.entity == NO_ENTITY:
                        raise GoalError(tr("an entity goal belongs to an entity"))
                    entity = _member_id(conn, ENTITY, values.entity)
                    if not rights.unit(entity, None):
                        raise AccessError(tr("you may not set goals for this entity"))
                    unit = {"entity_id": entity}
                elif values.cost_center:
                    cc = _member_id(conn, COST_CENTER, values.cost_center)
                    if not rights.unit(None, cc):
                        raise AccessError(tr("you may not set goals for this cost center"))
                    unit = {"cost_center_id": cc}
                else:
                    raise GoalError(tr("a goal belongs to an entity or a cost center"))
                goal_id = int(
                    conn.execute(
                        insert(goal)
                        .values(fiscal_year=r.fiscal_year, **unit, **row)
                        .returning(goal.c.goal_id)
                    ).scalar_one()
                )
            else:
                current = conn.execute(
                    select(
                        goal.c.entity_id,
                        goal.c.cost_center_id,
                        goal.c.owner_id,
                        goal.c.fiscal_year,
                        goal.c.row_version,
                    ).where(goal.c.goal_id == goal_id)
                ).first()
                if current is None or current.fiscal_year != r.fiscal_year:
                    raise GoalError(tr("the goal no longer exists"))
                unit_write = rights.unit(current.entity_id, current.cost_center_id)
                if not (unit_write or current.owner_id == user.user_id):
                    raise AccessError(tr("you may not change this goal"))
                before_version = int(current.row_version)
                new_owner = _user_id(conn, values.owner, keep=current.owner_id)
                # An owner-only user handing off ownership keeps owner_id until child rows are
                # written so row-level security on contributions, key results and check-ins passes.
                if not unit_write and new_owner != current.owner_id:
                    handoff = True
                    handoff_owner = new_owner
                    row["owner_id"] = current.owner_id
                else:
                    row["owner_id"] = new_owner
                existing_contributions = {
                    (c.initiative_id, c.parent_goal_id): (c.id, c.weight)
                    for c in conn.execute(
                        select(
                            goal_contribution.c.id,
                            goal_contribution.c.initiative_id,
                            goal_contribution.c.parent_goal_id,
                            goal_contribution.c.weight,
                        ).where(goal_contribution.c.goal_id == goal_id)
                    )
                }
                wanted_keys = {(c.initiative_id, c.parent_goal_id) for c in values.contributions}
                removed = [
                    cid
                    for key, (cid, _) in existing_contributions.items()
                    if key not in wanted_keys
                ]
                # Delete removed contributions first so turning a goal operative succeeds.
                if removed:
                    conn.execute(
                        delete(goal_contribution).where(goal_contribution.c.id.in_(removed))
                    )
                where = [goal.c.goal_id == goal_id]
                if expected is not None:
                    where.append(goal.c.row_version == expected)
                if conn.execute(update(goal).where(*where).values(**row)).rowcount == 0:
                    raise _missing_or_changed(conn, goal.c.goal_id == goal_id, "goal")
            child_changed = bool(removed) or _sync_contributions(
                conn, goal_id, values.contributions, existing_contributions
            )
            if values.key_results is not None:
                child_changed = (
                    _save_key_results(conn, goal_id, values.key_results) or child_changed
                )
            if values.check_in is not None:
                _check_in(conn, goal_id, values.check_in)
                child_changed = True
            if values.investments is not None:
                _link_investments(conn, user, r, goal_id, values.investments)
            if handoff:
                conn.execute(
                    update(goal).where(goal.c.goal_id == goal_id).values(owner_id=handoff_owner)
                )
            elif before_version is not None and child_changed:
                # Bump row_version when only child records changed so optimistic locking catches
                # concurrent key-result, contribution or check-in edits.
                conn.execute(
                    update(goal)
                    .where(goal.c.goal_id == goal_id, goal.c.row_version == before_version)
                    .values(row_version=before_version + 1)
                )
            return goal_id
    except DBAPIError as e:
        raise _refusal(e) from None


def delete_goal(engine: Engine, user: User, goal_id: int) -> None:
    """Delete a goal; what contributed to it and the investments serving it are let go."""
    try:
        with unit_of_work(engine, user) as conn:
            _require_on(conn)
            unit = conn.execute(
                select(goal.c.entity_id, goal.c.cost_center_id).where(goal.c.goal_id == goal_id)
            ).first()
            if unit is None:
                raise GoalError(tr("the goal no longer exists"))
            if not _rights(conn, user).unit(unit.entity_id, unit.cost_center_id):
                raise AccessError(tr("you may not delete this goal"))
            conn.execute(delete(goal).where(goal.c.goal_id == goal_id))
    except DBAPIError as e:
        raise _refusal(e) from None


def investment_fits(conn: Connection, item_id: int, goal_id: int) -> bool:
    """Whether ``item_id`` may serve ``goal_id``: not a project's line, same fiscal year, and
    same cost center or entity."""
    item_cc, goal_ent = member.alias("item_cc"), member.alias("goal_ent")
    row = conn.execute(
        select(
            capex_item.c.project_id,
            capex_item.c.cost_center_id,
            item_cc.c.entity_code.label("item_entity"),
            planning_round.c.fiscal_year.label("item_year"),
            goal.c.fiscal_year.label("goal_year"),
            goal.c.cost_center_id.label("goal_cc"),
            goal.c.entity_id.label("goal_entity_id"),
            goal_ent.c.code.label("goal_entity"),
        )
        .select_from(capex_item)
        .join(planning_round, planning_round.c.version_id == capex_item.c.version_id)
        .join(item_cc, item_cc.c.member_id == capex_item.c.cost_center_id)
        .join(goal, goal.c.goal_id == goal_id)
        .outerjoin(goal_ent, goal_ent.c.member_id == goal.c.entity_id)
        .where(capex_item.c.item_id == item_id)
    ).first()
    if row is None or row.project_id is not None or row.item_year != row.goal_year:
        return False
    if row.goal_cc is not None:
        return bool(row.goal_cc == row.cost_center_id)
    return bool(row.goal_entity is not None and row.item_entity == row.goal_entity)


def parent_fits(conn: Connection, child_goal_id: int, parent_goal_id: int) -> bool:
    """Whether ``child_goal_id`` (a cost center's goal) may contribute to ``parent_goal_id``
    (an entity goal of its entity in the same fiscal year)."""
    child, parent = goal.alias("child"), goal.alias("parent")
    cc, ent = member.alias("cc"), member.alias("ent")
    row = conn.execute(
        select(
            child.c.fiscal_year.label("cy"),
            parent.c.fiscal_year.label("py"),
            cc.c.entity_code,
            ent.c.code.label("ent_code"),
        )
        .select_from(child)
        .join(parent, parent.c.goal_id == parent_goal_id)
        .join(cc, cc.c.member_id == child.c.cost_center_id)
        .join(ent, ent.c.member_id == parent.c.entity_id)
        .where(child.c.goal_id == child_goal_id)
    ).first()
    return row is not None and row.cy == row.py and row.entity_code == row.ent_code


def _link_investments(
    conn: Connection, user: User, r: RoundRef, goal_id: int, item_ids: Iterable[int]
) -> None:
    wanted = set(item_ids)
    rights = cost_center_rights(conn, user)
    rows = conn.execute(
        select(capex_item.c.item_id, capex_item.c.cost_center_id, capex_item.c.project_id).where(
            capex_item.c.version_id == r.version_id
        )
    ).all()
    removable = {i.item_id for i in rows if rights.get(i.cost_center_id, False)}
    writable = {
        i.item_id for i in rows if i.project_id is None and rights.get(i.cost_center_id, False)
    }
    if not wanted <= writable:
        raise AccessError(tr("you may not link these investments"))
    conn.execute(
        delete(goal_investment).where(
            and_(
                goal_investment.c.goal_id == goal_id,
                goal_investment.c.item_id.in_(removable - wanted),
            )
        )
    )
    if wanted:
        stmt = pg_insert(goal_investment).values(
            [{"item_id": i, "goal_id": goal_id} for i in sorted(wanted)]
        )
        conn.execute(
            stmt.on_conflict_do_update(
                index_elements=["item_id"],
                set_={"goal_id": stmt.excluded.goal_id},
                where=goal_investment.c.goal_id != stmt.excluded.goal_id,
            )
        )


def link_investments(
    engine: Engine, user: User, round_code: str, goal_id: int, item_ids: Iterable[int]
) -> None:
    """The round's investments that serve the goal, replacing those the user writes; an
    investment serving another goal moves to this one."""
    try:
        with unit_of_work(engine, user) as conn:
            _require_on(conn)
            r = get_round(conn, round_code)
            _link_investments(conn, user, r, goal_id, item_ids)
    except DBAPIError as e:
        raise _refusal(e) from None


# --- What an investment serves, for the investments list ---------------------------------------


@dataclass
class GoalMark:
    """The goal an investment or large project serves, and the initiatives behind it: those
    the goal contributes to, directly or through an entity goal."""

    title: str
    level: Literal["entity", "cost_center"]
    initiatives: list[str]  # codes


def marks(conn: Connection, item_ids: list[int]) -> dict[int, GoalMark]:
    """The goal each of the investments serves; none while goals are off."""
    if not item_ids or not enabled(conn):
        return {}
    rows = conn.execute(
        select(goal_investment.c.item_id, goal.c.goal_id, goal.c.title, goal.c.entity_id)
        .join(goal, goal.c.goal_id == goal_investment.c.goal_id)
        .where(goal_investment.c.item_id.in_(item_ids))
    ).all()
    if not rows:
        return {}
    direct: dict[int, set[str]] = {}
    parents: dict[int, set[int]] = {}

    def read(goal_ids: set[int]) -> None:
        for c in conn.execute(
            select(
                goal_contribution.c.goal_id, goal_contribution.c.parent_goal_id, initiative.c.code
            )
            .outerjoin(initiative, initiative.c.initiative_id == goal_contribution.c.initiative_id)
            .where(goal_contribution.c.goal_id.in_(goal_ids))
        ):
            if c.code is not None:
                direct.setdefault(c.goal_id, set()).add(c.code)
            elif c.parent_goal_id is not None:
                parents.setdefault(c.goal_id, set()).add(c.parent_goal_id)

    read({r.goal_id for r in rows})
    if above := {p for ps in parents.values() for p in ps}:
        read(above)

    def served(goal_id: int) -> list[str]:
        codes = set(direct.get(goal_id, set()))
        for p in parents.get(goal_id, set()):
            codes |= direct.get(p, set())
        return sorted(codes)

    return {
        r.item_id: GoalMark(
            r.title, "entity" if r.entity_id is not None else "cost_center", served(r.goal_id)
        )
        for r in rows
    }
