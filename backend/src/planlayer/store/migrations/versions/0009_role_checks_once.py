"""Read policies that check the user's role once per statement, not once per row (ADR 0040).

A policy calling a function per row (``writes_as_hr()``) pays for it on every row it filters;
wrapped in a scalar subquery, Postgres evaluates it once (an InitPlan). And a controller or
viewer reads every cost center: checked first, the plan reads their facts as it reads them
without row-level security, instead of fetching every row through the cost center index. The
rules stay the same; ``reads_every_cost_center()`` is the access view's first branch.

Revision ID: 0009
Revises: 0008
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import migration_schema

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

USER = "(NULLIF(current_setting('app.user_id', true), ''))::integer"


def _cost_centers(s: str) -> str:
    return (
        f"cost_center_id = ANY (ARRAY(SELECT cost_center_id FROM {s}.cost_center_access "
        f"WHERE user_id = {USER}))"
    )


def _small_groups(s: str) -> str:
    """Personnel costs of a small group: only for those who read the cost center's pay."""
    return (
        "((version_id, dim_cost_center, dim_account) NOT IN ("
        f"SELECT version_id, cost_center_id, account_id FROM {s}.pay_small_group) "
        "OR (version_id, dim_cost_center) IN ("
        f"SELECT version_id, cost_center_id FROM {s}.pay_access WHERE user_id = {USER}))"
    )


def _policies(s: str, *, once: bool) -> dict[str, str]:
    hr = f"(SELECT {s}.writes_as_hr())" if once else f"{s}.writes_as_hr()"
    facts = _cost_centers(s).replace("cost_center_id = ANY", "dim_cost_center = ANY", 1)
    if once:
        facts = f"((SELECT {s}.reads_every_cost_center()) OR {facts})"
    return {
        "fact_cost_center": f"{facts} AND {_small_groups(s)}",
        "workforce_position": f"{hr} OR {_cost_centers(s)}",
        "hr_staff": f"{hr} OR {_cost_centers(s)}",
    }


def _replace(s: str, *, once: bool) -> None:
    for table, rule in _policies(s, once=once).items():
        op.execute(f"DROP POLICY read ON {s}.{table}")
        op.execute(f"CREATE POLICY read ON {s}.{table} FOR SELECT USING ({rule})")


def upgrade() -> None:
    s = migration_schema()
    op.execute(f"""
        CREATE FUNCTION {s}.reads_every_cost_center() RETURNS boolean
        LANGUAGE sql STABLE AS $$
            SELECT EXISTS (
                SELECT 1 FROM {s}.app_user u
                WHERE u.user_id = {USER} AND (u.is_controller OR u.is_viewer) AND NOT u.disabled)
        $$
    """)
    _replace(s, once=True)


def downgrade() -> None:
    s = migration_schema()
    _replace(s, once=False)
    op.execute(f"DROP FUNCTION {s}.reads_every_cost_center()")
