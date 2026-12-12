# ruff: noqa: E501
"""Workflow, planning grants and approvers keyed by module and planning unit (ADR 0043).

``workflow_status`` and ``workflow_event`` name the module and the unit (``unit_id``) instead of
the cost center; ``planner_grant`` and ``approver_assignment`` name the module. Every existing
row is the cost center module's, which the modules on cost centers (capacity, workforce,
personnel costs, capex) keep sharing. The access views read the cost center module's grants and
approvers only.

The lock triggers that read or start a cost center's status are rewritten in place: each
reference to the status row's cost center becomes the cost center module's unit. The rewrite
refuses to run on a trigger that doesn't read as expected.

Revision ID: 0016
Revises: 0015
"""

import re
from collections.abc import Sequence

from alembic import op
from sqlalchemy import text

from planlayer.store.migrate import migration_schema

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MODULE = "'cost_center'"

# The triggers reading workflow_status or writing it, as of 0015.
TRIGGERS = (
    "lock_capacity_line",
    "lock_capacity_staff",
    "lock_fact_capacity",
    "lock_fact_cost_center",
    "lock_fact_workforce",
    "lock_line_spread",
    "lock_position_pay",
    "lock_workforce_row",
)

# (old, new) as regular expressions with their replacement, applied in order on upgrade.
UP = (
    (
        r"workflow_status \(version_id, cost_center_id, status\)(\s+)SELECT DISTINCT t\.version_id, ",
        rf"workflow_status (version_id, module, unit_id, status)\1SELECT DISTINCT t.version_id, {MODULE}, ",
    ),
    (
        r"\(w\.version_id, w\.cost_center_id\) IN",
        rf"w.module = {MODULE} AND (w.version_id, w.unit_id) IN",
    ),
    (r"w\.cost_center_id = ", rf"w.module = {MODULE} AND w.unit_id = "),
    (r"RETURNING w\.version_id, w\.cost_center_id", "RETURNING w.version_id, w.unit_id"),
    (
        r"\(version_id, cost_center_id, actor, from_status, to_status\)(\s+)SELECT version_id, cost_center_id,",
        rf"(version_id, module, unit_id, actor, from_status, to_status)\1SELECT version_id, {MODULE}, unit_id,",
    ),
)

DOWN = (
    (
        rf"workflow_status \(version_id, module, unit_id, status\)(\s+)SELECT DISTINCT t\.version_id, {MODULE}, ",
        r"workflow_status (version_id, cost_center_id, status)\1SELECT DISTINCT t.version_id, ",
    ),
    (
        rf"w\.module = {MODULE} AND \(w\.version_id, w\.unit_id\) IN",
        "(w.version_id, w.cost_center_id) IN",
    ),
    (rf"w\.module = {MODULE} AND w\.unit_id = ", "w.cost_center_id = "),
    (r"RETURNING w\.version_id, w\.unit_id", "RETURNING w.version_id, w.cost_center_id"),
    (
        rf"\(version_id, module, unit_id, actor, from_status, to_status\)(\s+)SELECT version_id, {MODULE}, unit_id,",
        r"(version_id, cost_center_id, actor, from_status, to_status)\1SELECT version_id, cost_center_id,",
    ),
)

# What may not be left in a trigger after each direction.
LEFT_UP = re.compile(r"w\.cost_center_id|cost_center_id, status\)|cost_center_id, actor")
LEFT_DOWN = re.compile(r"w\.unit_id|unit_id, status\)|unit_id, actor")


def _rewrite(rules: tuple[tuple[str, str], ...], left: re.Pattern[str]) -> None:
    conn = op.get_bind()
    name = migration_schema().strip('"')
    for trigger in TRIGGERS:
        definition = conn.execute(
            text(
                "SELECT pg_get_functiondef(p.oid) FROM pg_proc p "
                "JOIN pg_namespace n ON n.oid = p.pronamespace "
                "WHERE n.nspname = :s AND p.proname = :f"
            ),
            {"s": name, "f": trigger},
        ).scalar_one()
        changed = definition
        for old, new in rules:
            changed = re.sub(old, new, changed)
        if changed == definition or left.search(changed):
            raise RuntimeError(f"{trigger} doesn't read as this migration expects")
        cursor = conn.connection.cursor()
        try:
            cursor.execute(changed)
        finally:
            cursor.close()


