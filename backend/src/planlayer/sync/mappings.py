"""The admin's dataset mappings (query and fields), the window of fiscal years for values per
period, and reading a dataset from the source (ADR 0012, 0025)."""

import logging
import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import date
from typing import Any

import pyarrow as pa
from sqlalchemy import (
    Connection,
    Engine,
    delete,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import DBAPIError

from planlayer.access import system_user
from planlayer.adapters.source import Query, SourceAdapter, SourceRefused
from planlayer.domain.periods import fiscal_year_of, fiscal_year_periods
from planlayer.store.schema import (
    ENTITY,
    dataset_mapping,
    fact_cost_center,
    installation,
    member,
    planning_round,
    version,
)
from planlayer.store.uow import Actor, unit_of_work
from planlayer.sync.common import (
    ACTUALS_CODE,
    DIMENSIONS,
    FIELDS,
    REQUIRED,
    MappingError,
    SyncError,
)
from planlayer.texts import english, plural, tr

log = logging.getLogger(__name__)


# --- Mappings -------------------------------------------------------------------------------------


@dataclass
class Mapping:
    dataset: str
    query: str
    fields: dict[str, str]  # field -> source column
    # {"parent": col} or {"levels": [{"code", "name"}]}; None: a flat list.
    hierarchy: dict[str, Any] | None = None

    def validate(self) -> None:
        if self.dataset not in FIELDS:
            raise MappingError(tr("unknown dataset {dataset}", dataset=self.dataset))
        if not self.query.strip():
            raise MappingError(tr("the query is empty"))
        check_query(self.query)
        unknown = set(self.fields) - set(FIELDS[self.dataset])
        if unknown:
            raise MappingError(
                plural(
                    len(unknown),
                    "unknown field: {fields}",
                    "unknown fields: {fields}",
                    fields=", ".join(sorted(unknown)),
                )
            )
        missing = [f for f in REQUIRED[self.dataset] if not self.fields.get(f)]
        if missing:
            raise MappingError(tr("name a column for: {fields}", fields=", ".join(missing)))
        has_tree = DIMENSIONS.get(self.dataset, (0, None))[1] is not None
        h = self.hierarchy
        if not has_tree:
            if h:
                raise MappingError(tr("{dataset} has no hierarchy", dataset=self.dataset))
            return
        if not h:
            return  # a flat list: every member at the top level
        if ("parent" in h) == ("levels" in h):
            raise MappingError(tr("name a parent column, or level columns"))
        if "levels" in h and (
            not h["levels"] or any(not lv.get("code") or not lv.get("name") for lv in h["levels"])
        ):
            raise MappingError(tr("every level needs a code and a name column"))

    def columns(self) -> dict[str, str]:
        """Contract field -> source column, hierarchy columns included."""
        out = {f: c for f, c in self.fields.items() if c}
        h = self.hierarchy or {}
        if "parent" in h:
            out["__parent"] = h["parent"]
        for i, lv in enumerate(h.get("levels", [])):
            out[f"__l{i}_code"], out[f"__l{i}_name"] = lv["code"], lv["name"]
        return out

    def contract(self) -> pa.Schema:
        types = FIELDS[self.dataset]
        return pa.schema([(f, types.get(f, pa.string())) for f in self.columns()])


def mappings(conn: Connection) -> dict[str, Mapping]:
    return {
        r.dataset: Mapping(r.dataset, r.query, dict(r.fields), r.hierarchy)
        for r in conn.execute(select(dataset_mapping))
    }


def save_mapping(engine: Engine, actor: Actor, m: Mapping) -> None:
    m.validate()
    with unit_of_work(engine, actor) as conn:
        stmt = pg_insert(dataset_mapping).values(
            dataset=m.dataset,
            query=m.query,
            fields=m.fields,
            hierarchy=m.hierarchy,
            updated_by=actor.login,
        )
        conn.execute(
            stmt.on_conflict_do_update(
                index_elements=[dataset_mapping.c.dataset],
                set_={
                    "query": stmt.excluded.query,
                    "fields": stmt.excluded.fields,
                    "hierarchy": stmt.excluded.hierarchy,
                    "updated_by": actor.login,
                    "updated_at": func.now(),
                },
            )
        )


def delete_mapping(engine: Engine, actor: Actor, dataset: str) -> None:
    with unit_of_work(engine, actor) as conn:
        conn.execute(delete(dataset_mapping).where(dataset_mapping.c.dataset == dataset))


# Pay in the dataset ``staff`` (ADR 0025): read from the source only when the admin turns it on.
PAY_FIELDS = ("monthly_salary",)


def pay_from_source(conn: Connection) -> bool:
    return bool(conn.execute(select(installation.c.pay_from_source)).scalar_one())


def set_pay_from_source(engine: Engine, actor: Actor, on: bool) -> None:
    """On, the sync replaces HR's salaries with the source's; off, HR uploads them."""
    with unit_of_work(engine, actor) as conn:
        conn.execute(update(installation).values(pay_from_source=on))


def staff_mapping(m: Mapping, pay: bool) -> Mapping:
    """The staff mapping as the sync reads it: without its pay columns unless ``pay``."""
    if pay:
        return m
    return replace(m, fields={f: c for f, c in m.fields.items() if f not in PAY_FIELDS})


# Datasets of values per period: synced for a window of fiscal years.
PERIOD_DATASETS = ("actuals", "capacity_actuals", "workforce_actuals", "sales_actuals")


@dataclass(frozen=True)
class Window:
    """Fiscal years ``first`` to ``last``, both included, as the periods they span."""

    first: int
    last: int
    start_month: int = 1

    @property
    def period_from(self) -> date:
        return fiscal_year_periods(self.first, self.start_month)[0]

    @property
    def period_to(self) -> date:
        return fiscal_year_periods(self.last, self.start_month)[-1]

    @property
    def after(self) -> date:
        """The first day after the window."""
        return fiscal_year_periods(self.last + 1, self.start_month)[0]


def start_month(conn: Connection) -> int:
    return int(conn.execute(select(installation.c.fiscal_year_start_month)).scalar_one())


def default_window(conn: Connection) -> Window | None:
    """The fiscal years the setup and open rounds compare with: each round's year and the year
    before. None without such rounds: every year the source delivers."""
    years = set(
        conn.execute(
            select(planning_round.c.fiscal_year).where(planning_round.c.status != "closed")
        ).scalars()
    )
    if not years:
        return None
    return Window(min(years) - 1, max(years), start_month(conn))


def window_of(conn: Connection, years: tuple[int, int] | None) -> Window | None:
    """The window for the years asked for, or the default one."""
    if years is None:
        return default_window(conn)
    first, last = years
    if first > last:
        raise SyncError(
            [
                tr(
                    "the window's first year {first} is after its last year {last}",
                    first=first,
                    last=last,
                )
            ]
        )
    return Window(first, last, start_month(conn))


@dataclass
class Years:
    """What the Sync page offers: the default window, and per fiscal year the actual cells
    stored, for the years stored or planned (and the one after the last round)."""

    default: Window | None
    stored: dict[int, int]


def years(engine: Engine) -> Years:
    # Counted as the system user, the sync's writer (row-level security, ADR 0009).
    with unit_of_work(engine, system_user(engine)) as conn:
        default = default_window(conn)
        stored = _stored_actuals(conn, None, start_month(conn), None)
        rounds = set(conn.execute(select(planning_round.c.fiscal_year)).scalars())
    known = set(stored) | rounds | ({default.first, default.last} if default else set())
    if not known:
        return Years(default, {})
    span = range(min(known), max(known) + 2)
    return Years(default, {y: stored.get(y, 0) for y in span})


def read_batches(
    adapter: SourceAdapter, m: Mapping, limit: int | None = None, window: Window | None = None
) -> Iterator[list[dict[str, Any]]]:
    """The mapped dataset's rows, cast to its contract, a batch at a time as the source sends
    them: a large dataset is never held whole. A dataset of values per period reads only the
    window's periods: the read adds a filter on the column mapped to ``period`` to the admin's
    query, which the source applies before sending rows. A period is any day of its month (a
    date, a timestamp or ISO text); it counts as the month, so daily rows add up."""
    within = None
    if m.dataset in PERIOD_DATASETS and window is not None:
        within = ("period", window.period_from, window.after)
    query = Query(m.query, within, limit)
    contract = m.contract()
    for batch in adapter.read(query, contract, m.columns()):
        rows: list[dict[str, Any]] = batch.to_pylist()
        if m.dataset in PERIOD_DATASETS:
            for r in rows:
                if r["period"] is not None:
                    r["period"] = r["period"].replace(day=1)
        yield rows


def read(
    adapter: SourceAdapter, m: Mapping, limit: int | None = None, window: Window | None = None
) -> list[dict[str, Any]]:
    """``read_batches`` as one list."""
    return [r for rows in read_batches(adapter, m, limit, window) for r in rows]


def default_mappings(schema: str) -> list[Mapping]:
    """Queries on the contract views of the generated test warehouse (tools/gen_testdata)."""
    s = schema
    hier = "{s}.v_{d}_hierarchy h LEFT JOIN {s}.v_{d}s c ON c.{d}_code = h.member_code"
    return [
        Mapping(
            "entities",
            f"SELECT entity_code, entity_name FROM {s}.v_entities",
            {"code": "entity_code", "name": "entity_name"},
        ),
        Mapping(
            "cost_centers",
            "SELECT h.member_code, h.member_name, h.parent_code, h.is_group, h.sort_order, "
            "c.entity_code, c.owner, c.valid_from, c.valid_to "
            f"FROM {hier.format(s=s, d='cost_center')}",
            {
                "code": "member_code",
                "name": "member_name",
                "is_group": "is_group",
                "sort_order": "sort_order",
                "entity_code": "entity_code",
                "owner": "owner",
                "valid_from": "valid_from",
                "valid_to": "valid_to",
            },
            {"parent": "parent_code"},
        ),
        Mapping(
            "accounts",
            "SELECT h.member_code, h.member_name, h.parent_code, h.is_group, h.sort_order, "
            f"c.account_type FROM {hier.format(s=s, d='account')}",
            {
                "code": "member_code",
                "name": "member_name",
                "is_group": "is_group",
                "sort_order": "sort_order",
                "account_type": "account_type",
            },
            {"parent": "parent_code"},
        ),
        Mapping(
            "actuals",
            "SELECT posting_month, company_code, cost_center, gl_account, amount_eur "
            f"FROM {s}.v_gl_actuals_natural",
            {
                "period": "posting_month",
                "entity_code": "company_code",
                "cost_center_code": "cost_center",
                "account_code": "gl_account",
                "amount": "amount_eur",
            },
        ),
        Mapping(
            "activity_types",
            "SELECT activity_type_code, activity_type_name, account_code, variable_account_code "
            f"FROM {s}.v_activity_types",
            {
                "code": "activity_type_code",
                "name": "activity_type_name",
                "account_code": "account_code",
                "variable_account_code": "variable_account_code",
            },
        ),
        Mapping(
            "work_centers",
            f"SELECT work_center_code, work_center_name, cost_center_code FROM {s}.v_work_centers",
            {
                "code": "work_center_code",
                "name": "work_center_name",
                "cost_center_code": "cost_center_code",
            },
        ),
        Mapping(
            "work_center_rates",
            f"SELECT work_center_code, activity_type_code, rate FROM {s}.v_work_center_rates",
            {f: f for f in REQUIRED["work_center_rates"]},
        ),
        Mapping(
            "capacity_actuals",
            "SELECT posting_month, work_center, activity_type, actual_hours "
            f"FROM {s}.v_capacity_actuals",
            {
                "period": "posting_month",
                "work_center_code": "work_center",
                "activity_type_code": "activity_type",
                "hours": "actual_hours",
            },
        ),
        # Workforce planning (ADR 0020): staff types are Planlayer's seeded ones.
        Mapping(
            "staff_categories",
            f"SELECT job_family, job_family_name FROM {s}.v_job_families",
            {"code": "job_family", "name": "job_family_name"},
        ),
        Mapping(
            "staff",
            "SELECT personnel_no, cost_center, job_title, employee_name, employee_group, "
            f"job_family, entry_date, exit_date, contract_pct, monthly_salary FROM {s}.v_staff",
            {
                "code": "personnel_no",
                "cost_center_code": "cost_center",
                "title": "job_title",
                "person_name": "employee_name",
                "staff_type_code": "employee_group",
                "staff_category_code": "job_family",
                "entry_date": "entry_date",
                "leave_date": "exit_date",
                "contract_percent": "contract_pct",
                "monthly_salary": "monthly_salary",
            },
        ),
        Mapping(
            "workforce_actuals",
            "SELECT snapshot_month, cost_center, employee_group, job_family, headcount, fte "
            f"FROM {s}.v_workforce_actuals",
            {
                "period": "snapshot_month",
                "cost_center_code": "cost_center",
                "staff_type_code": "employee_group",
                "staff_category_code": "job_family",
                "headcount": "headcount",
                "fte": "fte",
            },
        ),
        # Sales planning (ADR 0043).
        Mapping(
            "business_lines",
            "SELECT member_code, member_name, parent_code, is_group, sort_order "
            f"FROM {s}.v_business_line_hierarchy",
            {
                "code": "member_code",
                "name": "member_name",
                "is_group": "is_group",
                "sort_order": "sort_order",
            },
            {"parent": "parent_code"},
        ),
        Mapping(
            "products",
            "SELECT member_code, member_name, parent_code, is_group, sort_order "
            f"FROM {s}.v_product_hierarchy",
            {
                "code": "member_code",
                "name": "member_name",
                "is_group": "is_group",
                "sort_order": "sort_order",
            },
            {"parent": "parent_code"},
        ),
        Mapping(
            "countries",
            "SELECT member_code, member_name, parent_code, is_group, sort_order "
            f"FROM {s}.v_country_hierarchy",
            {
                "code": "member_code",
                "name": "member_name",
                "is_group": "is_group",
                "sort_order": "sort_order",
            },
            {"parent": "parent_code"},
        ),
        Mapping(
            "customers",
            "SELECT customer_code, customer_name, country_code, sales_rep, segment "
            f"FROM {s}.v_customers",
            {
                "code": "customer_code",
                "name": "customer_name",
                "country_code": "country_code",
                "sales_rep": "sales_rep",
                "segment": "segment",
            },
        ),
        Mapping(
            "sales_actuals",
            "SELECT period, entity_code, figure, amount, quantity, business_line_code, "
            f"customer_code, product_code, country_code FROM {s}.v_sales_figures",
            {f: f for f in FIELDS["sales_actuals"]},
        ),
    ]


# A query the source refuses, or values that don't fit the contract: reported, not raised, so
# the admin sees every dataset's problems at once.
SOURCE_ERRORS = (DBAPIError, pa.ArrowException, SourceRefused)


# Leading comments and blanks of a query, before its first word.
_LEADING = re.compile(r"\A(?:\s+|--[^\n]*(?:\n|\Z)|/\*.*?\*/)*", re.S)


def check_query(sql: str) -> None:
    """A query is one SELECT (or WITH … SELECT) statement: it is read as a subquery."""
    rest = _LEADING.sub("", sql, count=1)
    first = rest.split(None, 1)[0].lower() if rest.strip() else ""
    if first not in ("select", "with", "(select", "values", "table"):
        raise MappingError(tr("a query starts with SELECT or WITH"))


def source_error(e: Exception, adapter: SourceAdapter | None = None) -> str:
    """What the source said, for the admin: its first line; for a syntax error, how the query
    is run, since the error's position counts in that wrapping; for a table the source doesn't
    find, the readable tables and views of that name, from ``adapter``."""
    if isinstance(e, SourceRefused):
        return str(e)
    orig = getattr(e, "orig", None)
    detail = str(orig or e).splitlines()[0]
    match getattr(orig, "sqlstate", None):
        case "42601":  # syntax error
            return tr(
                "the source refused the query: {error} (the query runs as SELECT … FROM (query) "
                "AS src: one SELECT or WITH statement, without a semicolon inside)",
                error=detail,
            )
        case "42P01" if adapter is not None and (missing := _MISSING.search(detail)):
            hint = _missing_hint(adapter, missing.group(1))
            if hint is not None:
                return tr("the source refused the query: {error}. {hint}", error=detail, hint=hint)
    return tr("the source refused the query: {error}", error=detail)


# The undefined-table error names the table as the query wrote it, with its schema if any.
_MISSING = re.compile(r'relation "([^"]+)" does not exist')


def _missing_hint(adapter: SourceAdapter, written: str) -> str | None:
    """Where a table the query names without its schema, or in the wrong one, can be read."""
    try:
        found = [f"{r.schema}.{r.name}" for r in adapter.relations(written.rsplit(".", 1)[-1])]
    except SOURCE_ERRORS as e:
        log.warning("source: looking up %s failed: %s", written, english(e))
        return None
    found = [f for f in found if f != written]
    if not found:
        return tr("No table or view of that name is readable; Source tables lists those that are.")
    names = ", ".join(found[:5])
    if len(found) > 5:
        return plural(
            len(found) - 5,
            "Readable as {names} and {count} more: name the schema with the table.",
            "Readable as {names} and {count} more: name the schema with the table.",
            names=names,
        )
    return tr("Readable as {names}: name the schema with the table.", names=names)


def actuals_version_id(conn: Connection) -> int:
    found = conn.execute(
        select(version.c.version_id).where(version.c.code == ACTUALS_CODE)
    ).scalar()
    if found is not None:
        return int(found)
    return int(
        conn.execute(
            insert(version)
            .values(code=ACTUALS_CODE, name="Actuals", kind="actuals")
            .returning(version.c.version_id)
        ).scalar_one()
    )


def _stored_actuals(
    conn: Connection, window: Window | None, fy_start: int, entity: str | None
) -> dict[int, int]:
    """Stored actual cells per fiscal year in the window."""
    f = fact_cost_center
    query = (
        select(f.c.period, func.count())
        .join(version, version.c.version_id == f.c.version_id)
        .where(version.c.code == ACTUALS_CODE)
        .group_by(f.c.period)
    )
    if window is not None:
        query = query.where(f.c.period.between(window.period_from, window.period_to))
    if entity is not None:
        ent = member.alias("ent")
        query = query.join(ent, ent.c.member_id == f.c.dim_entity).where(
            ent.c.dim_id == ENTITY, ent.c.code == entity
        )
    out: dict[int, int] = defaultdict(int)
    for period, n in conn.execute(query):
        out[fiscal_year_of(period, fy_start)] += n
    return dict(out)
