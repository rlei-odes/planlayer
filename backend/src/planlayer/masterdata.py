"""Master data in Planlayer's tables (ADR 0012): the member tree, manual members, local
overrides on synced members.

Manual members are edited directly. A synced member can be renamed or moved; the override is
kept in ``member_override`` / ``edge_override`` and survives syncs, while ``member.name`` and
``hier_edge.parent_id`` hold the effective values every reader uses.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy import Connection, Engine, delete, insert, select, union, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError

from planlayer.access import AccessError, User
from planlayer.store.schema import (
    COST_CENTER,
    ENTITY,
    NO_ENTITY,
    STAFF_TYPE,
    closure,
    edge_override,
    fact_workforce,
    hier_edge,
    hr_staff,
    member,
    member_override,
    workforce_line,
    workforce_position,
)
from planlayer.store.uow import system_rights, unit_of_work
from planlayer.sync import DIMENSIONS, LABEL, REFERENCES, HierarchyCycle, rebuild_closure
from planlayer.texts import tr

# The attributes that name another member, by code (``REFERENCES`` says whose).
REFERENCE_FIELDS = ("cost_center_code", "account_code", "variable_account_code")


class MasterDataError(ValueError):
    """A change to master data that can't be made as asked; nothing was changed."""


def require_editor(user: User) -> None:
    if not (user.is_controller or user.is_admin):
        raise AccessError(tr("only a controller or admin may edit master data"))


def _dimension(dataset: str) -> tuple[int, int | None]:
    if dataset not in DIMENSIONS:
        raise MasterDataError(tr("unknown dataset {dataset}", dataset=dataset))
    return DIMENSIONS[dataset]


@dataclass
class MemberRow:
    code: str
    name: str
    source_name: str | None
    origin: str  # source / manual
    is_group: bool
    depth: int
    parent: str | None  # effective
    source_parent: str | None
    renamed: bool
    moved: bool
    entity_code: str | None
    owner: str | None
    account_type: str | None
    valid_from: date | None
    valid_to: date | None
    cost_center_code: str | None
    account_code: str | None
    variable_account_code: str | None
    missing_since: datetime | None = None  # synced, but no longer delivered by the source
    external: bool | None = None  # staff types (ADR 0020)
    offered: bool = True  # a seeded staff type the source's own replace is not (W-19)


def hidden_staff_types(conn: Connection) -> set[int]:
    """The seeded staff types not to offer (W-19): once the source delivers staff types of its
    own, those of Planlayer's seeded ones that no position, workforce line, plan value or HR
    record uses. Whether anything uses them is a question about every cost center's rows, so it
    is asked with the system user's rights."""
    t = member
    if (
        conn.execute(
            select(t.c.member_id)
            .where(t.c.dim_id == STAFF_TYPE, t.c.origin == "source", t.c.is_group.is_(False))
            .limit(1)
        ).first()
        is None
    ):
        return set()
    seeded = set(
        conn.execute(
            select(t.c.member_id).where(
                t.c.dim_id == STAFF_TYPE, t.c.seeded, t.c.origin == "manual"
            )
        ).scalars()
    )
    if not seeded:
        return set()
    with system_rights(conn):
        used = set(
            conn.execute(
                union(
                    select(workforce_position.c.staff_type_id),
                    select(workforce_line.c.staff_type_id),
                    select(fact_workforce.c.dim_staff_type),
                    select(hr_staff.c.staff_type_id),
                )
            ).scalars()
        )
    return seeded - used


