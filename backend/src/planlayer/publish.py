"""Publishing a round's plan values (ADR 0011): files, preview and run into ``planlayer_out``.

A run replaces the round's rows in the output with exactly the selected scope: the approved
cost centers only, or the whole round. The preview compares those rows by key with what the
output holds and lists rows added, changed and removed; it carries a fingerprint of both sides,
and a run refuses when the fingerprint no longer matches, so it does exactly what was previewed.

The output may live in another database, so a run is two transactions: the output is replaced,
then the run is recorded in the app store. Repeating a run is harmless. Values are published
natural-positive in ``amount``, and in ``amount_signed`` with the installation's sign convention
for each account's role (ADR 0019).

A forecast's closed months go out as its actuals at the moment of the run, marked ``origin``
``actual``; its own values are ``plan`` (ADR 0015). The sum over a version is its full year.
"""

import csv
import hashlib
import io
import zipfile
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal

import pyarrow as pa
import pyarrow.parquet as pq
from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    ColumnElement,
    Connection,
    Date,
    DateTime,
    Engine,
    Integer,
    Numeric,
    SmallInteger,
    Table,
    delete,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert

from planlayer.access import User
from planlayer.capex.published import CashOutRow, InvestmentRow, capex_types, published_rows
from planlayer.domain.signs import signed
from planlayer.rounds import RoundRef, closed_periods, get_round, module_accounts
from planlayer.sales.published import SalesKey, SalesRow, sales_records, sales_rows
from planlayer.signs import account_roles, convention
from planlayer.store.output import (
    LEVELS,
    dim_account,
    dim_activity_type,
    dim_business_line,
    dim_capex_type,
    dim_cost_center,
    dim_country,
    dim_customer,
    dim_entity,
    dim_product,
    dim_staff_category,
    dim_staff_type,
    dim_version,
    dim_work_center,
    ensure,
    fact_plan_capacity,
    fact_plan_capex,
    fact_plan_cash_out,
    fact_plan_cost_center,
    fact_plan_sales,
    fact_plan_workforce,
)
from planlayer.store.schema import (
    ACCOUNT,
    ACTIVITY_TYPE,
    AMOUNT,
    BASE_LAYER,
    BUSINESS_LINE,
    COST_CENTER,
    COUNTRY,
    CUSTOMER,
    ENTITY,
    FTE,
    H_ACCOUNT,
    H_BUSINESS_LINE,
    H_COST_CENTER,
    H_COUNTRY,
    H_PRODUCT,
    HEADCOUNT,
    HOURS,
    MODULE_CAPACITY,
    MODULE_COST_CENTER,
    MODULE_WORKFORCE,
    PRODUCT,
    STAFF_CATEGORY,
    STAFF_TYPE,
    WORK_CENTER,
    credit_account,
    fact_capacity,
    fact_cost_center,
    fact_workforce,
    forwarding_account,
    hier_edge,
    member,
    pay_account,
    publish_run,
    round_member,
    round_module,
    version,
    workflow_status,
)
from planlayer.store.uow import system_rights, unit_of_work
from planlayer.texts import plural, tr

Scope = Literal["approved", "all"]
Key = tuple[date, str, str, str, str]  # period, entity, cost center, account, measure
MEASURE = "amount"
COLUMNS = (
    "version_code",
    "fiscal_year",
    "period",
    "entity_code",
    "cost_center_code",
    "account_code",
    "measure",
    "amount",
    "status",
    "origin",
    "amount_signed",
)
Origin = Literal["plan", "actual"]


class PublishError(ValueError):
    """A publish that can't run as asked; nothing was written."""


@dataclass(frozen=True)
class OutRow:
    key: Key
    amount: Decimal
    status: str
    origin: Origin = "plan"
    signed: Decimal | None = None  # with the sign convention (ADR 0019)


def _planned(column: Column[int], version_id: int, module: str) -> ColumnElement[bool]:
    """``column``'s cost center is planned in the round, in ``module``. Values on cost centers
    the round doesn't plan stay in the app store, read only, but aren't published: a forecast
    publishes no actuals for them either."""
    return column.in_(
        select(round_member.c.member_id).where(
            round_member.c.version_id == version_id,
            round_member.c.module == module,
            round_member.c.enabled.is_(True),
        )
    )


def _plan_rows(
    conn: Connection, user: User, code: str, scope: Scope
) -> tuple[RoundRef, list[OutRow]]:
    """The round's plan values in the scope, as the output will hold them."""
    user.require_controller()
    f, e, cc, acc = fact_cost_center, member.alias("e"), member.alias("cc"), member.alias("acc")
    r = get_round(conn, code)
    # No total over fewer people than the minimum leaves Planlayer (ADR 0022). Imported
    # here: personnel costs build on planning.
    from planlayer.personnel import small_groups

    small = small_groups(conn, r.version_id)
    if small:
        raise PublishError(
            plural(
                len(small),
                "{count} cost center has personnel costs of fewer people than the minimum; "
                "HR charges them to other cost centers before the round is published",
                "{count} cost centers have personnel costs of fewer people than the minimum; "
                "HR charges them to other cost centers before the round is published",
            )
        )
    status = func.coalesce(workflow_status.c.status, "not_started")
    query = (
        select(f.c.period, e.c.code, cc.c.code, acc.c.code, f.c.amount, status)
        .join(e, e.c.member_id == f.c.dim_entity)
        .join(cc, cc.c.member_id == f.c.dim_cost_center)
        .join(acc, acc.c.member_id == f.c.dim_account)
        .outerjoin(
            workflow_status,
            (workflow_status.c.version_id == f.c.version_id)
            & (workflow_status.c.module == MODULE_COST_CENTER)
            & (workflow_status.c.unit_id == f.c.dim_cost_center),
        )
        .where(
            f.c.version_id == r.version_id,
            f.c.layer_id == BASE_LAYER,
            f.c.measure_id == AMOUNT,
            _planned(f.c.dim_cost_center, r.version_id, MODULE_COST_CENTER),
        )
    )
    closed = closed_periods(conn, r)
    if closed:
        query = query.where(f.c.period > closed[-1])
    if scope == "approved":
        query = query.where(workflow_status.c.status == "approved")
    rows = [
        OutRow((p, ent, c, a, MEASURE), amount, s)
        for p, ent, c, a, amount, s in conn.execute(query)
    ]
    if closed:
        rows += _actual_rows(conn, r, closed, scope)
    roles, sign = account_roles(conn), convention(conn)
    rows = sorted(
        (
            replace(row, signed=signed(row.amount, roles.get(row.key[3], "cost"), sign))
            for row in rows
        ),
        key=lambda row: row.key,
    )
    return r, rows


