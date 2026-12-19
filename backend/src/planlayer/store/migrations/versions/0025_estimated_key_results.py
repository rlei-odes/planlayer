"""Estimated key results (ADR 0042): a key result is measured (from a start value towards a
target, its current value typed) or estimated (its progress typed as a share, by its owner's
judgement). ``kind`` says which; ``estimate`` holds an estimated one's progress, 0 to 1; only a
measured one has a target.

Revision ID: 0025
Revises: 0024
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import every_row, migration_schema

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    s = migration_schema()
    op.execute(f"""
        ALTER TABLE {s}.goal_key_result
            ADD COLUMN kind text NOT NULL DEFAULT 'measured',
            ADD COLUMN estimate numeric(5,4),
            ALTER COLUMN target_value DROP NOT NULL,
            DROP CONSTRAINT ck_goal_key_result_target,
            ADD CONSTRAINT ck_goal_key_result_kind CHECK (
                (kind = 'measured' AND target_value IS NOT NULL
                    AND target_value <> start_value AND estimate IS NULL)
                OR (kind = 'estimated' AND target_value IS NULL AND current_value IS NULL)),
            ADD CONSTRAINT ck_goal_key_result_estimate CHECK (estimate BETWEEN 0 AND 1)""")


def downgrade() -> None:
    s = migration_schema()
    # Every goal's, not only those a role's policies show.
    with every_row(op.get_bind(), s, ("goal_key_result",)):
        op.execute(f"DELETE FROM {s}.goal_key_result WHERE kind = 'estimated'")
    op.execute(f"""
        ALTER TABLE {s}.goal_key_result
            DROP CONSTRAINT ck_goal_key_result_estimate,
            DROP CONSTRAINT ck_goal_key_result_kind,
            DROP COLUMN estimate,
            DROP COLUMN kind,
            ALTER COLUMN target_value SET NOT NULL,
            ADD CONSTRAINT ck_goal_key_result_target CHECK (target_value <> start_value)""")
