"""The Status page for sales (ADR 0043): every entity whose sales the round plans and the user
reads, with its status, sales approvers, history and the actions this user may take."""

from collections import defaultdict
from datetime import date
from typing import cast

from sqlalchemy import Engine, select

from planlayer.access import User, sales_rights
from planlayer.domain.workflow import ACTIONS, Status, allows, is_overdue
from planlayer.rounds import get_round
from planlayer.sales.sheet import enabled_entities
from planlayer.sales.workflow import refusal
from planlayer.store.schema import (
    MODULE_SALES,
    app_user,
    approver_assignment,
    member,
    planner_grant,
    workflow_status,
)
from planlayer.store.uow import unit_of_work
from planlayer.workflow import Event, Overview, StatusRow, events


def status(engine: Engine, user: User, code: str, today: date) -> Overview:
    with unit_of_work(engine, user) as conn:
        r = get_round(conn, code)
        rights = sales_rights(conn, user)
        enabled = sorted(
            m for m, on in enabled_entities(conn, r.version_id).items() if on and m in rights
        )
        info = {
            row.member_id: row
            for row in conn.execute(
                select(member.c.member_id, member.c.code, member.c.name).where(
                    member.c.member_id.in_(enabled)
                )
            )
        }
        statuses = {
            row.unit_id: row
            for row in conn.execute(
                select(workflow_status).where(
                    workflow_status.c.version_id == r.version_id,
                    workflow_status.c.module == MODULE_SALES,
                    workflow_status.c.unit_id.in_(enabled),
                )
            )
        }
        # Sales planners and approvers per entity: (user id, login).
        people: dict[tuple[str, int], list[tuple[int, str]]] = defaultdict(list)
        for kind, table in (("planners", planner_grant), ("approvers", approver_assignment)):
            for m, user_id, login in conn.execute(
                select(table.c.member_id, app_user.c.user_id, app_user.c.login)
                .join(app_user, app_user.c.user_id == table.c.user_id)
                .where(
                    table.c.module == MODULE_SALES,
                    table.c.member_id.in_(enabled),
                    app_user.c.disabled.is_(False),
                )
                .order_by(app_user.c.login)
            ):
                people[(kind, m)].append((user_id, login))
        controllers = set(
            conn.execute(
                select(app_user.c.user_id).where(
                    app_user.c.is_controller,
                    app_user.c.disabled.is_(False),
                    app_user.c.is_system.is_(False),
                )
            ).scalars()
        )
        history: dict[str, list[Event]] = defaultdict(list)
        for ev in events(conn, r.version_id, enabled, MODULE_SALES):
            history[ev.cost_center].append(ev)

    rows: list[StatusRow] = []
    for m in sorted(enabled, key=lambda m: info[m].code):
        s = statuses.get(m)
        state = cast(Status, s.status if s else "not_started")
        planners = {u for u, _ in people[("planners", m)]}
        approver_ids = {u for u, _ in people[("approvers", m)]}
        actions = [
            a
            for a in ACTIONS
            if r.status == "open"
            and allows(a, state)
            and refusal(
                a,
                can_write=rights[m],
                approver=user.user_id in approver_ids,
                controller=user.is_controller,
                planner=user.user_id in planners,
            )
            is None
        ]
        rows.append(
            StatusRow(
                "entity",
                info[m].code,
                info[m].name,
                0,
                status=state,
                approvers=[login for _, login in people[("approvers", m)]],
                changed_at=s.changed_at if s else None,
                changed_by=s.changed_by if s else None,
                overdue=is_overdue(state, r.deadline, today),
                actions=actions,
                history=history.get(info[m].code, []),
                # Everyone who may approve them plans them (ADR 0008).
                no_approver=not ((approver_ids | controllers) - planners),
            )
        )
    return Overview(r, rows, [])