def _actual_rows(conn: Connection, r: RoundRef, closed: list[date], scope: Scope) -> list[OutRow]:
    """A forecast's closed months: the actuals of the cost centers it plans, on the accounts of
    the module's groups."""
    f, e, cc, acc = fact_cost_center, member.alias("e"), member.alias("cc"), member.alias("acc")
    status = func.coalesce(workflow_status.c.status, "not_started")
    query = (
        select(f.c.period, e.c.code, cc.c.code, acc.c.code, f.c.amount, status)
        .join(e, e.c.member_id == f.c.dim_entity)
        .join(cc, cc.c.member_id == f.c.dim_cost_center)
        .join(acc, acc.c.member_id == f.c.dim_account)
        .join(version, version.c.version_id == f.c.version_id)
        .outerjoin(
            workflow_status,
            (workflow_status.c.version_id == r.version_id)
            & (workflow_status.c.module == MODULE_COST_CENTER)
            & (workflow_status.c.unit_id == f.c.dim_cost_center),
        )
        .where(
            version.c.kind == "actuals",
            f.c.layer_id == BASE_LAYER,
            f.c.measure_id == AMOUNT,
            f.c.period.in_(closed),
            _planned(f.c.dim_cost_center, r.version_id, MODULE_COST_CENTER),
        )
    )
    if scope == "approved":
        query = query.where(workflow_status.c.status == "approved")
    # Only the accounts cost center planning plans (ADR 0038), so plan and actual months of the
    # year cover the same accounts: the module's groups, and the accounts a calculation writes
    # (credits, forwardings, personnel costs), as on the sheet.
    module = module_accounts(conn, r.version_id)
    if module is not None:
        written = set(conn.execute(select(credit_account.c.account_id)).scalars())
        for t in (forwarding_account, pay_account):
            written |= set(
                conn.execute(select(t.c.account_id).where(t.c.version_id == r.version_id)).scalars()
            )
        query = query.where(f.c.dim_account.in_(module | written))
    return [
        OutRow((p, ent, c, a, MEASURE), amount, s, "actual")
        for p, ent, c, a, amount, s in conn.execute(query)
    ]


PUBLISH_LOCK = 2044  # advisory lock class, on the output's database: one publish run at a time

Published = dict[Key, tuple[Decimal, str, str, Decimal | None]]  # amount, status, origin, signed


def _published(conn: Connection, schema: str, version_code: str) -> Published:
    t = fact_plan_cost_center
    return {
        (p, ent, c, a, m): (amount, s, o, sg)
        for p, ent, c, a, m, amount, s, o, sg in conn.execute(
            select(
                t.c.period,
                t.c.entity_code,
                t.c.cost_center_code,
                t.c.account_code,
                t.c.measure,
                t.c.amount,
                t.c.status,
                t.c.origin,
                t.c.amount_signed,
            ).where(t.c.version_code == version_code)
        )
    }


def _fingerprint(rows: list[OutRow], current: Published) -> str:
    h = hashlib.sha256()
    for row in rows:
        h.update(f"+{row.key}|{row.amount}|{row.status}|{row.origin}|{row.signed}\n".encode())
    for key in sorted(current):
        amount, status, origin, sign = current[key]
        h.update(f"={key}|{amount}|{status}|{origin}|{sign}\n".encode())
    return h.hexdigest()


@dataclass
class Change:
    kind: Literal["added", "changed", "removed"]
    cost_center_code: str
    account_code: str
    period: date
    old: Decimal | None
    new: Decimal | None


@dataclass
class CostCenterCounts:
    code: str
    added: int = 0
    changed: int = 0
    removed: int = 0
    unchanged: int = 0


@dataclass
class Preview:
    version_code: str
    scope: Scope
    rows: int
    added: int
    changed: int
    removed: int
    unchanged: int
    cost_centers: list[CostCenterCounts]
    changes: list[Change] = field(default_factory=list)  # the first ones, for display
    fingerprint: str = ""
    hours_rows: int = 0  # planned hours in fact_plan_capacity (ADR 0016)
    workforce_rows: int = 0  # FTE and headcount in fact_plan_workforce (ADR 0020)
    capex_rows: int = 0  # investments in fact_plan_capex (ADR 0028)
    cash_out_rows: int = 0  # their cash out in fact_plan_cash_out
    capex_changed: bool = False  # investments or cash out differ from the output
    sales_rows: int = 0  # sales and order intake in fact_plan_sales (ADR 0043)
    sales_changed: bool = False  # they differ from the output


# --- Sales and order intake (ADR 0043) -----------------------------------------------------------

PublishedSales = dict[SalesKey, tuple[Decimal, str, str]]


