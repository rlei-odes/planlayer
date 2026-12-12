"""What a total typed on the sales sheet spreads by, one setting for the round's sales (ADR 0043):
evenly, like the line's prior-year actuals (evenly where it has none, ADR 0007), or by a
seasonality profile, the cost centers' profiles.

Revision ID: 0020
Revises: 0019
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import migration_schema

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    s = migration_schema()
    op.execute(f"""
        ALTER TABLE {s}.sales_setting
            ADD COLUMN spread text NOT NULL DEFAULT 'even',
            ADD COLUMN profile_id smallint,
            ADD CONSTRAINT fk_sales_setting_profile_id_seasonality_profile
                FOREIGN KEY (profile_id) REFERENCES {s}.seasonality_profile (profile_id),
            ADD CONSTRAINT ck_sales_setting_spread CHECK (
                (spread IN ('even', 'actuals') AND profile_id IS NULL)
                OR (spread = 'profile' AND profile_id IS NOT NULL))""")
    # Profiles are deleted in normal work.
    op.execute(f"CREATE INDEX ix_sales_setting_profile_id ON {s}.sales_setting (profile_id)")


def downgrade() -> None:
    s = migration_schema()
    op.execute(f"DROP INDEX {s}.ix_sales_setting_profile_id")
    op.execute(f"ALTER TABLE {s}.sales_setting DROP COLUMN profile_id, DROP COLUMN spread")
