"""The change log of a round for controllers: every change of plan values, planned hours, FTE
or headcount and investments, one entry per change batch, read from the audit's change logs
(ADR 0005) and the investments' log (ADR 0028).

A batch is what one request wrote: a planner's edit, a paste, an undo, a round's carry-over, a
recalculation. Batches are listed newest first. A batch whose cells are all written by the app
from other inputs (personnel costs, cost forwarding, capacity credits) or by the system user is
*calculated*; one with any typed cell is *entered*. An investment's change lists the fields it
changed; one that only confirms, declines or reopens it is a *confirmation*. A controller sees
the cost centers whose values they read, with small groups of personnel costs hidden as on the
sheet (ADR 0022): the change logs' row-level security and the queries here apply the same
rules."""

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import (
    Connection,
    Date,
    Engine,
    Integer,
    Numeric,
    Subquery,
    Text,
    and_,
    case,
    cast,
    func,
    literal,
    select,
    tuple_,
    union_all,
)

from planlayer.access import User, reads_capacity, reads_cost_center, shows_pay_total
from planlayer.rounds import RoundError, get_round
from planlayer.store.schema import (
    COST_CENTER,
    FTE,
    app_user,
    capacity_change_log,
    capex_item,
    capex_log,
    capex_type,
    change_log,
    credit_account,
    forwarding,
    member,
    pay_account,
    workforce_change_log,
)
from planlayer.store.uow import SYSTEM_LOGIN, unit_of_work
from planlayer.texts import tr

Sheet = Literal["costs", "capacity", "workforce", "investments"]
Source = Literal["plan", "personnel", "forwarding", "credit", "confirmation"]
Kind = Literal["all", "entered", "calculated"]
Unit = Literal["amount", "hours", "fte", "headcount"]
FieldName = Literal[
    "name", "type", "priority", "start_month", "status", "project", "cost_center", "cash_out",
    "carried",
]  # fmt: skip

PAGE = 50
DETAIL_LINES = 500
CALCULATED: tuple[Source, ...] = ("personnel", "forwarding", "credit")


@dataclass
class Person:
    login: str
    name: str


@dataclass
class CostCenter:
    code: str
    name: str


@dataclass
class Batch:
    batch_id: str
    at: datetime
    actor: Person
    sheets: list[Sheet]
    sources: list[Source]
    cost_centers: list[CostCenter]  # the first three, by code
    cost_center_count: int
    cells: int
    cleared: int  # cells blanked
    calculated: bool


@dataclass
class Page:
    batches: list[Batch]
    counts: dict[Kind, int]
    cursor: str | None  # the next page's; None: the last page
    users: list[Person]  # who changed anything in the round, for the filter
    cost_centers: list[CostCenter]  # where anything changed, for the filter


@dataclass
class FieldChange:
    """One field of an investment a batch changed, before and after as stored: text, a code, a
    month (ISO date) or an amount."""

    field: FieldName
    before: str | None
    after: str | None


@dataclass
class Line:
    sheet: Sheet
    cost_center: CostCenter
    code: str
    name: str
    unit: Unit
    source: Source
    months: list[date]  # the months changed
    # Amounts and hours: the changed months' sum; FTE and headcount: the last changed month.
    before: Decimal | None
    after: Decimal | None
    fields: list[FieldChange] = field(default_factory=list)  # investments: what else changed


@dataclass
class Detail:
    batch_id: str
    lines: list[Line]
    total_lines: int  # more than ``lines`` when the batch is too large to list whole


SHEETS: tuple[Sheet, ...] = ("costs", "capacity", "workforce", "investments")
SOURCES: tuple[Source, ...] = ("plan", "personnel", "forwarding", "credit", "confirmation")
# An investment's columns that a confirmation, decline or reopening writes, and those any write
# touches.
STATUS_KEYS = ("status", "status_by", "status_at")
META_KEYS = ("row_version", "changed_at", "changed_by")


def _without(column: Any, keys: tuple[str, ...]) -> Any:
    for k in keys:
        column = column.op("-")(literal(k))
    return column


