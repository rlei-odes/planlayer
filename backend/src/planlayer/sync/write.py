"""Writing a sync's plan: members, their shadows and hierarchies with the closure, actuals,
rates, actual hours, HR's staff and workforce actuals (ADR 0012)."""

import json
import logging
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Connection,
    Integer,
    Text,
    all_,
    any_,
    delete,
    func,
    insert,
    literal,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import insert as pg_insert

from planlayer.store.bulk import chunked, insert_all
from planlayer.store.schema import (
    ACCOUNT,
    ACTIVITY_TYPE,
    AMOUNT,
    BASE_LAYER,
    COST_CENTER,
    ENTITY,
    FTE,
    HEADCOUNT,
    HOURS,
    NO_ENTITY,
    QUANTITY,
    STAFF_CATEGORY,
    STAFF_TYPE,
    WORK_CENTER,
    closure,
    edge_override,
    fact_capacity,
    fact_cost_center,
    fact_sales,
    fact_workforce,
    hier_edge,
    hierarchy,
    hr_pay,
    hr_staff,
    member,
    member_override,
    member_shadow,
    work_center_rate,
)
from planlayer.store.uow import Actor
from planlayer.sync.common import (
    ATTRIBUTES,
    HIERARCHY_LOCK,
    LABEL,
    SALES_LINES,
    Match,
    SourceMember,
)
from planlayer.sync.mappings import Window, actuals_version_id
from planlayer.texts import tr

log = logging.getLogger(__name__)


def _shadow(conn: Connection, match: Match, actor: Actor) -> None:
    """Keep a manual member's data before the source takes it over."""
    dim = next(d for d, label in LABEL.items() if label == match.dimension)
    m = conn.execute(
        select(member).where(member.c.dim_id == dim, member.c.code == match.code)
    ).one()
    parent = member.alias("parent")
    parents = {
        h: p
        for h, p in conn.execute(
            select(hierarchy.c.code, parent.c.code)
            .select_from(hier_edge)
            .join(hierarchy, hierarchy.c.hier_id == hier_edge.c.hier_id)
            .outerjoin(parent, parent.c.member_id == hier_edge.c.parent_id)
            .where(hier_edge.c.member_id == m.member_id)
        )
    }
    attributes = {
        k: (v.isoformat() if isinstance(v, date) else v)
        for k, v in m._mapping.items()
        if k in ("is_group", "entity_code", "owner", "account_type", "valid_from", "valid_to")
    }
    conn.execute(
        insert(member_shadow).values(
            member_id=m.member_id,
            code=m.code,
            name=m.name,
            attributes=json.loads(json.dumps(attributes)),
            parents=parents,
            confirmed_by=actor.login,
        )
    )


def _write_members(conn: Connection, dim: int, members: list[SourceMember]) -> None:
    renamed = {
        mid: name
        for mid, name in conn.execute(select(member_override.c.member_id, member_override.c.name))
    }
    current = dict(
        conn.execute(select(member.c.code, member.c.member_id).where(member.c.dim_id == dim)).all()
    )
    rows = []
    for sm in members:
        a = sm.attrs
        override = renamed.get(current.get(sm.code, -1))
        rows.append(
            {
                "dim_id": dim,
                "code": sm.code,
                "name": override or sm.name,
                "source_name": sm.name,
                "is_group": sm.is_group,
                "origin": "source",
                "entity_code": (a.get("entity_code") or NO_ENTITY)
                if dim == COST_CENTER and not sm.is_group
                else None,
                **{attr: a.get(attr) for attr in ATTRIBUTES if attr != "entity_code"},
            }
        )
    for part in chunked(rows, len(rows[0])) if rows else ():
        stmt = pg_insert(member).values(list(part))
        conn.execute(
            stmt.on_conflict_do_update(
                index_elements=[member.c.dim_id, member.c.code],
                set_={
                    **{
                        c: stmt.excluded[c]
                        for c in ("name", "source_name", "is_group", "origin", *ATTRIBUTES)
                    },
                    "missing_since": None,
                },
            )
        )
    # Synced members the source no longer delivers are kept, and marked since when.
    conn.execute(
        update(member)
        .where(
            member.c.dim_id == dim,
            member.c.origin == "source",
            member.c.missing_since.is_(None),
            # One array parameter: a dataset may deliver more members than a statement takes.
            member.c.code != all_(literal([sm.code for sm in members], ARRAY(Text))),
        )
        .values(missing_since=func.now())
    )


