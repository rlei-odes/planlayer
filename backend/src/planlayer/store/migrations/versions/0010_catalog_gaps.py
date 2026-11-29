"""What the catalog test (F-11) found missing.

- Row-level security on the logs of tables that have it: a log holds what its table protects
  (positions with names, investments, notes and item lists). The capacity lines' log, which
  undo reads, gets its table's read rule; the others nothing in the app reads, so they take
  inserts (their triggers) and show no rows: a DBA or the backup role (BYPASSRLS) reads them.
- Indexes on the foreign keys to rows the app deletes in normal work (profiles, capex types and
  items, capacity lines, account sets, positions): each delete would scan the referencing table.

Revision ID: 0010
Revises: 0009
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import migration_schema

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

USER = "(NULLIF(current_setting('app.user_id', true), ''))::integer"

WRITE_ONLY = ("workforce_position_log", "capex_log", "capacity_staff_log", "annotation_log")

INDEXES = {
    "ix_account_set_assignment_set_id": ("account_set_assignment", "set_id"),
    "ix_capacity_line_profile_id": ("capacity_line", "profile_id"),
    "ix_capacity_position_line": (
        "capacity_position",
        "version_id, work_center_id, activity_type_id",
    ),
    "ix_capacity_unit_default_line": (
        "capacity_unit",
        "version_id, default_work_center_id, default_activity_type_id",
    ),
    "ix_capex_item_project": ("capex_item", "project_id, cost_center_id"),
    "ix_capex_item_type_id": ("capex_item", "type_id"),
    "ix_entry_form_profile_id": ("entry_form", "profile_id"),
    "ix_line_spread_profile_id": ("line_spread", "profile_id"),
    "ix_workforce_transfer_new_position_id": ("workforce_transfer", "new_position_id"),
}


def _protect(s: str, table: str) -> None:
    op.execute(f"ALTER TABLE {s}.{table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {s}.{table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY add ON {s}.{table} FOR INSERT WITH CHECK (true)")


def upgrade() -> None:
    s = migration_schema()
    for table in WRITE_ONLY:
        _protect(s, table)
    _protect(s, "capacity_line_log")
    op.execute(
        f"CREATE POLICY read ON {s}.capacity_line_log FOR SELECT USING (cost_center_id = ANY "
        f"(ARRAY(SELECT cost_center_id FROM {s}.capacity_access WHERE user_id = {USER})))"
    )
    for name, (table, columns) in INDEXES.items():
        op.execute(f"CREATE INDEX {name} ON {s}.{table} ({columns})")


def downgrade() -> None:
    s = migration_schema()
    for name in INDEXES:
        op.execute(f"DROP INDEX {s}.{name}")
    op.execute(f"DROP POLICY read ON {s}.capacity_line_log")
    for table in (*WRITE_ONLY, "capacity_line_log"):
        op.execute(f"DROP POLICY add ON {s}.{table}")
        op.execute(f"ALTER TABLE {s}.{table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {s}.{table} DISABLE ROW LEVEL SECURITY")