def _rows(version_id: int) -> Subquery:
    """Every logged cell of the round as one relation: batch, time, actor, sheet, cost center,
    operation, source, line and unit."""
    c, h, w = change_log, capacity_change_log, workforce_change_log
    forwarded = (
        select(forwarding.c.charge_account_id)
        .where(forwarding.c.version_id == version_id)
        .union(select(forwarding.c.credit_account_id).where(forwarding.c.version_id == version_id))
    )
    paid = select(pay_account.c.account_id).where(pay_account.c.version_id == version_id)
    source = case(
        (c.c.dim_account.in_(select(credit_account.c.account_id)), "credit"),
        (c.c.dim_account.in_(forwarded), "forwarding"),
        (c.c.dim_account.in_(paid), "personnel"),
        else_="plan",
    )
    none = literal(None, Integer)
    x = capex_log
    confirmation = and_(
        x.c.target == "capex_item",
        x.c.op == "UPDATE",
        _without(x.c.old, STATUS_KEYS + META_KEYS) == _without(x.c.new, STATUS_KEYS + META_KEYS),
    )
    return union_all(
        select(
            c.c.id,
            c.c.batch_id,
            c.c.at,
            c.c.actor,
            literal("costs").label("sheet"),
            c.c.dim_cost_center.label("cost_center_id"),
            c.c.op,
            source.label("source"),
            c.c.dim_account.label("line_a"),
            none.label("line_b"),
            literal("amount").label("unit"),
            c.c.period,
            c.c.old_amount,
            c.c.new_amount,
        ).where(
            c.c.version_id == version_id,
            reads_cost_center(c.c.dim_cost_center),
            shows_pay_total(c.c.version_id, c.c.dim_cost_center, c.c.dim_account),
        ),
        select(
            h.c.id,
            h.c.batch_id,
            h.c.at,
            h.c.actor,
            literal("capacity"),
            h.c.dim_cost_center,
            h.c.op,
            literal("plan"),
            h.c.dim_work_center,
            h.c.dim_activity_type,
            literal("hours"),
            h.c.period,
            h.c.old_amount,
            h.c.new_amount,
        ).where(h.c.version_id == version_id, reads_capacity(h.c.dim_cost_center)),
        select(
            w.c.id,
            w.c.batch_id,
            w.c.at,
            w.c.actor,
            literal("workforce"),
            w.c.dim_cost_center,
            w.c.op,
            literal("plan"),
            w.c.dim_staff_type,
            w.c.dim_staff_category,
            case((w.c.measure_id == FTE, "fte"), else_="headcount"),
            w.c.period,
            w.c.old_amount,
            w.c.new_amount,
        ).where(w.c.version_id == version_id, reads_cost_center(w.c.dim_cost_center)),
        select(
            x.c.id,
            x.c.batch_id,
            x.c.at,
            x.c.actor,
            literal("investments"),
            x.c.cost_center_id,
            x.c.op,
            case((confirmation, "confirmation"), else_="plan"),
            x.c.item_id,
            none,
            literal("amount"),
            cast(func.coalesce(x.c.new, x.c.old).op("->>")("period"), Date),
            cast(x.c.old.op("->>")("amount"), Numeric),
            cast(x.c.new.op("->>")("amount"), Numeric),
        ).where(
            x.c.version_id == version_id,
            x.c.cost_center_id.is_not(None),
            reads_cost_center(x.c.cost_center_id),
        ),
    ).subquery("logged")


def _cursor(at: datetime, batch_id: str) -> str:
    return f"{at.isoformat()}|{batch_id}"


