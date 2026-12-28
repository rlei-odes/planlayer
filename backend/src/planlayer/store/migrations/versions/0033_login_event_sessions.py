"""Logouts and ended sessions in ``login_event`` (E-15), and an index for reading newest first.

Revision ID: 0033
Revises: 0032
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import migration_schema

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    s = migration_schema()
    op.execute(f"""
        ALTER TABLE {s}.login_event
            DROP CONSTRAINT login_event_method,
            ADD CONSTRAINT login_event_method CHECK (
                method IN ('demo', 'password', 'oidc', 'setup', 'session')),
            DROP CONSTRAINT login_event_outcome,
            ADD CONSTRAINT login_event_outcome CHECK (
                outcome IN ('success', 'failed', 'refused', 'blocked', 'error', 'logout', 'ended'))
    """)
    op.execute(f"CREATE INDEX login_event_at_idx ON {s}.login_event (at DESC, event_id DESC)")


def downgrade() -> None:
    s = migration_schema()
    op.execute(f"DROP INDEX {s}.login_event_at_idx")
    op.execute(
        f"DELETE FROM {s}.login_event WHERE method = 'session' OR outcome IN ('logout', 'ended')"
    )
    op.execute(f"""
        ALTER TABLE {s}.login_event
            DROP CONSTRAINT login_event_method,
            ADD CONSTRAINT login_event_method CHECK (
                method IN ('demo', 'password', 'oidc', 'setup')),
            DROP CONSTRAINT login_event_outcome,
            ADD CONSTRAINT login_event_outcome CHECK (
                outcome IN ('success', 'failed', 'refused', 'blocked', 'error'))
    """)