def tree(engine: Engine, user: User, dataset: str) -> list[MemberRow]:
    """The dataset's members, depth first in hierarchy order; members outside the hierarchy
    (no longer delivered, or entities) follow at depth 0."""
    require_editor(user)
    dim, hier_id = _dimension(dataset)
    with engine.connect() as conn:
        members = {
            r.member_id: r for r in conn.execute(select(member).where(member.c.dim_id == dim))
        }
        renamed = set(conn.execute(select(member_override.c.member_id)).scalars())
        hidden = hidden_staff_types(conn) if dim == STAFF_TYPE else set()
        moved = set()
        edges = {}
        if hier_id is not None:
            moved = set(
                conn.execute(
                    select(edge_override.c.member_id).where(edge_override.c.hier_id == hier_id)
                ).scalars()
            )
            edges = {
                e.member_id: e
                for e in conn.execute(
                    select(hier_edge)
                    .where(hier_edge.c.hier_id == hier_id)
                    .order_by(hier_edge.c.sort_order)
                )
            }
    code = {m: r.code for m, r in members.items()}
    children: dict[int | None, list[int]] = defaultdict(list)
    for m, e in edges.items():
        children[e.parent_id].append(m)
    out: list[MemberRow] = []

    def row(m: int, depth: int) -> MemberRow:
        r, e = members[m], edges.get(m)
        return MemberRow(
            r.code,
            r.name,
            r.source_name,
            r.origin,
            r.is_group,
            depth,
            code.get(e.parent_id) if e and e.parent_id else None,
            code.get(e.source_parent_id) if e and e.source_parent_id else None,
            m in renamed,
            m in moved,
            r.entity_code,
            r.owner,
            r.account_type,
            r.valid_from,
            r.valid_to,
            r.cost_center_code,
            r.account_code,
            r.variable_account_code,
            r.missing_since,
            r.external,
            m not in hidden,
        )

    def visit(m: int, depth: int) -> None:
        out.append(row(m, depth))
        for child in children[m]:
            visit(child, depth + 1)

    for root in children[None]:
        visit(root, 0)
    placed = set(edges)
    out += [row(m, 0) for m in sorted(members, key=lambda m: code[m]) if m not in placed]
    return out


def _find(conn: Connection, dim: int, code: str) -> int:
    found = conn.execute(
        select(member.c.member_id).where(member.c.dim_id == dim, member.c.code == code)
    ).scalar()
    if found is None:
        raise MasterDataError(tr("{code} not found", code=code))
    return int(found)


def _rebuild_closure(conn: Connection) -> None:
    try:
        rebuild_closure(conn)
    except HierarchyCycle as e:
        raise MasterDataError(str(e)) from None


def _parent(
    conn: Connection, dim: int, hier_id: int, member_id: int | None, code: str | None
) -> int | None:
    """A valid new parent for ``member_id``: a group of the same dimension, not below it."""
    if code is None:
        return None
    parent_id = _find(conn, dim, code)
    is_group = conn.execute(
        select(member.c.is_group).where(member.c.member_id == parent_id)
    ).scalar()
    if not is_group:
        raise MasterDataError(tr("{code} is not a group", code=code))
    if member_id is not None:
        below = conn.execute(
            select(closure.c.descendant_id).where(
                closure.c.hier_id == hier_id,
                closure.c.ancestor_id == member_id,
                closure.c.descendant_id == parent_id,
            )
        ).first()
        if below is not None:
            raise MasterDataError(tr("{code} is below the member itself", code=code))
    return parent_id


def add_member(
    engine: Engine,
    user: User,
    dataset: str,
    code: str,
    name: str,
    *,
    parent: str | None = None,
    is_group: bool = False,
    entity_code: str | None = None,
    owner: str | None = None,
    account_type: str | None = None,
    references: dict[str, str | None] | None = None,
    external: bool | None = None,
) -> None:
    """A manual member; the same page builds master data from scratch. ``references`` are
    a work center's cost center and an activity type's accounts, by code; ``external`` marks
    a staff type of external staff."""
    require_editor(user)
    dim, hier_id = _dimension(dataset)
    code, name = code.strip(), name.strip()
    if not code or not name:
        raise MasterDataError(tr("a member needs a code and a name"))
    with unit_of_work(engine, user) as conn:
        exists = conn.execute(
            select(member.c.member_id).where(member.c.dim_id == dim, member.c.code == code)
        ).first()
        if exists is not None:
            raise MasterDataError(tr("{code} exists", code=code))
        parent_id = _parent(conn, dim, hier_id, None, parent) if hier_id is not None else None
        refs = _references(conn, dataset, references or {})
        member_id = conn.execute(
            insert(member)
            .values(
                dim_id=dim,
                code=code,
                name=name,
                is_group=is_group,
                origin="manual",
                entity_code=_entity(conn, entity_code)
                if dim == COST_CENTER and not is_group
                else None,
                owner=owner,
                account_type=account_type,
                external=bool(external) if dim == STAFF_TYPE else None,
                **refs,
            )
            .returning(member.c.member_id)
        ).scalar_one()
        if hier_id is not None:
            conn.execute(
                insert(hier_edge).values(
                    hier_id=hier_id, member_id=member_id, parent_id=parent_id, origin="manual"
                )
            )
            _rebuild_closure(conn)