def _write_hierarchy(
    conn: Connection,
    hier_id: int,
    dim: int,
    members: list[SourceMember],
    ids: dict[tuple[int, str], int],
) -> None:
    delivered = [ids[(dim, sm.code)] for sm in members]
    # The delivered members' edges are replaced, a taken-over member's manual edge too. A member
    # the source no longer delivers keeps its last edge, so its values still roll up.
    conn.execute(
        delete(hier_edge).where(
            hier_edge.c.hier_id == hier_id,
            hier_edge.c.member_id == any_(literal(delivered, ARRAY(Integer))),
        )
    )
    moved = {
        m: p
        for m, p in conn.execute(
            select(edge_override.c.member_id, edge_override.c.parent_id).where(
                edge_override.c.hier_id == hier_id
            )
        )
    }
    rows = []
    for sm in members:
        mid = ids[(dim, sm.code)]
        source_parent = ids[(dim, sm.parent)] if sm.parent is not None else None
        rows.append(
            {
                "hier_id": hier_id,
                "member_id": mid,
                "parent_id": moved.get(mid, source_parent),
                "source_parent_id": source_parent,
                "sort_order": sm.sort_order,
                "origin": "source",
            }
        )
    if rows:
        conn.execute(insert(hier_edge), rows)


class HierarchyCycle(ValueError):
    """A change that would put a member below itself."""


def _refuse_cycles(conn: Connection) -> None:
    """Each member's line of parents ends at a root. A parent restored from the source can meet an
    override that puts it the other way round; a closure built over that circle never ends."""
    parents: dict[tuple[int, int], int] = {
        (h, m): p
        for h, m, p in conn.execute(
            select(hier_edge.c.hier_id, hier_edge.c.member_id, hier_edge.c.parent_id).where(
                hier_edge.c.parent_id.is_not(None)
            )
        )
    }
    done: set[tuple[int, int]] = set()
    for start in parents:
        path: list[tuple[int, int]] = []
        on_path: set[tuple[int, int]] = set()
        node: tuple[int, int] | None = start
        while node is not None and node not in done:
            if node in on_path:
                circle = [m for _, m in path[path.index(node) :]] + [node[1]]
                codes = dict(
                    conn.execute(
                        select(member.c.member_id, member.c.code).where(
                            member.c.member_id.in_(circle)
                        )
                    ).all()
                )
                raise HierarchyCycle(
                    tr(
                        "the hierarchy would go in a circle: {codes}",
                        codes=" > ".join(codes[m] for m in circle),
                    )
                )
            path.append(node)
            on_path.add(node)
            parent = parents.get(node)
            node = (node[0], parent) if parent is not None else None
        done.update(path)


def rebuild_closure(conn: Connection) -> None:
    """The closure of every hierarchy, from its edges. One transaction at a time: two changes that
    together make a circle wait for each other, and the second sees the first's edges."""
    conn.execute(select(func.pg_advisory_xact_lock(HIERARCHY_LOCK)))
    _refuse_cycles(conn)
    conn.execute(delete(closure))
    edges = select(hier_edge.c.hier_id, hier_edge.c.member_id, hier_edge.c.parent_id).cte("edges")
    base = select(
        edges.c.hier_id,
        edges.c.member_id.label("anc"),
        edges.c.member_id.label("des"),
        literal(0).label("depth"),
    )
    tree = base.cte("tree", recursive=True)
    step = (
        select(tree.c.hier_id, edges.c.parent_id, tree.c.des, tree.c.depth + 1)
        .join(edges, (edges.c.hier_id == tree.c.hier_id) & (edges.c.member_id == tree.c.anc))
        .where(edges.c.parent_id.is_not(None))
    )
    tree = tree.union_all(step)
    conn.execute(
        insert(closure).from_select(
            ["hier_id", "ancestor_id", "descendant_id", "depth"], select(tree)
        )
    )


