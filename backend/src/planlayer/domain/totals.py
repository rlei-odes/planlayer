"""Total lines of a cost center (ADR 0037, ADR 0038). Pure: no I/O.

Every leaf account on a cost center is placed in one total line: by use (credited by capacity
planning, charged or credited by a forwarding), else by the controller's setting on the account
or a group above it, else by its type. Amounts come in as stored, natural-positive (T-7), and
go out as the sheet shows them: costs positive, what the cost center passes on, is credited or
earns negative, so a line's figures add up to the balance.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

# Where an account goes. ``forwarding`` splits by sign: a positive amount is forwarded in, a
# negative one forwarded out, as ERP charts book both sides on the same accounts.
Placement = Literal["primary", "forwarded_in", "forwarded_out", "forwarding", "credits", "revenue"]
PLACEMENTS: tuple[Placement, ...] = (
    "primary",
    "forwarded_in",
    "forwarded_out",
    "forwarding",
    "credits",
    "revenue",
)
Total = Literal[
    "primary",
    "forwarded_in",
    "total_costs",
    "forwarded_out",
    "credits",
    "revenue",
    "balance",
]
TOTALS: tuple[Total, ...] = (
    "primary",
    "forwarded_in",
    "total_costs",
    "forwarded_out",
    "credits",
    "revenue",
    "balance",
)
ALWAYS: frozenset[Total] = frozenset({"total_costs", "balance"})  # shown even when empty

Values = Sequence[Decimal | None]


@dataclass(frozen=True)
class Use:
    """What the round knows about an account on a cost center."""

    account_type: str | None
    credited: bool = False  # credited by the cost center's capacity planning
    forwarded: Literal["charge", "credit"] | None = None  # a forwarding's charge or credit
    setting: Placement | None = None  # the controller's, nearest above the account


def placement(use: Use) -> Placement:
    """By use first, then the controller's setting, then the type."""
    if use.credited:
        return "credits"
    match use.forwarded:
        case "charge":
            return "forwarded_in"
        case "credit":
            return "forwarded_out"
    if use.setting is not None:
        return use.setting
    return "revenue" if use.account_type == "revenue" else "primary"


def shown_sign(where: Placement) -> int:
    """The sign an account's stored amounts are shown with: negative where the cost center passes
    on, is credited or earns. A ``forwarding`` amount keeps the sign it was booked with."""
    return -1 if where in ("forwarded_out", "credits", "revenue") else 1


def as_shown(where: Placement, values: Values) -> list[Decimal | None]:
    sign = shown_sign(where)
    return [None if v is None else v * sign for v in values]


def plus(a: Decimal | None, b: Decimal | None) -> Decimal | None:
    """A sum where a blank adds nothing, and two blanks stay blank (zero and blank differ)."""
    if a is None:
        return b
    return a if b is None else a + b


def totals(
    lines: Iterable[tuple[Placement, Values]], width: int
) -> dict[Total, list[Decimal | None]]:
    """The total lines over ``width`` columns (months, or comparison and plan figures) from each
    account's placement and stored values. A line no value reaches is blank, not 0."""
    out: dict[Total, list[Decimal | None]] = {t: [None] * width for t in TOTALS}
    for where, values in lines:
        for i, v in enumerate(values):
            if v is None:
                continue
            match where:
                case "forwarding":
                    line: Total = "forwarded_in" if v >= 0 else "forwarded_out"
                    amount = v
                case _:
                    line = where
                    amount = v * shown_sign(where)
            out[line][i] = plus(out[line][i], amount)
    for i in range(width):
        out["total_costs"][i] = plus(out["primary"][i], out["forwarded_in"][i])
        balance = out["total_costs"][i]
        for t in ("forwarded_out", "credits", "revenue"):
            balance = plus(balance, out[t][i])
        out["balance"][i] = balance
    return out


def shown_lines(result: dict[Total, list[Decimal | None]]) -> list[Total]:
    """The total lines a sheet shows: those holding a value, and Total costs and Balance always."""
    return [t for t in TOTALS if t in ALWAYS or any(v is not None for v in result[t])]


def deviation(
    plan: Decimal | None, reference: Decimal | None
) -> tuple[Decimal | None, Decimal | None]:
    """Plan - reference and that in percent of the reference. Blank on both sides: no deviation.
    No reference value (blank or 0): no percentage."""
    if plan is None and reference is None:
        return None, None
    diff = (plan or Decimal(0)) - (reference or Decimal(0))
    if not reference:
        return diff, None
    return diff, diff / abs(reference) * 100
