"""Undo on the investments list (ADR 0028, as ADR 0010 for sheets): one of the user's own change
batches of a round's investments taken back, as a new batch, which redoes it when undone.

The batch is read from ``capex_log``: each investment's row and cash-out month as it was before
the batch and after it. Nothing is undone, and a conflict is raised, when any of them no longer
holds what the batch left: someone changed it since. Undo writes with the user's own rights, so
the round's locks, the cost center's write rights and the investments' rules apply as to any
change. A confirmation comes back only for a user who confirms the cost center; otherwise the
investment stays open, as after any change. Notes and goal links deleted with an investment are
not in the log and don't come back with it; decisions on last year's investments (taken over)
are not undone here.
"""

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Connection,
    Date,
    DateTime,
    Engine,
    Numeric,
    Text,
    cast,
    delete,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert

from planlayer.access import User
from planlayer.capex.common import CapexError
from planlayer.capex.items import _confirms, _writing
from planlayer.rounds import NotFoundError
from planlayer.sheet import Conflict, ConflictError
from planlayer.store.schema import capex_cash_out, capex_item, capex_log
from planlayer.store.uow import system_rights
from planlayer.texts import tr

META = ("row_version", "changed_at", "changed_by")
STATUS = ("status", "status_by", "status_at")
CONTENT = ("name", "type_id", "priority", "start_month", "amount", "kind", "project_id",
           "cost_center_id")  # fmt: skip


def _json(text: str | None) -> dict[str, Any] | None:
    """A logged or current row; numbers as Decimal, never floats (T-12)."""
    if text is None:
        return None
    row: dict[str, Any] = json.loads(text, parse_float=Decimal)
    return row


def _bare(row: dict[str, Any] | None) -> dict[str, Any] | None:
    return None if row is None else {k: v for k, v in row.items() if k not in META}


def _typed(row: dict[str, Any]) -> dict[str, Any]:
    """A logged row's values as the table's columns take them."""
    out: dict[str, Any] = {}
    for column in capex_item.c:
        if column.name not in row:
            continue
        value = row[column.name]
        if value is not None and isinstance(column.type, DateTime):
            value = datetime.fromisoformat(value)
        elif value is not None and isinstance(column.type, Date):
            value = date.fromisoformat(value)
        elif value is not None and isinstance(column.type, Numeric):
            value = Decimal(value)
        out[column.name] = value
    return out


@dataclass
class _Item:
    first: dict[str, Any] | None = None  # before the batch; None: the batch added it
    last: dict[str, Any] | None = None  # after; None: the batch deleted it
    seen: bool = False
    cash: dict[date, tuple[Decimal | None, Decimal | None]] = field(default_factory=dict)


def _batch(conn: Connection, user: User, version_id: int, batch_id: str) -> dict[int, _Item]:
    """The user's own batch, read whole whatever the log's read rule would show."""
    log = capex_log
    with system_rights(conn, actor=user.login):
        rows = conn.execute(
            select(log.c.target, log.c.item_id, cast(log.c.old, Text), cast(log.c.new, Text))
            .where(
                log.c.batch_id == batch_id,
                log.c.actor == user.login,
                log.c.version_id == version_id,
            )
            .order_by(log.c.id)
        ).all()
    if not rows:
        raise NotFoundError(tr("no change of yours to undo in this round's investments"))
    items: dict[int, _Item] = {}
    for target, item_id, old_text, new_text in rows:
        old, new = _json(old_text), _json(new_text)
        item = items.setdefault(item_id, _Item())
        match target:
            case "capex_item":
                if not item.seen:
                    item.first, item.seen = old, True
                item.last = new
            case "capex_cash_out":
                period = date.fromisoformat((new or old or {})["period"])
                before = item.cash.get(period, (_amount(old), None))[0]
                item.cash[period] = (before, _amount(new))
            case _:
                raise CapexError(
                    tr(
                        "taking over last year's investments isn't undone here: change the "
                        "decision on the Taken over tab"
                    )
                )
    return items


