"""Investments into a new round (ADR 0044).

A round of the same fiscal year as its source takes the source's investments and large projects
as they stand, the declined ones left behind: with their cash out, confirmation, note threads and
the goal they serve. Runs inside the round's creation, which writes as the system user.

A round of the next fiscal year takes over what wasn't declined, item by item, decided by those
who plan its cost center: realized and obsolete end, kept becomes an investment of the round with
what is left for the new year."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import Connection, Engine, exists, func, insert, select
from sqlalchemy.exc import DBAPIError

from planlayer.access import AccessError, User, cost_center_rights, reads_cost_center
from planlayer.capex.common import refusal, settings_of
from planlayer.domain.capex import CapexError
from planlayer.goals import CARRY_LOCK, investment_fits
from planlayer.rounds import RoundRef, fiscal_periods, get_round, not_open
from planlayer.sheet import LockedError
from planlayer.store.schema import (
    MODULE_COST_CENTER,
    capex_carry,
    capex_cash_out,
    capex_item,
    goal,
    goal_carry,
    goal_investment,
    member,
    note,
    note_mention,
    note_thread,
    planning_round,
    round_member,
    version,
)
from planlayer.store.uow import unit_of_work
from planlayer.texts import tr

ITEM_COLUMNS = (
    "kind", "cost_center_id", "name", "type_id", "priority", "start_month", "amount", "status",
    "status_by", "status_at", "created_by", "created_at",
)  # fmt: skip


def copy_investments(conn: Connection, source_id: int, target_id: int, planned: set[int]) -> int:
    """The source round's investments and large projects but the declined, on the cost centers
    planned in the target round, copied into it. Returns how many were copied, lines counted."""
    rows = conn.execute(
        select(capex_item)
        .where(capex_item.c.version_id == source_id, capex_item.c.cost_center_id.in_(planned))
        .order_by(capex_item.c.project_id.is_not(None), capex_item.c.item_id)
    ).all()
    declined = {r.item_id for r in rows if r.status == "declined"}
    new: dict[int, int] = {}
    for r in rows:  # projects and single investments first, then the projects' lines
        if r.item_id in declined or r.project_id in declined:
            continue
        if r.project_id is not None and r.project_id not in new:
            continue
        values = {c: getattr(r, c) for c in ITEM_COLUMNS}
        values["project_id"] = new.get(r.project_id) if r.project_id is not None else None
        new[r.item_id] = conn.execute(
            insert(capex_item)
            .values(version_id=target_id, **values)
            .returning(capex_item.c.item_id)
        ).scalar_one()
    if not new:
        return 0
    cash = conn.execute(select(capex_cash_out).where(capex_cash_out.c.item_id.in_(list(new)))).all()
    if cash:
        conn.execute(
            insert(capex_cash_out),
            [{"item_id": new[c.item_id], "period": c.period, "amount": c.amount} for c in cash],
        )
    links = [
        {"item_id": new[i], "goal_id": g}
        for i, g in conn.execute(
            select(goal_investment.c.item_id, goal_investment.c.goal_id).where(
                goal_investment.c.item_id.in_(list(new))
            )
        )
        if investment_fits(conn, new[i], g)
    ]
    if links:
        conn.execute(insert(goal_investment), links)
    _copy_threads(conn, new)
    return len(new)


def _copy_threads(conn: Connection, new: dict[int, int]) -> None:
    """Each investment's note threads, with their notes and mentions, onto its copy. A thread
    keeps the round it was last written in, so it shows as it did."""
    threads = conn.execute(
        select(note_thread)
        .where(note_thread.c.capex_item_id.in_(list(new)))
        .order_by(note_thread.c.thread_id)
    ).all()
    for th in threads:
        thread_id = conn.execute(
            insert(note_thread)
            .values(
                module=th.module,
                capex_item_id=new[th.capex_item_id],
                round_id=th.round_id,
                assignee_id=th.assignee_id,
                resolved_at=th.resolved_at,
                resolved_by=th.resolved_by,
                created_at=th.created_at,
                created_by=th.created_by,
            )
            .returning(note_thread.c.thread_id)
        ).scalar_one()
        for n in conn.execute(
            select(note).where(note.c.thread_id == th.thread_id).order_by(note.c.note_id)
        ):
            note_id = conn.execute(
                insert(note)
                .values(
                    thread_id=thread_id,
                    author_id=n.author_id,
                    body=n.body,
                    created_at=n.created_at,
                    edited_at=n.edited_at,
                )
                .returning(note.c.note_id)
            ).scalar_one()
            mentioned = conn.execute(
                select(note_mention.c.user_id).where(note_mention.c.note_id == n.note_id)
            ).scalars()
            users = [{"note_id": note_id, "user_id": u} for u in mentioned]
            if users:
                conn.execute(insert(note_mention), users)


# --- Taken over into the next year ---------------------------------------------------------------


@dataclass
class TakenOver:
    """An investment or large project of the year before, not decided yet for the round."""

    item_id: int
    kind: str  # line / project
    name: str
    cost_center_code: str
    cost_center_name: str
    status: str  # open / confirmed
    amount: Decimal | None  # as planned in the year before; a project: its lines'
    left: Decimal | None  # what is left for the new year, kept as the new amount
    lines: int  # a project's lines with something left
    goal: str | None  # the title of the goal it served
    can_decide: bool


@dataclass
class TakenOverView:
    source: str | None  # the round they come from; None: nothing to take over
    items: list[TakenOver]


def _source(conn: Connection, r: RoundRef) -> RoundRef | None:
    """The round of the year before that the round was set up like, when the round plans
    investments and the source did."""
    copied = conn.execute(
        select(planning_round.c.copied_from).where(planning_round.c.version_id == r.version_id)
    ).scalar()
    if copied is None or settings_of(conn, r.version_id) is None:
        return None
    code = conn.execute(select(version.c.code).where(version.c.version_id == copied)).scalar_one()
    source = get_round(conn, code)
    if source.fiscal_year != r.fiscal_year - 1 or settings_of(conn, source.version_id) is None:
        return None
    return source


def _left(
    item_id: int, amount: Decimal | None, cash: dict[int, list[Any]], start: date
) -> Decimal | None:
    """What is left of a single investment or a line for the year starting at ``start``: its
    cash out from then on, or with no schedule its whole amount."""
    scheduled = cash.get(item_id)
    if not scheduled:
        return amount
    return sum((c.amount for c in scheduled if c.period >= start), Decimal(0))


def _open_items(conn: Connection, source: RoundRef, target: RoundRef) -> list[Any]:
    """The source round's single investments and large projects not declined and not decided
    for the target round, on cost centers planned in the target round, the user's to read."""
    return list(
        conn.execute(
            select(capex_item, member.c.code.label("cc_code"), member.c.name.label("cc_name"))
            .join(member, member.c.member_id == capex_item.c.cost_center_id)
            .join(
                round_member,
                (round_member.c.version_id == target.version_id)
                & (round_member.c.module == MODULE_COST_CENTER)
                & (round_member.c.member_id == capex_item.c.cost_center_id)
                & round_member.c.enabled.is_(True),
            )
            .where(
                capex_item.c.version_id == source.version_id,
                capex_item.c.project_id.is_(None),
                capex_item.c.status != "declined",
                reads_cost_center(capex_item.c.cost_center_id),
                ~exists().where(
                    capex_carry.c.version_id == target.version_id,
                    capex_carry.c.item_id == capex_item.c.item_id,
                ),
            )
            .order_by(member.c.code, capex_item.c.name)
        )
    )


