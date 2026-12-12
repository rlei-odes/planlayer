"""The published output in ``planlayer_out`` (ADR 0011): BI-readable tables and a flat view.

Planlayer owns this schema (T-14); it is derived from the app store and rebuilt by republishing,
so its objects are created when missing rather than migrated. Tables are declared in the
symbolic schema ``OUT_SCHEMA``, translated by the output engine like the app store's.
"""

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Connection,
    Date,
    DateTime,
    Engine,
    Integer,
    MetaData,
    Numeric,
    PrimaryKeyConstraint,
    SmallInteger,
    Table,
    Text,
    create_engine,
    text,
)

from planlayer.config import Settings
from planlayer.store.db import CONNECT_TIMEOUT

OUT_SCHEMA = "planlayer_out"
LEVELS = 6  # level columns of the main hierarchy in the dimension tables

out_metadata = MetaData(schema=OUT_SCHEMA)


def _levels() -> list[Column[str]]:
    return [
        c
        for i in range(1, LEVELS + 1)
        for c in (Column(f"level_{i}_code", Text), Column(f"level_{i}_name", Text))
    ]


fact_plan_cost_center = Table(
    "fact_plan_cost_center",
    out_metadata,
    Column("version_code", Text, nullable=False),
    Column("fiscal_year", Integer, nullable=False),
    Column("period", Date, nullable=False),  # first day of the month
    Column("entity_code", Text, nullable=False),
    Column("cost_center_code", Text, nullable=False),
    Column("account_code", Text, nullable=False),
    Column("measure", Text, nullable=False),
    Column("amount", Numeric(18, 2), nullable=False),
    # The amount with the installation's sign convention (ADR 0019); null before the first run
    # that wrote it.
    Column("amount_signed", Numeric(18, 2)),
    Column("status", Text, nullable=False),  # the cost center's workflow status at publish
    Column("published_at", DateTime(timezone=True), nullable=False),
    Column("publish_run_id", BigInteger, nullable=False),
    # ``plan``: the round's value; ``actual``: a forecast's closed month at publish (ADR 0015).
    Column("origin", Text, nullable=False, server_default="plan"),
    PrimaryKeyConstraint(
        "version_code", "period", "entity_code", "cost_center_code", "account_code", "measure"
    ),
)

# Planned hours of productive cost centers (ADR 0016); a forecast's closed months as actuals.
fact_plan_capacity = Table(
    "fact_plan_capacity",
    out_metadata,
    Column("version_code", Text, nullable=False),
    Column("fiscal_year", Integer, nullable=False),
    Column("period", Date, nullable=False),
    Column("entity_code", Text, nullable=False),
    Column("cost_center_code", Text, nullable=False),
    Column("work_center_code", Text, nullable=False),
    Column("activity_type_code", Text, nullable=False),
    Column("measure", Text, nullable=False),
    Column("amount", Numeric(18, 2), nullable=False),
    Column("status", Text, nullable=False),
    Column("origin", Text, nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=False),
    Column("publish_run_id", BigInteger, nullable=False),
    PrimaryKeyConstraint(
        "version_code",
        "period",
        "entity_code",
        "cost_center_code",
        "work_center_code",
        "activity_type_code",
        "measure",
    ),
)

