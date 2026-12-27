"""A sync planned: every dataset read, every code resolved and every hierarchy built; the
problems, the changes and the matches to confirm. Nothing is written (ADR 0012)."""

import logging
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, cast

from sqlalchemy import (
    Engine,
    select,
)

from planlayer.access import system_user
from planlayer.adapters.source import SourceAdapter
from planlayer.domain.periods import fiscal_year_of
from planlayer.store.schema import (
    ACCOUNT,
    ACTIVITY_TYPE,
    COST_CENTER,
    COUNTRY,
    ENTITY,
    FIGURES,
    NO_ENTITY,
    STAFF_CATEGORY,
    STAFF_TYPE,
    WORK_CENTER,
    edge_override,
    hier_edge,
    member,
)
from planlayer.store.uow import unit_of_work
from planlayer.sync.common import (
    ATTRIBUTES,
    DATASETS,
    DIMENSIONS,
    LABEL,
    REQUIRED,
    SALES_LINES,
    Match,
    SourceMember,
    YearCount,
)
from planlayer.sync.mappings import (
    SOURCE_ERRORS,
    Mapping,
    Window,
    _stored_actuals,
    mappings,
    pay_from_source,
    read_batches,
    source_error,
    staff_mapping,
    start_month,
    window_of,
)
from planlayer.texts import english, joined, mark, plural, tr

log = logging.getLogger(__name__)


# --- Plan -----------------------------------------------------------------------------------------


SalesKey = tuple[date, str, str, str | None, str | None, str | None, str | None]


@dataclass
class SyncPlan:
    window: Window | None = None  # None: every year
    years: list[YearCount] = field(default_factory=list)  # actuals per fiscal year in the window
    problems: list[str] = field(default_factory=list)
    # What looks wrong without blocking a run: the preview shows it, a scheduled sync stops.
    warnings: list[str] = field(default_factory=list)
    new: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    gone: list[str] = field(default_factory=list)  # source members no longer delivered
    matches: list[Match] = field(default_factory=list)
    actual_cells: int | None = None  # None: actuals not mapped
    datasets: list[str] = field(default_factory=list)
    # What a run writes:
    members: dict[int, list[SourceMember]] = field(default_factory=dict)
    actuals: dict[tuple[date, str, str, str], Decimal] = field(default_factory=dict)
    rates: dict[tuple[str, str], Decimal] | None = None  # None: rates not mapped
    capacity: dict[tuple[date, str, str], Decimal] | None = None  # None: hours not mapped
    staff: list[dict[str, Any]] | None = None  # None: HR's staff list not mapped
    pay_from_source: bool = False  # the staff list's salaries replace HR's (ADR 0025)
    # Month-end FTE and headcount per period, cost center, staff type and category.
    workforce: dict[tuple[date, str, str, str], tuple[Decimal, Decimal | None]] | None = None
    # Sales and order intake (ADR 0043): amount and quantity per period, entity, figure and the
    # line dimensions' codes (business line, customer, product, country; None: not delivered).
    sales: dict[SalesKey, tuple[Decimal, Decimal | None]] | None = None


def _members(
    dataset: str, rows: list[dict[str, Any]], m: Mapping
) -> tuple[list[SourceMember], list[str]]:
    """Rows to members, building the hierarchy in its form (without one, all at the top)."""
    problems: list[str] = []
    attrs = [f for f in m.fields if f not in ("code", "name", "is_group", "sort_order")]
    out: dict[str, SourceMember] = {}
    h = m.hierarchy or {}

    def add(sm: SourceMember) -> None:
        known = out.get(sm.code)
        if known is None:
            out[sm.code] = sm
        elif known.parent != sm.parent or known.is_group != sm.is_group:
            problems.append(
                tr(
                    "{dataset}: {code} appears twice with different places",
                    dataset=dataset,
                    code=sm.code,
                )
            )
        elif not known.is_group:
            problems.append(tr("{dataset}: duplicate code {code}", dataset=dataset, code=sm.code))

    if "levels" in h:
        for i, r in enumerate(rows):
            parent: str | None = None
            for lv in range(len(h["levels"])):
                code, name = r.get(f"__l{lv}_code"), r.get(f"__l{lv}_name")
                if code in (None, ""):
                    continue
                add(SourceMember(str(code), str(name or code), True, parent, i))
                parent = str(code)
            leaf = SourceMember(
                str(r["code"]), str(r["name"] or r["code"]), False, parent, _order(r, i),
                {a: r.get(a) for a in attrs},
            )  # fmt: skip
            add(leaf)
    else:
        parents = {r.get("__parent") for r in rows} if "parent" in h else set()
        for i, r in enumerate(rows):
            is_group = r.get("is_group")
            parent = r.get("__parent") if "parent" in h else None
            add(
                SourceMember(
                    str(r["code"]),
                    str(r["name"] or r["code"]),
                    bool(is_group) if is_group is not None else r["code"] in parents,
                    None if parent in (None, "") else str(parent),
                    _order(r, i),
                    {a: r.get(a) for a in attrs},
                )
            )
    found = set(out)
    for sm in out.values():
        if sm.parent is not None and sm.parent not in found:
            problems.append(
                tr(
                    "{dataset}: {code} has unknown parent {parent}",
                    dataset=dataset,
                    code=sm.code,
                    parent=sm.parent,
                )
            )
    return list(out.values()), problems