def _lines(conn: Connection, project_ids: list[int]) -> dict[int, list[Any]]:
    out: dict[int, list[Any]] = {}
    for line in conn.execute(
        select(capex_item)
        .where(capex_item.c.project_id.in_(project_ids))
        .order_by(capex_item.c.item_id)
    ):
        out.setdefault(line.project_id, []).append(line)
    return out


def _cash(conn: Connection, ids: list[int]) -> dict[int, list[Any]]:
    out: dict[int, list[Any]] = {}
    for c in conn.execute(select(capex_cash_out).where(capex_cash_out.c.item_id.in_(ids))):
        out.setdefault(c.item_id, []).append(c)
    return out


def _lock_reason(r: RoundRef, user: User) -> str | None:
    if r.status == "open" or (r.status == "setup" and user.is_controller):
        return None
    return not_open(r.status)


def taken_over(engine: Engine, user: User, code: str) -> TakenOverView:
    with unit_of_work(engine, user) as conn:
        r = get_round(conn, code)
        source = _source(conn, r)
        if source is None:
            return TakenOverView(None, [])
        items = _open_items(conn, source, r)
        lines = _lines(conn, [i.item_id for i in items if i.kind == "project"])
        ids = [i.item_id for i in items] + [x.item_id for ls in lines.values() for x in ls]
        cash = _cash(conn, ids)
        start = fiscal_periods(conn, r.fiscal_year)[0]
        served = dict(
            conn.execute(
                select(goal_investment.c.item_id, goal.c.title)
                .join(goal, goal.c.goal_id == goal_investment.c.goal_id)
                .where(goal_investment.c.item_id.in_([i.item_id for i in items]))
            ).all()
        )
        rights = cost_center_rights(conn, user)
        locked = _lock_reason(r, user) is not None
        out = []
        for i in items:
            if i.kind == "project":
                own = lines.get(i.item_id, [])
                parts = [_left(x.item_id, x.amount, cash, start) for x in own]
                amount: Decimal | None = sum((x.amount or Decimal(0) for x in own), Decimal(0))
                left: Decimal | None = (
                    None
                    if own and all(p is None for p in parts)
                    else sum((p or Decimal(0) for p in parts), Decimal(0))
                )
                count = sum(1 for p in parts if p is None or p > 0)
            else:
                amount, left, count = i.amount, _left(i.item_id, i.amount, cash, start), 0
            out.append(
                TakenOver(
                    i.item_id, i.kind, i.name, i.cc_code, i.cc_name, i.status, amount, left, count,
                    served.get(i.item_id), not locked and rights.get(i.cost_center_id, False),
                )
            )  # fmt: skip
        return TakenOverView(source.name, out)