def _published_sales(conn: Connection, version_code: str) -> PublishedSales:
    t = fact_plan_sales
    if not conn.dialect.has_table(conn, t.name, schema=conn.schema_for_object(t)):
        return {}
    return {
        (p, en, fig, bl, cu, pr, co, m): (a, s, o)
        for p, en, fig, bl, cu, pr, co, m, a, s, o in conn.execute(
            select(
                t.c.period,
                t.c.entity_code,
                t.c.figure,
                t.c.business_line_code,
                t.c.customer_code,
                t.c.product_code,
                t.c.country_code,
                t.c.measure,
                t.c.amount,
                t.c.status,
                t.c.origin,
            ).where(t.c.version_code == version_code)
        )
    }


def _with_sales(done: Preview, rows: list[SalesRow], current: PublishedSales) -> Preview:
    """The preview with the sales rows counted and in its fingerprint."""
    h = hashlib.sha256(done.fingerprint.encode())
    for row in rows:
        h.update(f"+{row.key}|{row.amount}|{row.status}|{row.origin}\n".encode())
    for key in sorted(current):
        h.update(f"={key}|{current[key]}\n".encode())
    done.sales_rows = len(rows)
    done.sales_changed = {row.key: (row.amount, row.status, row.origin) for row in rows} != current
    done.fingerprint = h.hexdigest()
    return done


# --- Planned hours (ADR 0016) ---------------------------------------------------------------------

HourKey = tuple[date, str, str, str, str]  # period, entity, cost center, work center, activity type
HOURS_MEASURE = "hours"


@dataclass(frozen=True)
class HourRow:
    key: HourKey
    hours: Decimal
    status: str
    origin: Origin = "plan"


def _hour_rows(conn: Connection, r: RoundRef, scope: Scope) -> list[HourRow]:
    """The round's planned hours in the scope; a forecast's closed months as actual hours of
    the cost centers productive in the round."""
    f = fact_capacity
    e, cc, wc, at = (member.alias(n) for n in ("e", "cc", "wc", "at"))
    status = func.coalesce(workflow_status.c.status, "not_started")
    closed = closed_periods(conn, r)
    base = (
        select(f.c.period, e.c.code, cc.c.code, wc.c.code, at.c.code, f.c.amount, status)
        .join(e, e.c.member_id == f.c.dim_entity)
        .join(cc, cc.c.member_id == f.c.dim_cost_center)
        .join(wc, wc.c.member_id == f.c.dim_work_center)
        .join(at, at.c.member_id == f.c.dim_activity_type)
        .outerjoin(
            workflow_status,
            (workflow_status.c.version_id == r.version_id)
            & (workflow_status.c.module == MODULE_COST_CENTER)
            & (workflow_status.c.unit_id == f.c.dim_cost_center),
        )
        .where(
            f.c.layer_id == BASE_LAYER,
            f.c.measure_id == HOURS,
            _planned(f.c.dim_cost_center, r.version_id, MODULE_CAPACITY),
        )
    )
    if scope == "approved":
        base = base.where(workflow_status.c.status == "approved")
    planned = base.where(f.c.version_id == r.version_id)
    if closed:
        planned = planned.where(f.c.period > closed[-1])
    rows = [HourRow((p, en, c, w, a), h, s) for p, en, c, w, a, h, s in conn.execute(planned)]
    if closed:
        actual = base.join(version, version.c.version_id == f.c.version_id).where(
            version.c.kind == "actuals", f.c.period.in_(closed)
        )
        rows += [
            HourRow((p, en, c, w, a), h, s, "actual")
            for p, en, c, w, a, h, s in conn.execute(actual)
        ]
    rows.sort(key=lambda row: row.key)
    return rows


def _hour_records(r: RoundRef, hours: list[HourRow]) -> list[dict[str, object]]:
    """The rows of ``fact_plan_capacity`` for the round, without the run's time and id."""
    return [
        {
            "version_code": r.code,
            "fiscal_year": r.fiscal_year,
            "period": row.key[0],
            "entity_code": row.key[1],
            "cost_center_code": row.key[2],
            "work_center_code": row.key[3],
            "activity_type_code": row.key[4],
            "measure": HOURS_MEASURE,
            "amount": row.hours,
            "status": row.status,
            "origin": row.origin,
        }
        for row in hours
    ]


PublishedHours = dict[HourKey, tuple[Decimal, str, str]]


def _published_hours(conn: Connection, version_code: str) -> PublishedHours:
    t = fact_plan_capacity
    if not conn.dialect.has_table(conn, t.name, schema=conn.schema_for_object(t)):
        return {}
    return {
        (p, en, c, w, a): (h, s, o)
        for p, en, c, w, a, h, s, o in conn.execute(
            select(
                t.c.period,
                t.c.entity_code,
                t.c.cost_center_code,
                t.c.work_center_code,
                t.c.activity_type_code,
                t.c.amount,
                t.c.status,
                t.c.origin,
            ).where(t.c.version_code == version_code)
        )
    }


def _with_hours(done: Preview, rows: list[HourRow], current: PublishedHours) -> Preview:
    """The preview with the hour rows counted and in its fingerprint."""
    h = hashlib.sha256(done.fingerprint.encode())
    for row in rows:
        h.update(f"+{row.key}|{row.hours}|{row.status}|{row.origin}\n".encode())
    for key in sorted(current):
        h.update(f"={key}|{current[key]}\n".encode())
    done.hours_rows = len(rows)
    done.fingerprint = h.hexdigest()
    return done


# --- FTE and headcount (ADR 0020) -----------------------------------------------------------------

# period, entity, cost center, staff type, staff category, measure
StaffKey = tuple[date, str, str, str, str, str]
STAFF_MEASURES = {FTE: "fte", HEADCOUNT: "headcount"}


