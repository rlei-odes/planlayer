# ruff: noqa: E501
"""Hardening for goals and carry-over (ADR 0042, ADR 0044):

- Active-user checks on goal read and owner-write row-level security policies, and explicit
  per-command policies instead of FOR ALL (avoiding overlapping read/write plans and blocking
  direct DELETE on carry decisions).
- Allow goal ownership handoff by a goal's owner (goal_rules already freezes unit and year).
- Lock referenced parent rows FOR SHARE in goal and carry triggers against READ COMMITTED races,
  block closed-round DELETE/UPDATE on capex_carry, allow ON DELETE SET NULL on capex_carry even
  after an old investment is declined, check matching unit on carried items/goals, and preserve
  immutable metadata on updates.
- Add a full index on goal_contribution(goal_id) and make capex_carry(new_item_id) unique.

Revision ID: 0029
Revises: 0028
"""

from collections.abc import Sequence

from alembic import op

from planlayer.store.migrate import migration_schema

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

USER = "(NULLIF(current_setting('app.user_id', true), ''))::integer"


def _writes(s: str, cost_center: str) -> str:
    return (
        f"({cost_center} = ANY (ARRAY(SELECT cost_center_id FROM {s}.cost_center_access "
        f"WHERE user_id = {USER} AND can_write)))"
    )


def _approves(s: str, entity: str) -> str:
    return f"({entity} = ANY (ARRAY(SELECT entity_id FROM {s}.entity_approver WHERE user_id = {USER})))"


