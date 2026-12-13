"""The sales sheet's own comparison columns (ADR 0043): rows of ``comparison`` in the module
``sales``. A round that plans sales keeps the column its sheet showed, prior-year actuals.

Revision ID: 0021
Revises: 0020
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import migration_schema

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    s = migration_schema()
    op.execute(f"""
        INSERT INTO {s}.comparison (version_id, module, position, kind)
        SELECT version_id, 'sales', 1, 'prior_year_actuals' FROM {s}.sales_setting""")


def downgrade() -> None:
    s = migration_schema()
    op.execute(f"DELETE FROM {s}.comparison WHERE module = 'sales'")
