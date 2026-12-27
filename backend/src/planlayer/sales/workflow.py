"""An entity's sales through the workflow (ADR 0043, ADR 0008): its planners submit or recall
them, its sales approvers and controllers approve or reject, controllers reopen. One status per
round and entity, in the module ``sales``."""

from typing import cast

from sqlalchemy import Connection, Engine, Table, exists, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from planlayer.access import AccessError, User, sales_rights
from planlayer.domain.workflow import Action, Status, WorkflowError, transition
from planlayer.rounds import NotFoundError, get_round, not_open
from planlayer.sales.sheet import enabled_entities
from planlayer.store.schema import (
    ENTITY,
    MODULE_SALES,
    approver_assignment,
    member,
    planner_grant,
    workflow_event,
    workflow_status,
)
from planlayer.store.uow import unit_of_work
from planlayer.texts import plural, tr


def _granted(conn: Connection, t: Table, user: User, entity_id: int) -> bool:
    return bool(
        conn.execute(
            select(
                exists().where(
                    t.c.module == MODULE_SALES,
                    t.c.member_id == entity_id,
                    t.c.user_id == user.user_id,
                )
            )
        ).scalar()
    )


def _granted_set(conn: Connection, t: Table, user: User, entity_ids: list[int]) -> set[int]:
    if not entity_ids:
        return set()
    return set(
        conn.execute(
            select(t.c.member_id).where(
                t.c.module == MODULE_SALES,
                t.c.user_id == user.user_id,
                t.c.member_id.in_(entity_ids),
            )
        ).scalars()
    )


def plans(conn: Connection, user: User, entity_id: int) -> bool:
    """Whether the user is one of the entity's sales planners (a controller plans none)."""
    return _granted(conn, planner_grant, user, entity_id)


def approves(conn: Connection, user: User, entity_id: int) -> bool:
    return _granted(conn, approver_assignment, user, entity_id)


def can_recall(
    conn: Connection, user: User, round_status: str, entity_id: int, status: Status
) -> bool:
    return round_status == "open" and status == "submitted" and plans(conn, user, entity_id)


def refusal(
    action: Action, *, can_write: bool, approver: bool, controller: bool, planner: bool
) -> str | None:
    """Why a user may not take ``action`` on an entity's sales, or None (ADR 0009's rules)."""
    match action:
        case "submit":
            return None if can_write else tr("you don't plan these sales")
        case "recall":
            return None if planner else tr("only who plans these sales may recall them")
        case "approve" | "reject":
            if planner:
                return (
                    tr("you can't approve sales you plan")
                    if action == "approve"
                    else tr("you can't reject sales you plan")
                )
            return None if controller or approver else tr("you aren't their approver")
        case "reopen":
            return None if controller else tr("only a controller may reopen")


def act(
    engine: Engine,
    actor: User,
    code: str,
    action: Action,
    entities: list[str],
    comment: str | None = None,
) -> list[str]:
    """Apply ``action`` to the entities' sales; all or nothing. Returns the codes."""
    if not entities:
        raise WorkflowError(tr("no entities given"))
    if action == "recall":
        comment = None
    with unit_of_work(engine, actor) as conn:
        r = get_round(conn, code, lock="share")
        if r.status != "open":
            raise WorkflowError(not_open(r.status))
        rights = sales_rights(conn, actor)
        found = dict(
            conn.execute(
                select(member.c.code, member.c.member_id).where(
                    member.c.dim_id == ENTITY,
                    member.c.is_group.is_(False),
                    member.c.code.in_(entities),
                )
            ).all()
        )
        missing = sorted(c for c in entities if c not in found or found[c] not in rights)
        if missing:
            raise NotFoundError(
                plural(
                    len(missing),
                    "entity {codes} not found",
                    "entities {codes} not found",
                    codes=", ".join(missing),
                )
            )
        state = enabled_entities(conn, r.version_id)
        off = sorted(c for c, m in found.items() if not state.get(m))
        if off:
            raise WorkflowError(tr("sales not planned in the round: {codes}", codes=", ".join(off)))
        ids = sorted(found.values())
        conn.execute(
            pg_insert(workflow_status)
            .values(
                [
                    {
                        "version_id": r.version_id,
                        "module": MODULE_SALES,
                        "unit_id": m,
                        "status": "not_started",
                    }
                    for m in ids
                ]
            )
            .on_conflict_do_nothing()
        )
        locked = conn.execute(
            select(workflow_status.c.unit_id, workflow_status.c.status)
            .where(
                workflow_status.c.version_id == r.version_id,
                workflow_status.c.module == MODULE_SALES,
                workflow_status.c.unit_id.in_(ids),
            )
            .order_by(workflow_status.c.unit_id)
            .with_for_update()
        ).all()
        codes = {m: c for c, m in found.items()}
        planned = _granted_set(conn, planner_grant, actor, ids)
        approved = _granted_set(conn, approver_assignment, actor, ids)
        changes: list[tuple[int, Status, Status]] = []
        for entity_id, status in locked:
            why = refusal(
                action,
                can_write=rights[entity_id],
                approver=entity_id in approved,
                controller=actor.is_controller,
                planner=entity_id in planned,
            )
            if why is not None:
                raise AccessError(tr("{code}: {reason}", code=codes[entity_id], reason=why))
            try:
                changes.append(
                    (entity_id, status, transition(cast(Status, status), action, comment))
                )
            except WorkflowError as e:
                raise WorkflowError(
                    tr("{code}: {reason}", code=codes[entity_id], reason=e)
                ) from None
        by_target: dict[Status, list[int]] = {}
        for entity_id, _, target in changes:
            by_target.setdefault(target, []).append(entity_id)
        for target, unit_ids in by_target.items():
            conn.execute(
                update(workflow_status)
                .where(
                    workflow_status.c.version_id == r.version_id,
                    workflow_status.c.module == MODULE_SALES,
                    workflow_status.c.unit_id.in_(unit_ids),
                )
                .values(status=target, changed_at=func.now(), changed_by=actor.login)
            )
        conn.execute(
            insert(workflow_event),
            [
                {
                    "version_id": r.version_id,
                    "module": MODULE_SALES,
                    "unit_id": m,
                    "actor": actor.login,
                    "from_status": s,
                    "to_status": t,
                    "comment": comment,
                }
                for m, s, t in changes
            ],
        )
    return sorted(codes[m] for m, _, _ in changes)