def upgrade() -> None:
    s = migration_schema()
    active = f"(EXISTS (SELECT 1 FROM {s}.app_user u WHERE u.user_id = {USER} AND NOT u.disabled))"
    system = f"(EXISTS (SELECT 1 FROM {s}.app_user u WHERE u.user_id = {USER} AND u.is_system AND NOT u.disabled))"
    controller = f"(SELECT {s}.writes_as_controller())"

    # --- Indexes ----------------------------------------------------------------------------------
    op.execute(f"CREATE INDEX ix_goal_contribution_goal_id ON {s}.goal_contribution (goal_id)")
    op.execute(
        f"CREATE INDEX ix_workforce_transfer_position_id ON {s}.workforce_transfer (position_id)"
    )
    op.execute(f"DROP INDEX {s}.ix_capex_carry_new_item_id")
    op.execute(f"CREATE UNIQUE INDEX uq_capex_carry_new_item_id ON {s}.capex_carry (new_item_id)")

    # --- Trigger functions ------------------------------------------------------------------------
    op.execute(f"""
        CREATE OR REPLACE FUNCTION {s}.goal_rules() RETURNS trigger
            LANGUAGE plpgsql
            AS $$
            BEGIN
                IF TG_OP = 'UPDATE' THEN
                    IF (NEW.fiscal_year, NEW.entity_id, NEW.cost_center_id)
                       IS DISTINCT FROM (OLD.fiscal_year, OLD.entity_id, OLD.cost_center_id) THEN
                        RAISE EXCEPTION 'a goal keeps its fiscal year and its entity or cost center'
                            USING ERRCODE = 'PL004';
                    END IF;
                    NEW.created_by := OLD.created_by;
                    NEW.created_at := OLD.created_at;
                    IF NEW.kind = 'operative' AND OLD.kind = 'strategic' AND EXISTS (
                        SELECT 1 FROM {s}.goal_contribution WHERE goal_id = NEW.goal_id
                    ) THEN
                        RAISE EXCEPTION 'an operative goal contributes to nothing'
                            USING ERRCODE = 'PL004';
                    END IF;
                    IF to_jsonb(NEW) - 'changed_at' - 'changed_by' - 'row_version'
                       IS DISTINCT FROM to_jsonb(OLD) - 'changed_at' - 'changed_by' - 'row_version'
                       OR NEW.row_version IS DISTINCT FROM OLD.row_version THEN
                        NEW.row_version := OLD.row_version + 1;
                        NEW.changed_at := now();
                        NEW.changed_by := nullif(current_setting('app.actor', true), '');
                    ELSE
                        NEW.row_version := OLD.row_version;
                        NEW.changed_at := OLD.changed_at;
                        NEW.changed_by := OLD.changed_by;
                    END IF;
                    RETURN NEW;
                END IF;
                IF NEW.entity_id IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM {s}.member WHERE member_id = NEW.entity_id AND dim_id = 1 AND NOT is_group AND code <> '-'
                ) THEN
                    RAISE EXCEPTION 'an entity goal belongs to an entity' USING ERRCODE = 'PL004';
                END IF;
                IF NEW.cost_center_id IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM {s}.member WHERE member_id = NEW.cost_center_id AND dim_id = 2 AND NOT is_group
                ) THEN
                    RAISE EXCEPTION 'a goal belongs to a cost center' USING ERRCODE = 'PL004';
                END IF;
                NEW.created_by := nullif(current_setting('app.actor', true), '');
                NEW.changed_by := NEW.created_by;
                RETURN NEW;
            END $$""")

    op.execute(f"""
        CREATE OR REPLACE FUNCTION {s}.initiative_rules() RETURNS trigger
            LANGUAGE plpgsql
            AS $$
            BEGIN
                IF TG_OP = 'UPDATE' AND to_jsonb(NEW) - 'changed_at' - 'changed_by' - 'row_version'
                   IS NOT DISTINCT FROM to_jsonb(OLD) - 'changed_at' - 'changed_by' - 'row_version' THEN
                    NEW.row_version := OLD.row_version;
                    NEW.changed_at := OLD.changed_at;
                    NEW.changed_by := OLD.changed_by;
                    RETURN NEW;
                END IF;
                IF TG_OP = 'UPDATE' THEN
                    NEW.row_version := OLD.row_version + 1;
                    IF EXISTS (
                        SELECT 1 FROM {s}.goal_contribution c JOIN {s}.goal g USING (goal_id)
                        WHERE c.initiative_id = NEW.initiative_id
                          AND (g.fiscal_year < NEW.first_year OR g.fiscal_year > coalesce(NEW.last_year, g.fiscal_year))
                    ) THEN
                        RAISE EXCEPTION 'goals of years outside % to % contribute to the initiative',
                            NEW.first_year, coalesce(NEW.last_year::text, 'open')
                            USING ERRCODE = 'PL004';
                    END IF;
                END IF;
                NEW.changed_at := now();
                NEW.changed_by := nullif(current_setting('app.actor', true), '');
                RETURN NEW;
            END $$""")

    op.execute(f"""
        CREATE OR REPLACE FUNCTION {s}.goal_contribution_rules() RETURNS trigger
            LANGUAGE plpgsql
            AS $$
            DECLARE
                g record;
                i record;
                p record;
            BEGIN
                SELECT goal_id, fiscal_year, kind, cost_center_id INTO g
                FROM {s}.goal WHERE goal_id = NEW.goal_id FOR SHARE;
                IF g.kind <> 'strategic' THEN
                    RAISE EXCEPTION 'an operative goal contributes to nothing' USING ERRCODE = 'PL004';
                END IF;
                IF NEW.initiative_id IS NOT NULL THEN
                    SELECT code, first_year, last_year, closed INTO i
                    FROM {s}.initiative WHERE initiative_id = NEW.initiative_id FOR SHARE;
                    IF i.closed AND (
                        TG_OP = 'INSERT'
                        OR NEW.initiative_id IS DISTINCT FROM OLD.initiative_id
                        OR NEW.goal_id IS DISTINCT FROM OLD.goal_id
                    ) THEN
                        RAISE EXCEPTION 'the initiative % is closed', i.code USING ERRCODE = 'PL004';
                    END IF;
                    IF g.fiscal_year < i.first_year OR g.fiscal_year > coalesce(i.last_year, g.fiscal_year) THEN
                        RAISE EXCEPTION 'the initiative % doesn''t run in %', i.code, g.fiscal_year
                            USING ERRCODE = 'PL004';
                    END IF;
                ELSE
                    SELECT fiscal_year, entity_id INTO p
                    FROM {s}.goal WHERE goal_id = NEW.parent_goal_id FOR SHARE;
                    IF p.entity_id IS NULL OR g.cost_center_id IS NULL THEN
                        RAISE EXCEPTION 'a cost center''s goal contributes to an entity goal, nothing else'
                            USING ERRCODE = 'PL004';
                    END IF;
                    IF p.fiscal_year <> g.fiscal_year OR NOT EXISTS (
                        SELECT 1 FROM {s}.member c JOIN {s}.member e ON e.code = c.entity_code AND e.dim_id = 1
                        WHERE c.member_id = g.cost_center_id AND e.member_id = p.entity_id
                    ) THEN
                        RAISE EXCEPTION 'a goal contributes to entity goals of its own entity and year'
                            USING ERRCODE = 'PL004';
                    END IF;
                END IF;
                RETURN NEW;
            END $$""")

    op.execute(f"""
        CREATE OR REPLACE FUNCTION {s}.goal_investment_rules() RETURNS trigger
            LANGUAGE plpgsql
            AS $$
            DECLARE
                it record;
                g record;
            BEGIN
                SELECT i.project_id, i.cost_center_id, r.fiscal_year INTO it
                FROM {s}.capex_item i JOIN {s}.planning_round r USING (version_id)
                WHERE i.item_id = NEW.item_id FOR SHARE OF i;
                SELECT fiscal_year, entity_id, cost_center_id INTO g
                FROM {s}.goal WHERE goal_id = NEW.goal_id FOR SHARE;
                IF it.project_id IS NOT NULL THEN
                    RAISE EXCEPTION 'a large project''s line serves its project''s goal' USING ERRCODE = 'PL004';
                END IF;
                IF it.fiscal_year <> g.fiscal_year THEN
                    RAISE EXCEPTION 'an investment serves a goal of its round''s fiscal year' USING ERRCODE = 'PL004';
                END IF;
                IF g.cost_center_id IS NOT NULL AND g.cost_center_id <> it.cost_center_id
                   OR g.entity_id IS NOT NULL AND NOT EXISTS (
                       SELECT 1 FROM {s}.member c JOIN {s}.member e ON e.code = c.entity_code AND e.dim_id = 1
                       WHERE c.member_id = it.cost_center_id AND e.member_id = g.entity_id
                   ) THEN
                    RAISE EXCEPTION 'an investment serves a goal of its cost center or its entity'
                        USING ERRCODE = 'PL004';
                END IF;
                NEW.linked_by := nullif(current_setting('app.actor', true), '');
                NEW.linked_at := now();
                RETURN NEW;
            END $$""")

    op.execute(f"""
        CREATE OR REPLACE FUNCTION {s}.goal_carry_rules() RETURNS trigger
            LANGUAGE plpgsql
            AS $$
            DECLARE
                old_goal record;
            BEGIN
                IF TG_OP = 'UPDATE' THEN
                    IF (NEW.goal_id, NEW.decision) IS DISTINCT FROM (OLD.goal_id, OLD.decision) THEN
                        RAISE EXCEPTION 'a goal take-over decision cannot be changed'
                            USING ERRCODE = 'PL004';
                    END IF;
                    IF OLD.new_goal_id IS NOT NULL AND NEW.new_goal_id IS NOT NULL
                       AND NEW.new_goal_id IS DISTINCT FROM OLD.new_goal_id THEN
                        RAISE EXCEPTION 'a kept goal cannot be pointed at another goal'
                            USING ERRCODE = 'PL004';
                    END IF;
                    NEW.decided_by := OLD.decided_by;
                    NEW.decided_at := OLD.decided_at;
                END IF;
                SELECT fiscal_year, status, entity_id, cost_center_id INTO old_goal
                FROM {s}.goal WHERE goal_id = NEW.goal_id FOR SHARE;
                IF TG_OP = 'INSERT' AND old_goal.status IN ('achieved', 'missed', 'dropped') THEN
                    RAISE EXCEPTION 'the goal is %; nothing to take over', old_goal.status
                        USING ERRCODE = 'PL004';
                END IF;
                IF NEW.new_goal_id IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM {s}.goal
                    WHERE goal_id = NEW.new_goal_id
                      AND fiscal_year = old_goal.fiscal_year + 1
                      AND entity_id IS NOT DISTINCT FROM old_goal.entity_id
                      AND cost_center_id IS NOT DISTINCT FROM old_goal.cost_center_id
                ) THEN
                    RAISE EXCEPTION 'a goal is taken over into the next fiscal year of the same unit'
                        USING ERRCODE = 'PL004';
                END IF;
                IF TG_OP = 'INSERT' THEN
                    NEW.decided_by := nullif(current_setting('app.actor', true), '');
                    NEW.decided_at := now();
                END IF;
                RETURN NEW;
            END $$""")

    op.execute(f"""
        CREATE OR REPLACE FUNCTION {s}.capex_carry_rules() RETURNS trigger
            LANGUAGE plpgsql
            AS $$
            DECLARE
                target record;
                old_item record;
            BEGIN
                IF TG_OP = 'DELETE' THEN
                    SELECT version_id, status INTO target
                    FROM {s}.planning_round WHERE version_id = OLD.version_id FOR SHARE;
                    IF NOT (target.status = 'open' OR {s}.prepares(target.status)) THEN
                        RAISE EXCEPTION 'plan values are locked: the planning round is %', target.status
                            USING ERRCODE = 'PL001';
                    END IF;
                    RETURN OLD;
                END IF;
                SELECT version_id, fiscal_year, status INTO target
                FROM {s}.planning_round WHERE version_id = NEW.version_id FOR SHARE;
                IF NOT (target.status = 'open' OR {s}.prepares(target.status)) THEN
                    RAISE EXCEPTION 'plan values are locked: the planning round is %', target.status
                        USING ERRCODE = 'PL001';
                END IF;
                IF TG_OP = 'UPDATE' THEN
                    IF (NEW.version_id, NEW.item_id, NEW.decision)
                       IS DISTINCT FROM (OLD.version_id, OLD.item_id, OLD.decision) THEN
                        RAISE EXCEPTION 'an investment take-over decision cannot be changed'
                            USING ERRCODE = 'PL003';
                    END IF;
                    IF OLD.new_item_id IS NOT NULL AND NEW.new_item_id IS NOT NULL
                       AND NEW.new_item_id IS DISTINCT FROM OLD.new_item_id THEN
                        RAISE EXCEPTION 'a kept investment cannot be pointed at another item'
                            USING ERRCODE = 'PL003';
                    END IF;
                    NEW.decided_by := OLD.decided_by;
                    NEW.decided_at := OLD.decided_at;
                    IF NEW.new_item_id IS NULL THEN
                        RETURN NEW;
                    END IF;
                END IF;
                SELECT i.project_id, i.status, i.cost_center_id, r.fiscal_year INTO old_item
                FROM {s}.capex_item i JOIN {s}.planning_round r USING (version_id)
                WHERE i.item_id = NEW.item_id FOR SHARE OF i;
                IF TG_OP = 'INSERT' THEN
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
                    NEW.decided_by := nullif(current_setting('app.actor', true), '');
                    NEW.decided_at := now();
                END IF;
                IF NEW.new_item_id IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM {s}.capex_item
                    WHERE item_id = NEW.new_item_id
                      AND version_id = NEW.version_id
                      AND cost_center_id = old_item.cost_center_id
                      AND project_id IS NULL
                ) THEN
                    RAISE EXCEPTION 'a kept investment is one of the round''s on the same cost center'
                        USING ERRCODE = 'PL003';
                END IF;
                RETURN NEW;
            END $$""")
    op.execute(f"DROP TRIGGER rules ON {s}.capex_carry")
    op.execute(
        f"CREATE TRIGGER rules BEFORE INSERT OR UPDATE OR DELETE ON {s}.capex_carry "
        f"FOR EACH ROW EXECUTE FUNCTION {s}.capex_carry_rules()"
    )

    # --- Row-level security -----------------------------------------------------------------------
    plans = f"({controller} OR {_writes(s, 'cost_center_id')} OR {_approves(s, 'entity_id')})"
    changes = f"({plans} OR (owner_id = {USER} AND {active}))"
    goal_written = (
        f"(goal_id IN (SELECT g.goal_id FROM {s}.goal g WHERE {controller} "
        f"OR {_writes(s, 'g.cost_center_id')} OR {_approves(s, 'g.entity_id')} "
        f"OR (g.owner_id = {USER} AND {active})))"
    )

    for table in (
        "initiative",
        "goal",
        "goal_contribution",
        "goal_key_result",
        "goal_check_in",
        "goal_carry",
    ):
        op.execute(f"DROP POLICY read ON {s}.{table}")
        op.execute(f"CREATE POLICY read ON {s}.{table} FOR SELECT USING {active}")

    op.execute(f"DROP POLICY write ON {s}.initiative")
    op.execute(f"CREATE POLICY add ON {s}.initiative FOR INSERT WITH CHECK ({controller})")
    op.execute(
        f"CREATE POLICY change ON {s}.initiative FOR UPDATE USING ({controller}) WITH CHECK ({controller})"
    )
    op.execute(f"CREATE POLICY remove ON {s}.initiative FOR DELETE USING ({controller})")

    # Ownership handoff allowed: goal_rules() already freezes fiscal_year, entity_id, cost_center_id.
    op.execute(f"DROP POLICY change ON {s}.goal")
    op.execute(f"CREATE POLICY change ON {s}.goal FOR UPDATE USING {changes} WITH CHECK (true)")

    for table in ("goal_contribution", "goal_key_result"):
        op.execute(f"DROP POLICY write ON {s}.{table}")
        op.execute(f"CREATE POLICY add ON {s}.{table} FOR INSERT WITH CHECK {goal_written}")
        op.execute(
            f"CREATE POLICY change ON {s}.{table} FOR UPDATE USING {goal_written} WITH CHECK {goal_written}"
        )
        op.execute(f"CREATE POLICY remove ON {s}.{table} FOR DELETE USING {goal_written}")

    op.execute(f"DROP POLICY add ON {s}.goal_check_in")
    op.execute(f"CREATE POLICY add ON {s}.goal_check_in FOR INSERT WITH CHECK {goal_written}")

    op.execute(f"DROP POLICY write ON {s}.goal_carry")
    op.execute(f"CREATE POLICY add ON {s}.goal_carry FOR INSERT WITH CHECK {goal_written}")
    op.execute(
        f"CREATE POLICY change ON {s}.goal_carry FOR UPDATE USING {system} WITH CHECK {system}"
    )

    capex_writes = f"(item_id IN (SELECT i.item_id FROM {s}.capex_item i WHERE {_writes(s, 'i.cost_center_id')}))"
    op.execute(f"DROP POLICY write ON {s}.capex_carry")
    op.execute(f"CREATE POLICY add ON {s}.capex_carry FOR INSERT WITH CHECK {capex_writes}")


