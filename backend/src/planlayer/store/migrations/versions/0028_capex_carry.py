# ruff: noqa: E501
"""Investments taken over into the next fiscal year (ADR 0044): ``capex_carry`` keeps the
decision on each investment or large project of the source round, for the new round: realized,
obsolete or kept (with the new round's investment).

Read by whoever reads the old investment; decided by those who plan its cost center. A trigger
refuses a decision on a project's line, a declined investment, one of another year than the
round's year before, and for a round not open (in setup, controllers only); it names who decided
and when. Logged in ``capex_log``.

Revision ID: 0028
Revises: 0027
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import migration_schema

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

USER = "(NULLIF(current_setting('app.user_id', true), ''))::integer"


def upgrade() -> None:
    s = migration_schema()
    op.execute(f"""
        CREATE TABLE {s}.capex_carry (
            version_id smallint NOT NULL
                CONSTRAINT fk_capex_carry_version_id_planning_round REFERENCES {s}.planning_round (version_id),
            item_id integer NOT NULL
                CONSTRAINT fk_capex_carry_item_id_capex_item REFERENCES {s}.capex_item (item_id) ON DELETE CASCADE,
            decision text NOT NULL,
            new_item_id integer
                CONSTRAINT fk_capex_carry_new_item_id_capex_item REFERENCES {s}.capex_item (item_id) ON DELETE SET NULL,
            decided_by text,
            decided_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT pk_capex_carry PRIMARY KEY (version_id, item_id),
            CONSTRAINT ck_capex_carry_decision CHECK (decision IN ('realized', 'obsolete', 'kept')),
            CONSTRAINT ck_capex_carry_new_item CHECK (decision = 'kept' OR new_item_id IS NULL)
        )""")
    op.execute(f"CREATE INDEX ix_capex_carry_item_id ON {s}.capex_carry (item_id)")
    op.execute(f"CREATE INDEX ix_capex_carry_new_item_id ON {s}.capex_carry (new_item_id)")
    op.execute(f"""
        CREATE FUNCTION {s}.capex_carry_rules() RETURNS trigger
            LANGUAGE plpgsql
            AS $$
            DECLARE
                target record;
                old_item record;
            BEGIN
                SELECT version_id, fiscal_year, status INTO target
                FROM {s}.planning_round WHERE version_id = NEW.version_id FOR SHARE;
                IF NOT (target.status = 'open' OR {s}.prepares(target.status)) THEN
                    RAISE EXCEPTION 'plan values are locked: the planning round is %', target.status
                        USING ERRCODE = 'PL001';
                END IF;
                SELECT i.project_id, i.status, r.fiscal_year INTO old_item
                FROM {s}.capex_item i JOIN {s}.planning_round r USING (version_id)
                WHERE i.item_id = NEW.item_id;
                IF old_item.project_id IS NOT NULL THEN
                    RAISE EXCEPTION 'a large project''s line is taken over with its project'
                        USING ERRCODE = 'PL003';
                END IF;
                IF old_item.status = 'declined' THEN
                    RAISE EXCEPTION 'a declined investment is not taken over' USING ERRCODE = 'PL003';
                END IF;
                IF old_item.fiscal_year <> target.fiscal_year - 1 THEN
                    RAISE EXCEPTION 'investments are taken over from the year before'
                        USING ERRCODE = 'PL003';
                END IF;
                IF NEW.new_item_id IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM {s}.capex_item
                    WHERE item_id = NEW.new_item_id AND version_id = NEW.version_id
                ) THEN
                    RAISE EXCEPTION 'a kept investment is one of the round''s' USING ERRCODE = 'PL003';
                END IF;
                IF TG_OP = 'INSERT' THEN
                    NEW.decided_by := nullif(current_setting('app.actor', true), '');
                    NEW.decided_at := now();
                END IF;
                RETURN NEW;
            END $$""")
    op.execute(
        f"CREATE TRIGGER rules BEFORE INSERT OR UPDATE ON {s}.capex_carry "
        f"FOR EACH ROW EXECUTE FUNCTION {s}.capex_carry_rules()"
    )
    op.execute(f"""
        CREATE FUNCTION {s}.log_capex_carry() RETURNS trigger
            LANGUAGE plpgsql
            AS $$
            DECLARE
                r record;
            BEGIN
                IF TG_OP = 'DELETE' THEN r := OLD; ELSE r := NEW; END IF;
                INSERT INTO {s}.capex_log (actor, batch_id, op, target, version_id, item_id, old, new)
                VALUES (nullif(current_setting('app.actor', true), ''),
                        nullif(current_setting('app.batch_id', true), ''), TG_OP, 'carry',
                        r.version_id, r.item_id,
                        CASE WHEN TG_OP <> 'INSERT' THEN to_jsonb(OLD) END,
                        CASE WHEN TG_OP <> 'DELETE' THEN to_jsonb(NEW) END);
                RETURN NULL;
            END $$""")
    op.execute(
        f"CREATE TRIGGER log AFTER INSERT OR UPDATE OR DELETE ON {s}.capex_carry "
        f"FOR EACH ROW EXECUTE FUNCTION {s}.log_capex_carry()"
    )
    writes = (
        f"(item_id IN (SELECT i.item_id FROM {s}.capex_item i WHERE i.cost_center_id = ANY "
        f"(ARRAY(SELECT cost_center_id FROM {s}.cost_center_access WHERE user_id = {USER} AND can_write))))"
    )
    op.execute(f"ALTER TABLE {s}.capex_carry ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {s}.capex_carry FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY read ON {s}.capex_carry FOR SELECT USING "
        f"(item_id IN (SELECT item_id FROM {s}.capex_item))"
    )
    op.execute(f"CREATE POLICY write ON {s}.capex_carry FOR ALL USING {writes} WITH CHECK {writes}")


def downgrade() -> None:
    s = migration_schema()
    op.execute(f"DROP TABLE {s}.capex_carry")
    op.execute(f"DROP FUNCTION {s}.log_capex_carry()")
    op.execute(f"DROP FUNCTION {s}.capex_carry_rules()")