ATTRIBUTES = ("entity_code", "owner", "account_type", "external", *REFERENCE_FIELDS)


def change(engine: Engine, user: User, dataset: str, code: str, changes: dict[str, Any]) -> None:
    """Change a member in one transaction: only the keys of ``changes`` (its name, ``parent``,
    where ``None`` makes it a root, and the attributes of a manual member)."""
    require_editor(user)
    dim, hier_id = _dimension(dataset)
    if "name" in changes and not (changes["name"] or "").strip():
        raise MasterDataError(tr("a member needs a name"))
    with unit_of_work(engine, user) as conn:
        member_id = _find(conn, dim, code)
        if "name" in changes:
            _rename(conn, user, member_id, changes["name"])
        if "parent" in changes:
            if hier_id is None:
                raise MasterDataError(tr("{dataset} have no hierarchy", dataset=dataset))
            _move(conn, user, dim, hier_id, member_id, code, changes["parent"])
        attributes = {k: v for k, v in changes.items() if k in ATTRIBUTES}
        if attributes:
            _set_attributes(conn, dataset, dim, member_id, code, attributes)


def rename(engine: Engine, user: User, dataset: str, code: str, name: str) -> None:
    """Rename a manual member, or override a synced member's name."""
    change(engine, user, dataset, code, {"name": name})


def move(engine: Engine, user: User, dataset: str, code: str, parent: str | None) -> None:
    """Move a manual member, or override a synced member's parent; ``None``: a root."""
    change(engine, user, dataset, code, {"parent": parent})


def _rename(conn: Connection, user: User, member_id: int, name: str) -> None:
    origin = conn.execute(select(member.c.origin).where(member.c.member_id == member_id)).scalar()
    if origin == "source":
        stmt = pg_insert(member_override).values(member_id=member_id, name=name, set_by=user.login)
        conn.execute(
            stmt.on_conflict_do_update(
                index_elements=[member_override.c.member_id],
                set_={"name": name, "set_by": user.login},
            )
        )
    conn.execute(update(member).where(member.c.member_id == member_id).values(name=name))


def _move(
    conn: Connection,
    user: User,
    dim: int,
    hier_id: int,
    member_id: int,
    code: str,
    parent: str | None,
) -> None:
    parent_id = _parent(conn, dim, hier_id, member_id, parent)
    edge = conn.execute(
        select(hier_edge.c.origin).where(
            hier_edge.c.hier_id == hier_id, hier_edge.c.member_id == member_id
        )
    ).first()
    if edge is None:
        raise MasterDataError(tr("{code} is not in the hierarchy", code=code))
    if edge.origin == "source":
        stmt = pg_insert(edge_override).values(
            hier_id=hier_id, member_id=member_id, parent_id=parent_id, set_by=user.login
        )
        conn.execute(
            stmt.on_conflict_do_update(
                index_elements=[edge_override.c.hier_id, edge_override.c.member_id],
                set_={"parent_id": parent_id, "set_by": user.login},
            )
        )
    conn.execute(
        update(hier_edge)
        .where(hier_edge.c.hier_id == hier_id, hier_edge.c.member_id == member_id)
        .values(parent_id=parent_id)
    )
    _rebuild_closure(conn)


def reset(engine: Engine, user: User, dataset: str, code: str) -> None:
    """Remove a synced member's overrides: back to the source's name and parent."""
    require_editor(user)
    dim, hier_id = _dimension(dataset)
    with unit_of_work(engine, user) as conn:
        member_id = _find(conn, dim, code)
        conn.execute(delete(member_override).where(member_override.c.member_id == member_id))
        conn.execute(
            update(member)
            .where(member.c.member_id == member_id, member.c.origin == "source")
            .values(name=member.c.source_name)
        )
        if hier_id is not None:
            conn.execute(
                delete(edge_override).where(
                    edge_override.c.hier_id == hier_id, edge_override.c.member_id == member_id
                )
            )
            conn.execute(
                update(hier_edge)
                .where(
                    hier_edge.c.hier_id == hier_id,
                    hier_edge.c.member_id == member_id,
                    hier_edge.c.origin == "source",
                )
                .values(parent_id=hier_edge.c.source_parent_id)
            )
            _rebuild_closure(conn)