def downgrade() -> None:
    s = migration_schema()
    anyone = f"({USER} IS NOT NULL)"
    controller = f"(SELECT {s}.writes_as_controller())"
    plans = f"({controller} OR {_writes(s, 'cost_center_id')} OR {_approves(s, 'entity_id')})"
    changes = f"({plans} OR owner_id = {USER})"
    goal_written = (
        f"(goal_id IN (SELECT g.goal_id FROM {s}.goal g WHERE {controller} "
        f"OR {_writes(s, 'g.cost_center_id')} OR {_approves(s, 'g.entity_id')} "
        f"OR g.owner_id = {USER}))"
    )
    capex_writes = f"(item_id IN (SELECT i.item_id FROM {s}.capex_item i WHERE {_writes(s, 'i.cost_center_id')}))"

    op.execute(f"DROP POLICY add ON {s}.capex_carry")
    op.execute(
        f"CREATE POLICY write ON {s}.capex_carry FOR ALL USING {capex_writes} WITH CHECK {capex_writes}"
    )
    op.execute(f"DROP POLICY add ON {s}.goal_carry")
    op.execute(f"DROP POLICY change ON {s}.goal_carry")
    op.execute(
        f"CREATE POLICY write ON {s}.goal_carry FOR ALL USING {goal_written} WITH CHECK {goal_written}"
    )
    op.execute(f"DROP POLICY add ON {s}.goal_check_in")
    op.execute(f"CREATE POLICY add ON {s}.goal_check_in FOR INSERT WITH CHECK {goal_written}")
    for table in ("goal_contribution", "goal_key_result"):
        for pol in ("add", "change", "remove"):
            op.execute(f"DROP POLICY {pol} ON {s}.{table}")
        op.execute(
            f"CREATE POLICY write ON {s}.{table} FOR ALL USING {goal_written} WITH CHECK {goal_written}"
        )
    op.execute(f"DROP POLICY change ON {s}.goal")
    op.execute(f"CREATE POLICY change ON {s}.goal FOR UPDATE USING {changes} WITH CHECK {changes}")
    for pol in ("add", "change", "remove"):
        op.execute(f"DROP POLICY {pol} ON {s}.initiative")
    op.execute(
        f"CREATE POLICY write ON {s}.initiative FOR ALL USING ({controller}) WITH CHECK ({controller})"
    )
    for table in (
        "initiative",
        "goal",
        "goal_contribution",
        "goal_key_result",
        "goal_check_in",
        "goal_carry",
    ):
        op.execute(f"DROP POLICY read ON {s}.{table}")
        op.execute(f"CREATE POLICY read ON {s}.{table} FOR SELECT USING {anyone}")

    op.execute(f"DROP TRIGGER rules ON {s}.capex_carry")
    op.execute(
        f"CREATE TRIGGER rules BEFORE INSERT OR UPDATE ON {s}.capex_carry "
        f"FOR EACH ROW EXECUTE FUNCTION {s}.capex_carry_rules()"
    )
    op.execute(f"DROP INDEX {s}.uq_capex_carry_new_item_id")
    op.execute(f"CREATE INDEX ix_capex_carry_new_item_id ON {s}.capex_carry (new_item_id)")
    op.execute(f"DROP INDEX {s}.ix_workforce_transfer_position_id")
    op.execute(f"DROP INDEX {s}.ix_goal_contribution_goal_id")
