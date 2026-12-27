"""Goals taken over into the next fiscal year (ADR 0044).

Every goal of the previous fiscal year that isn't achieved, missed or dropped shows as taken over
until those responsible decide: kept, it becomes a goal of the new year as it stood, with its key
results and the contributions that still fit; discarded, it ends. A contribution to an entity
goal follows that goal's copy, whichever of the two is kept first.

The decision is written with the user's own rights, so the database enforces who decides; the
copy and the contributions that follow it are its consequence and written as the system user,
as they may touch goals of other cost centers."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from sqlalchemy import ColumnElement, Connection, Engine, and_, exists, func, insert, select, update
from sqlalchemy.exc import DBAPIError

from planlayer.access import AccessError, User
from planlayer.domain.goals import mean
from planlayer.goals import (
    CARRY_LOCK,
    DONE,
    GoalError,
    Person,
    Rights,
    Status,
    _key_result,
    _refusal,
    _require_on,
    _rights,
    enabled,
    investment_fits,
    parent_fits,
)
from planlayer.rounds import get_round
from planlayer.store.schema import (
    capex_carry,
    goal,
    goal_carry,
    goal_contribution,
    goal_investment,
    goal_key_result,
    initiative,
    member,
)
from planlayer.store.uow import system_rights, unit_of_work
from planlayer.texts import tr


@dataclass
class TakenOver:
    """An open goal of the previous fiscal year, not decided yet."""

    goal_id: int
    level: Literal["entity", "cost_center"]
    entity_code: str
    cost_center_code: str | None
    kind: str
    title: str
    owner: Person | None
    status: Status | None
    progress: Decimal | None
    can_decide: bool


def _open(year: int) -> list[ColumnElement[bool]]:
    """The goals of the year still open to take over into the next."""
    return [
        goal.c.fiscal_year == year,
        func.coalesce(goal.c.status, "").not_in(DONE),
        ~exists().where(goal_carry.c.goal_id == goal.c.goal_id),
    ]


def taken_over(
    conn: Connection, user: User, rights: Rights, people: dict[int, Person], year: int
) -> list[TakenOver]:
    """The open goals of the year before ``year``, not decided yet, in board order."""
    cc, ent = member.alias("cc"), member.alias("ent")
    rows = conn.execute(
        select(goal, cc.c.code.label("cc_code"), cc.c.entity_code, ent.c.code.label("ent_code"))
        .outerjoin(cc, cc.c.member_id == goal.c.cost_center_id)
        .outerjoin(ent, ent.c.member_id == goal.c.entity_id)
        .where(*_open(year - 1))
        .order_by(goal.c.goal_id)
    ).all()
    results: dict[int, list[Decimal | None]] = {}
    for k in conn.execute(
        select(goal_key_result).where(goal_key_result.c.goal_id.in_([r.goal_id for r in rows]))
    ):
        results.setdefault(k.goal_id, []).append(_key_result(k).progress)
    return [
        TakenOver(
            r.goal_id,
            "entity" if r.entity_id is not None else "cost_center",
            r.ent_code if r.entity_id is not None else (r.entity_code or ""),
            r.cc_code,
            r.kind,
            r.title,
            people.get(r.owner_id) if r.owner_id else None,
            r.status,
            mean(results.get(r.goal_id, [])),
            rights.unit(r.entity_id, r.cost_center_id) or r.owner_id == user.user_id,
        )
        for r in rows
    ]


def settle(engine: Engine, user: User, round_code: str, goal_id: int, keep: bool) -> None:
    """Decide on an open goal of the year before the round's: keep it into the round's year,
    or discard it."""
    try:
        with unit_of_work(engine, user) as conn:
            _require_on(conn)
            r = get_round(conn, round_code)
            conn.execute(select(func.pg_advisory_xact_lock(CARRY_LOCK, r.fiscal_year)))
            old = conn.execute(
                select(goal).where(goal.c.goal_id == goal_id, *_open(r.fiscal_year - 1))
            ).first()
            if old is None:
                raise GoalError(tr("the goal is no longer open to take over"))
            if not (
                _rights(conn, user).unit(old.entity_id, old.cost_center_id)
                or old.owner_id == user.user_id
            ):
                raise AccessError(tr("you may not decide on this goal"))
            conn.execute(
                insert(goal_carry).values(goal_id=goal_id, decision="kept" if keep else "discarded")
            )
            if not keep:
                return
            with system_rights(conn, actor=user.login):
                new_id = _copy(conn, old, r.fiscal_year)
                conn.execute(
                    update(goal_carry)
                    .where(goal_carry.c.goal_id == goal_id)
                    .values(new_goal_id=new_id)
                )
                _follow(conn, goal_id, new_id)
    except DBAPIError as e:
        raise _refusal(e) from None


def successor(conn: Connection, goal_id: int) -> int | None:
    """The next year's copy of a goal, once kept."""
    found = conn.execute(
        select(goal_carry.c.new_goal_id).where(goal_carry.c.goal_id == goal_id)
    ).scalar()
    return None if found is None else int(found)


