"""Goals and strategic initiatives (ADR 0042): initiatives across fiscal years, goals per fiscal
year on an entity or a cost center, what each goal contributes to, and the investments that
serve a goal. Created by migration 0023."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    Numeric,
    SmallInteger,
    Table,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB

from planlayer.store.schema.core import metadata

# Installation-wide, spanning fiscal years; controllers write them, everyone reads them.
initiative = Table(
    "initiative",
    metadata,
    Column("initiative_id", Integer, Identity(), primary_key=True),
    Column("code", Text, nullable=False, unique=True),
    Column("name", Text, nullable=False),
    Column("description", Text),
    Column("owner_id", Integer, ForeignKey("app_user.user_id")),
    Column("first_year", Integer, nullable=False),
    Column("last_year", Integer),  # open-ended without
    Column("closed", Boolean, nullable=False, server_default="false"),
    Column("row_version", Integer, nullable=False, server_default="1"),
    Column("changed_by", Text),
    Column("changed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# A goal of one fiscal year, on an entity (an entity goal) or a cost center. Strategic goals
# contribute to initiatives and entity goals; operative goals to nothing. The unit and the fiscal
# year are kept for the goal's life.
goal = Table(
    "goal",
    metadata,
    Column("goal_id", Integer, Identity(), primary_key=True),
    Column("fiscal_year", Integer, nullable=False),
    Column("entity_id", Integer, ForeignKey("member.member_id")),
    Column("cost_center_id", Integer, ForeignKey("member.member_id")),
    Column("kind", Text, nullable=False),  # strategic / operative
    Column("title", Text, nullable=False),
    Column("description", Text),
    Column("owner_id", Integer, ForeignKey("app_user.user_id")),
    # on_track / at_risk / off_track, at the end achieved / missed / dropped; NULL: not set yet.
    Column("status", Text),
    Column("row_version", Integer, nullable=False, server_default="1"),
    Column("created_by", Text),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("changed_by", Text),
    Column("changed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# What a strategic goal contributes to, and how much (1 some, 2 much, 3 most): an initiative,
# or, for a cost center's goal, an entity goal of its entity in the same fiscal year.
goal_contribution = Table(
    "goal_contribution",
    metadata,
    Column("id", Integer, Identity(), primary_key=True),
    Column("goal_id", Integer, ForeignKey("goal.goal_id", ondelete="CASCADE"), nullable=False),
    Column("initiative_id", Integer, ForeignKey("initiative.initiative_id")),
    Column("parent_goal_id", Integer, ForeignKey("goal.goal_id", ondelete="CASCADE")),
    Column("weight", SmallInteger, nullable=False),
)

# An investment or large project serving a goal, linked whole; at most one goal each.
goal_investment = Table(
    "goal_investment",
    metadata,
    Column(
        "item_id",
        Integer,
        ForeignKey("capex_item.item_id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("goal_id", Integer, ForeignKey("goal.goal_id", ondelete="CASCADE"), nullable=False),
    Column("linked_by", Text),
    Column("linked_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# What measures a goal, by a due month (ADR 0042): measured, a value from its start towards a
# target; or estimated, its progress typed as a share (0 to 1) by its owner's judgement.
goal_key_result = Table(
    "goal_key_result",
    metadata,
    Column("id", Integer, Identity(), primary_key=True),
    Column("goal_id", Integer, ForeignKey("goal.goal_id", ondelete="CASCADE"), nullable=False),
    Column("position", SmallInteger, nullable=False),
    Column("name", Text, nullable=False),
    Column("unit", Text),
    Column("start_value", Numeric(18, 4), nullable=False, server_default="0"),
    Column("kind", Text, nullable=False, server_default="measured"),  # measured / estimated
    Column("target_value", Numeric(18, 4)),  # measured only
    Column("current_value", Numeric(18, 4)),  # blank until measured
    Column("due_month", Date),
    Column("estimate", Numeric(5, 4)),  # estimated only; blank until estimated
)

# A check-in: a goal's status, a comment, its progress and its key results' values at a moment,
# kept as written (key_results: [{"name", "unit", "value", "target", "progress"}]).
goal_check_in = Table(
    "goal_check_in",
    metadata,
    Column("id", Integer, Identity(), primary_key=True),
    Column("goal_id", Integer, ForeignKey("goal.goal_id", ondelete="CASCADE"), nullable=False),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("actor", Text),
    Column("status", Text),
    Column("comment", Text),
    Column("progress", Numeric(5, 4)),
    Column("key_results", JSONB, nullable=False, server_default="[]"),
)

# A decision on an open goal of the previous fiscal year (ADR 0044): kept, with its copy in the
# next year, or discarded.
goal_carry = Table(
    "goal_carry",
    metadata,
    Column("goal_id", Integer, ForeignKey("goal.goal_id", ondelete="CASCADE"), primary_key=True),
    Column("decision", Text, nullable=False),  # kept / discarded
    Column("new_goal_id", Integer, ForeignKey("goal.goal_id", ondelete="SET NULL")),
    Column("decided_by", Text),
    Column("decided_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# Changes to the tables above, written by their triggers, as old and new row.
goal_log = Table(
    "goal_log",
    metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("actor", Text),
    Column("batch_id", Text),
    Column("op", Text, nullable=False),
    Column("target", Text, nullable=False),
    Column("old", JSONB),
    Column("new", JSONB),
)

# View: an entity's approvers, those who approve every cost center of the entity; they write
# its goals with the controllers.
entity_approver = Table(
    "entity_approver", metadata, Column("user_id", Integer), Column("entity_id", Integer)
)
