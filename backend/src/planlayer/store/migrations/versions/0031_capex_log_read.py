# ruff: noqa: E501
"""The investments' log for the Log page (ADR 0028): each entry names the investment's cost
center, and a user reads the entries of the cost centers whose investments they read, as on
``capex_item``. Entries written before name it where the investment, or another entry of it,
still tells it.

A cash-out row deleted with its investment finds the investment gone: it takes both from the
investment's own entry, which the same delete wrote just before.

Revision ID: 0031
Revises: 0030
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import every_row, migration_schema

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

USER = "(NULLIF(current_setting('app.user_id', true), ''))::integer"


def _log_capex(s: str, cost_center: bool) -> str:
    """The trigger function of capex_item and capex_cash_out, with or without the cost center."""
    declare = "l record; v smallint; c integer;" if cost_center else "l record; v smallint;"
    item = "v := l.version_id; c := l.cost_center_id;" if cost_center else "v := l.version_id;"
    other = (
        f"SELECT version_id, cost_center_id INTO v, c FROM {s}.capex_item WHERE item_id = l.item_id;"
        " IF NOT FOUND THEN"
        f" SELECT version_id, cost_center_id INTO v, c FROM {s}.capex_log"
        " WHERE item_id = l.item_id AND target = 'capex_item' ORDER BY id DESC LIMIT 1;"
        " END IF;"
        if cost_center
        else f"SELECT version_id INTO v FROM {s}.capex_item WHERE item_id = l.item_id;"
    )
    columns = "actor, batch_id, op, target, version_id, item_id, old, new"
    values = "TG_OP, TG_TABLE_NAME, v, l.item_id"
    if cost_center:
        columns += ", cost_center_id"
    return f"""
        CREATE OR REPLACE FUNCTION {s}.log_capex() RETURNS trigger
            LANGUAGE plpgsql
            AS $$
            DECLARE
                {declare}
            BEGIN
                IF TG_OP = 'DELETE' THEN l := OLD; ELSE l := NEW; END IF;
                IF TG_OP = 'UPDATE' AND to_jsonb(OLD) - 'changed_at' - 'changed_by' - 'row_version'
                                      = to_jsonb(NEW) - 'changed_at' - 'changed_by' - 'row_version'
                THEN
                    RETURN NULL;
                END IF;
                IF TG_TABLE_NAME = 'capex_item' THEN
                    {item}
                ELSE
                    {other}
                END IF;
                INSERT INTO {s}.capex_log ({columns})
                VALUES (nullif(current_setting('app.actor', true), ''),
                        nullif(current_setting('app.batch_id', true), ''),
                        {values},
                        CASE WHEN TG_OP <> 'INSERT' THEN to_jsonb(OLD) END,
                        CASE WHEN TG_OP <> 'DELETE' THEN to_jsonb(NEW) END{", c" if cost_center else ""});
                RETURN NULL;
            END $$"""


def _log_capex_carry(s: str, cost_center: bool) -> str:
    """The trigger function of capex_carry: the decision's cost center is its investment's."""
    columns = "actor, batch_id, op, target, version_id, item_id, old, new"
    extra = ""
    if cost_center:
        columns += ", cost_center_id"
        extra = f", (SELECT cost_center_id FROM {s}.capex_item WHERE item_id = r.item_id)"
    return f"""
        CREATE OR REPLACE FUNCTION {s}.log_capex_carry() RETURNS trigger
            LANGUAGE plpgsql
            AS $$
            DECLARE
                r record;
            BEGIN
                IF TG_OP = 'DELETE' THEN r := OLD; ELSE r := NEW; END IF;
                INSERT INTO {s}.capex_log ({columns})
                VALUES (nullif(current_setting('app.actor', true), ''),
                        nullif(current_setting('app.batch_id', true), ''), TG_OP, 'carry',
                        r.version_id, r.item_id,
                        CASE WHEN TG_OP <> 'INSERT' THEN to_jsonb(OLD) END,
                        CASE WHEN TG_OP <> 'DELETE' THEN to_jsonb(NEW) END{extra});
                RETURN NULL;
            END $$"""


def upgrade() -> None:
    s = migration_schema()
    op.execute(f"ALTER TABLE {s}.capex_log ADD COLUMN cost_center_id integer")
    with every_row(op.get_bind(), s, ("capex_log", "capex_item")):
        # An investment's own entries carry it in their row.
        op.execute(
            f"UPDATE {s}.capex_log SET cost_center_id = "
            "(coalesce(new, old) ->> 'cost_center_id')::integer WHERE target = 'capex_item'"
        )
        # Its cash out and carry decisions: from the investment, or from its own entries; a
        # cash-out row deleted with its investment takes its round from them too.
        op.execute(
            f"UPDATE {s}.capex_log l SET cost_center_id = coalesce("
            f"(SELECT i.cost_center_id FROM {s}.capex_item i WHERE i.item_id = l.item_id), "
            f"(SELECT o.cost_center_id FROM {s}.capex_log o WHERE o.item_id = l.item_id "
            "AND o.target = 'capex_item' ORDER BY o.id DESC LIMIT 1)) "
            "WHERE l.target <> 'capex_item'"
        )
        op.execute(
            f"UPDATE {s}.capex_log l SET version_id = (SELECT o.version_id FROM {s}.capex_log o "
            "WHERE o.item_id = l.item_id AND o.target = 'capex_item' ORDER BY o.id DESC LIMIT 1) "
            "WHERE l.target = 'capex_cash_out' AND l.version_id IS NULL"
        )
    op.execute(_log_capex(s, cost_center=True))
    op.execute(_log_capex_carry(s, cost_center=True))
    op.execute(
        f"CREATE POLICY read ON {s}.capex_log FOR SELECT USING (cost_center_id = ANY "
        f"(ARRAY(SELECT cost_center_id FROM {s}.cost_center_access WHERE user_id = {USER})))"
    )
    op.execute(f"CREATE INDEX ix_capex_log_version_batch ON {s}.capex_log (version_id, batch_id)")


def downgrade() -> None:
    s = migration_schema()
    op.execute(f"DROP INDEX {s}.ix_capex_log_version_batch")
    op.execute(f"DROP POLICY read ON {s}.capex_log")
    op.execute(_log_capex(s, cost_center=False))
    op.execute(_log_capex_carry(s, cost_center=False))
    op.execute(f"ALTER TABLE {s}.capex_log DROP COLUMN cost_center_id")
