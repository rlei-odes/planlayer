"""Capacity planning on or off per round (ADR 0013): a flag of its own, so a round keeps it on
before any cost center is productive. Rounds with productive cost centers start with it on.

Revision ID: 0030
Revises: 0029
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import every_row, migration_schema

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    s = migration_schema()
    op.execute(f"ALTER TABLE {s}.planning_round ADD COLUMN capacity boolean NOT NULL DEFAULT false")
    with every_row(op.get_bind(), s, ("planning_round", "round_member")):
        op.execute(
            f"UPDATE {s}.planning_round r SET capacity = true WHERE EXISTS ("
            f"SELECT FROM {s}.round_member m WHERE m.version_id = r.version_id"
            " AND m.module = 'capacity' AND m.enabled)"
        )


def downgrade() -> None:
    s = migration_schema()
    op.execute(f"ALTER TABLE {s}.planning_round DROP COLUMN capacity")