def _write_actuals(
    conn: Connection,
    cells: dict[tuple[date, str, str, str], Decimal],
    ids: dict[tuple[int, str], int],
    entity: str | None,
    window: Window | None,
) -> int:
    """The source's actuals replace the stored ones of the window's periods."""
    vid = actuals_version_id(conn)
    stmt = delete(fact_cost_center).where(fact_cost_center.c.version_id == vid)
    if entity is not None:
        stmt = stmt.where(fact_cost_center.c.dim_entity == ids[(ENTITY, entity)])
    if window is not None:
        stmt = stmt.where(fact_cost_center.c.period.between(window.period_from, window.period_to))
    conn.execute(stmt)
    insert_all(
        conn,
        fact_cost_center,
        [
            {
                "version_id": vid,
                "layer_id": BASE_LAYER,
                "measure_id": AMOUNT,
                "period": p,
                "dim_entity": ids[(ENTITY, e)],
                "dim_cost_center": ids[(COST_CENTER, c)],
                "dim_account": ids[(ACCOUNT, a)],
                "amount": v,
            }
            for (p, e, c, a), v in cells.items()
        ],
    )
    return len(cells)


def _write_sales_actuals(
    conn: Connection,
    cells: dict[Any, tuple[Decimal, Decimal | None]],
    ids: dict[tuple[int, str], int],
    entity: str | None,
    window: Window | None,
) -> int:
    """Sales and order intake of the window's periods replace the stored ones (ADR 0043): an
    amount row per cell, and a quantity row where the source delivered one."""
    vid = actuals_version_id(conn)
    stmt = delete(fact_sales).where(fact_sales.c.version_id == vid)
    if entity is not None:
        stmt = stmt.where(fact_sales.c.dim_entity == ids[(ENTITY, entity)])
    if window is not None:
        stmt = stmt.where(fact_sales.c.period.between(window.period_from, window.period_to))
    conn.execute(stmt)
    columns = ("dim_business_line", "dim_customer", "dim_product", "dim_country")
    rows = []
    for (p, e, figure, *codes), (amount, quantity) in cells.items():
        key = {
            "version_id": vid,
            "layer_id": BASE_LAYER,
            "figure": figure,
            "period": p,
            "dim_entity": ids[(ENTITY, e)],
            **{
                col: None if code is None else ids[(dim, code)]
                for col, code, (_, dim) in zip(columns, codes, SALES_LINES, strict=True)
            },
        }
        rows.append({**key, "measure_id": AMOUNT, "amount": amount})
        if quantity is not None:
            rows.append({**key, "measure_id": QUANTITY, "amount": quantity})
    insert_all(conn, fact_sales, rows)
    return len(rows)


def _write_rates(
    conn: Connection, rates: dict[tuple[str, str], Decimal], ids: dict[tuple[int, str], int]
) -> None:
    """The source's rates replace the stored ones; rounds keep their own plan rates."""
    conn.execute(delete(work_center_rate))
    if rates:
        conn.execute(
            insert(work_center_rate),
            [
                {
                    "work_center_id": ids[(WORK_CENTER, w)],
                    "activity_type_id": ids[(ACTIVITY_TYPE, t)],
                    "rate": rate,
                }
                for (w, t), rate in rates.items()
            ],
        )


def _write_capacity_actuals(
    conn: Connection,
    cells: dict[tuple[date, str, str], Decimal],
    ids: dict[tuple[int, str], int],
    entity: str | None,
    window: Window | None,
) -> int:
    """Actual hours of the window's periods, booked on each work center's cost center as it is
    now. A work center without a cost center is skipped."""
    vid = actuals_version_id(conn)
    cost_centers = {
        code: (ids.get((COST_CENTER, cc or "")), ids.get((ENTITY, ent or NO_ENTITY)))
        for code, cc, ent in conn.execute(
            select(member.c.code, member.c.cost_center_code, _entity_of_cost_center()).where(
                member.c.dim_id == WORK_CENTER
            )
        )
    }
    stmt = delete(fact_capacity).where(fact_capacity.c.version_id == vid)
    if entity is not None:
        stmt = stmt.where(fact_capacity.c.dim_entity == ids[(ENTITY, entity)])
    if window is not None:
        stmt = stmt.where(fact_capacity.c.period.between(window.period_from, window.period_to))
    conn.execute(stmt)
    rows = []
    for (p, w, t), hours in cells.items():
        cc, ent = cost_centers.get(w, (None, None))
        if cc is None or ent is None or (entity is not None and ent != ids[(ENTITY, entity)]):
            continue
        rows.append(
            {
                "version_id": vid,
                "layer_id": BASE_LAYER,
                "measure_id": HOURS,
                "period": p,
                "dim_entity": ent,
                "dim_cost_center": cc,
                "dim_work_center": ids[(WORK_CENTER, w)],
                "dim_activity_type": ids[(ACTIVITY_TYPE, t)],
                "amount": hours,
            }
        )
    insert_all(conn, fact_capacity, rows)
    return len(rows)