def history(
    engine: Engine,
    user: User,
    code: str,
    *,
    kind: Kind = "all",
    sheet: Sheet | None = None,
    actor: str | None = None,
    cost_center: str | None = None,
    cursor: str | None = None,
) -> Page:
    """A page of the round's change batches, newest first, with the filters applied."""
    user.require_controller()
    with unit_of_work(engine, user) as conn:
        r = get_round(conn, code)
        rows = _rows(r.version_id)
        cc = member.alias("cc")
        logged = rows.c
        where = []
        if sheet is not None:
            where.append(logged.sheet == sheet)
        if actor is not None:
            where.append(logged.actor == actor)
        if cost_center is not None:
            where.append(cc.c.code == cost_center)
        entered = func.bool_or(
            and_(logged.source.in_(("plan", "confirmation")), logged.actor != SYSTEM_LOGIN)
        ).label("entered")
        batches = (
            select(
                logged.batch_id,
                func.max(logged.at).label("at"),
                func.min(logged.actor).label("actor"),
                func.array_agg(func.distinct(logged.sheet)).label("sheets"),
                func.array_agg(func.distinct(logged.source)).label("sources"),
                func.array_agg(func.distinct(cc.c.code)).label("codes"),
                func.count().label("cells"),
                func.count().filter(logged.op == "DELETE").label("cleared"),
                entered,
            )
            .select_from(rows)
            .join(cc, cc.c.member_id == logged.cost_center_id)
            .where(*where)
            .group_by(logged.batch_id)
            .subquery("batches")
        )
        b = batches.c
        counts_row = conn.execute(
            select(
                func.count(),
                func.count().filter(b.entered),
                func.count().filter(~b.entered),
            )
        ).one()
        counts: dict[Kind, int] = {
            "all": counts_row[0],
            "entered": counts_row[1],
            "calculated": counts_row[2],
        }
        query = select(batches)
        if kind == "entered":
            query = query.where(b.entered)
        elif kind == "calculated":
            query = query.where(~b.entered)
        if cursor:
            at_text, _, last_id = cursor.partition("|")
            try:
                at = datetime.fromisoformat(at_text)
            except ValueError:
                raise RoundError(tr("not a page of this list")) from None
            query = query.where(tuple_(b.at, b.batch_id) < tuple_(literal(at), last_id))
        found = conn.execute(query.order_by(b.at.desc(), b.batch_id.desc()).limit(PAGE + 1)).all()
        more = len(found) > PAGE
        found = found[:PAGE]
        names = dict(
            conn.execute(
                select(member.c.code, member.c.name).where(
                    member.c.dim_id == COST_CENTER,
                    member.c.code.in_({c for row in found for c in row.codes}),
                )
            ).all()
        )
        people = dict(conn.execute(select(app_user.c.login, app_user.c.display_name)).all())
        users = sorted(
            {
                a
                for (a,) in conn.execute(select(func.distinct(logged.actor)).select_from(rows))
                if a
            },
            key=lambda a: str(people.get(a) or a).lower(),
        )
        changed = conn.execute(
            select(func.distinct(cc.c.code), cc.c.name)
            .select_from(rows)
            .join(cc, cc.c.member_id == logged.cost_center_id)
            .order_by(cc.c.code)
        ).all()
    return Page(
        [
            Batch(
                row.batch_id,
                row.at,
                Person(row.actor or SYSTEM_LOGIN, people.get(row.actor, row.actor or "System")),
                sorted(row.sheets, key=SHEETS.index),
                sorted(row.sources, key=SOURCES.index),
                [CostCenter(c, names.get(c, c)) for c in sorted(row.codes)[:3]],
                len(row.codes),
                row.cells,
                row.cleared,
                not row.entered,
            )
            for row in found
        ],
        counts,
        _cursor(found[-1].at, found[-1].batch_id) if more else None,
        [Person(a, people.get(a, a)) for a in users],
        [CostCenter(c, n) for c, n in changed],
    )


def batch_detail(
    engine: Engine, user: User, code: str, batch_id: str, cost_center: str | None = None
) -> Detail:
    """What one batch changed, per cost center and line."""
    user.require_controller()
    with unit_of_work(engine, user) as conn:
        r = get_round(conn, code)
        rows = _rows(r.version_id)
        logged = rows.c
        cc, a, b = member.alias("cc"), member.alias("a"), member.alias("b")
        query = (
            select(
                logged.sheet,
                cc.c.code,
                cc.c.name,
                a.c.code,
                a.c.name,
                b.c.code,
                b.c.name,
                logged.unit,
                logged.source,
                logged.period,
                logged.old_amount,
                logged.new_amount,
            )
            .select_from(rows)
            .join(cc, cc.c.member_id == logged.cost_center_id)
            .join(a, a.c.member_id == logged.line_a)
            .outerjoin(b, b.c.member_id == logged.line_b)
            .where(logged.batch_id == batch_id, logged.sheet != "investments")
            .order_by(logged.id)
        )
        if cost_center is not None:
            query = query.where(cc.c.code == cost_center)
        cells = conn.execute(query).all()
        invested = _investment_lines(conn, r.version_id, batch_id, cost_center)
    # A cell may be written twice in a batch (a value, then a follow-up): first old, last new.
    lines: dict[tuple[str, int, str, str], _Line] = {}
    for (
        sheet,
        cc_code,
        cc_name,
        a_code,
        a_name,
        b_code,
        b_name,
        unit,
        source,
        period,
        old,
        new,
    ) in cells:
        code = a_code if b_code is None else f"{a_code} · {b_code}"
        name = a_name if b_name is None else f"{a_name} · {b_name}"
        key = (cc_code, SHEETS.index(sheet), code, unit)
        if key not in lines:
            lines[key] = _Line(
                Line(sheet, CostCenter(cc_code, cc_name), code, name, unit, source, [], None, None)
            )
        lines[key].add(period, old, new)
    out = sorted(
        [lines[k].done() for k in sorted(lines)] + invested,
        key=lambda line: (line.cost_center.code, SHEETS.index(line.sheet)),
    )
    return Detail(batch_id, out[:DETAIL_LINES], len(out))