def _order(row: dict[str, Any], i: int) -> int:
    value = row.get("sort_order")
    return i if value is None else int(value)


def _cycles(label: str, parent: dict[str, str | None]) -> list[str]:
    for start in parent:
        seen: set[str] = set()
        node: str | None = start
        while node is not None:
            if node in seen:
                return [
                    tr(
                        "{dataset}: the hierarchy goes in a circle at {code}",
                        dataset=label,
                        code=node,
                    )
                ]
            seen.add(node)
            node = parent.get(node)
    return []


def _failed(dataset: str, e: Exception, adapter: SourceAdapter) -> str:
    log.warning("sync: reading %s failed: %s", dataset, english(e))
    return tr("{dataset}: reading failed: {error}", dataset=dataset, error=source_error(e, adapter))


def _read_batches(
    p: SyncPlan,
    adapter: SourceAdapter,
    m: Mapping,
    window: Window | None = None,
) -> Iterator[list[dict[str, Any]]]:
    """The dataset's rows with every required field given, a batch at a time: a row without one
    is a problem (a member without a name takes its code). A failed read is a problem too, and
    ends the rows."""
    required = [f for f in REQUIRED[m.dataset] if not (f == "name" and m.dataset in DIMENSIONS)]
    missing: dict[str, int] = defaultdict(int)
    try:
        for rows in read_batches(adapter, m, window=window):
            for f in required:
                missing[f] += sum(1 for r in rows if r[f] is None or r[f] == "")
            yield [r for r in rows if all(r[f] is not None and r[f] != "" for f in required)]
    except SOURCE_ERRORS as e:
        p.problems.append(_failed(m.dataset, e, adapter))
    p.problems += [
        plural(
            n,
            "{dataset}: {count} row without {field}",
            "{dataset}: {count} rows without {field}",
            dataset=m.dataset,
            field=f,
        )
        for f in required
        if (n := missing[f])
    ]


def _read(
    p: SyncPlan, adapter: SourceAdapter, m: Mapping, window: Window | None = None
) -> list[dict[str, Any]]:
    """``_read_batches`` as one list, for the datasets a plan keeps whole."""
    return [r for rows in _read_batches(p, adapter, m, window) for r in rows]


@dataclass
class _Stored:
    """What the app store holds of master data, as a plan compares it."""

    existing: dict[tuple[int, str], Any]  # members by dimension and code
    ids: dict[int, str]  # member codes by id
    edges: dict[tuple[int, str], Any]  # hierarchy edges by hierarchy and member code
    overrides: dict[tuple[int, str], str | None]  # parents set in Planlayer


