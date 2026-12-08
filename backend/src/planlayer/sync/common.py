"""What every part of the sync shares: the datasets and their fields, the dimensions, the
errors (ADR 0012)."""

import logging
from dataclasses import dataclass, field
from typing import Any

import pyarrow as pa

from planlayer.store.schema import (
    ACCOUNT,
    ACTIVITY_TYPE,
    COST_CENTER,
    ENTITY,
    H_ACCOUNT,
    H_COST_CENTER,
    STAFF_CATEGORY,
    STAFF_TYPE,
    WORK_CENTER,
)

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
}
DATASETS = tuple(FIELDS)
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
}
LABEL = {
    ENTITY: "entity",
    COST_CENTER: "cost center",
    ACCOUNT: "account",
    ACTIVITY_TYPE: "activity type",
    WORK_CENTER: "work center",
    STAFF_TYPE: "staff type",
    STAFF_CATEGORY: "staff category",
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
)


class SyncError(Exception):
    """The sync can't run as it is; nothing was written."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        shown = "; ".join(problems[:10])
        more = f" (and {len(problems) - 10} more)" if len(problems) > 10 else ""
        super().__init__(f"{len(problems)} problem(s): {shown}{more}")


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
