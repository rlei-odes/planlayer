# ruff: noqa: E501
"""Tighten the sales detail check constraint and row locks on sales triggers (ADR 0043).

- ``ck_sales_setting_detail`` required ``detail_value > 0`` / ``>= 1`` without ``IS NOT NULL``;
  SQL three-valued logic let NULL through for ``share`` and ``top``.
- ``lock_sales_line_insert`` and ``lock_sales_line_delete`` read ``planning_round`` and
  ``workflow_status`` without locking them; ``FOR SHARE`` stops a concurrent close or submit from
  racing an added or removed line.
- ``lock_fact_sales`` orders its ``FOR SHARE`` / ``FOR UPDATE`` locks by key so multi-entity
  statements can't deadlock.

Revision ID: 0022
Revises: 0021
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import migration_schema

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _sales_line_lock(s: str, *, lock: bool) -> None:
    for rows, function in (
        ("new_rows", "lock_sales_line_insert"),
        ("old_rows", "lock_sales_line_delete"),
    ):
        locking = (
            f"""
                    PERFORM 1 FROM {s}.planning_round
                        WHERE version_id IN (SELECT DISTINCT version_id FROM {rows})
                        ORDER BY version_id FOR SHARE;
                    PERFORM 1 FROM {s}.workflow_status w
                        WHERE w.module = 'sales' AND (w.version_id, w.unit_id) IN
                              (SELECT DISTINCT version_id, dim_entity FROM {rows})
                        ORDER BY w.version_id, w.unit_id FOR SHARE;"""
            if lock
            else ""
        )
        op.execute(f"""
            CREATE OR REPLACE FUNCTION {s}.{function}() RETURNS trigger
                LANGUAGE plpgsql
                AS $$
                DECLARE
                    problem text;
                BEGIN{locking}
                    SELECT CASE
                               WHEN r.version_id IS NULL THEN 'the version has no planning round'
                               WHEN NOT (r.status = 'open' OR {s}.prepares(r.status)) THEN 'the planning round is ' || r.status
                               WHEN rm.module IS NULL THEN 'the round doesn''t plan sales'
                               WHEN NOT coalesce(m.enabled, false) THEN 'the entity is not enabled in the round'
                               ELSE 'the entity''s sales are ' || w.status
                           END
                    INTO problem
                    FROM (SELECT DISTINCT version_id, dim_entity FROM {rows}) t
                    LEFT JOIN {s}.planning_round r ON r.version_id = t.version_id
                    LEFT JOIN {s}.round_module rm ON rm.version_id = t.version_id AND rm.module = 'sales'
                    LEFT JOIN {s}.round_member m
                        ON m.version_id = t.version_id AND m.module = 'sales' AND m.member_id = t.dim_entity
                    LEFT JOIN {s}.workflow_status w
                        ON w.version_id = t.version_id AND w.module = 'sales' AND w.unit_id = t.dim_entity
                    WHERE r.version_id IS NULL OR NOT (r.status = 'open' OR {s}.prepares(r.status))
                       OR rm.module IS NULL OR NOT coalesce(m.enabled, false)
                       OR coalesce(w.status, 'not_started') NOT IN ('not_started', 'in_progress')
                    LIMIT 1;
                    IF problem IS NOT NULL THEN
                        RAISE EXCEPTION 'plan values are locked: %', problem USING ERRCODE = 'PL001';
                    END IF;
                    RETURN NULL;
                END $$""")


def _fact_sales_lock(s: str, *, ordered: bool) -> None:
    actuals = f"SELECT version_id FROM {s}.version WHERE kind = 'actuals'"
    units = "unnest(v, e) AS t(version_id, dim_entity)"
    round_order = " ORDER BY version_id" if ordered else ""
    status_order = " ORDER BY w.version_id, w.unit_id" if ordered else ""
    op.execute(f"""
        CREATE OR REPLACE FUNCTION {s}.lock_fact_sales() RETURNS trigger
            LANGUAGE plpgsql
            AS $$
            DECLARE
                v smallint[];
                e int[];
                problem text;
            BEGIN
                IF TG_OP = 'INSERT' THEN
                    SELECT array_agg(version_id), array_agg(dim_entity) INTO v, e FROM (SELECT DISTINCT version_id, dim_entity FROM new_rows WHERE version_id NOT IN ({actuals})) x;
                ELSIF TG_OP = 'UPDATE' THEN
                    SELECT array_agg(version_id), array_agg(dim_entity) INTO v, e FROM (SELECT DISTINCT version_id, dim_entity FROM (SELECT * FROM new_rows UNION ALL SELECT * FROM old_rows) u WHERE version_id NOT IN ({actuals})) x;
                ELSE
                    SELECT array_agg(version_id), array_agg(dim_entity) INTO v, e FROM (SELECT DISTINCT version_id, dim_entity FROM old_rows WHERE version_id NOT IN ({actuals})) x;
                END IF;
                IF v IS NULL THEN
                    RETURN NULL;
                END IF;

                PERFORM 1 FROM {s}.planning_round WHERE version_id = ANY (v){round_order} FOR SHARE;
                INSERT INTO {s}.workflow_status (version_id, module, unit_id, status)
                    SELECT DISTINCT t.version_id, 'sales', t.dim_entity, 'not_started' FROM {units}
                    WHERE (t.version_id, 'sales') IN (SELECT version_id, module FROM {s}.round_module)
                    ON CONFLICT DO NOTHING;
                PERFORM 1 FROM {s}.workflow_status w
                    WHERE w.module = 'sales' AND (w.version_id, w.unit_id) IN
                          (SELECT t.version_id, t.dim_entity FROM {units})
                   {status_order} FOR UPDATE;

                SELECT CASE
                           WHEN r.version_id IS NULL THEN 'the version has no planning round'
                           WHEN NOT (r.status = 'open' OR {s}.prepares(r.status)) THEN 'the planning round is ' || r.status
                           WHEN rm.module IS NULL THEN 'the round doesn''t plan sales'
                           WHEN NOT coalesce(m.enabled, false) THEN 'the entity is not enabled in the round'
                           ELSE 'the entity''s sales are ' || w.status
                       END
                INTO problem
                FROM {units}
                LEFT JOIN {s}.planning_round r ON r.version_id = t.version_id
                LEFT JOIN {s}.round_module rm ON rm.version_id = t.version_id AND rm.module = 'sales'
                LEFT JOIN {s}.round_member m
                    ON m.version_id = t.version_id AND m.module = 'sales' AND m.member_id = t.dim_entity
                LEFT JOIN {s}.workflow_status w
                    ON w.version_id = t.version_id AND w.module = 'sales' AND w.unit_id = t.dim_entity
                WHERE r.version_id IS NULL OR NOT (r.status = 'open' OR {s}.prepares(r.status))
                   OR rm.module IS NULL OR NOT coalesce(m.enabled, false)
                   OR w.status NOT IN ('not_started', 'in_progress')
                LIMIT 1;
                IF problem IS NOT NULL THEN
                    RAISE EXCEPTION 'plan values are locked: %', problem USING ERRCODE = 'PL001';
                END IF;

                IF TG_OP <> 'DELETE' THEN
                    WITH started AS (
                        UPDATE {s}.workflow_status w
                        SET status = 'in_progress', changed_at = now(),
                            changed_by = nullif(current_setting('app.actor', true), '')
                        WHERE w.status = 'not_started'
                          AND w.module = 'sales' AND (w.version_id, w.unit_id) IN
                              (SELECT t.version_id, t.dim_entity FROM {units})
                          AND w.version_id IN
                              (SELECT version_id FROM {s}.planning_round WHERE status = 'open')
                        RETURNING w.version_id, w.unit_id
                    )
                    INSERT INTO {s}.workflow_event
                        (version_id, module, unit_id, actor, from_status, to_status)
                    SELECT version_id, 'sales', unit_id,
                           nullif(current_setting('app.actor', true), ''),
                           'not_started', 'in_progress'
                    FROM started;
                END IF;
                RETURN NULL;
            END $$""")


def upgrade() -> None:
    s = migration_schema()
    op.execute(
        f"UPDATE {s}.sales_setting SET detail_value = 80 "
        "WHERE detail_rule = 'share' AND detail_value IS NULL"
    )
    op.execute(
        f"UPDATE {s}.sales_setting SET detail_value = 20 "
        "WHERE detail_rule = 'top' AND detail_value IS NULL"
    )
    op.execute(f"""
        ALTER TABLE {s}.sales_setting
            DROP CONSTRAINT ck_sales_setting_detail,
            ADD CONSTRAINT ck_sales_setting_detail CHECK (
                (detail_rule = 'all' AND detail_value IS NULL)
                OR (detail_rule = 'share' AND detail_value IS NOT NULL
                    AND detail_value > 0 AND detail_value <= 100)
                OR (detail_rule = 'top' AND detail_value IS NOT NULL
                    AND detail_value >= 1 AND detail_value = trunc(detail_value)))""")
    _sales_line_lock(s, lock=True)
    _fact_sales_lock(s, ordered=True)


def downgrade() -> None:
    s = migration_schema()
    op.execute(f"""
        ALTER TABLE {s}.sales_setting
            DROP CONSTRAINT ck_sales_setting_detail,
            ADD CONSTRAINT ck_sales_setting_detail CHECK (
                (detail_rule = 'all' AND detail_value IS NULL)
                OR (detail_rule = 'share' AND detail_value > 0 AND detail_value <= 100)
                OR (detail_rule = 'top' AND detail_value >= 1
                    AND detail_value = trunc(detail_value)))""")
    _sales_line_lock(s, lock=False)
    _fact_sales_lock(s, ordered=False)