def plan(
    engine: Engine,
    adapter: SourceAdapter,
    entity: str | None = None,
    years: tuple[int, int] | None = None,
) -> SyncPlan:
    """``years``: the window of fiscal years for actuals and actual hours; None for the
    default window."""
    p = SyncPlan()
    # Actuals are counted as the system user, the sync's writer: row-level security shows the
    # admin no actuals (ADR 0009), and the preview compares what is stored with what comes.
    with unit_of_work(engine, system_user(engine)) as conn:
        p.window = window_of(conn, years)
        fy_start = start_month(conn)
        stored_by_year = _stored_actuals(conn, p.window, fy_start, entity)
        maps = mappings(conn)
        p.pay_from_source = pay_from_source(conn)
        p.datasets = [d for d in DATASETS if d in maps]
        existing = {
            (r.dim_id, r.code): r
            for r in conn.execute(
                select(
                    member.c.member_id,
                    member.c.dim_id,
                    member.c.code,
                    member.c.name,
                    member.c.source_name,
                    member.c.is_group,
                    member.c.origin,
                    *(member.c[a] for a in ATTRIBUTES),
                )
            )
        }
        ids = {r.member_id: code for (_, code), r in existing.items()}
        stored = _Stored(
            existing,
            ids,
            {(r.hier_id, ids[r.member_id]): r for r in conn.execute(select(hier_edge))},
            {
                (r.hier_id, ids[r.member_id]): ids.get(r.parent_id) if r.parent_id else None
                for r in conn.execute(select(edge_override))
            },
        )
    for dataset, (dim, hier_id) in DIMENSIONS.items():
        if dataset in maps:
            _plan_members(p, adapter, maps[dataset], dim, hier_id, stored)
    if entity is not None and entity not in _leaves(existing, p, ENTITY):
        p.problems.append(tr("entity {code} not found", code=entity))
    if "actuals" in maps:
        _plan_actuals(p, adapter, maps["actuals"], existing, entity, fy_start, stored_by_year)
    _plan_capacity(p, maps, adapter, existing)
    _plan_workforce(p, maps, adapter, existing)
    if "sales_actuals" in maps:
        _plan_sales(p, adapter, maps["sales_actuals"], existing, entity)
    return p


def _plan_members(
    p: SyncPlan,
    adapter: SourceAdapter,
    m: Mapping,
    dim: int,
    hier_id: int | None,
    stored: _Stored,
) -> None:
    """A member dataset: new, changed and gone members, matches with manual ones, and the
    hierarchy as it will be."""
    dataset, existing = m.dataset, stored.existing
    members, problems = _members(dataset, _read(p, adapter, m), m)
    p.problems += problems
    p.members[dim] = members
    delivered = {sm.code for sm in members}
    for sm in members:
        known = existing.get((dim, sm.code))
        if known is None:
            p.new.append(f"{_named(dim, sm.code)} {sm.name}")
        elif known.origin == "manual":
            p.matches.append(Match(LABEL[dim], sm.code, sm.name))
        elif diffs := _diffs(known, sm, dim, hier_id, stored):
            p.changed.append(f"{_named(dim, sm.code)} {sm.name}: {'; '.join(diffs)}")
    p.gone += [
        f"{_named(dim, code)} {r.name}"
        for (d, code), r in existing.items()
        if d == dim and r.origin == "source" and code not in delivered
    ]
    if hier_id is not None:
        # The hierarchy as it will be: the source's edges with overrides, plus manual ones.
        parent: dict[str, str | None] = {
            stored.ids[r.member_id]: stored.ids.get(r.parent_id) if r.parent_id else None
            for (h, _), r in stored.edges.items()
            if h == hier_id and r.origin == "manual"
        }
        for sm in members:
            parent[sm.code] = stored.overrides.get((hier_id, sm.code), sm.parent)
        p.problems += _cycles(dataset, parent)
    if dataset == "cost_centers":
        known_entities = _leaves(existing, p, ENTITY) | {
            c for (d, c), r in existing.items() if d == ENTITY
        }
        for sm in members:
            ent = sm.attrs.get("entity_code")
            if not sm.is_group and ent not in (None, "") and ent not in known_entities:
                p.problems.append(
                    tr(
                        "{member}: {what} {code} not found",
                        member=_named(COST_CENTER, sm.code),
                        what=tr(LABEL[ENTITY]),
                        code=ent,
                    )
                )
    for attr, dim_ref in REFERENCES.get(dataset, ()):
        refs = _leaves(existing, p, dim_ref)
        for sm in members:
            ref = sm.attrs.get(attr)
            if ref not in (None, "") and ref not in refs:
                p.problems.append(
                    tr(
                        "{member}: {what} {code} not found",
                        member=_named(dim, sm.code),
                        what=tr(LABEL[dim_ref]),
                        code=ref,
                    )
                )


