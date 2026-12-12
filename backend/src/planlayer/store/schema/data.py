"""Cost center plan values and their change log, master data overrides, and the runs of
syncs, publishes, scheduled jobs and checks."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    Numeric,
    PrimaryKeyConstraint,
    SmallInteger,
    Table,
    Text,
    Time,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

from planlayer.store.schema.core import (
    AMOUNT_TYPE,
    metadata,
)

# Fact table of the cost center planning area (ADR 0001): one column per dimension.
fact_cost_center = Table(
    "fact_cost_center",
    metadata,
    Column("version_id", SmallInteger, ForeignKey("version.version_id"), nullable=False),
    Column("layer_id", SmallInteger, nullable=False),
    Column("measure_id", SmallInteger, nullable=False),
    Column("period", Date, nullable=False),
    Column("dim_entity", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("dim_cost_center", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("dim_account", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("amount", AMOUNT_TYPE, nullable=False),
    # Per-cell optimistic concurrency (D-19).
    Column("row_version", BigInteger, nullable=False, server_default="1"),
    PrimaryKeyConstraint(
        "version_id", "layer_id", "measure_id", "period", "dim_entity", "dim_cost_center",
        "dim_account",
    ),
)  # fmt: skip

# One row per changed plan cell, written by statement-level triggers (ADR 0005).
change_log = Table(
    "change_log",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("actor", Text),
    Column("batch_id", Text),
    Column("op", Text, nullable=False),
    Column("version_id", SmallInteger, nullable=False),
    Column("period", Date, nullable=False),
    Column("dim_cost_center", Integer, nullable=False),
    Column("dim_account", Integer, nullable=False),
    Column("old_amount", AMOUNT_TYPE),
    Column("new_amount", AMOUNT_TYPE),
)

# Fact table of sales planning (ADR 0043): sales and order intake (``figure``), amounts and
# quantities, per entity and up to four line dimensions. A dimension the round doesn't plan is
# blank, so the grain is a unique index with NULLS NOT DISTINCT and the key a surrogate.
SALES_GRAIN = (
    "version_id", "layer_id", "measure_id", "figure", "period", "dim_entity",
    "dim_business_line", "dim_customer", "dim_product", "dim_country",
)  # fmt: skip
fact_sales = Table(
    "fact_sales",
    metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("version_id", SmallInteger, ForeignKey("version.version_id"), nullable=False),
    Column("layer_id", SmallInteger, nullable=False),
    Column("measure_id", SmallInteger, nullable=False),
    Column("figure", Text, nullable=False),
    Column("period", Date, nullable=False),
    Column("dim_entity", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("dim_business_line", Integer, ForeignKey("member.member_id")),
    Column("dim_customer", Integer, ForeignKey("member.member_id")),
    Column("dim_product", Integer, ForeignKey("member.member_id")),
    Column("dim_country", Integer, ForeignKey("member.member_id")),
    Column("amount", AMOUNT_TYPE, nullable=False),
    Column("row_version", BigInteger, nullable=False, server_default="1"),
    CheckConstraint("figure IN ('sales', 'order_intake')", name="figure"),
    Index("uq_fact_sales_grain", *SALES_GRAIN, unique=True, postgresql_nulls_not_distinct=True),
)

# A round's sales settings (ADR 0043): the dimensions the sheet's lines are made of, outer and
# optionally inner, and the figures planned. A row while the round plans sales.
SALES_DIMENSIONS = ("business_line", "customer", "product", "country")
sales_setting = Table(
    "sales_setting",
    metadata,
    Column("version_id", SmallInteger, primary_key=True),
    Column("module", Text, nullable=False, server_default="sales"),
    Column("outer_dimension", Text, nullable=False),
    Column("inner_dimension", Text),
    Column("figures", ARRAY(Text), nullable=False),
    # Customers planned one by one (migration 0019): ``share`` of last year's sales (percent),
    # the ``top`` N, or ``all``; the rest is summed on *Other customers*.
    Column("detail_rule", Text, nullable=False, server_default="share"),
    Column("detail_value", Numeric(6, 2)),
    # What a typed total spreads by (migration 0020): ``even``, prior-year ``actuals`` (even
    # where a line has none), or a seasonality ``profile``.
    Column("spread", Text, nullable=False, server_default="even"),
    Column("profile_id", SmallInteger, ForeignKey("seasonality_profile.profile_id"), index=True),
    Column("changed_by", Text),
    Column("changed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    ForeignKeyConstraint(
        ["version_id", "module"], ["round_module.version_id", "round_module.module"]
    ),
)

# Lines a planner added to an entity's sales sheet (migration 0019), among them customers lifted
# out of *Other customers* and prospects.
sales_line = Table(
    "sales_line",
    metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("version_id", SmallInteger, ForeignKey("version.version_id"), nullable=False),
    Column("dim_entity", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("outer_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("inner_id", Integer, ForeignKey("member.member_id")),
    Column("added_by", Text),
    Column("added_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Index(
        "uq_sales_line", "version_id", "dim_entity", "outer_id", "inner_id",
        unique=True, postgresql_nulls_not_distinct=True,
    ),
)  # fmt: skip

sales_change_log = Table(
    "sales_change_log",
    metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("actor", Text),
    Column("batch_id", Text),
    Column("op", Text, nullable=False),
    Column("version_id", SmallInteger, nullable=False),
    Column("measure_id", SmallInteger, nullable=False),
    Column("figure", Text, nullable=False),
    Column("period", Date, nullable=False),
    Column("dim_entity", Integer, nullable=False),
    Column("dim_business_line", Integer),
    Column("dim_customer", Integer),
    Column("dim_product", Integer),
    Column("dim_country", Integer),
    Column("old_amount", AMOUNT_TYPE),
    Column("new_amount", AMOUNT_TYPE),
)

sync_run = Table(
    "sync_run",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("started_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("finished_at", DateTime(timezone=True)),
    Column("actor", Text),
    Column("entity_filter", Text),
    Column("members", Integer),
    Column("actual_rows", Integer),
    Column("summary", JSONB),
)

# --- Scheduled jobs (ADR 0039) --------------------------------------------------------------------

job_schedule = Table(
    "job_schedule",
    metadata,
    Column("job", Text, primary_key=True),  # sync, backup, check
    Column("enabled", Boolean, nullable=False, server_default="false"),
    Column("days", Text, nullable=False, server_default="daily"),  # daily, weekdays
    Column("at", Time, nullable=False, server_default="06:00"),
    Column("time_zone", Text, nullable=False, server_default="UTC"),
    # The due time last claimed: a scheduler runs the job only after moving it forward.
    Column("last_due", DateTime(timezone=True)),
    Column("changed_by", Text),
    Column("changed_at", DateTime(timezone=True)),
    CheckConstraint("job IN ('sync', 'backup', 'check')", name="job"),
    CheckConstraint("days IN ('daily', 'weekdays')", name="days"),
)

job_run = Table(
    "job_run",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("job", Text, nullable=False),
    Column("due", DateTime(timezone=True), nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("finished_at", DateTime(timezone=True)),
    Column("outcome", Text),  # done, stopped, failed; null while it runs
    Column("message", Text),
    CheckConstraint("job IN ('sync', 'backup', 'check')", name="job"),
    CheckConstraint("outcome IN ('done', 'stopped', 'failed')", name="outcome"),
)

# A run of the invariant checks (F-07), from the Checks page or the schedule. ``results`` holds per
# check its name, how many problems and the first of them (codes, never amounts).
check_run = Table(
    "check_run",
    metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("started_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("finished_at", DateTime(timezone=True), nullable=False),
    Column("actor", Text, nullable=False),
    Column("results", JSONB, nullable=False),
)

# --- Master data (ADR 0012) -----------------------------------------------------------------------

NO_ENTITY = "-"  # the entity of cost centers that name none

# The admin's query per dataset and the source column of each field.
dataset_mapping = Table(
    "dataset_mapping",
    metadata,
    Column("dataset", Text, primary_key=True),
    Column("query", Text, nullable=False),
    Column("fields", JSONB, nullable=False),
    Column("hierarchy", JSONB),  # {"parent": column} or {"levels": [{"code": c, "name": c}]}
    Column("updated_by", Text),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# The controller's name for a synced member; survives syncs.
member_override = Table(
    "member_override",
    metadata,
    Column("member_id", Integer, ForeignKey("member.member_id"), primary_key=True),
    Column("name", Text, nullable=False),
    Column("set_by", Text),
    Column("set_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# The controller's parent for a synced member in a hierarchy; survives syncs.
edge_override = Table(
    "edge_override",
    metadata,
    Column("hier_id", SmallInteger, ForeignKey("hierarchy.hier_id"), nullable=False),
    Column("member_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("parent_id", Integer, ForeignKey("member.member_id")),
    Column("set_by", Text),
    Column("set_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    PrimaryKeyConstraint("hier_id", "member_id"),
)

# What a manual member looked like when the source took it over.
member_shadow = Table(
    "member_shadow",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("member_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("code", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("attributes", JSONB, nullable=False),
    Column("parents", JSONB, nullable=False),
    Column("confirmed_by", Text),
    Column("confirmed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# One row per publish run (ADR 0011); finished_at NULL means the run failed.
publish_run = Table(
    "publish_run",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("version_id", SmallInteger, ForeignKey("version.version_id"), nullable=False),
    Column("scope", Text, nullable=False),  # approved / all
    Column("actor", Text),
    Column("started_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("finished_at", DateTime(timezone=True)),
    Column("rows", Integer),
    Column("added", Integer),
    Column("changed", Integer),
    Column("removed", Integer),
    Column("fingerprint", Text),
)