# An investment's fields as the Log page names them, with the log's key for each.
ITEM_FIELDS: tuple[tuple[FieldName, str], ...] = (
    ("name", "name"),
    ("type", "type_id"),
    ("priority", "priority"),
    ("start_month", "start_month"),
    ("status", "status"),
    ("project", "project_id"),
    ("cost_center", "cost_center_id"),
)


def _investment_lines(
    conn: Connection, version_id: int, batch_id: str, cost_center: str | None
) -> list[Line]:
    """One line per investment the batch changed: its amount before and after, the cash-out
    months changed, and each other field that changed. Entries of cost centers the user doesn't
    read are left out, as on ``capex_log``'s read policy."""
    x = capex_log
    query = (
        # As text: JSON numbers parsed as Decimal, never as floats (T-12).
        select(
            x.c.target, x.c.item_id, x.c.cost_center_id, cast(x.c.old, Text), cast(x.c.new, Text)
        )
        .where(
            x.c.version_id == version_id,
            x.c.batch_id == batch_id,
            x.c.cost_center_id.is_not(None),
            reads_cost_center(x.c.cost_center_id),
        )
        .order_by(x.c.id)
    )
    if cost_center is not None:
        query = query.where(
            x.c.cost_center_id.in_(
                select(member.c.member_id).where(
                    member.c.dim_id == COST_CENTER, member.c.code == cost_center
                )
            )
        )
    found = conn.execute(query).all()
    if not found:
        return []
    items: dict[int, _Investment] = {}
    for target, item_id, cc_id, old, new in found:
        inv = items.setdefault(item_id, _Investment(cc_id))
        inv.add(target, _json(old), _json(new))
    ids = {i for inv in items.values() for i in inv.ids()} | set(items)
    names = dict(
        conn.execute(
            select(capex_item.c.item_id, capex_item.c.name).where(capex_item.c.item_id.in_(ids))
        ).all()
    )
    for inv in items.values():
        names = {**inv.names(), **names}
    types = dict(conn.execute(select(capex_type.c.type_id, capex_type.c.name)).all())
    ccs = {
        member_id: (code, name)
        for member_id, code, name in conn.execute(
            select(member.c.member_id, member.c.code, member.c.name).where(
                member.c.member_id.in_({c for inv in items.values() for c in inv.cost_centers()})
            )
        )
    }
    out = []
    for item_id, inv in items.items():
        code, name = ccs[inv.cost_center_id]
        out.append(
            Line(
                "investments",
                CostCenter(code, name),
                "",
                names.get(item_id) or f"#{item_id}",
                "amount",
                "confirmation" if inv.confirmation() else "plan",
                inv.months(),
                *inv.amounts(),
                inv.fields(names, types, {k: c for k, (c, _) in ccs.items()}),
            )
        )
    return out


def _json(text: str | None) -> dict[str, Any] | None:
    if text is None:
        return None
    row: dict[str, Any] = json.loads(text, parse_float=Decimal)
    return row


def _text(value: object) -> str | None:
    return None if value is None else str(value)