@dataclass(frozen=True)
class StaffRow:
    key: StaffKey
    value: Decimal
    status: str
    origin: Origin = "plan"


def _workforce_rows(conn: Connection, r: RoundRef, scope: Scope) -> list[StaffRow]:
    """The round's FTE and headcount in the scope, if it plans its workforce; a forecast's
    closed months as actuals of the cost centers planned in the round."""
    f = fact_workforce
    e, cc, st, sc = (member.alias(n) for n in ("e", "cc", "st", "sc"))
    status = func.coalesce(workflow_status.c.status, "not_started")
    planned_here = conn.execute(
        select(round_module.c.mode).where(
            round_module.c.version_id == r.version_id,
            round_module.c.module == MODULE_WORKFORCE,
        )
    ).scalar()
    if planned_here is None:
        return []
    closed = closed_periods(conn, r)
    base = (
        select(f.c.period, e.c.code, cc.c.code, st.c.code, sc.c.code, f.c.measure_id,
               f.c.amount, status)
        .join(e, e.c.member_id == f.c.dim_entity)
        .join(cc, cc.c.member_id == f.c.dim_cost_center)
        .join(st, st.c.member_id == f.c.dim_staff_type)
        .join(sc, sc.c.member_id == f.c.dim_staff_category)
        .outerjoin(
            workflow_status,
            (workflow_status.c.version_id == r.version_id)
            & (workflow_status.c.module == MODULE_COST_CENTER)
            & (workflow_status.c.unit_id == f.c.dim_cost_center),
        )
        .where(
            f.c.layer_id == BASE_LAYER,
            f.c.measure_id.in_(STAFF_MEASURES),
            _planned(f.c.dim_cost_center, r.version_id, MODULE_COST_CENTER),
        )
    )  # fmt: skip
    if scope == "approved":
        base = base.where(workflow_status.c.status == "approved")
    planned = base.where(f.c.version_id == r.version_id)
    if closed:
        planned = planned.where(f.c.period > closed[-1])
    rows = [
        StaffRow((p, en, c, t, k, STAFF_MEASURES[m]), v, s)
        for p, en, c, t, k, m, v, s in conn.execute(planned)
    ]
    if closed:
        actual = base.join(version, version.c.version_id == f.c.version_id).where(
            version.c.kind == "actuals", f.c.period.in_(closed)
        )
        rows += [
            StaffRow((p, en, c, t, k, STAFF_MEASURES[m]), v, s, "actual")
            for p, en, c, t, k, m, v, s in conn.execute(actual)
        ]
    rows.sort(key=lambda row: row.key)
    return rows


PublishedStaff = dict[StaffKey, tuple[Decimal, str, str]]


def _published_workforce(conn: Connection, version_code: str) -> PublishedStaff:
    t = fact_plan_workforce
    if not conn.dialect.has_table(conn, t.name, schema=conn.schema_for_object(t)):
        return {}
    return {
        (p, en, c, st, sc, m): (v, s, o)
        for p, en, c, st, sc, m, v, s, o in conn.execute(
            select(
                t.c.period,
                t.c.entity_code,
                t.c.cost_center_code,
                t.c.staff_type_code,
                t.c.staff_category_code,
                t.c.measure,
                t.c.amount,
                t.c.status,
                t.c.origin,
            ).where(t.c.version_code == version_code)
        )
    }


def _with_workforce(done: Preview, rows: list[StaffRow], current: PublishedStaff) -> Preview:
    """The preview with the workforce rows counted and in its fingerprint."""
    h = hashlib.sha256(done.fingerprint.encode())
    for row in rows:
        h.update(f"+{row.key}|{row.value}|{row.status}|{row.origin}\n".encode())
    for key in sorted(current):
        h.update(f"={key}|{current[key]}\n".encode())
    done.workforce_rows = len(rows)
    done.fingerprint = h.hexdigest()
    return done


# --- Investments and cash out (ADR 0028) ----------------------------------------------------------


def capex_rows(
    engine: Engine, user: User, r: RoundRef, scope: Scope
) -> tuple[list[InvestmentRow], list[CashOutRow]]:
    with unit_of_work(engine, user) as conn:
        return published_rows(conn, r, scope)


def _capex_records(
    r: RoundRef, investments: list[InvestmentRow], cash: list[CashOutRow]
) -> dict[str, list[dict[str, object]]]:
    """The rows of ``fact_plan_capex`` and ``fact_plan_cash_out`` for the round, without the
    run's time and id."""
    head = {"version_code": r.code, "fiscal_year": r.fiscal_year}
    return {
        fact_plan_capex.name: [
            {
                **head,
                "investment_id": i.investment_id,
                "investment_name": i.name,
                "project_id": i.project_id,
                "project_name": i.project_name,
                "entity_code": i.entity_code,
                "cost_center_code": i.cost_center_code,
                "capex_type_code": i.capex_type_code,
                "priority": i.priority,
                "start_month": i.start_month,
                "amount": i.amount,
                "confirmation": i.confirmation,
                "confirmed_by": i.confirmed_by,
                "confirmed_at": i.confirmed_at,
            }
            for i in investments
        ],
        fact_plan_cash_out.name: [
            {
                **head,
                "investment_id": c.investment_id,
                "period": c.period,
                "entity_code": c.entity_code,
                "cost_center_code": c.cost_center_code,
                "capex_type_code": c.capex_type_code,
                "amount": c.amount,
                "confirmation": c.confirmation,
            }
            for c in cash
        ],
    }


