"""A new installation's setup: HR's copy of the pay key (ADR 0029), which key HR confirmed to
keep a copy of, by whom and when (a confirmation names the key by its id, so a new key needs a
new one); and the optional setup steps the admins put off until later.

Revision ID: 0008
Revises: 0007
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import migration_schema

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    s = migration_schema()
    op.execute(f"""
        ALTER TABLE {s}.installation
            ADD COLUMN pay_key_copy_id bytea,
            ADD COLUMN pay_key_copy_by text,
            ADD COLUMN pay_key_copy_at timestamptz,
            ADD COLUMN setup_later text[] NOT NULL DEFAULT '{{}}'""")


def downgrade() -> None:
    s = migration_schema()
    op.execute(f"""
        ALTER TABLE {s}.installation
            DROP COLUMN setup_later,
            DROP COLUMN pay_key_copy_at,
            DROP COLUMN pay_key_copy_by,
            DROP COLUMN pay_key_copy_id""")
