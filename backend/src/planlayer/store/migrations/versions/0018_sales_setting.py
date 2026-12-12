"""A round's sales settings (ADR 0043): which dimensions make the sales sheet's lines, outer and
optionally inner, and which figures the round plans. Present while the round plans sales.

Revision ID: 0018
Revises: 0017
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import migration_schema

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DIMENSIONS = "'business_line', 'customer', 'product', 'country'"


def upgrade() -> None:
    s = migration_schema()
    op.execute(f"""
        CREATE TABLE {s}.sales_setting (
            version_id smallint NOT NULL,
            module text NOT NULL DEFAULT 'sales',
            outer_dimension text NOT NULL,
            inner_dimension text,
            figures text[] NOT NULL,
            changed_by text,
            changed_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT pk_sales_setting PRIMARY KEY (version_id),
            CONSTRAINT fk_sales_setting_version_id_module_round_module
                FOREIGN KEY (version_id, module) REFERENCES {s}.round_module (version_id, module),
            CONSTRAINT ck_sales_setting_module CHECK (module = 'sales'),
            CONSTRAINT ck_sales_setting_outer CHECK (outer_dimension IN ({DIMENSIONS})),
            CONSTRAINT ck_sales_setting_inner CHECK (
                inner_dimension IN ({DIMENSIONS}) AND inner_dimension <> outer_dimension),
            CONSTRAINT ck_sales_setting_figures CHECK (
                cardinality(figures) > 0 AND figures <@ ARRAY['sales', 'order_intake'])
        )""")


def downgrade() -> None:
    s = migration_schema()
    op.execute(f"DROP TABLE {s}.sales_setting")
