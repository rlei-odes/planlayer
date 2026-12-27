"""What every sheet shares: the cost center sheet (``planning``), capacity (ADR 0013) and
workforce (ADR 0020). A cell with its row version, conflicts between edits, comparison columns,
the context a cost center's sheet is read and written in, an amount as typed, and the lock
trigger's refusal (D-19, ADR 0008, ADR 0010)."""

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from sqlalchemy import Connection, Engine, Row, select
from sqlalchemy.exc import DBAPIError

from planlayer.access import User
from planlayer.database_texts import from_database
from planlayer.domain.periods import QUARTERS, closed_months, quarter_months
from planlayer.domain.workflow import EDITABLE, Status
from planlayer.rounds import NotFoundError, RoundRef, fiscal_periods, not_open
from planlayer.store.schema import COST_CENTER, ENTITY, NO_ENTITY, member, planning_round, version
from planlayer.store.uow import Actor, unit_of_work
from planlayer.sync.common import ACTUALS_CODE
from planlayer.texts import joined, plural, tr
from planlayer.words import STATUS, month_year

MONTHS = 12
LOCKED_SQLSTATE = "PL001"  # raised by the lock trigger


class EditError(ValueError):
    """An edit that can't be applied as sent (bad value, unknown account, a form's rule)."""


class LockedError(Exception):
    """The cost center can't be edited in this round now."""


@dataclass
class Conflict:
    account_code: str
    month: int


class ConflictError(Exception):
    def __init__(self, conflicts: list[Conflict]) -> None:
        self.conflicts = conflicts
        super().__init__(
            plural(
                len(conflicts),
                "{count} cell changed by someone else",
                "{count} cells changed by someone else",
            )
        )


@dataclass
class Cell:
    value: Decimal | None
    row_version: int | None


@dataclass
class ComparisonColumn:
    kind: str
    label: str
    note: str | None = None  # the controller's note to planners
    # Actuals columns: the last month holding actuals, and whether months after it are missing,
    # as for the current year's actuals in a budget prepared mid-year. A projection: the last
    # month it counts as booked.
    actuals_until: date | None = None
    partial: bool = False


@dataclass
class SheetContext:
    round: RoundRef
    actuals_id: int
    cost_center_id: int
    cost_center_name: str
    entity_id: int
    status: Status
    lock_reason: str | None
    periods: list[date]
    prior_periods: list[date]

    @property
    def version_id(self) -> int:
        return self.round.version_id

    @property
    def closed(self) -> int:
        """How many months, from the year's first, are closed (ADR 0015)."""
        return closed_months(self.periods, self.round.actuals_through)

    @property
    def open_months(self) -> range:
        return range(self.closed, MONTHS)


def parse_decimal(
    value: str | None,
    what: str | None = None,
    *,
    precision: int = 18,
    scale: int = 2,
    places: bool = True,
    comma: bool = False,
    percent: bool = False,
    minimum: Decimal | None = None,
) -> Decimal | None:
    """A number the API takes as text (T-12), for a ``numeric(precision, scale)`` column; blank
    is None. ``comma``: a decimal comma reads as a point; ``percent``: a trailing % is dropped.
    Refused with ``EditError``, naming ``what``: not a number, more decimals than ``scale``
    (with ``places``), too large for the column, below ``minimum``."""
    if value is None or not value.strip():
        return None
    said = joined([what, ": "], "") if what else ""
    text = value.strip()
    if percent:
        text = text.removesuffix("%").strip()
    if comma:
        text = text.replace(",", ".")
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise EditError(tr("{said}not a number: {value}", said=said, value=repr(value))) from None
    if not number.is_finite():
        raise EditError(tr("{said}not a number: {value}", said=said, value=repr(value)))
    exponent = number.as_tuple().exponent
    if places and isinstance(exponent, int) and exponent < -scale:
        raise EditError(
            tr(
                "{said}{value} has more than {scale} decimal places",
                said=said,
                value=value,
                scale=scale,
            )
        )
    # As stored: Postgres rounds to the column's scale, half away from zero, which may carry
    # past its precision (999.99999 to 1000.0000).
    if not fits(number, precision, scale) or not fits(
        number.quantize(Decimal(10) ** -scale, ROUND_HALF_UP), precision, scale
    ):
        raise EditError(tr("{said}{value} is too large", said=said, value=value))
    if minimum is not None and number < minimum:
        raise EditError(
            tr("{said}{value} is below {minimum}", said=said, value=value, minimum=minimum)
        )
    return number


def parse_amount(value: str | None) -> Decimal | None:
    """An amount (T-12): two decimals at most. None is blank; an empty text is no amount."""
    if value is not None and not value.strip():
        raise EditError(tr("not a number: {value}", value=repr(value)))
    return parse_decimal(value)


def fits(value: Decimal, precision: int = 18, scale: int = 2) -> bool:
    """Whether a value fits a ``numeric(precision, scale)`` column: amounts are
    ``numeric(18, 2)`` (T-12), so fewer than 16 digits before the point."""
    return abs(value) < Decimal(10) ** (precision - scale)


def locked_error(e: DBAPIError) -> LockedError | None:
    if getattr(e.orig, "sqlstate", None) == LOCKED_SQLSTATE:
        return LockedError(from_database(e.orig))
    return None