def _line(table: str, record: dict[str, object]) -> str:
    """A record as one comparable line; times in UTC, whatever the connection's time zone."""
    values = [
        v.astimezone(UTC).isoformat() if isinstance(v, datetime) else str(v)
        for _, v in sorted(record.items())
    ]
    return f"{table}|{'|'.join(values)}"


def _published_capex(conn: Connection, version_code: str) -> list[str]:
    """What the output holds of the round's investments and cash out, as comparable lines."""
    lines: list[str] = []
    for t in (fact_plan_capex, fact_plan_cash_out):
        if not conn.dialect.has_table(conn, t.name, schema=conn.schema_for_object(t)):
            continue
        columns = [c for c in t.c if c.name not in ("published_at", "publish_run_id")]
        lines += [
            _line(t.name, dict(row._mapping))
            for row in conn.execute(select(*columns).where(t.c.version_code == version_code))
        ]
    return sorted(lines)


def _with_capex(
    done: Preview,
    r: RoundRef,
    investments: list[InvestmentRow],
    cash: list[CashOutRow],
    current: list[str],
) -> Preview:
    """The preview with investments and cash out counted, compared and in its fingerprint."""
    wanted = sorted(
        _line(table, record)
        for table, records in _capex_records(r, investments, cash).items()
        for record in records
    )
    h = hashlib.sha256(done.fingerprint.encode())
    for line in wanted:
        h.update(f"+{line}\n".encode())
    for line in current:
        h.update(f"={line}\n".encode())
    done.capex_rows = len(investments)
    done.cash_out_rows = len(cash)
    done.capex_changed = wanted != current
    done.fingerprint = h.hexdigest()
    return done


def _compare(r: RoundRef, scope: Scope, rows: list[OutRow], current: Published) -> Preview:
    counts: dict[str, CostCenterCounts] = {}
    total: Counter[str] = Counter()
    changes: list[Change] = []

    def note(kind: str, key: Key, old: Decimal | None, new: Decimal | None) -> None:
        cc = counts.setdefault(key[2], CostCenterCounts(key[2]))
        setattr(cc, kind, getattr(cc, kind) + 1)
        total[kind] += 1
        if kind != "unchanged" and len(changes) < 200:
            changes.append(Change(kind, key[2], key[3], key[0], old, new))  # type: ignore[arg-type]

    seen = set()
    for row in rows:
        seen.add(row.key)
        old = current.get(row.key)
        if old is None:
            note("added", row.key, None, row.amount)
        elif old != (row.amount, row.status, row.origin, row.signed):
            note("changed", row.key, old[0], row.amount)
        else:
            note("unchanged", row.key, old[0], row.amount)
    for key in sorted(set(current) - seen):
        note("removed", key, current[key][0], None)
    return Preview(
        r.code,
        scope,
        len(rows),
        total["added"],
        total["changed"],
        total["removed"],
        total["unchanged"],
        sorted(counts.values(), key=lambda c: c.code),
        changes,
        _fingerprint(rows, current),
    )


def plan_rows(engine: Engine, user: User, code: str, scope: Scope) -> tuple[RoundRef, list[OutRow]]:
    """The round's plan values in the scope, as far as the user reads them (a download)."""
    with unit_of_work(engine, user) as conn:
        return _plan_rows(conn, user, code, scope)


def hour_rows(engine: Engine, user: User, r: RoundRef, scope: Scope) -> list[HourRow]:
    with unit_of_work(engine, user) as conn:
        return _hour_rows(conn, r, scope)


def workforce_rows(engine: Engine, user: User, r: RoundRef, scope: Scope) -> list[StaffRow]:
    with unit_of_work(engine, user) as conn:
        return _workforce_rows(conn, r, scope)


@dataclass
class _Round:
    """Everything a publish writes, read in one snapshot."""

    r: RoundRef
    rows: list[OutRow]
    hours: list[HourRow]
    staff: list[StaffRow]
    investments: list[InvestmentRow]
    cash: list[CashOutRow]
    sales: list[SalesRow]
    dimensions: list[tuple[Table, list[dict[str, object]]]]


def _round_rows(engine: Engine, user: User, code: str, scope: Scope) -> _Round:
    """What a publish writes, for its preview and its run: every cost center of the round, not
    only those the controller's own rights reach (it replaces the round's rows in the output),
    and every module from the same snapshot, so an edit made meanwhile is in all or none."""
    snapshot = engine.execution_options(isolation_level="REPEATABLE READ")
    with unit_of_work(snapshot, user) as conn, system_rights(conn, actor=user.login):
        r, rows = _plan_rows(conn, user, code, scope)
        investments, cash = published_rows(conn, r, scope)
        return _Round(
            r,
            rows,
            _hour_rows(conn, r, scope),
            _workforce_rows(conn, r, scope),
            investments,
            cash,
            sales_rows(conn, r, scope),
            _dimensions(conn),
        )


def _lock(conn: Connection, schema: str) -> None:
    conn.execute(select(func.pg_advisory_xact_lock(PUBLISH_LOCK, func.hashtext(schema))))


def _current_output(output: Engine, schema: str) -> None:
    """The output's tables as this release has them, before they are read; one at a time."""
    with output.begin() as conn:
        _lock(conn, schema)
        ensure(conn, schema)


def preview(
    engine: Engine, output: Engine, schema: str, user: User, code: str, scope: Scope
) -> Preview:
    _current_output(output, schema)
    d = _round_rows(engine, user, code, scope)
    with output.connect() as conn:
        return _compared(conn, schema, d, scope)


