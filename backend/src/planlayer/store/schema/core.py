"""The installation, dimensions, members and hierarchies, planning rounds and their workflow."""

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
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    PrimaryKeyConstraint,
    SmallInteger,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

APP_SCHEMA = "planlayer_app"

# Constraint names are deterministic, so migrations can refer to them.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

metadata = MetaData(schema=APP_SCHEMA, naming_convention=NAMING_CONVENTION)

# Fixed ids of the dimensions and hierarchies the cost center planning area uses. The dimension
# registry (D-04, E-03) replaces these constants.
ENTITY, COST_CENTER, ACCOUNT = 1, 2, 3
WORK_CENTER, ACTIVITY_TYPE = 4, 5  # capacity planning (ADR 0013)
STAFF_TYPE, STAFF_CATEGORY = 6, 7  # workforce planning (ADR 0020)
BUSINESS_LINE, CUSTOMER, PRODUCT, COUNTRY = 8, 9, 10, 11  # sales planning (ADR 0043)
H_COST_CENTER, H_ACCOUNT = 1, 2
H_BUSINESS_LINE, H_PRODUCT, H_COUNTRY = 3, 4, 5
BASE_LAYER = 1  # T-23
AMOUNT, HOURS = 1, 2  # measures, T-23
FTE, HEADCOUNT = 3, 4  # workforce planning (ADR 0020)
QUANTITY = 5  # sales planning (ADR 0043)
FIGURES = ("sales", "order_intake")  # what sales planning plans (ADR 0043)
# The built-in customers (migration 0019): those not planned one by one, and new business.
OTHER_CUSTOMERS, NEW_CUSTOMERS = "-OTHER", "-NEW"

AMOUNT_TYPE = Numeric(18, 2)  # T-12

NUMBER_SEPARATORS = "{} IN ('comma_dot', 'dot_comma', 'apostrophe_dot', 'space_comma')"
NUMBER_SCALE = "{} IN ('full', 'k', 'M')"

