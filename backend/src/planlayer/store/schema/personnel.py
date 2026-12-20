"""Personnel costs and capex planning."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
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
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

from planlayer.crypto import SealedAmount
from planlayer.store.schema.core import (
    AMOUNT_TYPE,
    MODULE_PERSONNEL,
    _module_fk,
    metadata,
)

# --- Personnel costs (ADR 0022) ------------------------------------------------------------------
# Pay is guarded by row-level security through the view ``pay_access``.


def _personnel() -> list[Column | ForeignKeyConstraint]:  # type: ignore[type-arg]
    return [
        Column("module", Text, nullable=False, server_default=MODULE_PERSONNEL),
        ForeignKeyConstraint(
            ["version_id", "module"], ["round_module.version_id", "round_module.module"]
        ),
    ]


# HR's monthly salaries from the dataset ``staff``, replaced by each sync.
hr_pay = Table(
    "hr_pay",
    metadata,
    Column("code", Text, primary_key=True),
    Column("cost_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("monthly_salary", SealedAmount("hr_pay.monthly_salary"), nullable=False),  # ADR 0029
)

pay_setting = Table(
    "pay_setting",
    metadata,
    Column("version_id", SmallInteger, primary_key=True),
    *_personnel(),
    Column("min_group", SmallInteger, nullable=False, server_default="3"),
    # HR's review before approval (ADR 0024); off unless HR switches it on for the round.
    Column("review_required", Boolean, nullable=False, server_default="false"),
    Column("bonus_account_id", Integer, ForeignKey("member.member_id")),
    Column("changed_by", Text),
    Column("changed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# Per staff type: the salary account, and whether its positions' amounts are typed.
pay_staff_type = Table(
    "pay_staff_type",
    metadata,
    Column("version_id", SmallInteger, nullable=False),
    *_personnel(),
    Column("staff_type_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("account_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("typed", Boolean, nullable=False),
    PrimaryKeyConstraint("version_id", "staff_type_id"),
)

# A rule of the round: extra (salaries per year), raise (percent from a month), award (steps by
# years of service), contribution (percent up to a monthly ceiling).
pay_rule = Table(
    "pay_rule",
    metadata,
    Column("rule_id", Integer, Identity(), primary_key=True),
    Column("version_id", SmallInteger, nullable=False),
    *_personnel(),
    Column("kind", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("account_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("entity_id", Integer, ForeignKey("member.member_id")),
    Column("salaries", Numeric(8, 4)),
    Column("percent", Numeric(7, 4)),
    Column("ceiling", AMOUNT_TYPE),
    Column("starts", Date),
    Column("changed_by", Text),
    Column("changed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

pay_rule_step = Table(
    "pay_rule_step",
    metadata,
    Column("rule_id", Integer, ForeignKey("pay_rule.rule_id", ondelete="CASCADE"), nullable=False),
    Column("years", SmallInteger, nullable=False),
    Column("salaries", Numeric(8, 4)),
    Column("amount", AMOUNT_TYPE),
    PrimaryKeyConstraint("rule_id", "years"),
)

position_pay = Table(
    "position_pay",
    metadata,
    Column(
        "position_id",
        Integer,
        ForeignKey("workforce_position.position_id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("version_id", SmallInteger, nullable=False),
    *_personnel(),
    # Sealed (ADR 0029): readable only with PLANLAYER_PAY_KEY.
    Column("hr_salary", SealedAmount("position_pay.hr_salary")),  # taken from HR, read only
    Column("salary", SealedAmount("position_pay.salary")),  # planned, monthly; None: HR's
    Column("bonus", SealedAmount("position_pay.bonus")),  # yearly
    Column("charged_to_id", Integer, ForeignKey("member.member_id")),
    # Rules of the round HR excluded the position from (ADR 0026); ids of removed rules are
    # ignored.
    Column("excluded_rules", ARRAY(Integer), nullable=False, server_default="{}"),
    Column("changed_by", Text),
    Column("changed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

position_pay_log = Table(
    "position_pay_log",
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

# Cost center x personnel account with values from fewer positions than the round's minimum;
# rewritten by every recompute, read by the read policy of ``fact_cost_center``.
pay_small_group = Table(
    "pay_small_group",
    metadata,
    Column("version_id", SmallInteger, nullable=False),
    Column("cost_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("account_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("positions", SmallInteger, nullable=False),
    PrimaryKeyConstraint("version_id", "cost_center_id", "account_id"),
)

pay_review = Table(
    "pay_review",
    metadata,
    Column("version_id", SmallInteger, nullable=False),
    Column("cost_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("confirmed_by", Text, nullable=False),
    Column("confirmed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    PrimaryKeyConstraint("version_id", "cost_center_id"),
)

# Pay rights per round (ADR 0023): who reads a cost center's pay once HR has released the round.
pay_reader = Table(
    "pay_reader",
    metadata,
    Column("version_id", SmallInteger, nullable=False),
    *_personnel(),
    Column("cost_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("user_id", Integer, ForeignKey("app_user.user_id"), nullable=False),
    Column("added_by", Text),
    Column("added_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    PrimaryKeyConstraint("version_id", "cost_center_id", "user_id"),
)

# The source owner HR last decided on per cost center; another one now is a proposal.
pay_owner_seen = Table(
    "pay_owner_seen",
    metadata,
    Column("version_id", SmallInteger, nullable=False),
    *_personnel(),
    Column("cost_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("owner_id", Integer, ForeignKey("app_user.user_id")),
    PrimaryKeyConstraint("version_id", "cost_center_id"),
)

pay_release = Table(
    "pay_release",
    metadata,
    Column("version_id", SmallInteger, primary_key=True),
    *_personnel(),
    Column("released_by", Text, nullable=False),
    Column("released_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# HR hands a cost center's pay over to its readers, who edit it from then on (ADR 0024).
pay_handover = Table(
    "pay_handover",
    metadata,
    Column("version_id", SmallInteger, nullable=False),
    *_personnel(),
    Column("cost_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("handed_by", Text, nullable=False),
    Column("handed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    PrimaryKeyConstraint("version_id", "cost_center_id"),
)

# Every change of pay rights and of the HR role, written by triggers; read by HR.
pay_access_log = Table(
    "pay_access_log",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("actor", Text),
    Column("action", Text, nullable=False),
    Column("version_id", SmallInteger),
    Column("cost_center_id", Integer),
    Column("user_id", Integer),
)

# Views (migrations 0019, 0020).
pay_access = Table(
    "pay_access",
    metadata,
    Column("user_id", Integer),
    Column("version_id", SmallInteger),
    Column("cost_center_id", Integer),
)
pay_account = Table(
    "pay_account", metadata, Column("version_id", SmallInteger), Column("account_id", Integer)
)


# --- Capex planning (ADR 0028) -------------------------------------------------------------------

MODULE_CAPEX = "capex"

# The installation's investment types, set by controllers: the balance sheet account an
# investment of the type is capitalised on, and its default useful life for depreciation.
capex_type = Table(
    "capex_type",
    metadata,
    Column("type_id", SmallInteger, Identity(), primary_key=True),
    Column("code", Text, nullable=False, unique=True),
    Column("name", Text, nullable=False),
    Column("asset_account", Text),
    Column("useful_life", SmallInteger),  # years
    Column("active", Boolean, nullable=False, server_default="true"),
)

# A round's capex settings: above which amount an investment is better planned as a large
# project, and whether planners schedule cash out.
capex_setting = Table(
    "capex_setting",
    metadata,
    Column("version_id", SmallInteger, primary_key=True),
    Column("module", Text, nullable=False, server_default=MODULE_CAPEX),
    Column("project_threshold", AMOUNT_TYPE),
    Column("cash_out", Boolean, nullable=False, server_default="false"),
    Column("changed_by", Text),
    Column("changed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    _module_fk(),
)

# An investment (kind line) or a large project (kind project) grouping lines. A project's lines
# share its cost center, priority and confirmation; it has no type, start or amount of its own.
# Scoped by the cost center; confirmed by ``capex_confirmer``; locked with the round.
capex_item = Table(
    "capex_item",
    metadata,
    Column("item_id", Integer, Identity(), primary_key=True),
    Column("version_id", SmallInteger, nullable=False),
    Column("module", Text, nullable=False, server_default=MODULE_CAPEX),
    Column("kind", Text, nullable=False),
    Column("project_id", Integer),
    Column("cost_center_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("name", Text, nullable=False),
    Column("type_id", SmallInteger, ForeignKey("capex_type.type_id")),
    Column("priority", SmallInteger),  # 1 to 3
    Column("start_month", Date),  # first of the month it is taken into use
    Column("amount", AMOUNT_TYPE),
    Column("status", Text),  # open / confirmed / declined
    Column("status_by", Text),
    Column("status_at", DateTime(timezone=True)),
    Column("row_version", Integer, nullable=False, server_default="1"),
    Column("created_by", Text),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("changed_by", Text),
    Column("changed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    _module_fk(),
    UniqueConstraint("item_id", "cost_center_id", name="uq_capex_item_cost_center"),
    ForeignKeyConstraint(
        ["project_id", "cost_center_id"],
        ["capex_item.item_id", "capex_item.cost_center_id"],
        name="fk_capex_item_project",
        ondelete="CASCADE",
        onupdate="CASCADE",
    ),
)

# An investment's cash out by period: a month, or a quarter's first month in rounds planned by
# quarter, or the next fiscal year's first month for what is paid after the year. Never more
# than the investment's amount.
capex_cash_out = Table(
    "capex_cash_out",
    metadata,
    Column(
        "item_id", Integer, ForeignKey("capex_item.item_id", ondelete="CASCADE"), nullable=False
    ),
    Column("period", Date, nullable=False),
    Column("amount", AMOUNT_TYPE, nullable=False),
    PrimaryKeyConstraint("item_id", "period"),
)

capex_log = Table(
    "capex_log",
    metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("actor", Text),
    Column("batch_id", Text),
    Column("op", Text, nullable=False),
    Column("target", Text, nullable=False),
    Column("version_id", SmallInteger),
    Column("item_id", Integer, nullable=False),
    Column("old", JSONB),
    Column("new", JSONB),
    # The investment's cost center, for the read rule.
    Column("cost_center_id", Integer),
)

# A decision on an investment or large project of the year before, for a new round (ADR 0044):
# realized, obsolete, or kept with the round's investment it became.
capex_carry = Table(
    "capex_carry",
    metadata,
    Column("version_id", SmallInteger, ForeignKey("planning_round.version_id"), nullable=False),
    Column(
        "item_id", Integer, ForeignKey("capex_item.item_id", ondelete="CASCADE"), nullable=False
    ),
    Column("decision", Text, nullable=False),  # realized / obsolete / kept
    Column("new_item_id", Integer, ForeignKey("capex_item.item_id", ondelete="SET NULL")),
    Column("decided_by", Text),
    Column("decided_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    PrimaryKeyConstraint("version_id", "item_id"),
)

# View (migration 0027): who confirms the investments of which cost center.
capex_confirmer = Table(
    "capex_confirmer", metadata, Column("user_id", Integer), Column("cost_center_id", Integer)
)