def _compared(conn: Connection, schema: str, d: _Round, scope: Scope) -> Preview:
    """The round's rows against those in the output: what a run adds, changes and removes."""
    done = _compare(d.r, scope, d.rows, _published(conn, schema, d.r.code))
    done = _with_hours(done, d.hours, _published_hours(conn, d.r.code))
    done = _with_workforce(done, d.staff, _published_workforce(conn, d.r.code))
    done = _with_sales(done, d.sales, _published_sales(conn, d.r.code))
    return _with_capex(done, d.r, d.investments, d.cash, _published_capex(conn, d.r.code))


def run(
    engine: Engine,
    output: Engine,
    schema: str,
    user: User,
    code: str,
    scope: Scope,
    fingerprint: str | None,
) -> Preview:
    """Replace the round's rows in the output. ``fingerprint`` is the preview's; ``None`` skips
    the check (republish). Returns what the run did."""
    _current_output(output, schema)
    d = _round_rows(engine, user, code, scope)
    r, rows, hours, staff = d.r, d.rows, d.hours, d.staff
    investments, cash, dimensions = d.investments, d.cash, d.dimensions
    with output.begin() as conn:
        # One run writes at a time: runs of any round replace the shared dimension tables, and
        # the comparison with the output must see what the run then replaces.
        _lock(conn, schema)
        done = _compared(conn, schema, d, scope)  # on the run's own connection, locked
        if fingerprint is not None and fingerprint != done.fingerprint:
            raise PublishError(
                tr("the plan values or the output changed since the preview; preview again")
            )
        with unit_of_work(engine, user) as app:
            run_id = int(
                app.execute(
                    insert(publish_run)
                    .values(version_id=r.version_id, scope=scope, actor=user.login)
                    .returning(publish_run.c.id)
                ).scalar_one()
            )
        capex_records = _capex_records(r, investments, cash)
        now = datetime.now().astimezone()
        ensure(conn, schema, views=True)
        t = fact_plan_cost_center
        conn.execute(delete(t).where(t.c.version_code == r.code))
        if rows:
            conn.execute(
                insert(t),
                [
                    {
                        "version_code": r.code,
                        "fiscal_year": r.fiscal_year,
                        "period": row.key[0],
                        "entity_code": row.key[1],
                        "cost_center_code": row.key[2],
                        "account_code": row.key[3],
                        "measure": row.key[4],
                        "amount": row.amount,
                        "amount_signed": row.signed,
                        "status": row.status,
                        "origin": row.origin,
                        "published_at": now,
                        "publish_run_id": run_id,
                    }
                    for row in rows
                ],
            )
        h = fact_plan_capacity
        conn.execute(delete(h).where(h.c.version_code == r.code))
        if hours:
            conn.execute(
                insert(h),
                [
                    {**record, "published_at": now, "publish_run_id": run_id}
                    for record in _hour_records(r, hours)
                ],
            )
        w = fact_plan_workforce
        conn.execute(delete(w).where(w.c.version_code == r.code))
        if staff:
            conn.execute(
                insert(w),
                [
                    {**record, "published_at": now, "publish_run_id": run_id}
                    for record in _staff_records(r, staff)
                ],
            )
        stamp = {"published_at": now, "publish_run_id": run_id}
        for table, records in (
            (fact_plan_capex, capex_records[fact_plan_capex.name]),
            (fact_plan_cash_out, capex_records[fact_plan_cash_out.name]),
            (fact_plan_sales, sales_records(r, d.sales)),
        ):
            conn.execute(delete(table).where(table.c.version_code == r.code))
            if records:
                conn.execute(insert(table), [{**record, **stamp} for record in records])
        for table, members in dimensions:
            conn.execute(delete(table))
            if members:
                conn.execute(insert(table), members)
        stmt = pg_insert(dim_version).values(
            code=r.code,
            name=r.name,
            kind=r.kind,
            fiscal_year=r.fiscal_year,
            published_at=now,
            scope=scope,
            actuals_through=r.actuals_through,
        )
        conn.execute(
            stmt.on_conflict_do_update(
                index_elements=[dim_version.c.code],
                set_={
                    c: stmt.excluded[c]
                    for c in (
                        "name",
                        "kind",
                        "fiscal_year",
                        "published_at",
                        "scope",
                        "actuals_through",
                    )
                },
            )
        )
    with unit_of_work(engine, user) as conn:
        conn.execute(
            update(publish_run)
            .where(publish_run.c.id == run_id)
            .values(
                finished_at=func.now(),
                rows=done.rows,
                added=done.added,
                changed=done.changed,
                removed=done.removed,
                fingerprint=done.fingerprint,
            )
        )
    return done


def _dimension(
    conn: Connection, dim: int, hier_id: int, extra: tuple[str, ...] = ()
) -> list[dict[str, object]]:
    """Members of a dimension with parent, depth and the level columns of the main hierarchy;
    ``extra``: member columns published as they are, e.g. a cost center's entity."""
    rows = {
        m.member_id: m
        for m in conn.execute(
            select(member.c.member_id, member.c.code, member.c.name,
                   *(member.c[x] for x in extra)).where(member.c.dim_id == dim)
        )
    }  # fmt: skip
    parent = dict(
        conn.execute(
            select(hier_edge.c.member_id, hier_edge.c.parent_id).where(
                hier_edge.c.hier_id == hier_id
            )
        ).all()
    )
    out = []
    for mid, m in rows.items():
        path: list[int] = []
        node: int | None = mid
        while node is not None and node in rows and len(path) < 50:
            path.append(node)
            node = parent.get(node)
        path.reverse()
        row: dict[str, object] = {
            "code": m.code,
            "name": m.name,
            "parent_code": rows[parent[mid]].code if parent.get(mid) in rows else None,
            "depth": len(path) - 1 if mid in parent else None,
        }
        for x in extra:
            row[x] = m._mapping[x]
        for i in range(LEVELS):
            level = rows[path[i]] if mid in parent and i < len(path) else None
            row[f"level_{i + 1}_code"] = level.code if level else None
            row[f"level_{i + 1}_name"] = level.name if level else None
        out.append(row)
    return out


