"""A sync run: the plan applied in one transaction, one sync at a time; unattended, only a plan
with nothing a person would be asked about (ADR 0012, 0039)."""

import logging
import time
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import (
    Connection,
    Engine,
    func,
    insert,
    select,
    update,
)

from planlayer.access import system_user
from planlayer.adapters.source import SourceAdapter
from planlayer.store.schema import (
    APP_SCHEMA,
    member,
    sync_run,
)
from planlayer.store.uow import Actor, unit_of_work
from planlayer.sync.common import DIMENSIONS, SYNC_LOCK, SyncError, SyncStopped
from planlayer.sync.plan import SyncPlan, plan
from planlayer.sync.write import (
    HierarchyCycle,
    _shadow,
    _write_actuals,
    _write_capacity_actuals,
    _write_hierarchy,
    _write_members,
    _write_rates,
    _write_sales_actuals,
    _write_staff,
    _write_workforce_actuals,
    rebuild_closure,
)
from planlayer.texts import tr

log = logging.getLogger(__name__)


# --- Run ------------------------------------------------------------------------------------------


@dataclass
class SyncResult:
    members: int  # every member the source delivered, all written again
    actual_rows: int  # the window's actual cells, all replaced
    matched: list[str]
    seconds: float = 0.0  # how long the run took, preview included
    # Of the members: new since the last sync, changed, and no longer delivered.
    new: int = 0
    changed: int = 0
    gone: int = 0


class _Steps:
    """Times the steps of a run; each is logged, and all are kept in the run's summary."""

    def __init__(self) -> None:
        self.started = time.perf_counter()
        self.last = self.started
        self.seconds: dict[str, float] = {}

    def done(self, step: str, detail: str = "") -> None:
        now = time.perf_counter()
        self.seconds[step] = round(now - self.last, 2)
        log.info("sync: %s in %.1f s%s", step, now - self.last, f" ({detail})" if detail else "")
        self.last = now

    @property
    def total(self) -> float:
        return round(time.perf_counter() - self.started, 2)


def run(
    engine: Engine,
    adapter: SourceAdapter,
    actor: Actor,
    entity: str | None = None,
    confirm: Iterable[str] = (),
    years: tuple[int, int] | None = None,
) -> SyncResult:
    """Plan and apply. ``actor`` is who asked for the run; the system user writes it, as for
    every job (ADR 0009), so an admin without access to cost centers can sync. ``confirm`` lists
    the matches (``Match.key``) the user confirmed; a run refuses while there are problems or
    unconfirmed matches. ``years`` is the window of fiscal years for actuals (see ``plan``)."""
    steps = _Steps()
    p = plan(engine, adapter, entity, years)
    steps.done("read the source", f"{len(p.datasets)} datasets")
    return _apply(engine, p, actor, entity, confirm, steps)


def sync_lock(conn: Connection) -> tuple[int, Any]:
    """The advisory lock of syncs, keyed by the app schema: advisory locks are per database, and
    installations (or test runs) in other schemas of it sync on their own."""
    schema = conn.get_execution_options()["schema_translate_map"][APP_SCHEMA]
    return SYNC_LOCK, func.hashtext(schema)


def stop_reasons(p: SyncPlan) -> list[str]:
    """What a person would be asked about before this plan is applied: problems, warnings,
    matches to confirm, and years the source no longer delivers actuals for. A scheduled sync
    stops on any of them (ADR 0039)."""
    reasons = p.problems[:5]
    if len(p.problems) > 5:
        reasons.append(f"and {len(p.problems) - 5} more problems")
    reasons += p.warnings
    if p.matches:
        codes = ", ".join(m.code for m in p.matches[:5])
        n = len(p.matches)
        reasons.append(f"{n} manual member(s) the source now delivers need confirming: {codes}")
    for y in p.years:
        if y.stored and not y.delivered:
            reasons.append(
                f"the source delivers no actuals for {y.fiscal_year}, which has {y.stored} cells"
            )
    return reasons


