"""The Overview for sales (ADR 0043): one figure's year totals of every entity the user reads, or
of one, by a dimension of the round's lines, against last year's actuals. Each row lists the
entities behind it, with their status and the decisions the user may take.

Totals are each entity's sheet summed: its lines as the sheet shows them (customers outside the
detail rule on *Other customers*), a forecast's closed months as actuals."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import Engine

from planlayer.access import User
from planlayer.domain.totals import deviation
from planlayer.domain.workflow import Action, Status
from planlayer.rounds import NotFoundError, RoundRef
from planlayer.sales.setup import Dimension, Figure, settings_of
from planlayer.sales.sheet import SalesGrid, read_grid_in
from planlayer.sales.status import status_in
from planlayer.store.uow import unit_of_work
from planlayer.texts import tr
from planlayer.words import FIGURE, SALES_DIMENSION

Amount = Decimal | None


@dataclass
class EntityShare:
    code: str
    name: str
    prior: Amount
    plan: Amount


@dataclass
class ReviewRow:
    code: str
    name: str
    prior: Amount  # last year's actuals
    plan: Amount
    deviation: Amount = None
    percent: Amount = None
    shares: list[EntityShare] = field(default_factory=list)  # the entities behind it


@dataclass
class ReviewEntity:
    code: str
    name: str
    status: Status
    actions: list[Action]


@dataclass
class SalesOverview:
    round: RoundRef
    figure: Figure
    figures: list[Figure]
    by: Dimension
    dimensions: list[Dimension]  # the round's line dimensions, outer first
    entity: str | None  # None: every entity the user reads
    entities: list[ReviewEntity]  # those shown, with their status
    rows: list[ReviewRow]
    total: ReviewRow


def _sum(values: list[Amount]) -> Amount:
    found = [v for v in values if v is not None]
    return sum(found, Decimal(0)) if found else None


def _add(a: Amount, b: Amount) -> Amount:
    return b if a is None else a if b is None else a + b


def overview(
    engine: Engine,
    user: User,
    code: str,
    *,
    entity: str | None = None,
    figure: Figure | None = None,
    by: Dimension | None = None,
    today: date,
) -> SalesOverview:
    """``by``: the outer dimension (default) or the inner one."""
    with unit_of_work(engine, user) as conn:
        st = status_in(conn, user, code, today)
        rows_of = {r.code: r for r in st.rows}
        if entity is not None and entity not in rows_of:
            raise NotFoundError(tr("entity {code} not found", code=entity))
        shown = [entity] if entity is not None else list(rows_of)
        grids: list[SalesGrid] = [
            read_grid_in(conn, user, code, e, figure, with_comparisons=False) for e in shown
        ]
        if grids:
            first = grids[0]
            dims: list[Dimension] = [first.outer] + ([first.inner] if first.inner else [])
            figures, chosen = first.figures, first.figure
        else:
            # No entity to show: the round's settings still name the choices.
            settings = settings_of(conn, st.round.version_id)
            if settings is None:
                raise NotFoundError(tr("{code} doesn't plan sales", code=code))
            dims = [settings.outer] + ([settings.inner] if settings.inner else [])
            figures = settings.figures
            chosen = figure or settings.figures[0]
            if chosen not in figures:
                raise NotFoundError(
                    tr("{code} doesn't plan {figure}", code=code, figure=tr(FIGURE[chosen]))
                )
    by = by or dims[0]
    if by not in dims:
        raise NotFoundError(
            tr("the round's sales lines have no {dimension}", dimension=tr(SALES_DIMENSION[by]))
        )
    inner = by != dims[0]

    names: dict[str, str] = {}
    shares: dict[str, dict[str, EntityShare]] = defaultdict(dict)
    for g in grids:
        for line in g.rows:
            if line.kind != "line":
                continue
            key = line.inner_code if inner else line.code
            if key is None:
                continue
            names[key] = (line.inner_name if inner else line.name) or key
            prior = _sum(line.prior)
            plan = _sum([c.value for c in line.plan])
            if prior is None and plan is None:
                continue
            was = shares[key].get(g.entity_code)
            shares[key][g.entity_code] = EntityShare(
                g.entity_code,
                g.entity_name,
                _add(was.prior if was else None, prior),
                _add(was.plan if was else None, plan),
            )

    def row(key: str, name: str, parts: list[EntityShare]) -> ReviewRow:
        r = ReviewRow(key, name, _sum([s.prior for s in parts]), _sum([s.plan for s in parts]))
        r.deviation, r.percent = deviation(r.plan, r.prior)
        r.shares = sorted(parts, key=lambda s: s.code)
        return r

    rows = [row(k, names[k], list(v.values())) for k, v in shares.items()]
    # The largest first, by the larger of plan and last year; the built-in lines last.
    rows.sort(key=lambda r: (r.code.startswith("-"), -max(r.plan or 0, r.prior or 0), r.name))
    by_entity: dict[str, list[EntityShare]] = defaultdict(list)
    for r in rows:
        for s in r.shares:
            by_entity[s.code].append(s)
    total = row(
        "",
        tr("Total"),
        [
            EntityShare(
                e, parts[0].name, _sum([s.prior for s in parts]), _sum([s.plan for s in parts])
            )
            for e, parts in by_entity.items()
        ],
    )
    return SalesOverview(
        st.round,
        chosen,
        figures,
        by,
        dims,
        entity,
        [
            ReviewEntity(r.code, r.name, r.status or "not_started", r.actions)
            for c in shown
            for r in [rows_of[c]]
        ],
        rows,
        total,
    )
