"""A default investment type (ADR 0028), so a round with investments can start without the
controller defining types first. Only an installation without types gets it; Home asks the
controller to set up their own while it is the only type, unchanged (capex/common.py).

Revision ID: 0013
Revises: 0012
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import migration_schema

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    s = migration_schema()
    op.execute(f"""
        INSERT INTO {s}.capex_type (code, name, asset_account, useful_life, active)
        SELECT 'PL-DEF', 'Planlayer Default', NULL, 10, true
        WHERE NOT EXISTS (SELECT 1 FROM {s}.capex_type)
    """)


def downgrade() -> None:
    s = migration_schema()
    op.execute(f"""
        DELETE FROM {s}.capex_type t
        WHERE t.code = 'PL-DEF' AND t.name = 'Planlayer Default' AND t.asset_account IS NULL
          AND t.useful_life = 10 AND t.active
          AND NOT EXISTS (SELECT 1 FROM {s}.capex_item i WHERE i.type_id = t.type_id)
    """)