def _diffs(
    known: Any, sm: SourceMember, dim: int, hier_id: int | None, stored: _Stored
) -> list[str]:
    """How a synced member delivered differs from the one stored, as the preview says it."""
    parent_now = None
    if hier_id is not None and (hier_id, sm.code) in stored.edges:
        pid = stored.edges[(hier_id, sm.code)].source_parent_id
        parent_now = stored.ids.get(pid) if pid else None
    was: dict[str, Any] = {
        "name": known.source_name,
        "group": known.is_group,
        "parent": parent_now,
        **{a: getattr(known, a) for a in sm.attrs},
    }
    now: dict[str, Any] = {"name": sm.name, "group": sm.is_group, "parent": sm.parent, **sm.attrs}
    if "entity_code" in now:
        # Stored as the run writes it: a cost center that names none has the "no entity" one.
        cost_center = dim == COST_CENTER and not sm.is_group
        now["entity_code"] = (now["entity_code"] or NO_ENTITY) if cost_center else None
    return [
        f"{tr(_FIELD_TEXT.get(k, k))} {_shown(was[k])} → {_shown(now[k])}"
        for k in was
        if was[k] != now[k]
    ]


def _plan_actuals(
    p: SyncPlan,
    adapter: SourceAdapter,
    m: Mapping,
    existing: dict[tuple[int, str], Any],
    entity: str | None,
    fy_start: int,
    stored_by_year: dict[int, int],
) -> None:
    """The actuals of the window: every code known, several rows of a cell added up."""
    codes: dict[int, set[str]] = defaultdict(set)
    for (d, c), row in existing.items():
        if not row.is_group:
            codes[d].add(c)
    for d, members in p.members.items():
        codes[d] |= {sm.code for sm in members if not sm.is_group}
    fields = (("entity_code", ENTITY), ("cost_center_code", COST_CENTER), ("account_code", ACCOUNT))
    seen: dict[str, set[str]] = {fld: set() for fld, _ in fields}
    # Summed batch by batch: the source may deliver several rows per cell (e.g. several
    # documents), and the rows are never held all at once.
    cells: dict[tuple[date, str, str, str], Decimal] = defaultdict(Decimal)
    for rows in _read_batches(p, adapter, m, p.window):
        for r in rows:
            if entity is not None and r["entity_code"] != entity:
                continue
            key = (r["period"], r["entity_code"], r["cost_center_code"], r["account_code"])
            cells[key] += cast(Decimal, r["amount"])
            for fld, _ in fields:
                seen[fld].add(str(r[fld]))
    for fld, dim in fields:
        p.problems += [
            tr("{dataset}: {what} {code} not found", dataset="actuals", what=tr(LABEL[dim]), code=c)
            for c in sorted(seen[fld] - codes[dim])
        ]
    p.actuals = dict(cells)
    p.actual_cells = len(cells)
    p.warnings += _sign_warnings(cells, p.members.get(ACCOUNT, []))
    by_year: dict[int, int] = defaultdict(int)
    for period, *_ in cells:
        by_year[fiscal_year_of(period, fy_start)] += 1
    p.years = [
        YearCount(y, stored_by_year.get(y, 0), by_year.get(y, 0))
        for y in sorted(set(stored_by_year) | set(by_year))
    ]


def _plan_capacity(
    p: SyncPlan,
    maps: dict[str, Mapping],
    adapter: SourceAdapter,
    existing: dict[tuple[int, str], Any],
) -> None:
    """Work center rates and actual hours (ADR 0027): every code they name must be known."""
    work_centers = _leaves(existing, p, WORK_CENTER)
    activity_types = _leaves(existing, p, ACTIVITY_TYPE)

    def report_unknown(dataset: str, rows: list[dict[str, Any]]) -> None:
        for fld, known, dim in (
            ("work_center_code", work_centers, WORK_CENTER),
            ("activity_type_code", activity_types, ACTIVITY_TYPE),
        ):
            p.problems += [
                tr(
                    "{dataset}: {what} {code} not found",
                    dataset=dataset,
                    what=tr(LABEL[dim]),
                    code=c,
                )
                for c in sorted({str(r[fld]) for r in rows} - known)
            ]

    if "work_center_rates" in maps:
        rows = _read(p, adapter, maps["work_center_rates"])
        report_unknown("work_center_rates", rows)
        p.rates = {}
        for r in rows:
            pair = (str(r["work_center_code"]), str(r["activity_type_code"]))
            if pair in p.rates:
                p.problems.append(
                    tr(
                        "{dataset}: {line} has two rates",
                        dataset="work_center_rates",
                        line="/".join(pair),
                    )
                )
            if cast(Decimal, r["rate"]) < 0:
                p.problems.append(
                    tr(
                        "{dataset}: {line} has a negative rate",
                        dataset="work_center_rates",
                        line="/".join(pair),
                    )
                )
            p.rates[pair] = cast(Decimal, r["rate"])
    if "capacity_actuals" in maps:
        rows = _read(p, adapter, maps["capacity_actuals"], p.window)
        report_unknown("capacity_actuals", rows)
        hours: dict[tuple[date, str, str], Decimal] = defaultdict(Decimal)
        for r in rows:
            hours[(r["period"], str(r["work_center_code"]), str(r["activity_type_code"]))] += cast(
                Decimal, r["hours"]
            )
        p.capacity = dict(hours)