def _entity_of_cost_center() -> Any:
    """The entity code of a work center's cost center, as a scalar subquery."""
    cc = member.alias("cc")
    return (
        select(cc.c.entity_code)
        .where(cc.c.dim_id == COST_CENTER, cc.c.code == member.c.cost_center_code)
        .scalar_subquery()
    )


def _write_staff(
    conn: Connection, rows: list[dict[str, Any]], ids: dict[tuple[int, str], int], pay: bool
) -> None:
    """HR's staff list replaces the stored one; rounds keep their own positions. With ``pay``,
    its salaries replace HR's; without, HR's uploaded salaries stay (ADR 0025)."""
    conn.execute(delete(hr_staff))
    insert_all(
        conn,
        hr_staff,
        [
            {
                "code": str(r["code"]),
                "cost_center_id": ids[(COST_CENTER, str(r["cost_center_code"]))],
                "title": str(r["title"]).strip(),
                "person_name": r.get("person_name"),
                "staff_type_id": ids[(STAFF_TYPE, str(r["staff_type_code"]))],
                "staff_category_id": ids[(STAFF_CATEGORY, str(r["staff_category_code"]))],
                "entry_date": r.get("entry_date"),
                "leave_date": r.get("leave_date"),
                "contract_percent": r.get("contract_percent"),
            }
            for r in rows
        ],
    )
    if not pay:
        return
    # Salaries go to their own table, which only readers of pay read (ADR 0022).
    conn.execute(delete(hr_pay))
    insert_all(
        conn,
        hr_pay,
        [
            {
                "code": str(r["code"]),
                "cost_center_id": ids[(COST_CENTER, str(r["cost_center_code"]))],
                "monthly_salary": r["monthly_salary"],
            }
            for r in rows
            if r.get("monthly_salary") is not None
        ],
    )


def _write_workforce_actuals(
    conn: Connection,
    cells: dict[tuple[date, str, str, str], tuple[Decimal, Decimal | None]],
    ids: dict[tuple[int, str], int],
    entity: str | None,
    window: Window | None,
) -> int:
    """Actual FTE and headcount of the window's periods, on the cost center's entity; with an
    entity filter, only that entity's cost centers."""
    vid = actuals_version_id(conn)
    entities = {
        code: ids.get((ENTITY, ent or NO_ENTITY))
        for code, ent in conn.execute(
            select(member.c.code, member.c.entity_code).where(member.c.dim_id == COST_CENTER)
        )
    }
    f = fact_workforce
    stmt = delete(f).where(f.c.version_id == vid)
    if entity is not None:
        stmt = stmt.where(f.c.dim_entity == ids[(ENTITY, entity)])
    if window is not None:
        stmt = stmt.where(f.c.period.between(window.period_from, window.period_to))
    conn.execute(stmt)
    rows = []
    for (p, cc, t, c), (heads, fte) in cells.items():
        ent = entities.get(cc)
        if ent is None or (entity is not None and ent != ids[(ENTITY, entity)]):
            continue
        for measure, value in ((HEADCOUNT, heads), (FTE, fte)):
            if value is None:
                continue
            rows.append(
                {
                    "version_id": vid,
                    "layer_id": BASE_LAYER,
                    "measure_id": measure,
                    "period": p,
                    "dim_entity": ent,
                    "dim_cost_center": ids[(COST_CENTER, cc)],
                    "dim_staff_type": ids[(STAFF_TYPE, t)],
                    "dim_staff_category": ids[(STAFF_CATEGORY, c)],
                    "amount": value,
                }
            )
    insert_all(conn, f, rows)
    return len(rows)
