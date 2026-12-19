# ruff: noqa: E501
"""Goals taken over into the next fiscal year (ADR 0044): ``goal_carry`` keeps the decision on
each open goal of the previous year, kept (with the new year's copy) or discarded.

Read by everyone logged in; decided by whoever may change the old goal (controllers, those who
plan its cost center or approve its entity, its owner). A trigger refuses a decision on a goal
that is done (achieved, missed, dropped) and a copy that isn't of the next fiscal year; it names
who decided and when. Logged in ``goal_log``.

Revision ID: 0027
Revises: 0026
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import migration_schema

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

USER = "(NULLIF(current_setting('app.user_id', true), ''))::integer"


def upgrade() -> None:
    s = migration_schema()
    op.execute(f"""
        CREATE TABLE {s}.goal_carry (
            goal_id integer NOT NULL
                CONSTRAINT fk_goal_carry_goal_id_goal REFERENCES {s}.goal (goal_id) ON DELETE CASCADE,
            decision text NOT NULL,
            new_goal_id integer
                CONSTRAINT fk_goal_carry_new_goal_id_goal REFERENCES {s}.goal (goal_id) ON DELETE SET NULL,
            decided_by text,
            decided_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT pk_goal_carry PRIMARY KEY (goal_id),
            CONSTRAINT ck_goal_carry_decision CHECK (decision IN ('kept', 'discarded')),
            CONSTRAINT ck_goal_carry_discarded CHECK (decision = 'kept' OR new_goal_id IS NULL)
        )""")
    op.execute(f"CREATE UNIQUE INDEX uq_goal_carry_new_goal_id ON {s}.goal_carry (new_goal_id)")
    op.execute(f"""
        CREATE FUNCTION {s}.goal_carry_rules() RETURNS trigger
            LANGUAGE plpgsql
            AS $$
            DECLARE
                old_goal record;
            BEGIN
                SELECT fiscal_year, status INTO old_goal FROM {s}.goal WHERE goal_id = NEW.goal_id;
                IF TG_OP = 'INSERT' AND old_goal.status IN ('achieved', 'missed', 'dropped') THEN
                    RAISE EXCEPTION 'the goal is %; nothing to take over', old_goal.status
                        USING ERRCODE = 'PL004';
                END IF;
                IF NEW.new_goal_id IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM {s}.goal WHERE goal_id = NEW.new_goal_id
                      AND fiscal_year = old_goal.fiscal_year + 1
                ) THEN
                    RAISE EXCEPTION 'a goal is taken over into the next fiscal year'
                        USING ERRCODE = 'PL004';
                END IF;
                IF TG_OP = 'INSERT' THEN
                    NEW.decided_by := nullif(current_setting('app.actor', true), '');
                    NEW.decided_at := now();
                END IF;
                RETURN NEW;
            END $$""")
    op.execute(
        f"CREATE TRIGGER rules BEFORE INSERT OR UPDATE ON {s}.goal_carry "
        f"FOR EACH ROW EXECUTE FUNCTION {s}.goal_carry_rules()"
    )
    op.execute(
        f"CREATE TRIGGER log AFTER INSERT OR UPDATE OR DELETE ON {s}.goal_carry "
        f"FOR EACH ROW EXECUTE FUNCTION {s}.log_goal()"
    )
    controller = f"(SELECT {s}.writes_as_controller())"
    writes = (
        f"(g.cost_center_id = ANY (ARRAY(SELECT cost_center_id FROM {s}.cost_center_access "
        f"WHERE user_id = {USER} AND can_write)))"
    )
    approves = f"(g.entity_id = ANY (ARRAY(SELECT entity_id FROM {s}.entity_approver WHERE user_id = {USER})))"
    decides = (
        f"(goal_id IN (SELECT g.goal_id FROM {s}.goal g WHERE {controller} OR {writes} "
        f"OR {approves} OR g.owner_id = {USER}))"
    )
    op.execute(f"ALTER TABLE {s}.goal_carry ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {s}.goal_carry FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY read ON {s}.goal_carry FOR SELECT USING ({USER} IS NOT NULL)")
    op.execute(
        f"CREATE POLICY write ON {s}.goal_carry FOR ALL USING {decides} WITH CHECK {decides}"
    )


def downgrade() -> None:
    s = migration_schema()
    op.execute(f"DROP TABLE {s}.goal_carry")
    op.execute(f"DROP FUNCTION {s}.goal_carry_rules()")
