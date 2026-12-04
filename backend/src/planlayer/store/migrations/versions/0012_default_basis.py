"""The default entry form's basis (ADR 0007): the seasonality profile a default of *Year · season*
spreads by, and the version a default of *Year · reference* or *Monthly* spreads like, as an
exception names them. Without a reference the basis stays prior-year actuals. A *Monthly* form,
the default or an exception, can also spread a typed year total evenly.

Revision ID: 0012
Revises: 0011
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import migration_schema

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    s = migration_schema()
    op.execute(f"""
        ALTER TABLE {s}.round_module
            ADD COLUMN profile_id smallint,
            ADD COLUMN reference_version_id smallint,
            ADD CONSTRAINT fk_round_module_profile_id_seasonality_profile
                FOREIGN KEY (profile_id) REFERENCES {s}.seasonality_profile (profile_id),
            ADD CONSTRAINT fk_round_module_reference_version_id_version
                FOREIGN KEY (reference_version_id) REFERENCES {s}.version (version_id),
            ADD CONSTRAINT ck_round_module_one_basis
                CHECK (profile_id IS NULL OR reference_version_id IS NULL),
            ADD CONSTRAINT ck_round_module_profile
                CHECK (profile_id IS NULL OR default_form IN ('monthly', 'annual_profile')),
            ADD CONSTRAINT ck_round_module_reference
                CHECK (reference_version_id IS NULL
                       OR default_form IN ('monthly', 'annual_reference'))
    """)
    for table, form in (("round_module", "default_form"), ("entry_form", "form")):
        op.execute(f"""
            ALTER TABLE {s}.{table}
                ADD COLUMN even boolean NOT NULL DEFAULT false,
                ADD CONSTRAINT ck_{table}_even CHECK (NOT even OR (
                    {form} = 'monthly' AND profile_id IS NULL AND reference_version_id IS NULL))
        """)
    # Profiles are deleted in normal work.
    op.execute(f"CREATE INDEX ix_round_module_profile_id ON {s}.round_module (profile_id)")


def downgrade() -> None:
    s = migration_schema()
    op.execute(f"DROP INDEX {s}.ix_round_module_profile_id")
    op.execute(f"ALTER TABLE {s}.entry_form DROP COLUMN even")
    op.execute(
        f"ALTER TABLE {s}.round_module DROP COLUMN profile_id, DROP COLUMN reference_version_id, "
        "DROP COLUMN even"
    )
