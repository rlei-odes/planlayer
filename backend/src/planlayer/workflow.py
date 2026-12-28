"""Workflow per round x cost center (ADR 0008): transitions and the status page.

A cost center's approvers are the users assigned to the nearest node above it in the cost
center hierarchy; the controller may approve every cost center (ADR 0009). Who may act:

- **submit:** whoever may write the cost center (owner, deputy, controller);
- **approve, reject:** its approvers and the controller, but not someone who plans it;
- **reopen:** the controller.

The status page shows the enabled cost centers the user may read, with counts rolled up per
node over them, and per cost center the actions the user may take.
"""

from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal, cast

from sqlalchemy import Connection, Engine, Select, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from planlayer.access import (
    AccessError,
    User,
    approvers,
    cost_center_rights,
    plans,
    without_approver,
)
from planlayer.domain.workflow import (
    ACTIONS,
    STATUSES,
    Action,
    EventKind,
    Status,
    WorkflowError,
    allows,
    event_kind,
    is_overdue,
    refusal,
    transition,
)
from planlayer.rounds import NotFoundError, RoundRef, get_round, not_open, valid_cost_centers
from planlayer.store.bulk import chunked
from planlayer.store.schema import (
    COST_CENTER,
    H_COST_CENTER,
    MODULE_COST_CENTER,
    app_user,
    closure,
    member,
    round_member,
    workflow_event,
    workflow_status,
)
from planlayer.store.tree import children_of
from planlayer.store.uow import system_rights, unit_of_work
from planlayer.texts import plural, tr


@dataclass
class Event:
    """A status change of a cost center: who, when, what, and why for a reject or reopen."""

    cost_center: str
    cost_center_name: str
    at: datetime
    by: str  # display name; the login when no user has it
    login: str | None
    kind: EventKind
    comment: str | None


@dataclass
class StatusRow:
    kind: Literal["node", "cost_center", "entity"]  # an entity: its sales (ADR 0043)
    code: str
    name: str
    depth: int
    # Nodes: enabled cost centers below, per status.
    counts: dict[Status, int] = field(default_factory=dict)
    # Cost centers:
    status: Status | None = None
    owner: str | None = None
    approvers: list[str] = field(default_factory=list)  # empty: the controller
    changed_at: datetime | None = None
    changed_by: str | None = None
    overdue: bool = False
    actions: list[Action] = field(default_factory=list)  # what this user may do now
    history: list[Event] = field(default_factory=list)  # newest first
    # Everyone who may approve it plans it (ADR 0008): nobody can, until responsibilities change.
    no_approver: bool = False
    # Submitted cost centers in a personnel costs round with HR's review on (ADR 0024).
    hr_review: Literal["waiting", "confirmed"] | None = None
    # Personnel accounts with fewer positions than HR's minimum: blocks approving and closing.
    small_groups: int = 0


@dataclass
class Returned:
    """A cost center sent back to its planner with a comment: rejected, or reopened after its
    approval. Shown until the next submit."""

    how: Literal["rejected", "reopened"]
    by: str  # display name
    at: datetime
    comment: str


@dataclass
class NotPlanned:
    code: str
    name: str
    reason: Literal["new", "disabled"]


@dataclass
class Overview:
    round: RoundRef
    rows: list[StatusRow]
    not_planned: list[NotPlanned]


def enabled_members(conn: Connection, version_id: int) -> dict[int, bool]:
    return {
        m: e
        for m, e in conn.execute(
            select(round_member.c.member_id, round_member.c.enabled).where(
                round_member.c.version_id == version_id,
                round_member.c.module == MODULE_COST_CENTER,
            )
        )
    }


def enabled_cost_centers(version_id: int) -> Select[tuple[int]]:
    """The cost centers the round plans, as a subquery. Values elsewhere are kept, read only
    (ADR 0014): a round-wide write or delete stays within these."""
    return select(round_member.c.member_id).where(
        round_member.c.version_id == version_id,
        round_member.c.module == MODULE_COST_CENTER,
        round_member.c.enabled.is_(True),
    )


def lock_status(
    conn: Connection, version_id: int, cost_centers: Iterable[int], module: str = MODULE_COST_CENTER
) -> None:
    """Lock the cost centers' status rows, in the order of their ids, before their values are
    locked or written. Every write of plan values takes these rows too (the lock trigger, which
    also adds a missing one as not started), but only when it writes, after the values are
    locked: two requests on the same cost centers could then each hold what the other waits for
    (a deadlock). Taken first and in one order, the second waits for the first. ``module``: the
    units' module, an entity's sales for ``sales`` (ADR 0043)."""
    ccs = sorted(set(cost_centers))
    if not ccs:
        return
    w = workflow_status
    with system_rights(conn):
        for part in chunked(ccs, 3):
            rows = [{"version_id": version_id, "module": module, "unit_id": cc,
                     "status": "not_started"} for cc in part]  # fmt: skip
            conn.execute(pg_insert(w).values(rows).on_conflict_do_nothing())
        for part in chunked(ccs, 1):
            conn.execute(
                select(w.c.unit_id)
                .where(
                    w.c.version_id == version_id,
                    w.c.module == module,
                    w.c.unit_id.in_(part),
                )
                .order_by(w.c.unit_id)
                .with_for_update()
            )