@contextmanager
def lock_refusals() -> Iterator[None]:
    """A write the lock trigger refuses (a closed month, a submitted cost center) raises
    ``LockedError`` with the trigger's reason; any other database error as it is."""
    try:
        yield
    except DBAPIError as e:
        locked = locked_error(e)
        if locked is None:
            raise
        raise locked from None


def in_batch(engine: Engine, actor: Actor, work: Callable[[Connection], None]) -> str:
    """Run ``work`` in one transaction under a new change batch; returns the batch id."""
    batch_id = uuid.uuid4().hex
    with lock_refusals(), unit_of_work(engine, actor, batch_id) as conn:
        work(conn)
    return batch_id


def edit_months(
    grain: str, month: int | None, quarter: int | None, closed: int, periods: list[date], label: str
) -> list[int] | None:
    """The months an edit names: one month, or a quarter's three in a round planned by quarter
    (ADR 0015); None for the year, whose open months the sheet knows. A closed month of a
    forecast shows actuals and takes no edit."""
    if month is not None and quarter is not None:
        raise EditError(tr("an edit names a month or a quarter, not both"))
    if month is not None:
        if not 0 <= month < MONTHS:
            raise EditError(tr("month {month} out of range", month=month))
        if grain == "quarter":
            raise EditError(tr("this round is planned by quarter"))
        months = [month]
    elif quarter is not None:
        if not 0 <= quarter < QUARTERS:
            raise EditError(tr("quarter {quarter} out of range", quarter=quarter))
        if grain != "quarter":
            raise EditError(tr("this round is planned by month"))
        months = list(quarter_months(quarter))
    else:
        return None
    if months[0] < closed:
        raise EditError(
            tr(
                "{label}: {month} is closed in this forecast",
                label=label,
                month=month_year(periods[months[0]]),
            )
        )
    return months


# --- A sheet's cost center -----------------------------------------------------------------------


def sheet_cost_center(conn: Connection, cc_code: str, rights: dict[int, bool]) -> Row[Any]:
    """The leaf cost center a sheet shows. One the user may not read (``rights``, the sheet's
    own) is reported as not found, like a missing one."""
    cc = conn.execute(
        select(member).where(
            member.c.dim_id == COST_CENTER, member.c.code == cc_code, member.c.is_group.is_(False)
        )
    ).first()
    if cc is None or cc.member_id not in rights:
        raise NotFoundError(tr("cost center {code} not found", code=cc_code))
    return cc


def entity_id(conn: Connection, entity_code: str | None) -> int:
    """The member of a cost center's entity; one that names none has the "no entity" one."""
    return int(
        conn.execute(
            select(member.c.member_id).where(
                member.c.dim_id == ENTITY, member.c.code == (entity_code or NO_ENTITY)
            )
        ).scalar_one()
    )


def actuals_id(conn: Connection) -> int:
    """The actuals version; -1 before the first sync made it."""
    found = conn.execute(
        select(version.c.version_id).where(version.c.code == ACTUALS_CODE)
    ).scalar()
    return -1 if found is None else int(found)


def lock_reason(
    conn: Connection, actor: User, r: RoundRef, cc_id: int, may_write: bool
) -> tuple[Status, str | None]:
    """The cost center's status in the round, and why its sheet is read-only, or None when it
    takes edits. Controllers prepare a round in setup (ADR 0014)."""
    # Imported here: workflow builds on what the sheets share.
    from planlayer.workflow import enabled_members, status_of

    status = status_of(conn, r.version_id, cc_id)
    if r.status != "open" and not (r.status == "setup" and actor.is_controller):
        return status, not_open(r.status)
    if not enabled_members(conn, r.version_id).get(cc_id, False):
        return status, tr("the cost center is not enabled in this round")
    if status not in EDITABLE:
        return status, tr("the cost center is {status}", status=tr(STATUS[status]))
    if not may_write:
        return status, tr("you may only read this cost center")
    return status, None


# --- Another round's year, as its sheet shows it -------------------------------------------------


def version_year(conn: Connection, version_id: int, periods: list[date]) -> tuple[list[date], int]:
    """The months of a version's year and how many are closed: a round's own fiscal year with a
    forecast's closed months (ADR 0015); a version without a round (the actuals) over
    ``periods``, none closed."""
    found = conn.execute(
        select(planning_round.c.fiscal_year, planning_round.c.actuals_through).where(
            planning_round.c.version_id == version_id
        )
    ).first()
    if found is None:
        return periods, 0
    year = fiscal_periods(conn, found.fiscal_year)
    return year, closed_months(year, found.actuals_through)


def with_actuals[K](
    values: dict[K, list[Decimal | None]], actuals: dict[K, list[Decimal | None]], closed: int
) -> dict[K, list[Decimal | None]]:
    """A forecast's year as it reads: its ``closed`` months are the actuals, the rest its own
    values. Each line has MONTHS values; one missing on either side is blank."""
    blank: list[Decimal | None] = [None] * MONTHS
    return {
        key: (actuals.get(key, blank)[:closed] + values.get(key, blank)[closed:])
        for key in set(values) | set(actuals)
    }