dim_work_center = Table(
    "dim_work_center",
    out_metadata,
    Column("code", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("cost_center_code", Text),
)

dim_activity_type = Table(
    "dim_activity_type",
    out_metadata,
    Column("code", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("account_code", Text),  # the account its credits go to
)

# FTE and headcount at month end per staff type and category (ADR 0020); positions are not
# published. A forecast's closed months as actuals.
fact_plan_workforce = Table(
    "fact_plan_workforce",
    out_metadata,
    Column("version_code", Text, nullable=False),
    Column("fiscal_year", Integer, nullable=False),
    Column("period", Date, nullable=False),
    Column("entity_code", Text, nullable=False),
    Column("cost_center_code", Text, nullable=False),
    Column("staff_type_code", Text, nullable=False),
    Column("staff_category_code", Text, nullable=False),
    Column("measure", Text, nullable=False),  # fte / headcount
    Column("amount", Numeric(18, 2), nullable=False),
    Column("status", Text, nullable=False),
    Column("origin", Text, nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=False),
    Column("publish_run_id", BigInteger, nullable=False),
    PrimaryKeyConstraint(
        "version_code",
        "period",
        "entity_code",
        "cost_center_code",
        "staff_type_code",
        "staff_category_code",
        "measure",
    ),
)

dim_staff_type = Table(
    "dim_staff_type",
    out_metadata,
    Column("code", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("external", Boolean),  # external staff, e.g. freelancers
)

dim_staff_category = Table(
    "dim_staff_category",
    out_metadata,
    Column("code", Text, primary_key=True),
    Column("name", Text, nullable=False),
)

# Investments of rounds that plan capex (ADR 0028): one row per investment, a large project's
# lines with their project; and their cash out by period.
fact_plan_capex = Table(
    "fact_plan_capex",
    out_metadata,
    Column("version_code", Text, nullable=False),
    Column("fiscal_year", Integer, nullable=False),
    Column("investment_id", Integer, nullable=False),
    Column("investment_name", Text, nullable=False),
    Column("project_id", Integer),
    Column("project_name", Text),
    Column("entity_code", Text, nullable=False),
    Column("cost_center_code", Text, nullable=False),
    Column("capex_type_code", Text),
    Column("priority", SmallInteger, nullable=False),
    Column("start_month", Date),
    Column("amount", Numeric(18, 2)),
    Column("confirmation", Text, nullable=False),  # open / confirmed / declined
    Column("confirmed_by", Text),
    Column("confirmed_at", DateTime(timezone=True)),
    Column("published_at", DateTime(timezone=True), nullable=False),
    Column("publish_run_id", BigInteger, nullable=False),
    PrimaryKeyConstraint("version_code", "investment_id"),
)

fact_plan_cash_out = Table(
    "fact_plan_cash_out",
    out_metadata,
    Column("version_code", Text, nullable=False),
    Column("fiscal_year", Integer, nullable=False),
    Column("investment_id", Integer, nullable=False),
    Column("period", Date, nullable=False),
    Column("entity_code", Text, nullable=False),
    Column("cost_center_code", Text, nullable=False),
    Column("capex_type_code", Text),
    Column("amount", Numeric(18, 2), nullable=False),
    Column("confirmation", Text, nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=False),
    Column("publish_run_id", BigInteger, nullable=False),
    PrimaryKeyConstraint("version_code", "investment_id", "period"),
)

dim_capex_type = Table(
    "dim_capex_type",
    out_metadata,
    Column("code", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("asset_account", Text),
    Column("useful_life", SmallInteger),  # years
    Column("active", Boolean),
)

# Sales and order intake of rounds that plan sales (ADR 0043): one row per entity, figure, line
# and month; a dimension the round's lines don't use is ``-``. A forecast's closed months as
# actuals.
fact_plan_sales = Table(
    "fact_plan_sales",
    out_metadata,
    Column("version_code", Text, nullable=False),
    Column("fiscal_year", Integer, nullable=False),
    Column("period", Date, nullable=False),
    Column("entity_code", Text, nullable=False),
    Column("figure", Text, nullable=False),  # sales / order_intake
    Column("business_line_code", Text, nullable=False),
    Column("customer_code", Text, nullable=False),
    Column("product_code", Text, nullable=False),
    Column("country_code", Text, nullable=False),
    Column("measure", Text, nullable=False),
    Column("amount", Numeric(18, 2), nullable=False),
    Column("status", Text, nullable=False),  # the entity's sales status at publish
    Column("origin", Text, nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=False),
    Column("publish_run_id", BigInteger, nullable=False),
    PrimaryKeyConstraint(
        "version_code",
        "period",
        "entity_code",
        "figure",
        "business_line_code",
        "customer_code",
        "product_code",
        "country_code",
        "measure",
    ),
)

dim_entity = Table(
    "dim_entity",
    out_metadata,
    Column("code", Text, primary_key=True),
    Column("name", Text, nullable=False),
)


def _hierarchy(name: str, *extra: Column[str]) -> Table:
    """A dimension table with its main hierarchy, like ``dim_cost_center``."""
    return Table(
        name,
        out_metadata,
        Column("code", Text, primary_key=True),
        Column("name", Text, nullable=False),
        Column("parent_code", Text),
        Column("depth", SmallInteger),
        *extra,
        *_levels(),
    )


dim_business_line = _hierarchy("dim_business_line")
dim_product = _hierarchy("dim_product")
dim_country = _hierarchy("dim_country")
dim_customer = Table(
    "dim_customer",
    out_metadata,
    Column("code", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("country_code", Text),
    Column("sales_rep", Text),
    Column("segment", Text),
)

dim_version = Table(
    "dim_version",
    out_metadata,
    Column("code", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("fiscal_year", Integer, nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=False),
    Column("scope", Text, nullable=False),
    Column("actuals_through", Date),  # a forecast's last closed month
)

dim_cost_center = Table(
    "dim_cost_center",
    out_metadata,
    Column("code", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("parent_code", Text),
    Column("depth", SmallInteger),
    Column("entity_code", Text),
    *_levels(),
)

dim_account = Table(
    "dim_account",
    out_metadata,
    Column("code", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("parent_code", Text),
    Column("depth", SmallInteger),
    Column("account_type", Text),
    Column("role", Text),  # leaf accounts: cost, revenue or credit (ADR 0019)
    *_levels(),
)


def create_output_engine(settings: Settings) -> Engine:
    engine = create_engine(
        settings.output_url, pool_pre_ping=True, connect_args={"connect_timeout": CONNECT_TIMEOUT}
    )
    return engine.execution_options(schema_translate_map={OUT_SCHEMA: settings.output_schema})


# Columns added since the tables were first created: table, column, type (ADR 0015, 0019).
ADDED_COLUMNS = [
    ("fact_plan_cost_center", "origin", "text NOT NULL DEFAULT 'plan'"),
    ("dim_version", "actuals_through", "date"),
    ("fact_plan_cost_center", "amount_signed", "numeric(18,2)"),
    ("dim_account", "role", "text"),
]
VIEWS = ["v_plan_cost_center", "v_plan_capacity", "v_plan_workforce", "v_plan_capex",
         "v_plan_cash_out", "v_plan_sales"]  # fmt: skip


def ensure(conn: Connection, schema: str, *, views: bool = False) -> None:
    """Create the output tables and views when missing, and add the columns added since. DDL
    only for what is missing, so a preview against a current output changes nothing and waits on
    no BI query; ``views`` replaces the views too, as a publish run does. ``schema`` is the
    configured output schema, a validated plain identifier (``Settings``); the raw SQL needs it."""
    out_metadata.create_all(conn, checkfirst=True)
    s = conn.dialect.identifier_preparer.quote_schema(schema)
    columns = set(
        conn.execute(
            text(
                "SELECT table_name, column_name FROM information_schema.columns"
                " WHERE table_schema = :s"
            ),
            {"s": schema},
        ).tuples()
    )
    added = [(t, c, kind) for t, c, kind in ADDED_COLUMNS if (t, c) not in columns]
    for table, column, kind in added:
        conn.exec_driver_sql(f"ALTER TABLE {s}.{table} ADD COLUMN IF NOT EXISTS {column} {kind}")
    present = set(
        conn.execute(
            text("SELECT table_name FROM information_schema.views WHERE table_schema = :s"),
            {"s": schema},
        ).scalars()
    )
    if views or added or not set(VIEWS) <= present:
        _replace_views(conn, s)


def _replace_views(conn: Connection, s: str) -> None:
    conn.exec_driver_sql(f"""
        CREATE OR REPLACE VIEW {s}.v_plan_cost_center AS
        SELECT f.version_code, v.name AS version_name, f.fiscal_year, f.period,
               f.entity_code, f.cost_center_code, cc.name AS cost_center_name,
               f.account_code, a.name AS account_name, a.account_type,
               f.measure, f.amount, f.status, f.published_at, f.origin,
               f.amount_signed, a.role
        FROM {s}.fact_plan_cost_center f
        LEFT JOIN {s}.dim_version v ON v.code = f.version_code
        LEFT JOIN {s}.dim_cost_center cc ON cc.code = f.cost_center_code
        LEFT JOIN {s}.dim_account a ON a.code = f.account_code
    """)
    conn.exec_driver_sql(f"""
        CREATE OR REPLACE VIEW {s}.v_plan_capacity AS
        SELECT f.version_code, v.name AS version_name, f.fiscal_year, f.period,
               f.entity_code, f.cost_center_code, cc.name AS cost_center_name,
               f.work_center_code, w.name AS work_center_name,
               f.activity_type_code, t.name AS activity_type_name,
               f.measure, f.amount, f.status, f.origin, f.published_at
        FROM {s}.fact_plan_capacity f
        LEFT JOIN {s}.dim_version v ON v.code = f.version_code
        LEFT JOIN {s}.dim_cost_center cc ON cc.code = f.cost_center_code
        LEFT JOIN {s}.dim_work_center w ON w.code = f.work_center_code
        LEFT JOIN {s}.dim_activity_type t ON t.code = f.activity_type_code
    """)
    conn.exec_driver_sql(f"""
        CREATE OR REPLACE VIEW {s}.v_plan_workforce AS
        SELECT f.version_code, v.name AS version_name, f.fiscal_year, f.period,
               f.entity_code, f.cost_center_code, cc.name AS cost_center_name,
               f.staff_type_code, t.name AS staff_type_name, t.external,
               f.staff_category_code, c.name AS staff_category_name,
               f.measure, f.amount, f.status, f.origin, f.published_at
        FROM {s}.fact_plan_workforce f
        LEFT JOIN {s}.dim_version v ON v.code = f.version_code
        LEFT JOIN {s}.dim_cost_center cc ON cc.code = f.cost_center_code
        LEFT JOIN {s}.dim_staff_type t ON t.code = f.staff_type_code
        LEFT JOIN {s}.dim_staff_category c ON c.code = f.staff_category_code
    """)
    conn.exec_driver_sql(f"""
        CREATE OR REPLACE VIEW {s}.v_plan_capex AS
        SELECT f.version_code, v.name AS version_name, f.fiscal_year, f.investment_id,
               f.investment_name, f.project_id, f.project_name, f.entity_code,
               f.cost_center_code, cc.name AS cost_center_name, f.capex_type_code,
               t.name AS capex_type_name, t.asset_account, t.useful_life, f.priority,
               f.start_month, f.amount, f.confirmation, f.confirmed_by, f.confirmed_at,
               f.published_at
        FROM {s}.fact_plan_capex f
        LEFT JOIN {s}.dim_version v ON v.code = f.version_code
        LEFT JOIN {s}.dim_cost_center cc ON cc.code = f.cost_center_code
        LEFT JOIN {s}.dim_capex_type t ON t.code = f.capex_type_code
    """)
    conn.exec_driver_sql(f"""
        CREATE OR REPLACE VIEW {s}.v_plan_sales AS
        SELECT f.version_code, v.name AS version_name, f.fiscal_year, f.period,
               f.entity_code, e.name AS entity_name, f.figure,
               f.business_line_code, bl.name AS business_line_name,
               f.customer_code, c.name AS customer_name, c.segment, c.sales_rep,
               f.product_code, p.name AS product_name,
               f.country_code, co.name AS country_name,
               f.measure, f.amount, f.status, f.origin, f.published_at
        FROM {s}.fact_plan_sales f
        LEFT JOIN {s}.dim_version v ON v.code = f.version_code
        LEFT JOIN {s}.dim_entity e ON e.code = f.entity_code
        LEFT JOIN {s}.dim_business_line bl ON bl.code = f.business_line_code
        LEFT JOIN {s}.dim_customer c ON c.code = f.customer_code
        LEFT JOIN {s}.dim_product p ON p.code = f.product_code
        LEFT JOIN {s}.dim_country co ON co.code = f.country_code
    """)
    conn.exec_driver_sql(f"""
        CREATE OR REPLACE VIEW {s}.v_plan_cash_out AS
        SELECT f.version_code, v.name AS version_name, f.fiscal_year, f.period,
               f.investment_id, i.investment_name, i.project_name, f.entity_code,
               f.cost_center_code, cc.name AS cost_center_name, f.capex_type_code,
               t.name AS capex_type_name, f.amount, f.confirmation, f.published_at
        FROM {s}.fact_plan_cash_out f
        LEFT JOIN {s}.fact_plan_capex i
            ON i.version_code = f.version_code AND i.investment_id = f.investment_id
        LEFT JOIN {s}.dim_version v ON v.code = f.version_code
        LEFT JOIN {s}.dim_cost_center cc ON cc.code = f.cost_center_code
        LEFT JOIN {s}.dim_capex_type t ON t.code = f.capex_type_code
    """)