def statuses_of(conn: Connection, version_id: int, cc_ids: Iterable[int]) -> dict[int, Status]:
    """``status_of`` for many cost centers in one query: every one asked for, not started where
    it has no status row yet."""
    ids = set(cc_ids)
    found: dict[int, Status] = {cc: "not_started" for cc in ids}
    for part in chunked(sorted(ids), 1):
        for cc, status in conn.execute(
            select(workflow_status.c.unit_id, workflow_status.c.status).where(
                workflow_status.c.version_id == version_id,
                workflow_status.c.module == MODULE_COST_CENTER,
                workflow_status.c.unit_id.in_(part),
            )
        ):
            found[cc] = cast(Status, status)
    return found


def status_of(conn: Connection, version_id: int, cc_id: int) -> Status:
    found = conn.execute(
        select(workflow_status.c.status).where(
            workflow_status.c.version_id == version_id,
            workflow_status.c.module == MODULE_COST_CENTER,
            workflow_status.c.unit_id == cc_id,
        )
    ).scalar()
    return cast(Status, found or "not_started")


def returned(
    conn: Connection,
    version_id: int,
    cc_id: int,
    status: Status,
    module: str = MODULE_COST_CENTER,
) -> Returned | None:
    """Why an in-progress cost center is with its planner again, if a reject or a reopen sent it
    back: the latest workflow event, as long as nothing was submitted since. With ``module``
    ``sales``, an entity's sales (ADR 0043)."""
    if status != "in_progress":
        return None
    e = workflow_event
    last = conn.execute(
        select(e.c.from_status, e.c.to_status, e.c.comment, e.c.at, e.c.actor)
        .where(
            e.c.version_id == version_id,
            e.c.module == module,
            e.c.unit_id == cc_id,
        )
        .order_by(e.c.id.desc())
        .limit(1)
    ).first()
    if last is None or last.to_status != "in_progress" or not last.comment:
        return None
    if last.from_status not in ("submitted", "approved"):
        return None
    name = conn.execute(
        select(app_user.c.display_name).where(app_user.c.login == last.actor)
    ).scalar()
    return Returned(
        "rejected" if last.from_status == "submitted" else "reopened",
        name or last.actor or "",
        last.at,
        last.comment,
    )


def events(
    conn: Connection,
    version_id: int,
    cost_centers: Collection[int],
    module: str = MODULE_COST_CENTER,
) -> list[Event]:
    """The round's status changes of the given cost centers, newest first; with ``module``
    ``sales``, of the given entities' sales (ADR 0043)."""
    e, cc = workflow_event, member.alias("cc")
    return [
        Event(
            r.code,
            r.name,
            r.at,
            r.display_name or r.actor or "",
            r.actor,
            event_kind(r.from_status, r.to_status, r.comment),
            r.comment,
        )
        for r in conn.execute(
            select(e, cc.c.code, cc.c.name, app_user.c.display_name)
            .join(cc, cc.c.member_id == e.c.unit_id)
            .outerjoin(app_user, app_user.c.login == e.c.actor)
            .where(
                e.c.version_id == version_id,
                e.c.module == module,
                e.c.unit_id.in_(sorted(cost_centers)),
            )
            .order_by(e.c.id.desc())
        )
    ]


def status_changes(engine: Engine, user: User, code: str) -> list[Event]:
    """The round's status changes for the change log (controllers): every cost center they read,
    newest first."""
    user.require_controller()
    with unit_of_work(engine, user) as conn:
        r = get_round(conn, code)
        return events(conn, r.version_id, cost_center_rights(conn, user).keys())


def _refusal(
    action: Action, user: User, can_write: bool, approver_ids: set[int], plans_it: bool
) -> str | None:
    return refusal(
        action,
        can_write=can_write,
        approves=user.user_id in approver_ids,
        controller=user.is_controller,
        plans_it=plans_it,
    )


