"""Seeded staff types marked (ADR 0020, W-19): Employee, Apprentice, Temporary and Freelancer,
which every installation starts with. Once the source delivers staff types of its own, the
seeded ones nothing uses are no longer offered (masterdata.hidden_staff_types); a type an admin
entered stays offered.

Revision ID: 0014
Revises: 0013
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import migration_schema

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    s = migration_schema()
    op.execute(f"ALTER TABLE {s}.member ADD COLUMN seeded boolean NOT NULL DEFAULT false")
    op.execute(f"""
        UPDATE {s}.member SET seeded = true
        WHERE dim_id = 6 AND origin = 'manual' AND code IN ('EMP', 'APP', 'TMP', 'FRL')
    """)


def downgrade() -> None:
    s = migration_schema()
    op.execute(f"ALTER TABLE {s}.member DROP COLUMN seeded")
