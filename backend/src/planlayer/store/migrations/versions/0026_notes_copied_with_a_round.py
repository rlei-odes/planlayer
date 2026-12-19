"""Notes copied with a round (ADR 0044): a round of the same fiscal year copies its source's
investments with their note threads, as the system user does round-wide copies. A note and its
mentions are added by their author, or copied by the system user keeping their author.

Revision ID: 0026
Revises: 0025
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import migration_schema

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

USER = "(NULLIF(current_setting('app.user_id', true), ''))::integer"


def _policies(s: str, *, copied: bool) -> None:
    system = (
        f" OR EXISTS (SELECT 1 FROM {s}.app_user u WHERE u.user_id = {USER} AND u.is_system)"
        if copied
        else ""
    )
    op.execute(f"DROP POLICY add ON {s}.note")
    op.execute(
        f"CREATE POLICY add ON {s}.note FOR INSERT WITH CHECK ("
        f"thread_id IN (SELECT thread_id FROM {s}.note_thread) AND (author_id = {USER}{system}))"
    )
    op.execute(f"DROP POLICY add ON {s}.note_mention")
    op.execute(
        f"CREATE POLICY add ON {s}.note_mention FOR INSERT WITH CHECK ("
        f"note_id IN (SELECT note_id FROM {s}.note WHERE author_id = {USER}){system})"
    )


def upgrade() -> None:
    _policies(migration_schema(), copied=True)


def downgrade() -> None:
    _policies(migration_schema(), copied=False)
