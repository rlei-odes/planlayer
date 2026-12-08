"""A password set for an HR user is logged in pay_access_log (ADR 0023): whoever sets it can log
in as that user and read pay, so HR sees it beside the other changes of pay rights. Written by a
trigger, so an admin's reset and the command line's are logged alike.

Revision ID: 0015
Revises: 0014
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import migration_schema

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    s = migration_schema()
    op.execute(f"""
        CREATE FUNCTION {s}.log_hr_password() RETURNS trigger
            LANGUAGE plpgsql
            AS $$
            BEGIN
                INSERT INTO {s}.pay_access_log (actor, action, user_id)
                VALUES (nullif(current_setting('app.actor', true), ''), 'hr_password_set',
                        NEW.user_id);
                RETURN NULL;
            END $$
    """)
    op.execute(f"""
        CREATE TRIGGER log_hr_password AFTER UPDATE OF password_hash ON {s}.app_user
            FOR EACH ROW
            WHEN (NEW.is_hr AND NEW.password_hash IS NOT NULL
                  AND NEW.password_hash IS DISTINCT FROM OLD.password_hash)
            EXECUTE FUNCTION {s}.log_hr_password()
    """)


def downgrade() -> None:
    s = migration_schema()
    op.execute(f"DROP TRIGGER log_hr_password ON {s}.app_user")
    op.execute(f"DROP FUNCTION {s}.log_hr_password()")
