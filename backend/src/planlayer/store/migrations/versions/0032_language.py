"""The interface language (ADR 0045): the installation's default, and each user's own choice.

Revision ID: 0032
Revises: 0031
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import migration_schema

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    s = migration_schema()
    op.execute(f"ALTER TABLE {s}.installation ADD COLUMN language text NOT NULL DEFAULT 'en'")
    op.execute(f"ALTER TABLE {s}.app_user ADD COLUMN language text")


def downgrade() -> None:
    s = migration_schema()
    op.execute(f"ALTER TABLE {s}.app_user DROP COLUMN language")
    op.execute(f"ALTER TABLE {s}.installation DROP COLUMN language")