def overview(engine: Engine, user: User, code: str, today: date) -> Overview:
    with unit_of_work(engine, user) as conn:
        r = get_round(conn, code)
        state = enabled_members(conn, r.version_id)
        rights = cost_center_rights(conn, user)
        enabled = {m for m, e in state.items() if e and m in rights}
        planned_by_me = plans(conn, user, sorted(enabled))
        info = {
            row.member_id: row
            for row in conn.execute(
                select(member.c.member_id, member.c.code, member.c.name, member.c.owner).where(
                    member.c.dim_id == COST_CENTER
                )
            )
        }
        statuses = {
            row.unit_id: row
            for row in conn.execute(
                select(workflow_status).where(
                    workflow_status.c.version_id == r.version_id,
                    workflow_status.c.module == MODULE_COST_CENTER,
                )
            )
        }
        children = children_of(conn, H_COST_CENTER)
        assigned = approvers(conn, sorted(enabled))
        stuck = without_approver(conn, sorted(enabled), assigned)
        history: dict[str, list[Event]] = defaultdict(list)
        for ev in events(conn, r.version_id, enabled):
            history[ev.cost_center].append(ev)
        valid = valid_cost_centers(conn, r.fiscal_year) if user.is_controller else []
        # Imported here: personnel costs build on this module.
        from planlayer.personnel import review_states, small_groups

        submitted_ids = [
            m for m in enabled if (st := statuses.get(m)) is not None and st.status == "submitted"
        ]
        hr_states = review_states(conn, r.version_id, submitted_ids)
        small = small_groups(conn, r.version_id)

    rows: list[StatusRow] = []

    def visit(node: int, depth: int) -> dict[Status, int]:
        """Append the node's rows, depth first; returns its counts (empty: nothing enabled)."""
        m = info[node]
        if node not in children:
            if node not in enabled:
                return {}
            s = statuses.get(node)
            status = cast(Status, s.status if s else "not_started")
            ids = {u for u, _ in assigned.get(node, [])}
            hr = hr_states.get(node) if status == "submitted" else None
            small_n = len(small.get(node, []))
            actions = [
                a
                for a in ACTIONS
                if r.status == "open"
                and allows(a, status)
                and _refusal(a, user, rights[node], ids, node in planned_by_me) is None
                and (a != "approve" or (hr != "waiting" and small_n == 0))
            ]
            rows.append(
                StatusRow(
                    "cost_center",
                    m.code,
                    m.name,
                    depth,
                    status=status,
                    owner=m.owner,
                    approvers=[login for _, login in assigned.get(node, [])],
                    changed_at=s.changed_at if s else None,
                    changed_by=s.changed_by if s else None,
                    overdue=is_overdue(status, r.deadline, today),
                    actions=actions,
                    history=history.get(m.code, []),
                    no_approver=node in stuck,
                    hr_review=hr,
                    small_groups=small_n,
                )
            )
            return {status: 1}
        at = len(rows)
        rows.append(StatusRow("node", m.code, m.name, depth))
        counts: dict[Status, int] = {}
        for child in children[node]:
            for status, n in visit(child, depth + 1).items():
                counts[status] = counts.get(status, 0) + n
        if not counts:
            del rows[at:]
            return {}
        rows[at].counts = {s: counts.get(s, 0) for s in STATUSES}
        return counts

    for root in children[None]:
        visit(root, 0)
    not_planned = [
        NotPlanned(info[m].code, info[m].name, "new" if m not in state else "disabled")
        for m in valid
        if m not in enabled
    ]
    not_planned.sort(key=lambda n: n.code)
    return Overview(r, rows, not_planned)