def _plan_workforce(
    p: SyncPlan,
    maps: dict[str, Mapping],
    adapter: SourceAdapter,
    existing: dict[tuple[int, str], Any],
) -> None:
    """HR's staff list and workforce actuals (ADR 0020): every code they name must be known."""
    known = {dim: _leaves(existing, p, dim) for dim in (COST_CENTER, STAFF_TYPE, STAFF_CATEGORY)}

    def report_unknown(dataset: str, rows: list[dict[str, Any]]) -> None:
        for fld, dim in (
            ("cost_center_code", COST_CENTER),
            ("staff_type_code", STAFF_TYPE),
            ("staff_category_code", STAFF_CATEGORY),
        ):
            p.problems += [
                tr(
                    "{dataset}: {what} {code} not found",
                    dataset=dataset,
                    what=tr(LABEL[dim]),
                    code=c,
                )
                for c in sorted({str(r[fld]) for r in rows} - known[dim])
            ]

    if "staff" in maps:
        rows = _read(p, adapter, staff_mapping(maps["staff"], p.pay_from_source))
        report_unknown("staff", rows)
        seen: set[str] = set()
        for r in rows:
            code, percent = str(r["code"]), r.get("contract_percent")
            if code in seen:
                p.problems.append(
                    tr("{dataset}: duplicate code {code}", dataset="staff", code=code)
                )
            seen.add(code)
            if percent is not None and not 0 < percent <= 100:
                p.problems.append(
                    tr(
                        "{dataset}: {code} has a contract percentage of {percent}",
                        dataset="staff",
                        code=code,
                        percent=percent,
                    )
                )
            if r.get("entry_date") and r.get("leave_date") and r["leave_date"] < r["entry_date"]:
                p.problems.append(
                    tr("{dataset}: {code} leaves before entering", dataset="staff", code=code)
                )
            if not str(r["title"] or "").strip():
                p.problems.append(tr("{dataset}: {code} has no title", dataset="staff", code=code))
            if r.get("monthly_salary") is not None and r["monthly_salary"] < 0:
                p.problems.append(
                    tr("{dataset}: {code} has a negative salary", dataset="staff", code=code)
                )
        p.staff = rows
    if "workforce_actuals" in maps:
        rows = _read(p, adapter, maps["workforce_actuals"], p.window)
        report_unknown("workforce_actuals", rows)
        cells: dict[tuple[date, str, str, str], tuple[Decimal, Decimal | None]] = {}
        for r in rows:
            key = (
                r["period"],
                str(r["cost_center_code"]),
                str(r["staff_type_code"]),
                str(r["staff_category_code"]),
            )
            heads, fte = cast(Decimal, r["headcount"]), cast(Decimal | None, r.get("fte"))
            if heads < 0 or (fte is not None and fte < 0):
                p.problems.append(
                    tr(
                        "{dataset}: negative values for {line}",
                        dataset="workforce_actuals",
                        line="/".join(key[1:]),
                    )
                )
            # Several rows per cell (e.g. per person) add up.
            before = cells.get(key)
            if before is not None:
                fte = fte if before[1] is None else before[1] + (fte or Decimal(0))
                heads += before[0]
            cells[key] = (heads, fte)
        p.workforce = cells