Decision = Literal["realized", "obsolete", "kept"]


def settle(engine: Engine, user: User, code: str, item_id: int, decision: Decision) -> None:
    """Decide on an investment or large project of the year before for the round: realized or
    obsolete, it ends; kept, it becomes an investment of the round, open, with what is left for
    the new year, serving its goal's copy once that goal is kept."""
    try:
        with unit_of_work(engine, user) as conn:
            r = get_round(conn, code)
            conn.execute(select(func.pg_advisory_xact_lock(CARRY_LOCK, r.fiscal_year)))
            r = get_round(conn, code, lock="share")
            if (reason := _lock_reason(r, user)) is not None:
                raise LockedError(reason)
            source = _source(conn, r)
            items = [] if source is None else _open_items(conn, source, r)
            old = next((i for i in items if i.item_id == item_id), None)
            if old is None:
                raise CapexError(tr("the investment is no longer open to take over"))
            if not cost_center_rights(conn, user).get(old.cost_center_id, False):
                raise AccessError(tr("you may not settle this investment"))
            new_id = _keep(conn, r, old) if decision == "kept" else None
            conn.execute(
                insert(capex_carry).values(
                    version_id=r.version_id, item_id=item_id, decision=decision, new_item_id=new_id
                )
            )
            if new_id is not None:
                _follow_goal(conn, item_id, new_id)
    except DBAPIError as e:
        raise refusal(e) from None


def _keep(conn: Connection, r: RoundRef, old: Any) -> int:
    """The kept investment in the round, open, with what is left of it; a project with its lines
    that have something left."""
    start = fiscal_periods(conn, r.fiscal_year)[0]
    own = [old] if old.kind == "line" else _lines(conn, [old.item_id]).get(old.item_id, [])
    cash = _cash(conn, [x.item_id for x in own])

    def values(item: Any) -> dict[str, object]:
        month = item.start_month
        return {
            "version_id": r.version_id,
            "kind": item.kind,
            "cost_center_id": old.cost_center_id,
            "name": item.name,
            "type_id": item.type_id,
            "start_month": month if month is not None and month >= start else None,
        }

    if old.kind == "line":
        left = _left(old.item_id, old.amount, cash, start)
        if left == 0:
            raise CapexError(
                tr(
                    "{name}: nothing is left of it for {fiscal_year}",
                    name=old.name,
                    fiscal_year=r.fiscal_year,
                )
            )
        return int(
            conn.execute(
                insert(capex_item)
                .values(**values(old), priority=old.priority, amount=left, status="open")
                .returning(capex_item.c.item_id)
            ).scalar_one()
        )
    parts = [(x, _left(x.item_id, x.amount, cash, start)) for x in own]
    parts = [(x, left) for x, left in parts if left != 0]
    if not parts:
        raise CapexError(
            tr(
                "{name}: nothing is left of its lines for {fiscal_year}",
                name=old.name,
                fiscal_year=r.fiscal_year,
            )
        )
    project = int(
        conn.execute(
            insert(capex_item)
            .values(
                version_id=r.version_id, kind="project", cost_center_id=old.cost_center_id,
                name=old.name, priority=old.priority, status="open",
            )
            .returning(capex_item.c.item_id)
        ).scalar_one()
    )  # fmt: skip
    for x, left in parts:
        conn.execute(insert(capex_item).values(**values(x), project_id=project, amount=left))
    return project


def _follow_goal(conn: Connection, old_id: int, new_id: int) -> None:
    """The kept investment serves its old goal's copy, if that goal was kept already."""
    goal_id = conn.execute(
        select(goal_investment.c.goal_id).where(goal_investment.c.item_id == old_id)
    ).scalar()
    if goal_id is None:
        return
    successor = conn.execute(
        select(goal_carry.c.new_goal_id).where(goal_carry.c.goal_id == goal_id)
    ).scalar()
    if successor is not None and investment_fits(conn, new_id, int(successor)):
        conn.execute(insert(goal_investment).values(item_id=new_id, goal_id=successor))


def open_count(conn: Connection, r: RoundRef) -> int:
    """How many investments and large projects of the year before the round has still to settle,
    of those the user reads."""
    source = _source(conn, r)
    return 0 if source is None else len(_open_items(conn, source, r))