def _amount(row: dict[str, Any] | None) -> Decimal | None:
    value = None if row is None else row.get("amount")
    return None if value is None else Decimal(value)


def _conflicts(conn: Connection, items: dict[int, _Item]) -> list[Conflict]:
    """The investments that no longer hold what the batch left them."""
    current = {
        item_id: _json(text)
        for item_id, text in conn.execute(
            select(
                capex_item.c.item_id, cast(func.to_jsonb(capex_item.table_valued()), Text)
            ).where(capex_item.c.item_id.in_(list(items)))
        )
    }
    cash = {
        (item_id, period): amount
        for item_id, period, amount in conn.execute(
            select(
                capex_cash_out.c.item_id, capex_cash_out.c.period, capex_cash_out.c.amount
            ).where(capex_cash_out.c.item_id.in_(list(items)))
        )
    }
    out = []
    for item_id, item in items.items():
        now = current.get(item_id)
        changed = item.seen and _bare(now) != _bare(item.last)
        changed = changed or any(
            cash.get((item_id, p)) != after
            for p, (_, after) in item.cash.items()
            if not (item.seen and item.last is None)  # deleted with its investment
        )
        if changed:
            name = (now or item.last or item.first or {}).get("name") or f"#{item_id}"
            out.append(Conflict(str(name), 0))
    return out


def undo(engine: Engine, user: User, code: str, batch_id: str, new_batch: str) -> None:
    """Take back one of the user's change batches of the round's investments, as ``new_batch``."""
    with _writing(engine, user, code, new_batch) as (conn, r):
        items = _batch(conn, user, r.version_id, batch_id)
        if conflicts := _conflicts(conn, items):
            raise ConflictError(conflicts)
        confirms = _confirms(conn, user)

        def status(before: dict[str, Any]) -> dict[str, Any]:
            """The confirmation the investment had, where the user may give it back."""
            if before.get("status") in (None, "open") or before["cost_center_id"] in confirms:
                return {k: _typed(before).get(k) for k in STATUS}
            return {"status": "open", "status_by": None, "status_at": None}

        # Deleted by the batch: back, large projects before their lines.
        deleted = [i for i in items.values() if i.seen and i.first and i.last is None]
        for item in sorted(deleted, key=lambda i: (i.first or {}).get("kind") != "project"):
            before = item.first or {}
            row = {k: v for k, v in _typed(before).items() if k not in META + STATUS}
            conn.execute(
                insert(capex_item).values(
                    **row, **status(before), changed_by=user.login, changed_at=func.now()
                )
            )
        # Changed by the batch: their fields back.
        for item_id, item in items.items():
            if not (item.seen and item.first and item.last):
                continue
            before = item.first
            values = {k: v for k, v in _typed(before).items() if k in CONTENT}
            if before.get("status") != item.last.get("status"):
                values |= status(before)
            conn.execute(
                update(capex_item)
                .where(capex_item.c.item_id == item_id)
                .values(**values, changed_by=user.login)
            )
        # Added by the batch: gone again, after the changes (a project's delete takes its lines).
        added = [item_id for item_id, i in items.items() if i.seen and i.first is None]
        if added:
            conn.execute(delete(capex_item).where(capex_item.c.item_id.in_(added)))
        # Cash out as it was, for the investments that are still there.
        for item_id, item in items.items():
            if item_id in added:
                continue
            for period, (was, _) in item.cash.items():
                if was is None:
                    conn.execute(
                        delete(capex_cash_out).where(
                            capex_cash_out.c.item_id == item_id, capex_cash_out.c.period == period
                        )
                    )
                    continue
                stmt = pg_insert(capex_cash_out).values(item_id=item_id, period=period, amount=was)
                conn.execute(
                    stmt.on_conflict_do_update(
                        index_elements=["item_id", "period"], set_={"amount": was}
                    )
                )
