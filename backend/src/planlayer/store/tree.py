"""A hierarchy as the pages walk it."""

from collections import defaultdict

from sqlalchemy import Connection, select

from planlayer.store.schema import hier_edge, member


def children_of(conn: Connection, hier_id: int) -> defaultdict[int | None, list[int]]:
    """Each member's children in the hierarchy, in the order the sheets show them (sort order,
    then code); the roots under None. A member with no children has no entry."""
    children: defaultdict[int | None, list[int]] = defaultdict(list)
    for m, parent in conn.execute(
        select(hier_edge.c.member_id, hier_edge.c.parent_id)
        .join(member, member.c.member_id == hier_edge.c.member_id)
        .where(hier_edge.c.hier_id == hier_id)
        .order_by(hier_edge.c.sort_order, member.c.code)
    ):
        children[parent].append(m)
    return children