def _copy(conn: Connection, old: object, year: int) -> int:
    """The goal as it stood, in ``year``: its key results, its contributions that still fit."""
    o = old._mapping  # type: ignore[attr-defined]
    new_id = int(
        conn.execute(
            insert(goal)
            .values(
                fiscal_year=year,
                entity_id=o["entity_id"],
                cost_center_id=o["cost_center_id"],
                kind=o["kind"],
                title=o["title"],
                description=o["description"],
                owner_id=o["owner_id"],
                status=o["status"],
            )
            .returning(goal.c.goal_id)
        ).scalar_one()
    )
    results = conn.execute(
        select(goal_key_result).where(goal_key_result.c.goal_id == o["goal_id"])
    ).all()
    if results:
        columns = [c.name for c in goal_key_result.c if c.name not in ("id", "goal_id")]
        conn.execute(
            insert(goal_key_result),
            [{"goal_id": new_id, **{c: getattr(k, c) for c in columns}} for k in results],
        )
    if o["kind"] != "strategic":
        return new_id
    running = select(initiative.c.initiative_id).where(
        initiative.c.closed.is_(False),
        initiative.c.first_year <= year,
        func.coalesce(initiative.c.last_year, year) >= year,
    )
    keep = []
    for c in conn.execute(
        select(goal_contribution).where(goal_contribution.c.goal_id == o["goal_id"])
    ):
        if c.initiative_id is not None:
            if conn.execute(running.where(initiative.c.initiative_id == c.initiative_id)).first():
                keep.append({"initiative_id": c.initiative_id, "weight": c.weight})
        elif (parent := successor(conn, c.parent_goal_id)) is not None and parent_fits(
            conn, new_id, parent
        ):
            keep.append({"parent_goal_id": parent, "weight": c.weight})
    if keep:
        conn.execute(
            insert(goal_contribution),
            [{"goal_id": new_id, "initiative_id": None, "parent_goal_id": None, **k} for k in keep],
        )
    return new_id


def _follow(conn: Connection, old_id: int, new_id: int) -> None:
    """Goals kept before this one that contributed to it contribute to its copy too; investments
    kept before it that served it serve its copy (ADR 0044)."""
    kept = conn.execute(
        select(capex_carry.c.new_item_id)
        .join(goal_investment, goal_investment.c.item_id == capex_carry.c.item_id)
        .where(goal_investment.c.goal_id == old_id, capex_carry.c.new_item_id.is_not(None))
    ).scalars()
    for item in kept:
        if (
            investment_fits(conn, item, new_id)
            and not conn.execute(
                select(goal_investment.c.item_id).where(goal_investment.c.item_id == item)
            ).first()
        ):
            conn.execute(insert(goal_investment).values(item_id=item, goal_id=new_id))
    for c in conn.execute(
        select(goal_contribution.c.goal_id, goal_contribution.c.weight).where(
            goal_contribution.c.parent_goal_id == old_id
        )
    ):
        child = successor(conn, c.goal_id)
        if (
            child is None
            or not parent_fits(conn, child, new_id)
            or conn.execute(
                select(goal.c.goal_id).where(goal.c.goal_id == child, goal.c.kind != "strategic")
            ).first()
        ):
            continue
        already = conn.execute(
            select(goal_contribution.c.id).where(
                and_(
                    goal_contribution.c.goal_id == child,
                    goal_contribution.c.parent_goal_id == new_id,
                )
            )
        ).first()
        if already is None:
            conn.execute(
                insert(goal_contribution).values(
                    goal_id=child, parent_goal_id=new_id, weight=c.weight
                )
            )


def open_count(conn: Connection, year: int) -> int:
    """How many open goals of the year before ``year`` are still to keep or discard."""
    if not enabled(conn):
        return 0
    return int(
        conn.execute(select(func.count()).select_from(goal).where(*_open(year - 1))).scalar_one()
    )