# How a changed member's fields read in the sync preview.
_FIELD_TEXT = {
    "name": mark("name"),
    "group": mark("group"),
    "parent": mark("parent"),
    "entity_code": mark("entity"),
    "account_type": mark("type"),
    "valid_from": mark("valid from"),
    "valid_to": mark("valid to"),
    "cost_center_code": mark("cost center"),
    "account_code": mark("account"),
    "variable_account_code": mark("variable account"),
    "external": mark("external"),
}


def _plan_sales(
    p: SyncPlan,
    adapter: SourceAdapter,
    m: Mapping,
    existing: dict[tuple[int, str], Any],
    entity: str | None,
) -> None:
    """Sales and order intake of the window (ADR 0043): every code a known leaf, every figure
    sales or order intake, several rows of a cell added up."""
    known = {dim: _leaves(existing, p, dim) for dim in (ENTITY, *(d for _, d in SALES_LINES))}
    unknown: dict[int, set[str]] = defaultdict(set)
    figures: set[str] = set()
    cells: dict[SalesKey, tuple[Decimal, Decimal | None]] = {}
    for rows in _read_batches(p, adapter, m, p.window):
        for r in rows:
            if entity is not None and r["entity_code"] != entity:
                continue
            codes = [r.get(fld) or None for fld, _ in SALES_LINES]
            for code, (_, dim) in zip(codes, SALES_LINES, strict=True):
                if code is not None and code not in known[dim]:
                    unknown[dim].add(code)
            if r["entity_code"] not in known[ENTITY]:
                unknown[ENTITY].add(str(r["entity_code"]))
            figures.add(str(r["figure"]))
            key: SalesKey = (r["period"], r["entity_code"], r["figure"], *codes)
            amount, quantity = cells.get(key, (Decimal(0), None))
            q = cast(Decimal | None, r.get("quantity"))
            cells[key] = (
                amount + cast(Decimal, r["amount"]),
                quantity if q is None else (quantity or Decimal(0)) + q,
            )
    for dim, missing in sorted(unknown.items()):
        p.problems += [
            tr(
                "{dataset}: {what} {code} not found",
                dataset="sales_actuals",
                what=tr(LABEL[dim]),
                code=c,
            )
            for c in sorted(missing)
        ]
    p.problems += [
        tr(
            "{dataset}: unknown figure {figure} (sales or order_intake)",
            dataset="sales_actuals",
            figure=f,
        )
        for f in sorted(figures - set(FIGURES))
    ]
    p.sales = cells


def _named(dim: int, code: str) -> str:
    """ "cost center CC1"."""
    return joined([tr(LABEL[dim]), code], " ")


def _shown(value: Any) -> str:
    match value:
        case None | "":
            return tr("none")
        case bool():
            return tr("yes") if value else tr("no")
        case _:
            return str(value)


# Attributes naming a member of another dimension: (attribute, dimension).
REFERENCES: dict[str, tuple[tuple[str, int], ...]] = {
    "work_centers": (("cost_center_code", COST_CENTER),),
    "activity_types": (("account_code", ACCOUNT), ("variable_account_code", ACCOUNT)),
    "customers": (("country_code", COUNTRY),),
}


def _leaves(existing: dict[tuple[int, str], Any], p: SyncPlan, dim: int) -> set[str]:
    """Leaf codes of a dimension as they will be after the run: stored and delivered ones."""
    return {c for (d, c), r in existing.items() if d == dim and not r.is_group} | {
        sm.code for sm in p.members.get(dim, []) if not sm.is_group
    }


def _sign_warnings(
    cells: dict[tuple[date, str, str, str], Decimal], accounts: list[SourceMember]
) -> list[str]:
    """Actuals are read in natural signs (T-7): costs, revenue and credits positive. Revenue
    accounts that total below zero mean the query delivers ledger signs (debit positive)."""
    revenue = {a.code for a in accounts if a.attrs.get("account_type") == "revenue"}
    total = sum((v for (_, _, _, acc), v in cells.items() if acc in revenue), Decimal(0))
    if total >= 0:
        return []
    return [
        tr(
            "Actuals look like ledger signs: the revenue accounts total {total}. Planlayer reads "
            "costs, revenue and credits as positive amounts; turn revenue and credit accounts "
            "around in the actuals query on Sources.",
            total=f"{total:,.2f}",
        )
    ]