# One row per installation: settings that hold for the whole installation.
installation = Table(
    "installation",
    metadata,
    Column("id", SmallInteger, primary_key=True, server_default="1"),
    # First month of the fiscal year (T-18).
    Column("fiscal_year_start_month", SmallInteger, nullable=False, server_default="1"),
    # The sign convention of published amounts (ADR 0019): ledger or result.
    Column("published_signs", Text, nullable=False, server_default="ledger"),
    # Whether the sync reads HR's salaries from the dataset ``staff`` (ADR 0025); off, HR
    # uploads them on the personnel costs page.
    Column("pay_from_source", Boolean, nullable=False, server_default="false"),
    # How amounts are shown and typed, unless a user overrides it (planlayer.number_format).
    Column("number_separators", Text, nullable=False, server_default="comma_dot"),
    Column("number_decimals", Boolean, nullable=False, server_default="false"),
    Column("number_scale", Text, nullable=False, server_default="full"),
    Column("number_units", Boolean, nullable=False, server_default="true"),
    # The interface's language, unless a user chooses their own (planlayer.language).
    Column("language", Text, nullable=False, server_default="en"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    # HR's copy of the pay key (ADR 0029): the id of the key HR confirmed to keep, by whom, when.
    Column("pay_key_copy_id", LargeBinary),
    Column("pay_key_copy_by", Text),
    Column("pay_key_copy_at", DateTime(timezone=True)),
    # Optional setup steps the admins put off (planlayer.checklist): Home no longer asks for them.
    Column("setup_later", ARRAY(Text), nullable=False, server_default="{}"),
    # Goals and initiatives (ADR 0042): off, their pages and fields are hidden; data stays.
    Column("goals", Boolean, nullable=False, server_default="false"),
    CheckConstraint("id = 1", name="single_row"),
    CheckConstraint("fiscal_year_start_month BETWEEN 1 AND 12", name="fiscal_month"),
    CheckConstraint(NUMBER_SEPARATORS.format("number_separators"), name="number_separators"),
    CheckConstraint(NUMBER_SCALE.format("number_scale"), name="number_scale"),
)

dimension = Table(
    "dimension",
    metadata,
    Column("dim_id", SmallInteger, primary_key=True, autoincrement=False),
    Column("code", Text, nullable=False, unique=True),
    Column("name", Text, nullable=False),
)

# Members of every dimension, synced from the source (T-17). Codes are the source's codes.
member = Table(
    "member",
    metadata,
    Column("member_id", Integer, primary_key=True),
    Column("dim_id", SmallInteger, ForeignKey("dimension.dim_id"), nullable=False),
    Column("code", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("is_group", Boolean, nullable=False),
    # Cost centers: the entity they belong to, and their owner (T-17).
    Column("entity_code", Text),
    Column("owner", Text),
    Column("account_type", Text),  # accounts: revenue / cost (T-7)
    Column("valid_from", Date),
    Column("valid_to", Date),
    # Work centers: their cost center. Activity types: the accounts they credit (ADR 0013).
    Column("cost_center_code", Text),
    Column("account_code", Text),
    Column("variable_account_code", Text),
    # ADR 0012: synced from a source, or added by hand. ``name`` is effective (a local override
    # wins); ``source_name`` is what the source delivered.
    Column("origin", Text, nullable=False, server_default="source"),
    Column("source_name", Text),
    # ADR 0014: since when the source no longer delivers a synced member; NULL while it does.
    Column("missing_since", DateTime(timezone=True)),
    Column("external", Boolean),  # staff types (ADR 0020): external staff, e.g. freelancers
    # Customers (ADR 0043): their country's code, sales rep and segment.
    Column("country_code", Text),
    Column("sales_rep", Text),
    Column("segment", Text),
    # One of the staff types every installation starts with (W-19): not offered once the source
    # delivers its own and nothing uses it.
    Column("seeded", Boolean, nullable=False, server_default="false"),
    UniqueConstraint("dim_id", "code"),
)

hierarchy = Table(
    "hierarchy",
    metadata,
    Column("hier_id", SmallInteger, primary_key=True, autoincrement=False),
    Column("dim_id", SmallInteger, ForeignKey("dimension.dim_id"), nullable=False),
    Column("code", Text, nullable=False, unique=True),
    Column("name", Text, nullable=False),
)

# Parent-child edges and their closure (ADR 0002). The closure is rebuilt after each sync.
hier_edge = Table(
    "hier_edge",
    metadata,
    Column("hier_id", SmallInteger, ForeignKey("hierarchy.hier_id"), nullable=False),
    Column("member_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("parent_id", Integer, ForeignKey("member.member_id")),  # effective
    Column("sort_order", Integer, nullable=False, server_default="0"),
    Column("origin", Text, nullable=False, server_default="source"),
    Column("source_parent_id", Integer, ForeignKey("member.member_id")),
    PrimaryKeyConstraint("hier_id", "member_id"),
)

closure = Table(
    "closure",
    metadata,
    Column("hier_id", SmallInteger, nullable=False),
    Column("ancestor_id", Integer, nullable=False),
    Column("descendant_id", Integer, nullable=False),
    Column("depth", SmallInteger, nullable=False),
    PrimaryKeyConstraint("hier_id", "ancestor_id", "descendant_id"),
)

version = Table(
    "version",
    metadata,
    Column("version_id", SmallInteger, primary_key=True),
    Column("code", Text, nullable=False, unique=True),
    Column("name", Text, nullable=False),
    Column("kind", Text, nullable=False),
    CheckConstraint("kind IN ('actuals', 'budget', 'forecast')", name="kind"),
)

# --- Planning rounds (ADR 0007) -------------------------------------------------------------------

MODULE_COST_CENTER = "cost_center"
MODULE_CAPACITY = "capacity"  # its enabled members are the productive cost centers (ADR 0013)
MODULE_WORKFORCE = "workforce"  # FTE, headcount or positions (ADR 0020)
MODULE_PERSONNEL = "personnel_costs"  # costs from positions (ADR 0022)
MODULE_SALES = "sales"  # its enabled members are the entities whose sales are planned (ADR 0043)
# Modules with planning units of their own, each submitted, approved and granted on its own
# (ADR 0043). The modules on cost centers (capacity, workforce, personnel costs, capex) share
# the cost center's status, grants and approvers.
UNIT_MODULES = (MODULE_COST_CENTER, MODULE_SALES)
UNIT_MODULE_CHECK = f"module IN ({', '.join(repr(m) for m in UNIT_MODULES)})"

# A plan version for one fiscal year, one-to-one; the version's code and name are the round's.
planning_round = Table(
    "planning_round",
    metadata,
    Column("version_id", SmallInteger, ForeignKey("version.version_id"), primary_key=True),
    Column("fiscal_year", Integer, nullable=False),
    Column("deadline", Date),
    Column("status", Text, nullable=False, server_default="setup"),  # ADR 0008
    Column("copied_from", SmallInteger, ForeignKey("planning_round.version_id")),
    # How the round was created (ADR 0014): who, when, and what it carried over.
    Column("created_by", Text),
    Column("created_at", DateTime(timezone=True)),
    Column("carried", JSONB),
    # How the round is planned (ADR 0015): by month or by quarter; values are months either way.
    Column("grain", Text, nullable=False, server_default="month"),
    # A forecast's last closed month: months up to it show actuals and take no plan values.
    Column("actuals_through", Date),
    # Capacity planning (ADR 0013) is on, with or without productive cost centers yet.
    Column("capacity", Boolean, nullable=False, server_default="false"),
)

round_module = Table(
    "round_module",
    metadata,
    Column("version_id", SmallInteger, ForeignKey("planning_round.version_id"), nullable=False),
    Column("module", Text, nullable=False),
    # Entry form of accounts without a setting of their own or of a group above them.
    Column("default_form", Text, nullable=False, server_default="monthly"),
    # The default form's basis, as on an entry form: a profile, or a reference other than
    # prior-year actuals.
    Column("profile_id", SmallInteger, ForeignKey("seasonality_profile.profile_id")),
    Column("reference_version_id", SmallInteger, ForeignKey("version.version_id")),
    Column("even", Boolean, nullable=False, server_default="false"),  # monthly: a year evenly
    # Workforce planning's mode (ADR 0020): fte / headcount / both / positions.
    Column("mode", Text),
    # Capacity planning (ADR 0027): the hours a full-time position works in the year.
    Column("fte_hours", Numeric(7, 2)),
    PrimaryKeyConstraint("version_id", "module"),
)


def _module_fk() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["version_id", "module"], ["round_module.version_id", "round_module.module"]
    )


# The planning units a round has seen: enabled or disabled by the controller. A cost center that
# arrived after the round was created has no row, and isn't planned until it's enabled.
round_member = Table(
    "round_member",
    metadata,
    Column("version_id", SmallInteger, nullable=False),
    Column("module", Text, nullable=False),
    Column("member_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("enabled", Boolean, nullable=False),
    PrimaryKeyConstraint("version_id", "module", "member_id"),
    _module_fk(),
)

# Installation-wide seasonality profiles (D-28), one value per fiscal month, as entered.
seasonality_profile = Table(
    "seasonality_profile",
    metadata,
    Column("profile_id", SmallInteger, primary_key=True),
    Column("code", Text, nullable=False, unique=True),
    Column("name", Text, nullable=False),
    Column("entered_as", Text, nullable=False),
    Column("values", ARRAY(Numeric), nullable=False),
)

# Entry form of an account group or a single account; the nearest setting above an account wins.
entry_form = Table(
    "entry_form",
    metadata,
    Column("version_id", SmallInteger, nullable=False),
    Column("module", Text, nullable=False),
    Column("account_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("form", Text, nullable=False),
    Column("profile_id", SmallInteger, ForeignKey("seasonality_profile.profile_id")),
    # Spread reference other than prior-year actuals.
    Column("reference_version_id", SmallInteger, ForeignKey("version.version_id")),
    # A monthly form spreading a typed year total evenly.
    Column("even", Boolean, nullable=False, server_default="false"),
    PrimaryKeyConstraint("version_id", "module", "account_id"),
    _module_fk(),
)

# Comparison columns shown next to the plan, in order.
comparison = Table(
    "comparison",
    metadata,
    Column("version_id", SmallInteger, nullable=False),
    Column("module", Text, nullable=False),
    Column("position", SmallInteger, nullable=False),
    Column("kind", Text, nullable=False),  # prior_year_actuals / actuals / version / projection
    Column("compare_version_id", SmallInteger, ForeignKey("version.version_id")),
    # A budget's projection: the last month of the prior year counted as booked.
    Column("through", Date),
    Column("note", Text),  # the controller's note to planners, e.g. "January to June only"
    PrimaryKeyConstraint("version_id", "module", "position"),
    _module_fk(),
)

# Accounts a planner added to a cost center's sheet.
sheet_account = Table(
    "sheet_account",
    metadata,
    Column("version_id", SmallInteger, nullable=False),
    Column("module", Text, nullable=False),
    Column("cost_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("account_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("added_by", Text),
    Column("added_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    PrimaryKeyConstraint("version_id", "module", "cost_center_id", "account_id"),
    _module_fk(),
)

# How one cost center's line spreads its year total, chosen on the sheet instead of the entry
# form's basis; "reference" is prior-year actuals. Scoped and locked like plan values.
line_spread = Table(
    "line_spread",
    metadata,
    Column("version_id", SmallInteger, nullable=False),
    Column("module", Text, nullable=False),
    Column("cost_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("account_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("basis", Text, nullable=False),
    Column("profile_id", SmallInteger, ForeignKey("seasonality_profile.profile_id")),
    Column("changed_by", Text),
    Column("changed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    PrimaryKeyConstraint("version_id", "module", "cost_center_id", "account_id"),
    _module_fk(),
    CheckConstraint("basis IN ('even', 'reference', 'profile')", name="basis"),
    CheckConstraint("(basis = 'profile') = (profile_id IS NOT NULL)", name="profile"),
)

# Accounts a module doesn't plan in a round (ADR 0014): shown read only where they have
# comparison values; the lock trigger refuses plan values on them.
not_planned_account = Table(
    "not_planned_account",
    metadata,
    Column("version_id", SmallInteger, nullable=False),
    Column("module", Text, nullable=False),
    Column("account_id", Integer, ForeignKey("member.member_id"), nullable=False),
    PrimaryKeyConstraint("version_id", "module", "account_id"),
    _module_fk(),
)

# The account groups (or accounts) a module plans in a round (ADR 0038); none: the whole chart.
module_account = Table(
    "module_account",
    metadata,
    Column("version_id", SmallInteger, nullable=False),
    Column("module", Text, nullable=False),
    Column("account_id", Integer, ForeignKey("member.member_id"), nullable=False),
    PrimaryKeyConstraint("version_id", "module", "account_id"),
    _module_fk(),
)

# The total line an account group or account is placed in (ADR 0037, ADR 0038), set by the
# controller where use and type don't say; the nearest setting above an account wins.
TOTAL_LINES = ("primary", "forwarded_in", "forwarded_out", "forwarding", "credits", "revenue")
account_total_line = Table(
    "account_total_line",
    metadata,
    Column("version_id", SmallInteger, nullable=False),
    Column("module", Text, nullable=False),
    Column("account_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("line", Text, nullable=False),
    PrimaryKeyConstraint("version_id", "module", "account_id"),
    CheckConstraint(f"line IN ({', '.join(repr(x) for x in TOTAL_LINES)})", name="line"),
    _module_fk(),
)

# Named lists of accounts and account groups per round (ADR 0014), assigned to cost center nodes
# or cost centers; the nearest assignment above a cost center decides what its sheet plans.
account_set = Table(
    "account_set",
    metadata,
    Column("set_id", Integer, Identity(), primary_key=True),
    Column("version_id", SmallInteger, nullable=False),
    Column("module", Text, nullable=False),
    Column("name", Text, nullable=False),
    UniqueConstraint("version_id", "module", "name"),
    _module_fk(),
)
account_set_account = Table(
    "account_set_account",
    metadata,
    Column("set_id", Integer, ForeignKey("account_set.set_id", ondelete="CASCADE"), nullable=False),
    Column("account_id", Integer, ForeignKey("member.member_id"), nullable=False),
    PrimaryKeyConstraint("set_id", "account_id"),
)
account_set_assignment = Table(
    "account_set_assignment",
    metadata,
    Column("version_id", SmallInteger, nullable=False),
    Column("module", Text, nullable=False),
    Column("member_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("set_id", Integer, ForeignKey("account_set.set_id", ondelete="CASCADE"), nullable=False),
    PrimaryKeyConstraint("version_id", "module", "member_id"),
    _module_fk(),
)

# --- Workflow (ADR 0008) --------------------------------------------------------------------------

# Status per round x module x planning unit (ADR 0043): a cost center in the cost center module.
# No row means not_started. Read by the lock triggers.
workflow_status = Table(
    "workflow_status",
    metadata,
    Column("version_id", SmallInteger, ForeignKey("planning_round.version_id"), nullable=False),
    Column("module", Text, nullable=False),
    Column("unit_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("status", Text, nullable=False),
    Column("changed_at", DateTime(timezone=True)),
    Column("changed_by", Text),
    PrimaryKeyConstraint("version_id", "module", "unit_id"),
    CheckConstraint(UNIT_MODULE_CHECK, name="module"),
    _module_fk(),
)

workflow_event = Table(
    "workflow_event",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("version_id", SmallInteger, ForeignKey("planning_round.version_id"), nullable=False),
    Column("module", Text, nullable=False),
    Column("unit_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("actor", Text),
    Column("from_status", Text, nullable=False),
    Column("to_status", Text, nullable=False),
    Column("comment", Text),
    CheckConstraint(UNIT_MODULE_CHECK, name="module"),
    _module_fk(),
)

# Approvers per module: in the cost center module, of the cost centers below a node of the cost
# center hierarchy.
approver_assignment = Table(
    "approver_assignment",
    metadata,
    Column("module", Text, nullable=False),
    Column("member_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("user_id", Integer, ForeignKey("app_user.user_id"), nullable=False),
    PrimaryKeyConstraint("member_id", "module", "user_id"),
    CheckConstraint(UNIT_MODULE_CHECK, name="module"),
)