@dataclass
class _Investment:
    """What one batch did to an investment: its row first and last, its cash out per month."""

    cost_center_id: int
    first: dict[str, Any] | None = None  # the row before the batch; None: it didn't exist
    last: dict[str, Any] | None = None  # after
    seen: bool = False  # the batch wrote the investment's row
    cash: dict[str, tuple[Decimal | None, Decimal | None]] = field(default_factory=dict)
    carried: tuple[str | None, str | None] | None = None

    def add(self, target: str, old: dict[str, Any] | None, new: dict[str, Any] | None) -> None:
        match target:
            case "capex_item":
                if not self.seen:
                    self.first, self.seen = old, True
                self.last = new
                if new is not None:
                    self.cost_center_id = new["cost_center_id"]
            case "capex_cash_out":
                row = new or old or {}
                month = str(row["period"])
                before = self.cash.get(month, (_amount(old), None))[0]
                self.cash[month] = (before, _amount(new))
            case "carry":
                was = self.carried[0] if self.carried else _text((old or {}).get("decision"))
                self.carried = (was, _text((new or {}).get("decision")))

    def ids(self) -> set[int]:
        """The projects the investment's rows name."""
        return {
            row["project_id"]
            for row in (self.first, self.last)
            if row is not None and row.get("project_id") is not None
        }

    def cost_centers(self) -> set[int]:
        return {self.cost_center_id} | {
            row["cost_center_id"] for row in (self.first, self.last) if row is not None
        }

    def names(self) -> dict[int, str]:
        """The investment's name as the log tells it, for one deleted since."""
        row = self.last or self.first
        return {row["item_id"]: row["name"]} if row is not None else {}

    def months(self) -> list[date]:
        return sorted(date.fromisoformat(m) for m in self.cash)

    def amounts(self) -> tuple[Decimal | None, Decimal | None]:
        if not self.seen:
            return None, None
        return (
            None if self.first is None else _amount(self.first),
            None if self.last is None else _amount(self.last),
        )

    def confirmation(self) -> bool:
        """Only the confirmation changed: a confirm, decline or reopen."""
        if not self.seen or self.first is None or self.last is None or self.cash:
            return False
        keys = set(self.first) | set(self.last)
        changed = {k for k in keys if self.first.get(k) != self.last.get(k)}
        return bool(changed) and changed <= set(STATUS_KEYS + META_KEYS) and ("status" in changed)

    def fields(
        self, names: dict[int, str], types: dict[int, str], codes: dict[int, str]
    ) -> list[FieldChange]:
        out = []
        if self.seen and self.first is not None and self.last is not None:
            lookups: dict[str, dict[int, str]] = {
                "type_id": types,
                "project_id": names,
                "cost_center_id": codes,
            }
            for name, key in ITEM_FIELDS:
                before, after = self.first.get(key), self.last.get(key)
                if before == after:
                    continue
                lookup = lookups.get(key)

                def show(v: object, lookup: dict[int, str] | None = lookup) -> str | None:
                    if v is None:
                        return None
                    return str(v) if lookup is None else lookup.get(int(str(v)), f"#{v}")

                out.append(FieldChange(name, show(before), show(after)))
        if self.cash:
            out.append(
                FieldChange(
                    "cash_out",
                    _text(_sum(b for b, _ in self.cash.values())),
                    _text(_sum(a for _, a in self.cash.values())),
                )
            )
        if self.carried is not None:
            out.append(FieldChange("carried", *self.carried))
        return out


def _amount(row: dict[str, Any] | None) -> Decimal | None:
    value = None if row is None else row.get("amount")
    return None if value is None else Decimal(value)


@dataclass
class _Line:
    line: Line
    cells: dict[date, tuple[Decimal | None, Decimal | None]] = field(default_factory=dict)

    def add(self, month: date, old: Decimal | None, new: Decimal | None) -> None:
        first = self.cells.get(month, (old, new))[0]
        self.cells[month] = (first, new)

    def done(self) -> Line:
        line = self.line
        line.months = sorted(self.cells)
        if line.unit in ("fte", "headcount"):
            line.before, line.after = self.cells[line.months[-1]]
        else:
            line.before = _sum(o for o, _ in self.cells.values())
            line.after = _sum(n for _, n in self.cells.values())
        return line


def _sum(values: Iterable[Decimal | None]) -> Decimal | None:
    """Blank when every value is blank; otherwise the sum with blanks as nothing."""
    known = [v for v in values if v is not None]
    return sum(known, Decimal(0)) if known else None