def _staff_records(r: RoundRef, staff: list[StaffRow]) -> list[dict[str, object]]:
    """Planned FTE and headcount as rows of ``fact_plan_workforce``, without the run's columns."""
    return [
        {
            "version_code": r.code,
            "fiscal_year": r.fiscal_year,
            "period": row.key[0],
            "entity_code": row.key[1],
            "cost_center_code": row.key[2],
            "staff_type_code": row.key[3],
            "staff_category_code": row.key[4],
            "measure": row.key[5],
            "amount": row.value,
            "status": row.status,
            "origin": row.origin,
        }
        for row in staff
    ]


def _dimensions(conn: Connection) -> list[tuple[Table, list[dict[str, object]]]]:
    """The output's dimension tables but the versions, each with its rows: names, hierarchy
    levels and account roles, the sales dimensions too, as a publish run writes them and the
    master data download has them."""
    cost_centers, accounts = (
        _dimension(conn, COST_CENTER, H_COST_CENTER, ("entity_code",)),
        _dimension(conn, ACCOUNT, H_ACCOUNT, ("account_type",)),
    )
    roles = account_roles(conn)
    for account in accounts:
        account["role"] = roles.get(str(account["code"]))
    work_centers = [
        {"code": c, "name": n, "cost_center_code": cc}
        for c, n, cc in conn.execute(
            select(member.c.code, member.c.name, member.c.cost_center_code).where(
                member.c.dim_id == WORK_CENTER, member.c.is_group.is_(False)
            )
        )
    ]
    activity_types = [
        {"code": c, "name": n, "account_code": a}
        for c, n, a in conn.execute(
            select(member.c.code, member.c.name, member.c.account_code).where(
                member.c.dim_id == ACTIVITY_TYPE, member.c.is_group.is_(False)
            )
        )
    ]
    staff_types = [
        {"code": c, "name": n, "external": bool(x)}
        for c, n, x in conn.execute(
            select(member.c.code, member.c.name, member.c.external).where(
                member.c.dim_id == STAFF_TYPE, member.c.is_group.is_(False)
            )
        )
    ]
    types = capex_types(conn)
    staff_categories = [
        {"code": c, "name": n}
        for c, n in conn.execute(
            select(member.c.code, member.c.name).where(
                member.c.dim_id == STAFF_CATEGORY, member.c.is_group.is_(False)
            )
        )
    ]
    entities = [
        {"code": c, "name": n}
        for c, n in conn.execute(
            select(member.c.code, member.c.name).where(
                member.c.dim_id == ENTITY, member.c.is_group.is_(False)
            )
        )
    ]
    customers = [
        {"code": c, "name": n, "country_code": co, "sales_rep": rep, "segment": seg}
        for c, n, co, rep, seg in conn.execute(
            select(
                member.c.code,
                member.c.name,
                member.c.country_code,
                member.c.sales_rep,
                member.c.segment,
            ).where(member.c.dim_id == CUSTOMER, member.c.is_group.is_(False))
        )
    ]
    return [
        (dim_capex_type, types),
        (dim_entity, entities),
        (dim_business_line, _dimension(conn, BUSINESS_LINE, H_BUSINESS_LINE)),
        (dim_customer, customers),
        (dim_product, _dimension(conn, PRODUCT, H_PRODUCT)),
        (dim_country, _dimension(conn, COUNTRY, H_COUNTRY)),
        (dim_cost_center, cost_centers),
        (dim_account, accounts),
        (dim_work_center, work_centers),
        (dim_activity_type, activity_types),
        (dim_staff_type, staff_types),
        (dim_staff_category, staff_categories),
    ]


# --- Files ----------------------------------------------------------------------------------------


def _records(r: RoundRef, rows: list[OutRow]) -> Iterator[tuple[object, ...]]:
    for row in rows:
        p, ent, c, a, m = row.key
        amount = f"{row.amount:.2f}"
        sign = "" if row.signed is None else f"{row.signed:.2f}"
        yield (
            r.code, r.fiscal_year, p.isoformat(), ent, c, a, m, amount, row.status, row.origin, sign
        )  # fmt: skip


def csv_bytes(engine: Engine, user: User, code: str, scope: Scope) -> bytes:
    r, rows = plan_rows(engine, user, code, scope)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(COLUMNS)
    writer.writerows(_records(r, rows))
    return buffer.getvalue().encode("utf-8")


def parquet_bytes(engine: Engine, user: User, code: str, scope: Scope) -> bytes:
    r, rows = plan_rows(engine, user, code, scope)
    columns: dict[str, list[object]] = defaultdict(list)
    for row in rows:
        p, ent, c, a, m = row.key
        for name, value in zip(
            COLUMNS,
            (
                r.code,
                r.fiscal_year,
                p,
                ent,
                c,
                a,
                m,
                row.amount,
                row.status,
                row.origin,
                row.signed,
            ),
            strict=True,
        ):
            columns[name].append(value)
    schema = pa.schema(
        [
            ("version_code", pa.string()),
            ("fiscal_year", pa.int32()),
            ("period", pa.date32()),
            ("entity_code", pa.string()),
            ("cost_center_code", pa.string()),
            ("account_code", pa.string()),
            ("measure", pa.string()),
            ("amount", pa.decimal128(18, 2)),
            ("status", pa.string()),
            ("origin", pa.string()),
            ("amount_signed", pa.decimal128(18, 2)),
        ]
    )
    table = pa.table({n: columns.get(n, []) for n in COLUMNS}, schema=schema)
    buffer = io.BytesIO()
    pq.write_table(table, buffer)
    return buffer.getvalue()