def _views(s: str, *, module: bool) -> None:
    grants = f" AND g.module = {MODULE}" if module else ""
    approvers = f" AND a.module = {MODULE}" if module else ""
    op.execute(f"""
        CREATE OR REPLACE VIEW {s}.cost_center_access AS
         SELECT u.user_id, m.member_id AS cost_center_id, u.is_controller AS can_write
           FROM {s}.app_user u CROSS JOIN {s}.member m
          WHERE (u.is_controller OR u.is_viewer) AND NOT u.disabled AND m.dim_id = 2
            AND NOT m.is_group
        UNION ALL
         SELECT o.user_id, o.cost_center_id, true AS can_write
           FROM {s}.cost_center_owner o JOIN {s}.app_user u USING (user_id)
          WHERE NOT u.disabled
        UNION ALL
         SELECT g.user_id, c.descendant_id AS cost_center_id, true AS can_write
           FROM {s}.planner_grant g
           JOIN {s}.app_user u USING (user_id)
           JOIN {s}.closure c ON c.hier_id = 1 AND c.ancestor_id = g.member_id
          WHERE NOT u.disabled{grants}
        UNION ALL
         SELECT a.user_id, c.descendant_id AS cost_center_id, false AS can_write
           FROM {s}.approver_assignment a
           JOIN {s}.app_user u USING (user_id)
           JOIN {s}.closure c ON c.hier_id = 1 AND c.ancestor_id = a.member_id
          WHERE NOT u.disabled{approvers}
        UNION ALL
         SELECT g.user_id, c.descendant_id AS cost_center_id, false AS can_write
           FROM {s}.capacity_grant g
           JOIN {s}.app_user u USING (user_id)
           JOIN {s}.closure c ON c.hier_id = 1 AND c.ancestor_id = g.member_id
          WHERE NOT u.disabled
    """)
    op.execute(f"""
        CREATE OR REPLACE VIEW {s}.capex_confirmer AS
         SELECT u.user_id, m.member_id AS cost_center_id
           FROM {s}.app_user u CROSS JOIN {s}.member m
          WHERE u.is_controller AND NOT u.disabled AND m.dim_id = 2 AND NOT m.is_group
        UNION
         SELECT a.user_id, c.descendant_id AS cost_center_id
           FROM {s}.approver_assignment a
           JOIN {s}.app_user u USING (user_id)
           JOIN {s}.closure c ON c.hier_id = 1 AND c.ancestor_id = a.member_id
          WHERE NOT u.disabled{approvers}
            AND NOT EXISTS (
                SELECT 1 FROM {s}.cost_center_owner o
                WHERE o.user_id = a.user_id AND o.cost_center_id = c.descendant_id)
            AND NOT EXISTS (
                SELECT 1 FROM {s}.planner_grant g
                JOIN {s}.closure p ON p.hier_id = 1 AND p.ancestor_id = g.member_id
                WHERE g.user_id = a.user_id AND p.descendant_id = c.descendant_id{grants})
    """)


def _module_column(s: str, table: str) -> None:
    op.execute(f"ALTER TABLE {s}.{table} ADD COLUMN module text NOT NULL DEFAULT {MODULE}")
    op.execute(f"ALTER TABLE {s}.{table} ALTER COLUMN module DROP DEFAULT")
    op.execute(
        f"ALTER TABLE {s}.{table} ADD CONSTRAINT ck_{table}_module CHECK (module IN ({MODULE}))"
    )


def upgrade() -> None:
    s = migration_schema()
    for table in ("workflow_status", "workflow_event"):
        op.execute(f"ALTER TABLE {s}.{table} RENAME COLUMN cost_center_id TO unit_id")
        op.execute(
            f"ALTER TABLE {s}.{table} RENAME CONSTRAINT fk_{table}_cost_center_id_member "
            f"TO fk_{table}_unit_id_member"
        )
        _module_column(s, table)
        op.execute(
            f"ALTER TABLE {s}.{table} ADD CONSTRAINT fk_{table}_version_id_module_round_module "
            f"FOREIGN KEY (version_id, module) REFERENCES {s}.round_module(version_id, module)"
        )
    op.execute(f"ALTER TABLE {s}.workflow_status DROP CONSTRAINT pk_workflow_status")
    op.execute(
        f"ALTER TABLE {s}.workflow_status ADD CONSTRAINT pk_workflow_status "
        "PRIMARY KEY (version_id, module, unit_id)"
    )
    op.execute(f"DROP INDEX {s}.ix_workflow_event_cc")
    op.execute(
        f"CREATE INDEX ix_workflow_event_unit ON {s}.workflow_event (version_id, module, unit_id)"
    )
    for table in ("planner_grant", "approver_assignment"):
        _module_column(s, table)
        op.execute(f"ALTER TABLE {s}.{table} DROP CONSTRAINT pk_{table}")
        op.execute(
            f"ALTER TABLE {s}.{table} ADD CONSTRAINT pk_{table} "
            "PRIMARY KEY (member_id, module, user_id)"
        )
    _views(s, module=True)
    _rewrite(UP, LEFT_UP)


def downgrade() -> None:
    s = migration_schema()
    _rewrite(DOWN, LEFT_DOWN)
    _views(s, module=False)
    for table in ("planner_grant", "approver_assignment"):
        op.execute(f"DELETE FROM {s}.{table} WHERE module <> {MODULE}")
        op.execute(f"ALTER TABLE {s}.{table} DROP CONSTRAINT pk_{table}")
        op.execute(f"ALTER TABLE {s}.{table} DROP COLUMN module")
        op.execute(
            f"ALTER TABLE {s}.{table} ADD CONSTRAINT pk_{table} PRIMARY KEY (member_id, user_id)"
        )
    op.execute(f"DROP INDEX {s}.ix_workflow_event_unit")
    op.execute(f"ALTER TABLE {s}.workflow_status DROP CONSTRAINT pk_workflow_status")
    for table in ("workflow_status", "workflow_event"):
        op.execute(f"DELETE FROM {s}.{table} WHERE module <> {MODULE}")
        op.execute(f"ALTER TABLE {s}.{table} DROP COLUMN module")
        op.execute(
            f"ALTER TABLE {s}.{table} RENAME CONSTRAINT fk_{table}_unit_id_member "
            f"TO fk_{table}_cost_center_id_member"
        )
        op.execute(f"ALTER TABLE {s}.{table} RENAME COLUMN unit_id TO cost_center_id")
    op.execute(
        f"ALTER TABLE {s}.workflow_status ADD CONSTRAINT pk_workflow_status "
        "PRIMARY KEY (version_id, cost_center_id)"
    )
    op.execute(
        f"CREATE INDEX ix_workflow_event_cc ON {s}.workflow_event (version_id, cost_center_id)"
    )