def set_attributes(
    engine: Engine,
    user: User,
    dataset: str,
    code: str,
    *,
    entity_code: str | None = None,
    owner: str | None = None,
    account_type: str | None = None,
    references: dict[str, str | None] | None = None,
    external: bool | None = None,
) -> None:
    """All attributes of a manual member; a synced member's come from the source (its planner
    is set on the responsibilities page)."""
    changes: dict[str, Any] = {
        "entity_code": entity_code,
        "owner": owner,
        "account_type": account_type,
        "external": external,
    }
    changes |= {f: (references or {}).get(f) for f in REFERENCE_FIELDS}
    change(engine, user, dataset, code, changes)


def _set_attributes(
    conn: Connection,
    dataset: str,
    dim: int,
    member_id: int,
    code: str,
    given: dict[str, Any],
) -> None:
    r = conn.execute(select(member).where(member.c.member_id == member_id)).one()
    if r.origin != "manual":
        raise MasterDataError(tr("{code} comes from the source; change it there", code=code))
    values: dict[str, object] = {}
    if "entity_code" in given:
        values["entity_code"] = (
            _entity(conn, given["entity_code"]) if dim == COST_CENTER and not r.is_group else None
        )
    if "owner" in given:
        values["owner"] = given["owner"]
    if "account_type" in given:
        values["account_type"] = given["account_type"]
    if "external" in given:
        values["external"] = bool(given["external"]) if dim == STAFF_TYPE else None
    values |= _references(
        conn, dataset, {f: given[f] for f in REFERENCE_FIELDS if f in given}, only_given=True
    )
    if values:
        conn.execute(update(member).where(member.c.member_id == member_id).values(**values))


def _entity(conn: Connection, code: str | None) -> str:
    """An existing entity's code; none named: the entity of cost centers that name none."""
    code = (code or "").strip() or NO_ENTITY
    found = conn.execute(
        select(member.c.member_id).where(member.c.dim_id == ENTITY, member.c.code == code)
    ).first()
    if found is None:
        raise MasterDataError(tr("unknown entity {code}", code=code))
    return code


def _references(
    conn: Connection, dataset: str, given: dict[str, str | None], *, only_given: bool = False
) -> dict[str, object]:
    """The dataset's reference attributes from ``given`` (with ``only_given``, only those it
    names), each an existing leaf member's code or empty."""
    out: dict[str, object] = {}
    for attr, dim in REFERENCES.get(dataset, ()):
        if only_given and attr not in given:
            continue
        code = (given.get(attr) or "").strip() or None
        if code is not None:
            found = conn.execute(
                select(member.c.member_id).where(
                    member.c.dim_id == dim, member.c.code == code, member.c.is_group.is_(False)
                )
            ).first()
            if found is None:
                raise MasterDataError(tr("{what} {code} not found", what=tr(LABEL[dim]), code=code))
        out[attr] = code
    return out


def delete_member(engine: Engine, user: User, dataset: str, code: str) -> None:
    """Delete a manual member nothing refers to."""
    require_editor(user)
    dim, hier_id = _dimension(dataset)
    try:
        with unit_of_work(engine, user) as conn:
            member_id = _find(conn, dim, code)
            origin = conn.execute(
                select(member.c.origin).where(member.c.member_id == member_id)
            ).scalar()
            if origin != "manual":
                raise MasterDataError(
                    tr("{code} comes from the source and can't be deleted", code=code)
                )
            has_children = conn.execute(
                select(hier_edge.c.member_id).where(hier_edge.c.parent_id == member_id).limit(1)
            ).first()
            if has_children is not None:
                raise MasterDataError(tr("{code} has members below it", code=code))
            conn.execute(delete(hier_edge).where(hier_edge.c.member_id == member_id))
            conn.execute(delete(member).where(member.c.member_id == member_id))
            if hier_id is not None:
                _rebuild_closure(conn)
    except IntegrityError:
        raise MasterDataError(
            tr("{code} is still used (plan values, rounds or settings)", code=code)
        ) from None