def act(
    engine: Engine,
    actor: User,
    code: str,
    action: Action,
    cost_centers: list[str] | None = None,
    node: str | None = None,
    comment: str | None = None,
) -> list[str]:
    """Apply ``action`` to the named cost centers, or to every enabled cost center below
    ``node`` that the action applies to and the actor may act on (bulk approve). All or
    nothing; returns the codes."""
    if (cost_centers is None) == (node is None):
        raise WorkflowError(tr("name either cost centers or a node"))
    if action == "recall":
        comment = None  # a recall says nothing to anyone: only a reject or reopen returns

    with unit_of_work(engine, actor) as conn:
        r = get_round(conn, code, lock="share")
        if r.status != "open":
            raise WorkflowError(not_open(r.status))
        state = enabled_members(conn, r.version_id)
        if node is not None:
            node_id = conn.execute(
                select(member.c.member_id).where(
                    member.c.dim_id == COST_CENTER, member.c.code == node
                )
            ).scalar()
            if node_id is None:
                raise NotFoundError(tr("node {node} not found", node=node))
            below = conn.execute(
                select(closure.c.descendant_id).where(
                    closure.c.hier_id == H_COST_CENTER, closure.c.ancestor_id == node_id
                )
            ).scalars()
            ids = [m for m in below if state.get(m)]
        else:
            assert cost_centers is not None
            found = dict(
                conn.execute(
                    select(member.c.code, member.c.member_id).where(
                        member.c.dim_id == COST_CENTER,
                        member.c.is_group.is_(False),
                        member.c.code.in_(cost_centers),
                    )
                ).all()
            )
            missing = sorted(set(cost_centers) - set(found))
            if missing:
                raise NotFoundError(
                    plural(
                        len(missing),
                        "cost center {codes} not found",
                        "cost centers {codes} not found",
                        codes=", ".join(missing),
                    )
                )
            not_enabled = sorted(c for c, m in found.items() if not state.get(m))
            if not_enabled:
                raise WorkflowError(
                    tr(
                        "not enabled in the round: {codes}",
                        codes=", ".join(not_enabled),
                    )
                )
            ids = list(found.values())
        if not ids:
            raise WorkflowError(tr("no enabled cost centers"))
        rights = cost_center_rights(conn, actor)
        mine = plans(conn, actor, ids)
        assigned = approvers(conn, ids)
        # Pay is approved once HR has confirmed it and no small group remains (ADR 0022).
        # Imported here: personnel costs build on this module.
        from planlayer.personnel import needs_review, small_groups

        unreviewed = needs_review(conn, r.version_id, ids) if action == "approve" else set()
        with_small = (
            set(small_groups(conn, r.version_id)) & set(ids) if action == "approve" else set()
        )

        def why_not(cc: int) -> str | None:
            if cc not in rights:
                return tr("you can't see this cost center")
            approver_ids = {u for u, _ in assigned.get(cc, [])}
            return _refusal(action, actor, rights[cc], approver_ids, cc in mine)

        if node is not None:
            statuses = statuses_of(conn, r.version_id, ids)
            ids = [
                m
                for m in ids
                if allows(action, statuses[m])
                and why_not(m) is None
                and m not in unreviewed
                and m not in with_small
            ]
            if not ids:
                raise WorkflowError(
                    tr("below {node} is no cost center you may take this step for", node=node)
                )
        conn.execute(
            pg_insert(workflow_status)
            .values(
                [
                    {
                        "version_id": r.version_id,
                        "module": MODULE_COST_CENTER,
                        "unit_id": m,
                        "status": "not_started",
                    }
                    for m in sorted(ids)
                ]
            )
            .on_conflict_do_nothing()
        )
        # Locked in the order of the ids, as lock_status and every write of plan values lock
        # them (a deadlock otherwise); worked through in the order of the codes.
        locked = conn.execute(
            select(workflow_status.c.unit_id, workflow_status.c.status, member.c.code)
            .join(member, member.c.member_id == workflow_status.c.unit_id)
            .where(
                workflow_status.c.version_id == r.version_id,
                workflow_status.c.module == MODULE_COST_CENTER,
                workflow_status.c.unit_id.in_(ids),
            )
            .order_by(workflow_status.c.unit_id)
            .with_for_update(of=workflow_status)
        ).all()
        current = sorted(locked, key=lambda row: row.code)
        changes: list[tuple[int, Status, Status]] = []
        for cc_id, status, cc_code in current:
            reason = why_not(cc_id)
            if reason is not None:
                raise AccessError(tr("{code}: {reason}", code=cc_code, reason=reason))
            if cc_id in unreviewed:
                raise WorkflowError(tr("{code}: HR hasn't confirmed its pay yet", code=cc_code))
            if cc_id in with_small:
                raise WorkflowError(
                    tr(
                        "{code}: personnel costs of fewer people than the minimum; HR charges "
                        "them to other cost centers first",
                        code=cc_code,
                    )
                )
            try:
                changes.append((cc_id, status, transition(status, action, comment)))
            except WorkflowError as e:
                raise WorkflowError(tr("{code}: {reason}", code=cc_code, reason=e)) from None
        for target in {t for _, _, t in changes}:
            conn.execute(
                update(workflow_status)
                .where(
                    workflow_status.c.version_id == r.version_id,
                    workflow_status.c.module == MODULE_COST_CENTER,
                    workflow_status.c.unit_id.in_([m for m, _, t in changes if t == target]),
                )
                .values(status=target, changed_at=func.now(), changed_by=actor.login)
            )
        # Back with the planner, HR's confirmation of the pay goes (ADR 0024). Imported here:
        # personnel costs build on this module.
        back = [m for m, _, t in changes if t == "in_progress"]
        if back:
            from planlayer.personnel import withdraw_reviews

            withdraw_reviews(conn, r.version_id, back)
        conn.execute(
            insert(workflow_event),
            [
                {
                    "version_id": r.version_id,
                    "module": MODULE_COST_CENTER,
                    "unit_id": m,
                    "actor": actor.login,
                    "from_status": s,
                    "to_status": t,
                    "comment": comment,
                }
                for m, s, t in changes
            ],
        )
        return [c.code for c in current]
