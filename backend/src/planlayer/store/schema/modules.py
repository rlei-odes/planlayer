"""Capacity planning, line notes and item lists, cost forwarding, workforce planning."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Integer,
    Numeric,
    PrimaryKeyConstraint,
    SmallInteger,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB

from planlayer.store.schema.core import (
    AMOUNT_TYPE,
    MODULE_CAPACITY,
    MODULE_WORKFORCE,
    _module_fk,
    metadata,
)

# --- Capacity planning (ADR 0013) -----------------------------------------------------------------

RATE_TYPE = Numeric(18, 4)

# The source's rate per work center and activity type; replaced by each sync.
work_center_rate = Table(
    "work_center_rate",
    metadata,
    Column("work_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("activity_type_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("rate", RATE_TYPE, nullable=False),
    PrimaryKeyConstraint("work_center_id", "activity_type_id"),
)

# A work center x activity type line of a productive cost center in a round: its plan rate,
# whether it is active, and how a year total of hours spreads. Scoped and locked like hours.
capacity_line = Table(
    "capacity_line",
    metadata,
    Column("version_id", SmallInteger, nullable=False),
    Column("module", Text, nullable=False, server_default=MODULE_CAPACITY),
    Column("cost_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("work_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("activity_type_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("rate", RATE_TYPE, nullable=False),
    Column("variable_rate", RATE_TYPE),  # credited to the variable account; no UI yet
    Column("active", Boolean, nullable=False, server_default="true"),
    Column("basis", Text),  # NULL: like prior-year actual hours
    Column("profile_id", SmallInteger, ForeignKey("seasonality_profile.profile_id")),
    # Its hours come from the cost center's positions (ADR 0027); kept by every recompute.
    Column("staffed", Boolean, nullable=False, server_default="false"),
    Column("changed_by", Text),
    Column("changed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    PrimaryKeyConstraint("version_id", "work_center_id", "activity_type_id"),
    _module_fk(),
)


def _line_fk(prefix: str) -> ForeignKeyConstraint:
    """A capacity line of the round; removing the line clears the reference."""
    return ForeignKeyConstraint(
        ["version_id", f"{prefix}work_center_id", f"{prefix}activity_type_id"],
        [
            "capacity_line.version_id",
            "capacity_line.work_center_id",
            "capacity_line.activity_type_id",
        ],
        ondelete=f"SET NULL ({prefix}work_center_id, {prefix}activity_type_id)",
    )


# Where a productive cost center's hours come from in a round (ADR 0027): typed per line (work
# centers), from its positions (workforce), or both. No row: typed only. With positions, the
# line their hours go to and their productive share unless a position has its own.
capacity_unit = Table(
    "capacity_unit",
    metadata,
    Column("version_id", SmallInteger, nullable=False),
    Column("module", Text, nullable=False, server_default=MODULE_CAPACITY),
    Column("cost_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("typed_hours", Boolean, nullable=False, server_default="true"),
    Column("staff_hours", Boolean, nullable=False, server_default="false"),
    Column("default_work_center_id", Integer),
    Column("default_activity_type_id", Integer),
    Column("default_percent", Numeric(5, 2)),
    Column("changed_by", Text),
    Column("changed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    PrimaryKeyConstraint("version_id", "cost_center_id"),
    _module_fk(),
    _line_fk("default_"),
)

# A position's productive share and its own line, where they differ from the cost center's;
# a position without a contract % has its year's hours typed instead.
capacity_position = Table(
    "capacity_position",
    metadata,
    Column(
        "position_id",
        Integer,
        ForeignKey("workforce_position.position_id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("version_id", SmallInteger, nullable=False),
    Column("module", Text, nullable=False, server_default=MODULE_CAPACITY),
    Column("cost_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("productive_percent", Numeric(5, 2)),
    Column("hours", Numeric(10, 2)),  # a year's hours, for a position without a contract %
    Column("work_center_id", Integer),
    Column("activity_type_id", Integer),
    Column("changed_by", Text),
    Column("changed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    _module_fk(),
    _line_fk(""),
)

# Changes to capacity_unit and capacity_position, written by a trigger, as old and new row.
capacity_staff_log = Table(
    "capacity_staff_log",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("actor", Text),
    Column("batch_id", Text),
    Column("op", Text, nullable=False),
    Column("target", Text, nullable=False),  # the table changed
    Column("version_id", SmallInteger, nullable=False),
    Column("cost_center_id", Integer, nullable=False),
    Column("old", JSONB),
    Column("new", JSONB),
)

# Planned and actual hours (ADR 0001 shape): one column per dimension.
fact_capacity = Table(
    "fact_capacity",
    metadata,
    Column("version_id", SmallInteger, ForeignKey("version.version_id"), nullable=False),
    Column("layer_id", SmallInteger, nullable=False),
    Column("measure_id", SmallInteger, nullable=False),
    Column("period", Date, nullable=False),
    Column("dim_entity", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("dim_cost_center", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("dim_work_center", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("dim_activity_type", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("amount", AMOUNT_TYPE, nullable=False),
    Column("row_version", BigInteger, nullable=False, server_default="1"),
    PrimaryKeyConstraint(
        "version_id", "layer_id", "measure_id", "period", "dim_entity", "dim_cost_center",
        "dim_work_center", "dim_activity_type",
    ),
)  # fmt: skip

capacity_change_log = Table(
    "capacity_change_log",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("actor", Text),
    Column("batch_id", Text),
    Column("op", Text, nullable=False),
    Column("version_id", SmallInteger, nullable=False),
    Column("period", Date, nullable=False),
    Column("dim_cost_center", Integer, nullable=False),
    Column("dim_work_center", Integer, nullable=False),
    Column("dim_activity_type", Integer, nullable=False),
    Column("old_amount", AMOUNT_TYPE),
    Column("new_amount", AMOUNT_TYPE),
)

# Changes to capacity lines, written by a trigger (migration 0009): a line's state before and
# after, under the request's change batch, for audit and undo. No old state: the line was added.
capacity_line_log = Table(
    "capacity_line_log",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("actor", Text),
    Column("batch_id", Text),
    Column("op", Text, nullable=False),
    Column("version_id", SmallInteger, nullable=False),
    Column("cost_center_id", Integer, nullable=False),
    Column("work_center_id", Integer, nullable=False),
    Column("activity_type_id", Integer, nullable=False),
    *(
        Column(f"{when}_{name}", kind)
        for when in ("old", "new")
        for name, kind in (
            ("rate", RATE_TYPE),
            ("variable_rate", RATE_TYPE),
            ("active", Boolean),
            ("basis", Text),
            ("profile_id", SmallInteger),
        )
    ),
)

# Capacity planners: they write the capacity of a cost center, or of every one below a node.
capacity_grant = Table(
    "capacity_grant",
    metadata,
    Column("member_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("user_id", Integer, ForeignKey("app_user.user_id"), nullable=False),
    Column("granted_by", Text),
    Column("granted_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    PrimaryKeyConstraint("member_id", "user_id"),
)

# Views (migration 0008), declared for queries only.
capacity_access = Table(
    "capacity_access",
    metadata,
    Column("user_id", Integer),
    Column("cost_center_id", Integer),
    Column("can_write", Boolean),
)
credit_account = Table("credit_account", metadata, Column("account_id", Integer))


# --- Line notes and item lists (ADR 0017) --------------------------------------------------------


def _line() -> list[Column]:  # type: ignore[type-arg]
    """A line: a cost center with an account (module ``cost_center``), or with a work center and
    an activity type (module ``capacity``)."""
    return [
        Column("module", Text, nullable=False),
        Column("cost_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
        Column("account_id", Integer, ForeignKey("member.member_id")),
        Column("work_center_id", Integer, ForeignKey("member.member_id")),
        Column("activity_type_id", Integer, ForeignKey("member.member_id")),
    ]


# A thread of notes on a line of a sheet, or on an investment (module ``capex``, migration
# 0028): an investment's thread keeps no cost center, as the investment moves between them.
note_thread = Table(
    "note_thread",
    metadata,
    Column("thread_id", BigInteger, Identity(), primary_key=True),
    Column("module", Text, nullable=False),
    Column("cost_center_id", Integer, ForeignKey("member.member_id")),
    Column("account_id", Integer, ForeignKey("member.member_id")),
    Column("work_center_id", Integer, ForeignKey("member.member_id")),
    Column("activity_type_id", Integer, ForeignKey("member.member_id")),
    Column("capex_item_id", Integer, ForeignKey("capex_item.item_id", ondelete="CASCADE")),
    # The round it was last written in: it shows there, and while open in every later round.
    Column("round_id", SmallInteger, ForeignKey("planning_round.version_id"), nullable=False),
    Column("assignee_id", Integer, ForeignKey("app_user.user_id")),  # a task's assignee
    Column("resolved_at", DateTime(timezone=True)),
    Column("resolved_by", Integer, ForeignKey("app_user.user_id")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("created_by", Integer, ForeignKey("app_user.user_id"), nullable=False),
)

note = Table(
    "note",
    metadata,
    Column("note_id", BigInteger, Identity(), primary_key=True),
    Column("thread_id", BigInteger, ForeignKey("note_thread.thread_id"), nullable=False),
    Column("author_id", Integer, ForeignKey("app_user.user_id"), nullable=False),
    Column("body", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("edited_at", DateTime(timezone=True)),
)

note_mention = Table(
    "note_mention",
    metadata,
    Column("note_id", BigInteger, ForeignKey("note.note_id"), nullable=False),
    Column("user_id", Integer, ForeignKey("app_user.user_id"), nullable=False),
    PrimaryKeyConstraint("note_id", "user_id"),
)

# A line's notepad: rows of a text and an amount.
note_grid = Table(
    "note_grid",
    metadata,
    Column("grid_id", BigInteger, Identity(), primary_key=True),
    *_line(),
    Column("round_id", SmallInteger, ForeignKey("planning_round.version_id"), nullable=False),
    Column("rows", JSONB, nullable=False),
    Column("changed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("changed_by", Integer, ForeignKey("app_user.user_id"), nullable=False),
)

item_list = Table(
    "item_list",
    metadata,
    Column("list_id", BigInteger, Identity(), primary_key=True),
    Column("cost_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("account_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("owner_id", Integer, ForeignKey("app_user.user_id"), nullable=False),
    Column("visibility", Text, nullable=False, server_default="private"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("changed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("changed_by", Integer, ForeignKey("app_user.user_id"), nullable=False),
)

item = Table(
    "item",
    metadata,
    Column("item_id", BigInteger, Identity(), primary_key=True),
    Column("list_id", BigInteger, ForeignKey("item_list.list_id"), nullable=False),
    Column("position", Integer, nullable=False),
    # An item, or a category heading: a name only, grouping the items below it up to the next.
    Column("kind", Text, nullable=False, server_default="item"),
    Column("name", Text, nullable=False),
    Column("supplier", Text),
    Column("quantity", Numeric(18, 4), nullable=False, server_default="1"),
    Column("unit_price", Numeric(18, 2)),
    # quantity x unit price, rounded to the cent, computed by the database; NULL for a heading.
    Column("amount", Numeric(18, 2), Computed("round(quantity * unit_price, 2)", persisted=True)),
    Column("comment", Text),
    CheckConstraint("kind IN ('item', 'heading')", name="kind"),
    CheckConstraint(
        "(kind = 'item' AND unit_price IS NOT NULL) OR (kind = 'heading' AND unit_price IS NULL "
        "AND supplier IS NULL AND comment IS NULL AND quantity = 1)",
        name="heading",
    ),
)

annotation_log = Table(
    "annotation_log",
    metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("actor", Text),
    Column("batch_id", Text),
    Column("table_name", Text, nullable=False),
    Column("op", Text, nullable=False),
    Column("old", JSONB),
    Column("new", JSONB),
)


# --- Cost forwarding (ADR 0018) ------------------------------------------------------------------

# A forwarding of a round: what a source cost center passes on, by which method, onto which
# accounts. Written by controllers only, while the round is in setup or open (guard trigger).
forwarding = Table(
    "forwarding",
    metadata,
    Column("forwarding_id", Integer, primary_key=True),
    Column("version_id", SmallInteger, ForeignKey("planning_round.version_id"), nullable=False),
    Column("code", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("method", Text, nullable=False),  # full / fixed / rate
    Column("source_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("shares", Text),  # full and fixed: percent / portion
    Column("amount", AMOUNT_TYPE),  # fixed: the year's amount
    Column("rate", RATE_TYPE),  # rate: per unit and year
    Column("unit", Text),  # rate: what a quantity counts
    Column("charge_account_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("credit_account_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("changed_by", Text),
    Column("changed_at", DateTime(timezone=True), server_default=func.now()),
    UniqueConstraint("version_id", "code"),
)

# A receiver's share (percent or portion) or quantity of the forwarding's unit.
forwarding_receiver = Table(
    "forwarding_receiver",
    metadata,
    Column(
        "forwarding_id",
        Integer,
        ForeignKey("forwarding.forwarding_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("cost_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("quantity", RATE_TYPE, nullable=False),
    PrimaryKeyConstraint("forwarding_id", "cost_center_id"),
)

# View (migration 0014): the accounts each round's forwardings charge and credit.
forwarding_account = Table(
    "forwarding_account",
    metadata,
    Column("version_id", SmallInteger),
    Column("account_id", Integer),
    Column("side", Text),  # charge / credit
    Column("forwarding_id", Integer),
)


# --- Workforce planning (ADR 0020) ---------------------------------------------------------------

# FTE and headcount per line and month, as levels at month end: planned values, actuals synced
# from HR, and in a positions round the positions' roll-up.
fact_workforce = Table(
    "fact_workforce",
    metadata,
    Column("version_id", SmallInteger, ForeignKey("version.version_id"), nullable=False),
    Column("layer_id", SmallInteger, nullable=False),
    Column("measure_id", SmallInteger, nullable=False),
    Column("period", Date, nullable=False),
    Column("dim_entity", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("dim_cost_center", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("dim_staff_type", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("dim_staff_category", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("amount", AMOUNT_TYPE, nullable=False),
    Column("row_version", BigInteger, nullable=False, server_default="1"),
    PrimaryKeyConstraint(
        "version_id", "layer_id", "measure_id", "period", "dim_entity", "dim_cost_center",
        "dim_staff_type", "dim_staff_category",
    ),
)  # fmt: skip

workforce_change_log = Table(
    "workforce_change_log",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("actor", Text),
    Column("batch_id", Text),
    Column("op", Text, nullable=False),
    Column("version_id", SmallInteger, nullable=False),
    Column("measure_id", SmallInteger, nullable=False),
    Column("period", Date, nullable=False),
    Column("dim_cost_center", Integer, nullable=False),
    Column("dim_staff_type", Integer, nullable=False),
    Column("dim_staff_category", Integer, nullable=False),
    Column("old_amount", AMOUNT_TYPE),
    Column("new_amount", AMOUNT_TYPE),
)

# A staff type x category line a planner added to a cost center's workforce sheet.
workforce_line = Table(
    "workforce_line",
    metadata,
    Column("version_id", SmallInteger, nullable=False),
    Column("module", Text, nullable=False, server_default=MODULE_WORKFORCE),
    Column("cost_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("staff_type_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("staff_category_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("changed_by", Text),
    Column("changed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    PrimaryKeyConstraint("version_id", "cost_center_id", "staff_type_id", "staff_category_id"),
    _module_fk(),
)

# A position of a cost center in a round with mode ``positions``; logged by a trigger.
workforce_position = Table(
    "workforce_position",
    metadata,
    Column("position_id", Integer, Identity(), primary_key=True),
    Column("version_id", SmallInteger, nullable=False),
    Column("module", Text, nullable=False, server_default=MODULE_WORKFORCE),
    Column("cost_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    # HR's personnel number, or Planlayer's (N00001, ...) for a position added here.
    Column("code", Text, nullable=False),
    # hr: taken from HR's staff list, keeping its number, name, entry date and flags; manual.
    Column("origin", Text, nullable=False, server_default="manual"),
    Column("title", Text, nullable=False),
    Column("person_name", Text),
    Column("staff_type_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("staff_category_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("entry_date", Date),  # None: before the fiscal year
    Column("leave_date", Date),  # None: stays
    Column("contract_percent", Numeric(5, 2)),
    Column("is_plan", Boolean, nullable=False, server_default="false"),
    Column("is_replacement", Boolean, nullable=False, server_default="false"),
    Column("description", Text),
    Column("changed_by", Text),
    Column("changed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    # Transfers (ADR 0021): the cost center a position came from, and for one that ended on this
    # cost center during the year, the cost center it went to. A number is unique per round among
    # the positions that haven't ended in a transfer.
    Column("transferred_from_id", Integer, ForeignKey("member.member_id")),
    Column("transferred_to_id", Integer, ForeignKey("member.member_id")),
    _module_fk(),
)

# A position's transfer to another cost center (ADR 0021): proposed by the sending side, decided
# by the receiving side. ``starts`` is the first day on the receiving cost center (during_year).
workforce_transfer = Table(
    "workforce_transfer",
    metadata,
    Column("transfer_id", Integer, Identity(), primary_key=True),
    Column("version_id", SmallInteger, nullable=False),
    Column("module", Text, nullable=False, server_default=MODULE_WORKFORCE),
    Column(
        "position_id",
        Integer,
        ForeignKey("workforce_position.position_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("from_cost_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("to_cost_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("kind", Text, nullable=False),  # full / during_year
    Column("starts", Date),
    Column("status", Text, nullable=False, server_default="proposed"),
    Column("note", Text),
    Column("proposed_by", Integer, ForeignKey("app_user.user_id"), nullable=False),
    Column("proposed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("decided_by", Integer, ForeignKey("app_user.user_id")),
    Column("decided_at", DateTime(timezone=True)),
    Column("reason", Text),
    Column(
        "new_position_id",
        Integer,
        ForeignKey("workforce_position.position_id", ondelete="SET NULL"),
    ),
    _module_fk(),
)

workforce_position_log = Table(
    "workforce_position_log",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("actor", Text),
    Column("batch_id", Text),
    Column("op", Text, nullable=False),
    Column("version_id", SmallInteger, nullable=False),
    Column("cost_center_id", Integer, nullable=False),
    Column("position_id", Integer, nullable=False),
    Column("old", JSONB),
    Column("new", JSONB),
)

# HR's list of people (dataset ``staff``), replaced by each sync; holds names, so row-level
# security shows it only to those who read the cost center.
hr_staff = Table(
    "hr_staff",
    metadata,
    Column("code", Text, primary_key=True),
    Column("cost_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("title", Text, nullable=False),
    Column("person_name", Text),
    Column("staff_type_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("staff_category_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("entry_date", Date),
    Column("leave_date", Date),
    Column("contract_percent", Numeric(5, 2)),
)
