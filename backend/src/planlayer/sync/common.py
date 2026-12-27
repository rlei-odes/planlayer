"""What every part of the sync shares: the datasets and their fields, the dimensions, the
errors (ADR 0012)."""

import logging
from dataclasses import dataclass, field
from typing import Any

import pyarrow as pa

from planlayer.store.schema import (
    ACCOUNT,
    ACTIVITY_TYPE,
    BUSINESS_LINE,
    COST_CENTER,
    COUNTRY,
    CUSTOMER,
    ENTITY,
    H_ACCOUNT,
    H_BUSINESS_LINE,
    H_COST_CENTER,
    H_COUNTRY,
    H_PRODUCT,
    PRODUCT,
    STAFF_CATEGORY,
    STAFF_TYPE,
    WORK_CENTER,
)
from planlayer.texts import joined, mark, plural

log = logging.getLogger(__name__)


ACTUALS_CODE = "ACT"
SYNC_LOCK = 2039  # advisory lock class: one sync writes at a time (ADR 0039)
HIERARCHY_LOCK = 2043  # advisory lock class: one change of the hierarchies at a time

# Dataset fields and their contract types (ADR 0012). Required fields first.
FIELDS: dict[str, dict[str, pa.DataType]] = {
    "entities": {"code": pa.string(), "name": pa.string()},
    "cost_centers": {
        "code": pa.string(),
        "name": pa.string(),
        "entity_code": pa.string(),
        "owner": pa.string(),
        "valid_from": pa.date32(),
        "valid_to": pa.date32(),
        "is_group": pa.bool_(),
        "sort_order": pa.int32(),
    },
    "accounts": {
        "code": pa.string(),
        "name": pa.string(),
        "account_type": pa.string(),
        "is_group": pa.bool_(),
        "sort_order": pa.int32(),
    },
    "actuals": {
        "period": pa.date32(),
        "entity_code": pa.string(),
        "cost_center_code": pa.string(),
        "account_code": pa.string(),
        "amount": pa.decimal128(18, 2),
    },
    # Capacity planning (ADR 0013).
    "activity_types": {
        "code": pa.string(),
        "name": pa.string(),
        "account_code": pa.string(),
        "variable_account_code": pa.string(),
    },
    "work_centers": {"code": pa.string(), "name": pa.string(), "cost_center_code": pa.string()},
    "work_center_rates": {
        "work_center_code": pa.string(),
        "activity_type_code": pa.string(),
        "rate": pa.decimal128(18, 4),
    },
    "capacity_actuals": {
        "period": pa.date32(),
        "work_center_code": pa.string(),
        "activity_type_code": pa.string(),
        "hours": pa.decimal128(18, 2),
    },
    # Workforce planning (ADR 0020).
    "staff_types": {"code": pa.string(), "name": pa.string(), "external": pa.bool_()},
    "staff_categories": {"code": pa.string(), "name": pa.string()},
    "staff": {
        "code": pa.string(),
        "cost_center_code": pa.string(),
        "title": pa.string(),
        "staff_type_code": pa.string(),
        "staff_category_code": pa.string(),
        "person_name": pa.string(),
        "entry_date": pa.date32(),
        "leave_date": pa.date32(),
        "contract_percent": pa.decimal128(5, 2),
        # Pay (ADR 0022): stored apart, under the pay rules.
        "monthly_salary": pa.decimal128(18, 2),
    },
    "workforce_actuals": {
        "period": pa.date32(),
        "cost_center_code": pa.string(),
        "staff_type_code": pa.string(),
        "staff_category_code": pa.string(),
        "headcount": pa.decimal128(18, 2),
        "fte": pa.decimal128(18, 2),
    },
    # Sales planning (ADR 0043).
    "business_lines": {
        "code": pa.string(),
        "name": pa.string(),
        "is_group": pa.bool_(),
        "sort_order": pa.int32(),
    },
    "customers": {
        "code": pa.string(),
        "name": pa.string(),
        "country_code": pa.string(),
        "sales_rep": pa.string(),
        "segment": pa.string(),
    },
    "products": {
        "code": pa.string(),
        "name": pa.string(),
        "is_group": pa.bool_(),
        "sort_order": pa.int32(),
    },
    "countries": {
        "code": pa.string(),
        "name": pa.string(),
        "is_group": pa.bool_(),
        "sort_order": pa.int32(),
    },
    "sales_actuals": {
        "period": pa.date32(),
        "entity_code": pa.string(),
        "figure": pa.string(),  # sales or order_intake
        "amount": pa.decimal128(18, 2),
        "quantity": pa.decimal128(18, 2),
        "business_line_code": pa.string(),
        "customer_code": pa.string(),
        "product_code": pa.string(),
        "country_code": pa.string(),
    },
}
REQUIRED: dict[str, tuple[str, ...]] = {
    "entities": ("code", "name"),
    "cost_centers": ("code", "name"),
    "accounts": ("code", "name"),
    "actuals": ("period", "entity_code", "cost_center_code", "account_code", "amount"),
    "activity_types": ("code", "name"),
    "work_centers": ("code", "name"),
    "work_center_rates": ("work_center_code", "activity_type_code", "rate"),
    "capacity_actuals": ("period", "work_center_code", "activity_type_code", "hours"),
    "staff_types": ("code", "name"),
    "staff_categories": ("code", "name"),
    "staff": ("code", "cost_center_code", "title", "staff_type_code", "staff_category_code"),
    "workforce_actuals": (
        "period",
        "cost_center_code",
        "staff_type_code",
        "staff_category_code",
        "headcount",
    ),
    "business_lines": ("code", "name"),
    "customers": ("code", "name"),
    "products": ("code", "name"),
    "countries": ("code", "name"),
    "sales_actuals": ("period", "entity_code", "figure", "amount"),
}
DATASETS = tuple(FIELDS)
# The line dimensions of sales actuals, in the order of a SalesKey's codes.
SALES_LINES = (
    ("business_line_code", BUSINESS_LINE),
    ("customer_code", CUSTOMER),
    ("product_code", PRODUCT),
    ("country_code", COUNTRY),
)
# Member datasets: dimension and hierarchy (None: no hierarchy). Work centers and activity types
# come after the cost centers and accounts their codes refer to.
DIMENSIONS: dict[str, tuple[int, int | None]] = {
    "entities": (ENTITY, None),
    "cost_centers": (COST_CENTER, H_COST_CENTER),
    "accounts": (ACCOUNT, H_ACCOUNT),
    "activity_types": (ACTIVITY_TYPE, None),
    "work_centers": (WORK_CENTER, None),
    "staff_types": (STAFF_TYPE, None),
    "staff_categories": (STAFF_CATEGORY, None),
    "business_lines": (BUSINESS_LINE, H_BUSINESS_LINE),
    "countries": (COUNTRY, H_COUNTRY),
    "customers": (CUSTOMER, None),
    "products": (PRODUCT, H_PRODUCT),
}
LABEL = {
    ENTITY: mark("entity"),
    COST_CENTER: mark("cost center"),
    ACCOUNT: mark("account"),
    ACTIVITY_TYPE: mark("activity type"),
    WORK_CENTER: mark("work center"),
    STAFF_TYPE: mark("staff type"),
    STAFF_CATEGORY: mark("staff category"),
    BUSINESS_LINE: mark("business line"),
    CUSTOMER: mark("customer"),
    PRODUCT: mark("product"),
    COUNTRY: mark("country"),
}
# Member attributes kept on ``member``, as codes.
ATTRIBUTES = (
    "entity_code",
    "owner",
    "account_type",
    "valid_from",
    "valid_to",
    "cost_center_code",
    "account_code",
    "variable_account_code",
    "external",
    "country_code",
    "sales_rep",
    "segment",
)


class SyncError(Exception):
    """The sync can't run as it is; nothing was written."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        shown: str = joined(problems[:10], "; ")
        if len(problems) > 10:
            shown = plural(
                len(problems) - 10,
                "{problems} (and {count} more)",
                "{problems} (and {count} more)",
                problems=shown,
            )
        super().__init__(
            plural(
                len(problems),
                "{count} problem: {problems}",
                "{count} problems: {problems}",
                problems=shown,
            )
        )


class SyncStopped(SyncError):
    """A scheduled sync that stopped before writing, on what a person would be asked about."""


class MappingError(ValueError):
    """A mapping that can't be saved as it is."""


@dataclass
class SourceMember:
    code: str
    name: str
    is_group: bool
    parent: str | None
    sort_order: int
    attrs: dict[str, Any] = field(default_factory=dict)


@dataclass
class Match:
    dimension: str  # entity / cost center / account
    code: str
    name: str

    @property
    def key(self) -> str:
        return f"{self.dimension}:{self.code}"


@dataclass
class YearCount:
    """Actual cells of one fiscal year: stored now, and delivered by the source."""

    fiscal_year: int
    stored: int
    delivered: int