# A download per published table: the plan amounts (above), planned hours, FTE and headcount,
# investments and their cash out, sales and order intake, each with its table's columns but the
# run's time and id; and the master data, the dimension tables as one zip, so the files hold
# what a publish writes.
Download = Literal[
    "amounts", "hours", "workforce", "investments", "cash_out", "sales", "master_data"
]
RUN_COLUMNS = ("published_at", "publish_run_id")


def _arrow_type(column: Column[object]) -> pa.DataType:
    match column.type:
        case Numeric() as n:
            return pa.decimal128(n.precision or 18, n.scale or 0)
        case DateTime():
            return pa.timestamp("us", tz="UTC")
        case Date():
            return pa.date32()
        case Boolean():
            return pa.bool_()
        case BigInteger():
            return pa.int64()
        case SmallInteger():
            return pa.int16()
        case Integer():
            return pa.int32()
        case _:
            return pa.string()


def _text(value: object) -> object:
    match value:
        case None:
            return ""
        case datetime():
            return value.astimezone(UTC).isoformat()
        case date():
            return value.isoformat()
        case _:
            return value


def _table_file(
    table: Table, records: list[dict[str, object]], fmt: Literal["csv", "parquet"]
) -> bytes:
    columns = [c for c in table.columns if c.name not in RUN_COLUMNS]
    if fmt == "csv":
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow([c.name for c in columns])
        writer.writerows([_text(record.get(c.name)) for c in columns] for record in records)
        return buffer.getvalue().encode("utf-8")
    schema = pa.schema([(c.name, _arrow_type(c)) for c in columns])
    data = {c.name: [record.get(c.name) for record in records] for c in columns}
    out = io.BytesIO()
    pq.write_table(pa.table(data, schema=schema), out)
    return out.getvalue()


def _master_data(
    engine: Engine, user: User, r: RoundRef, scope: Scope, fmt: Literal["csv", "parquet"]
) -> bytes:
    """The dimension tables as a publish run writes them, one file each in a zip: the round's
    version, cost centers and accounts with their hierarchy levels (accounts with their role),
    work centers, activity types, staff types and categories, investment types, entities and
    the sales dimensions."""
    with unit_of_work(engine, user) as conn:
        tables = _dimensions(conn)
    version = {
        "code": r.code,
        "name": r.name,
        "kind": r.kind,
        "fiscal_year": r.fiscal_year,
        "scope": scope,
        "actuals_through": r.actuals_through,
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for table, records in [(dim_version, [version]), *tables]:
            z.writestr(f"{table.name}.{fmt}", _table_file(table, records, fmt))
    return out.getvalue()


def download(
    engine: Engine,
    user: User,
    code: str,
    scope: Scope,
    what: Download,
    fmt: Literal["csv", "parquet"],
) -> bytes:
    """One published table of the round in the scope, as a file; writes nothing."""
    if what == "amounts":
        return (
            csv_bytes(engine, user, code, scope)
            if fmt == "csv"
            else parquet_bytes(engine, user, code, scope)
        )
    user.require_controller()
    with unit_of_work(engine, user) as conn:
        r = get_round(conn, code)
    if what == "hours":
        return _table_file(
            fact_plan_capacity, _hour_records(r, hour_rows(engine, user, r, scope)), fmt
        )
    if what == "workforce":
        return _table_file(
            fact_plan_workforce, _staff_records(r, workforce_rows(engine, user, r, scope)), fmt
        )
    if what == "master_data":
        return _master_data(engine, user, r, scope, fmt)
    if what == "sales":
        with unit_of_work(engine, user) as conn:
            return _table_file(fact_plan_sales, sales_records(r, sales_rows(conn, r, scope)), fmt)
    records = _capex_records(r, *capex_rows(engine, user, r, scope))
    table = fact_plan_capex if what == "investments" else fact_plan_cash_out
    return _table_file(table, records[table.name], fmt)


# --- History and republish ------------------------------------------------------------------------


@dataclass
class RunRow:
    id: int
    scope: str
    actor: str | None
    started_at: datetime
    finished_at: datetime | None
    rows: int | None
    added: int | None
    changed: int | None
    removed: int | None


def history(engine: Engine, user: User, code: str) -> list[RunRow]:
    user.require_controller()
    with engine.connect() as conn:
        r = get_round(conn, code)
        return [
            RunRow(**row._mapping)
            for row in conn.execute(
                select(
                    publish_run.c.id,
                    publish_run.c.scope,
                    publish_run.c.actor,
                    publish_run.c.started_at,
                    publish_run.c.finished_at,
                    publish_run.c.rows,
                    publish_run.c.added,
                    publish_run.c.changed,
                    publish_run.c.removed,
                )
                .where(publish_run.c.version_id == r.version_id)
                .order_by(publish_run.c.id.desc())
                .limit(50)
            )
        ]


def republish_all(engine: Engine, output: Engine, schema: str, user: User) -> list[str]:
    """Rebuild the output from every round's last finished run and its scope (D-30 restore)."""
    with engine.connect() as conn:
        latest = (
            select(func.max(publish_run.c.id))
            .where(publish_run.c.finished_at.is_not(None))
            .group_by(publish_run.c.version_id)
        )
        last = conn.execute(
            select(version.c.code, publish_run.c.scope)
            .join(version, version.c.version_id == publish_run.c.version_id)
            .where(publish_run.c.id.in_(latest))
            .order_by(version.c.code)
        ).all()
    for code, scope in last:
        run(engine, output, schema, user, code, scope, fingerprint=None)
    return [code for code, _ in last]