def run_unattended(engine: Engine, adapter: SourceAdapter, actor: Actor) -> SyncResult:
    """A sync nobody watches (ADR 0039): the default window, applied only when the plan has
    nothing a person would be asked about; otherwise ``SyncStopped`` with the reasons, and
    nothing written."""
    steps = _Steps()
    p = plan(engine, adapter)
    steps.done("read the source", f"{len(p.datasets)} datasets")
    if reasons := stop_reasons(p):
        raise SyncStopped(reasons)
    return _apply(engine, p, actor, None, (), steps)


def _apply(
    engine: Engine,
    p: SyncPlan,
    actor: Actor,
    entity: str | None,
    confirm: Iterable[str],
    steps: _Steps,
) -> SyncResult:
    if p.problems:
        raise SyncError(p.problems)
    unconfirmed = [m.key for m in p.matches if m.key not in set(confirm)]
    if unconfirmed:
        raise SyncError(
            [tr("confirm the match with the source: {match}", match=k) for k in unconfirmed]
        )

    with unit_of_work(engine, system_user(engine)) as conn:
        # One sync writes at a time: two would replace the same actuals.
        if not conn.execute(select(func.pg_try_advisory_xact_lock(*sync_lock(conn)))).scalar_one():
            raise SyncError([tr("another sync is running; try again when it is done")])
        run_id = conn.execute(
            insert(sync_run)
            .values(actor=actor.login, entity_filter=entity)
            .returning(sync_run.c.id)
        ).scalar_one()
        for match in p.matches:
            _shadow(conn, match, actor)
        for dim, members in p.members.items():
            _write_members(conn, dim, members)
        members_written = sum(len(ms) for ms in p.members.values())
        ids = {
            (d, c): i
            for d, c, i in conn.execute(select(member.c.dim_id, member.c.code, member.c.member_id))
        }
        for dim, hier_id in DIMENSIONS.values():
            if hier_id is not None and dim in p.members:
                _write_hierarchy(conn, hier_id, dim, p.members[dim], ids)
        try:
            rebuild_closure(conn)
        except HierarchyCycle as e:
            # The source's parents against a parent changed in Planlayer: nothing is written.
            raise SyncError(
                [tr("{problem}; reset the member's parent under Master data", problem=e)]
            ) from None
        steps.done("write members and hierarchies", f"{members_written} members")
        n = (
            _write_actuals(conn, p.actuals, ids, entity, p.window)
            if p.actual_cells is not None
            else 0
        )
        steps.done("write actuals", f"{n} cells")
        if p.rates is not None:
            _write_rates(conn, p.rates, ids)
        if p.capacity is not None:
            hours = _write_capacity_actuals(conn, p.capacity, ids, entity, p.window)
            steps.done("write rates and actual hours", f"{hours} cells")
        if p.staff is not None:
            _write_staff(conn, p.staff, ids, p.pay_from_source)
        if p.workforce is not None:
            cells = _write_workforce_actuals(conn, p.workforce, ids, entity, p.window)
            steps.done("write staff and workforce actuals", f"{cells} cells")
        if p.sales is not None:
            cells = _write_sales_actuals(conn, p.sales, ids, entity, p.window)
            steps.done("write sales actuals", f"{cells} cells")
        summary = {
            "window": [p.window.first, p.window.last] if p.window else None,
            "datasets": p.datasets,
            "new": len(p.new),
            "changed": len(p.changed),
            "gone": len(p.gone),
            "matched": [m.key for m in p.matches],
            "seconds": steps.seconds,
        }
        # now() is the transaction's start; the clock gives the real end.
        conn.execute(
            update(sync_run)
            .where(sync_run.c.id == run_id)
            .values(
                finished_at=func.clock_timestamp(),
                members=members_written,
                actual_rows=n,
                summary=summary,
            )
        )
    log.info("sync: done in %.1f s (%d members, %d actual cells)", steps.total, members_written, n)
    return SyncResult(
        members_written,
        n,
        [m.key for m in p.matches],
        steps.total,
        new=len(p.new),
        changed=len(p.changed),
        gone=len(p.gone),
    )
