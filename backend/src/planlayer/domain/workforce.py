"""Workforce planning rules (ADR 0020): FTE and headcount are levels at month end.

A year or a quarter shows the value of its last month; a typed year or quarter value fills its
months. Positions count in a month when they are active on its last day, and roll up per staff
type x category into headcount and FTE.
"""

from calendar import monthrange
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from planlayer.texts import tr
from planlayer.words import month_year

Mode = Literal["fte", "headcount", "both", "positions"]
MODES: tuple[Mode, ...] = ("fte", "headcount", "both", "positions")
Measure = Literal["fte", "headcount"]
HUNDRED = Decimal(100)


def measures(mode: Mode) -> tuple[Measure, ...]:
    """The measures a round's sheets show: positions give both."""
    match mode:
        case "fte":
            return ("fte",)
        case "headcount":
            return ("headcount",)
        case _:
            return ("fte", "headcount")


def level(months: Sequence[Decimal | None]) -> Decimal | None:
    """The value of a year or a quarter: its last month's."""
    return months[-1] if months else None


def month_end(period: date) -> date:
    return period.replace(day=monthrange(period.year, period.month)[1])


@dataclass(frozen=True)
class Position:
    staff_type: int
    staff_category: int
    entry_date: date | None
    leave_date: date | None
    contract_percent: Decimal | None
    is_plan: bool = False
    is_replacement: bool = False
    moved_in: bool = False  # entered from another cost center during the year (ADR 0021)
    moved_out: bool = False  # left for another cost center during the year
    # A full transfer moves the position with its whole year; it counted on the sending cost
    # center at the end of the year before, so the build-up has it transfer in the first month.
    came_for_year: bool = False  # here all year, by a full transfer from another cost center
    went_for_year: bool = False  # here at the end of the year before, then fully transferred

    @property
    def line(self) -> tuple[int, int]:
        return (self.staff_type, self.staff_category)

    def counts(self, period: date) -> bool:
        """Active on the month's last day: entered by then, and not left before it."""
        end = month_end(period)
        return (self.entry_date is None or self.entry_date <= end) and (
            self.leave_date is None or self.leave_date >= end
        )

    @property
    def fte(self) -> Decimal | None:
        return None if self.contract_percent is None else self.contract_percent / HUNDRED


class PositionError(ValueError):
    pass


def check(p: Position, external: bool) -> None:
    """A position as ADR 0020 allows it; the store checks the rest (dates, flags, range)."""
    if p.contract_percent is None and not external:
        raise PositionError(tr("employees need a contract percentage"))
    if p.contract_percent is not None and not 0 < p.contract_percent <= HUNDRED:
        raise PositionError(tr("a contract percentage is above 0 and at most 100"))
    if p.entry_date and p.leave_date and p.leave_date < p.entry_date:
        raise PositionError(tr("the leave date is before the entry date"))
    if p.is_replacement and not p.is_plan:
        raise PositionError(tr("only a plan position replaces someone"))


Months = list[Decimal | None]


def rollup(
    positions: Iterable[Position], periods: Sequence[date]
) -> dict[tuple[int, int], dict[Measure, Months]]:
    """Headcount and FTE per line and month. A line with positions has a headcount in every
    month (0 once everyone has left); its FTE is blank in a month where none of the positions
    counted has a contract percentage."""
    by_line: dict[tuple[int, int], list[Position]] = defaultdict(list)
    for p in positions:
        by_line[p.line].append(p)
    out: dict[tuple[int, int], dict[Measure, Months]] = {}
    for line, members in by_line.items():
        heads: Months = []
        ftes: Months = []
        for period in periods:
            active = [p for p in members if p.counts(period)]
            heads.append(Decimal(len(active)))
            parts = [p.fte for p in active if p.fte is not None]
            ftes.append(sum(parts, Decimal(0)) if parts or not active else None)
        out[line] = {"headcount": heads, "fte": ftes}
    return out


@dataclass
class BuildUp:
    """Who comes and who goes in each month, as month-end headcounts show it: from the start of
    the year (the prior year's end) to its end, headcount changes by ``entering`` minus
    ``leaving``."""

    start: int  # counted at the end of the month before the year
    end: int  # counted at the end of the year's last month
    entering: list[int]  # positions counted where they weren't a month before
    new: list[int]  # of them: plan positions that aren't replacements
    replacements: list[int]  # of them: plan positions replacing a leaver
    leaving: list[int]  # positions no longer counted where they were a month before
    moving_in: list[int] = field(default_factory=list)  # of entering: from other cost centers
    moving_out: list[int] = field(default_factory=list)  # of leaving: to other cost centers


def build_up(positions: Iterable[Position], periods: Sequence[date]) -> BuildUp:
    """Moves between cost centers count as entering and leaving, and are named apart: they
    cancel out over the company, so they are neither new positions nor leavers to replace. A
    full transfer counts where the position was at the end of the year before, and moves in the
    first month."""
    n = len(periods)
    out = BuildUp(0, 0, [0] * n, [0] * n, [0] * n, [0] * n, [0] * n, [0] * n)
    before = periods[0] - timedelta(days=1)  # a day of the month before the year
    for p in positions:
        counted = [p.counts(before), *(p.counts(period) for period in periods)]
        if p.came_for_year:
            counted[0] = False
        if p.went_for_year:
            counted[1:] = [False] * n
        out.start += counted[0]
        out.end += counted[-1]
        for m in range(n):
            if counted[m + 1] and not counted[m]:
                out.entering[m] += 1
                if p.moved_in or p.came_for_year:
                    out.moving_in[m] += 1
                elif p.is_plan:
                    (out.replacements if p.is_replacement else out.new)[m] += 1
            elif counted[m] and not counted[m + 1]:
                out.leaving[m] += 1
                if p.moved_out or p.went_for_year:
                    out.moving_out[m] += 1
    return out


TransferKind = Literal["full", "during_year"]
TRANSFER_KINDS: tuple[TransferKind, ...] = ("full", "during_year")


def check_transfer(
    entry_date: date | None,
    leave_date: date | None,
    kind: TransferKind,
    starts: date | None,
    periods: Sequence[date],
    closed: int = 0,
) -> None:
    """A transfer as ADR 0021 allows it. A full transfer moves the position with its whole year;
    one during the year starts on the first of a month after the year's first and not in a
    forecast's closed months, and needs the person on the sending cost center the day before."""
    if kind == "full":
        if starts is not None:
            raise PositionError(tr("a full transfer has no start month"))
        return
    if starts is None:
        raise PositionError(tr("a transfer during the year needs its start month"))
    if starts.day != 1 or starts not in periods:
        raise PositionError(tr("a transfer starts on the first of a month of the fiscal year"))
    if starts == periods[0]:
        raise PositionError(tr("a transfer from the year's first month is a full transfer"))
    if periods.index(starts) < closed:
        raise PositionError(tr("{month} is closed in this forecast", month=month_year(starts)))
    if entry_date is not None and entry_date >= starts:
        raise PositionError(tr("the person enters after the transfer would start"))
    if leave_date is not None and leave_date < starts:
        raise PositionError(tr("the person leaves before the transfer would start"))
