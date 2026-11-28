# ruff: noqa: E501
"""The chart of accounts per module (ADR 0038): the account groups a module plans in a round, and
the total line an account group or account is placed in on the cost center sheet (ADR 0037).
The lock trigger refuses plan values on an account outside the module's groups, as it does
outside an account set.

Revision ID: 0006
Revises: 0005
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import migration_schema

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LINES = ("primary", "forwarded_in", "forwarded_out", "forwarding", "credits", "revenue")

T = "unnest(v, c, a) AS t(version_id, dim_cost_center, dim_account)"

WRITTEN = """
        LEFT JOIN LATERAL (
            SELECT w.account_id, w.source FROM {s}.written_account w
            WHERE w.version_id = t.version_id AND w.account_id = t.dim_account LIMIT 1
        ) fa ON true"""

# Outside the module: the round lists groups for the module and none of them holds the account.
OUTSIDE = """
        LEFT JOIN LATERAL (
            SELECT EXISTS (
                       SELECT 1 FROM {s}.module_account g
                       WHERE g.version_id = t.version_id AND g.module = 'cost_center')
                   AND NOT EXISTS (
                       SELECT 1 FROM {s}.module_account g
                       JOIN {s}.closure ca ON ca.hier_id = 2 AND ca.ancestor_id = g.account_id
                       WHERE g.version_id = t.version_id AND g.module = 'cost_center'
                         AND ca.descendant_id = t.dim_account) AS outside
        ) ms ON true"""


def _lock_fact_cost_center(s: str, *, module: bool) -> str:
    """The lock trigger of ``fact_cost_center``; ``module`` adds the module's accounts."""
    written = WRITTEN.format(s=s)
    outside_join = OUTSIDE.format(s=s) if module else ""
    outside_case = (
        f"""
                       WHEN ms.outside
                            AND t.dim_account NOT IN (SELECT account_id FROM {s}.credit_account)
                           THEN 'the account is not in the module''s accounts'"""
        if module
        else ""
    )
    outside_where = (
        f""" OR (TG_OP <> 'DELETE' AND ms.outside
               AND t.dim_account NOT IN (SELECT account_id FROM {s}.credit_account))"""
        if module
        else ""
    )
    actuals = f"""SELECT version_id FROM {s}.version WHERE kind = 'actuals'"""
    return f"""
CREATE OR REPLACE FUNCTION {s}.lock_fact_cost_center() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
        DECLARE
            v smallint[];
            c int[];
            a int[];
            problem text;
            controller boolean := {s}.writes_as_controller();
        BEGIN
            IF TG_OP = 'INSERT' THEN
                SELECT array_agg(version_id), array_agg(dim_cost_center), array_agg(dim_account) INTO v, c, a FROM (SELECT DISTINCT version_id, dim_cost_center, dim_account FROM new_rows WHERE version_id NOT IN ({actuals})) x;
            ELSIF TG_OP = 'UPDATE' THEN
                SELECT array_agg(version_id), array_agg(dim_cost_center), array_agg(dim_account) INTO v, c, a FROM (SELECT DISTINCT version_id, dim_cost_center, dim_account FROM (SELECT * FROM new_rows UNION ALL SELECT * FROM old_rows) u WHERE version_id NOT IN ({actuals})) x;
            ELSE
                SELECT array_agg(version_id), array_agg(dim_cost_center), array_agg(dim_account) INTO v, c, a FROM (SELECT DISTINCT version_id, dim_cost_center, dim_account FROM old_rows WHERE version_id NOT IN ({actuals})) x;
            END IF;
            IF v IS NULL THEN
                RETURN NULL;
            END IF;

            PERFORM 1 FROM {s}.planning_round WHERE version_id = ANY (v) FOR SHARE;
            INSERT INTO {s}.workflow_status (version_id, cost_center_id, status)
                SELECT DISTINCT t.version_id, t.dim_cost_center, 'not_started' FROM {T}
                WHERE t.version_id IN (SELECT version_id FROM {s}.planning_round)
                ON CONFLICT DO NOTHING;
            PERFORM 1 FROM {s}.workflow_status w
                WHERE (w.version_id, w.cost_center_id) IN
                      (SELECT t.version_id, t.dim_cost_center FROM {T})
                FOR UPDATE;

            SELECT CASE
                       WHEN r.version_id IS NULL THEN 'the version has no planning round'
                       WHEN NOT (r.status = 'open' OR {s}.prepares(r.status)) THEN 'the planning round is ' || r.status
                       WHEN NOT coalesce(m.enabled, false)
                           THEN 'the cost center is not enabled in the round'
                       WHEN fa.source = 'forwarding'
                           THEN 'the account is written by cost forwarding'
                       WHEN fa.source = 'personnel'
                           THEN 'the account is written by personnel costs'
                       WHEN w.status NOT IN ('not_started', 'in_progress')
                           THEN 'the cost center is ' || w.status
                       WHEN h.account_id IS NOT NULL
                           THEN 'the account is not planned in the round'{outside_case}
                       ELSE 'the account is not in the cost center''s account set'
                   END
            INTO problem
            FROM {T}
            LEFT JOIN {s}.planning_round r ON r.version_id = t.version_id
            LEFT JOIN {s}.round_member m
                ON m.version_id = t.version_id AND m.module = 'cost_center'
                AND m.member_id = t.dim_cost_center
            LEFT JOIN {s}.workflow_status w
                ON w.version_id = t.version_id AND w.cost_center_id = t.dim_cost_center
            LEFT JOIN {s}.not_planned_account h
                ON h.version_id = t.version_id AND h.module = 'cost_center'
                AND h.account_id = t.dim_account
            {written}
        LEFT JOIN LATERAL (
            SELECT x.set_id FROM {s}.closure cl
            JOIN {s}.account_set_assignment x
                ON x.member_id = cl.ancestor_id AND x.version_id = t.version_id
                AND x.module = 'cost_center'
            WHERE cl.hier_id = 1 AND cl.descendant_id = t.dim_cost_center
            ORDER BY cl.depth LIMIT 1
        ) cs ON true{outside_join}
            WHERE r.version_id IS NULL OR NOT (r.status = 'open' OR {s}.prepares(r.status)) OR NOT coalesce(m.enabled, false)
               OR (fa.account_id IS NOT NULL AND NOT controller)
               OR (fa.account_id IS NULL AND (w.status NOT IN ('not_started', 'in_progress') OR h.account_id IS NOT NULL{outside_where} OR (TG_OP <> 'DELETE' AND cs.set_id IS NOT NULL
               AND t.dim_account NOT IN (SELECT account_id FROM {s}.credit_account)
               AND NOT EXISTS (
                   SELECT 1 FROM {s}.account_set_account i
                   JOIN {s}.closure ca ON ca.hier_id = 2 AND ca.ancestor_id = i.account_id
                   WHERE i.set_id = cs.set_id AND ca.descendant_id = t.dim_account))))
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
                      AND (w.version_id, w.cost_center_id) IN
                          (SELECT t.version_id, t.dim_cost_center FROM {T} {written}
                           WHERE fa.account_id IS NULL)
                      AND w.version_id IN
                          (SELECT version_id FROM {s}.planning_round WHERE status = 'open')
                    RETURNING w.version_id, w.cost_center_id
                )
                INSERT INTO {s}.workflow_event
                    (version_id, cost_center_id, actor, from_status, to_status)
                SELECT version_id, cost_center_id,
                       nullif(current_setting('app.actor', true), ''),
                       'not_started', 'in_progress'
                FROM started;
            END IF;
            RETURN NULL;
        END $$;
"""


def upgrade() -> None:
    s = migration_schema()
    lines = ", ".join(f"'{line}'" for line in LINES)
    for table, extra in (
        ("module_account", ""),
        (
            "account_total_line",
            f"line text NOT NULL CONSTRAINT ck_account_total_line_line CHECK (line IN ({lines})),",
        ),
    ):
        op.execute(
            f"CREATE TABLE {s}.{table} ("
            "version_id smallint NOT NULL, module text NOT NULL, account_id integer NOT NULL, "
            f"{extra} "
            f"CONSTRAINT pk_{table} PRIMARY KEY (version_id, module, account_id), "
            f"CONSTRAINT fk_{table}_account_id_member FOREIGN KEY (account_id) "
            f"REFERENCES {s}.member (member_id), "
            f"CONSTRAINT fk_{table}_version_id_module_round_module FOREIGN KEY (version_id, module) "
            f"REFERENCES {s}.round_module (version_id, module))"
        )
    op.execute(_lock_fact_cost_center(s, module=True))


def downgrade() -> None:
    s = migration_schema()
    op.execute(_lock_fact_cost_center(s, module=False))
    op.execute(f"DROP TABLE {s}.account_total_line")
    op.execute(f"DROP TABLE {s}.module_account")
