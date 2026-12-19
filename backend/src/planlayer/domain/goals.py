"""How far a goal has come (ADR 0042): pure rules, no I/O.

A key result's progress is the way from its start value towards its target covered by its
current value, held between 0 and 1; a target below the start counts down. Blank without a
current value. A goal's progress is the mean of its key results' progress, those not measured
yet left out; blank when none is measured."""

from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal

PLACES = Decimal("0.0001")  # progress as stored: numeric(5, 4)


def progress(start: Decimal, target: Decimal, current: Decimal | None) -> Decimal | None:
    if current is None or target == start:
        return None
    share = (current - start) / (target - start)
    return min(max(share, Decimal(0)), Decimal(1)).quantize(PLACES, ROUND_HALF_UP)


def mean(values: Iterable[Decimal | None]) -> Decimal | None:
    measured = [v for v in values if v is not None]
    if not measured:
        return None
    return (sum(measured, Decimal(0)) / len(measured)).quantize(PLACES, ROUND_HALF_UP)
