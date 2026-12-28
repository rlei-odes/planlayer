"""The setup page's view of a round and saving it all or nothing (E-03, ADR 0014)."""

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Connection,
    Engine,
    Table,
    delete,
    func,
    insert,
    select,
    tuple_,
    union,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert

from planlayer.access import User
from planlayer.domain.entry_forms import Form
from planlayer.domain.periods import (
    closed_months,
)
from planlayer.domain.totals import PLACEMENTS, Placement
from planlayer.domain.workforce import Mode
from planlayer.rounds.core import (
    Clearing,
    Grain,
    RoundError,
    RoundRef,
    _check_periods,
    _member_id,
    account_scopes,
    fiscal_periods,
    get_round,
    latest_actuals,
    module_accounts,
)
from planlayer.rounds.creating import CARRY_ITEMS, CarryOver, _round_members
from planlayer.rounds.forms import (
    Comparison,
    _exclude,
    _include,
    _set_comparisons,
    _set_default_form,
    _set_entry_form,
)
from planlayer.store.bulk import chunked
from planlayer.store.schema import (
    ACCOUNT,
    COST_CENTER,
    MODULE_CAPACITY,
    MODULE_COST_CENTER,
    MODULE_WORKFORCE,
    account_set,
    account_set_account,
    account_set_assignment,
    account_total_line,
    capacity_line,
    capacity_position,
    capacity_unit,
    comparison,
    credit_account,
    dataset_mapping,
    entry_form,
    fact_capacity,
    fact_cost_center,
    fact_sales,
    fact_workforce,
    forwarding_account,
    member,
    module_account,
    not_planned_account,
    pay_account,
    planning_round,
    round_member,
    round_module,
    seasonality_profile,
    version,
)
from planlayer.store.uow import system_rights, unit_of_work
from planlayer.texts import tr

if TYPE_CHECKING:
    from planlayer.capex import CapexSettings
    from planlayer.sales import SalesSettings


@dataclass
class EntryFormRule:
    account_code: str  # an account group or an account
    form: Form
    profile_code: str | None = None
    reference_version_code: str | None = None
    even: bool = False  # monthly: a typed year total spreads evenly


@dataclass
class TotalLineRule:
    """The total line an account group or account is placed in where use doesn't decide
    (ADR 0038)."""

    account_code: str
    line: Placement


@dataclass
class AccountSet:
    """A named list of accounts and account groups, assigned to cost center nodes or cost
    centers (ADR 0014)."""

    name: str
    accounts: list[str]  # account or account group codes
    assigned_to: list[str] = field(default_factory=list)  # cost center node or cost center codes


@dataclass
class Setup:
    """A round's whole setup, as the setup page edits it."""

    default_form: Form
    entry_forms: list[EntryFormRule]
    comparisons: list[Comparison]
    not_planned_accounts: list[str]
    deadline: date | None
    # Productive cost centers (ADR 0013), by code: hours typed per line of their work centers,
    # and hours from their positions (ADR 0027). Either makes a cost center productive.
    capacity_work_centers: list[str] = field(default_factory=list)
    capacity_workforce: list[str] = field(default_factory=list)
    fte_hours: Decimal | None = None  # hours a full-time position works in the year
    # Cost centers planned in the round, by code; None leaves them as they are.
    planned_cost_centers: list[str] | None = None
    account_sets: list[AccountSet] = field(default_factory=list)
    grain: Grain = "month"
    actuals_through: date | None = None  # forecasts: the last closed month (ADR 0015)
    # Workforce planning's mode (ADR 0020); None: the round doesn't plan its workforce.
    workforce_mode: Mode | None = None
    # Personnel costs from positions (ADR 0022).
    personnel_costs: bool = False
    # Capex planning (ADR 0028): its settings; None: the round doesn't plan investments.
    capex: "CapexSettings | None" = None
    # Sales planning (ADR 0043): its settings; None: the round doesn't plan sales.
    sales: "SalesSettings | None" = None
    # The account groups (or accounts) cost center planning plans (ADR 0038); empty: all.
    module_accounts: list[str] = field(default_factory=list)
    total_lines: list[TotalLineRule] = field(default_factory=list)
    # The default form's basis, as an entry form rule names it (ADR 0007).
    default_profile_code: str | None = None
    default_reference_version_code: str | None = None
    default_even: bool = False
    # Capacity planning (ADR 0013) is on, also before any cost center is productive; a
    # productive cost center turns it on.
    capacity: bool = False


@dataclass
class SetupView:
    round: RoundRef
    copied_from: str | None
    setup: Setup
    actuals_available: bool  # synced actuals exist, so actuals comparisons and references work
    enabled_cost_centers: int
    sample_cost_center: str | None  # a name for the preview
    periods: list[date]
    created: "Created | None" = None
    latest_actuals: date | None = None  # the latest month with synced actuals
    # Positions planned: per planned cost center, the people Add staff from HR would add.
    staff_to_add: dict[str, int] | None = None


@dataclass
class Created:
    """How a round was created (ADR 0014); ``carried`` is None for a round set up from the
    defaults."""

    by: str | None
    at: datetime | None
    carried: CarryOver | None
    cells: int | None  # plan values copied; None: none were carried
    hours: int | None = None  # planned hour cells copied (ADR 0016)
    sales: int | None = None  # sales plan values copied (ADR 0043)
    investments: int | None = None  # investments copied (ADR 0044)


def _created(conn: Connection, version_id: int) -> Created | None:
    row = conn.execute(
        select(
            planning_round.c.created_by, planning_round.c.created_at, planning_round.c.carried
        ).where(planning_round.c.version_id == version_id)
    ).one()
    if row.created_at is None:
        return None  # created before rounds kept a record
    record = row.carried
    if record is None:
        return Created(row.created_by, row.created_at, None, None)
    carry = CarryOver(
        **{k: bool(record.get(k, False)) for k in CARRY_ITEMS}, uplift=Decimal(record["uplift"])
    )
    return Created(
        row.created_by,
        row.created_at,
        carry,
        record.get("cells"),
        record.get("hours"),
        record.get("sales"),
        record.get("investments"),
    )


def setup_of(engine: Engine, user: User, code: str) -> SetupView:
    user.require_controller()
    with unit_of_work(engine, user) as conn:
        r = get_round(conn, code)
        acc, ref = member.alias("acc"), version.alias("ref")
        default, default_profile, default_reference, default_even = conn.execute(
            select(
                round_module.c.default_form,
                seasonality_profile.c.code,
                ref.c.code,
                round_module.c.even,
            )
            .outerjoin(
                seasonality_profile, seasonality_profile.c.profile_id == round_module.c.profile_id
            )
            .outerjoin(ref, ref.c.version_id == round_module.c.reference_version_id)
            .where(
                round_module.c.version_id == r.version_id,
                round_module.c.module == MODULE_COST_CENTER,
            )
        ).one()
        rules = [
            EntryFormRule(a, f, p, v, e)
            for a, f, p, v, e in conn.execute(
                select(
                    acc.c.code,
                    entry_form.c.form,
                    seasonality_profile.c.code,
                    ref.c.code,
                    entry_form.c.even,
                )
                .join(acc, acc.c.member_id == entry_form.c.account_id)
                .outerjoin(
                    seasonality_profile,
                    seasonality_profile.c.profile_id == entry_form.c.profile_id,
                )
                .outerjoin(ref, ref.c.version_id == entry_form.c.reference_version_id)
                .where(
                    entry_form.c.version_id == r.version_id,
                    entry_form.c.module == MODULE_COST_CENTER,
                )
                .order_by(acc.c.code)
            )
        ]
        columns = [
            Comparison(k, v, n, t)
            for k, v, n, t in conn.execute(
                select(comparison.c.kind, version.c.code, comparison.c.note, comparison.c.through)
                .outerjoin(version, version.c.version_id == comparison.c.compare_version_id)
                .where(
                    comparison.c.version_id == r.version_id,
                    comparison.c.module == MODULE_COST_CENTER,
                )
                .order_by(comparison.c.position)
            )
        ]
        not_planned = list(
            conn.execute(
                select(member.c.code)
                .join(not_planned_account, not_planned_account.c.account_id == member.c.member_id)
                .where(not_planned_account.c.version_id == r.version_id)
                .order_by(member.c.code)
            ).scalars()
        )
        sets = _account_sets(conn, r.version_id)
        in_module = _codes(conn, module_account, r.version_id)
        placed = [
            TotalLineRule(code, line)
            for code, line in conn.execute(
                select(member.c.code, account_total_line.c.line)
                .join(member, member.c.member_id == account_total_line.c.account_id)
                .where(
                    account_total_line.c.version_id == r.version_id,
                    account_total_line.c.module == MODULE_COST_CENTER,
                )
                .order_by(member.c.code)
            )
        ]
        copied = conn.execute(
            select(version.c.code)
            .join(planning_round, planning_round.c.copied_from == version.c.version_id)
            .where(planning_round.c.version_id == r.version_id)
        ).scalar()
        periods = fiscal_periods(conn, r.fiscal_year)
        created = _created(conn, r.version_id)
        actuals = (
            conn.execute(
                select(dataset_mapping.c.dataset).where(dataset_mapping.c.dataset == "actuals")
            ).first()
            is not None
        )
        enabled = conn.execute(
            select(member.c.code, member.c.name, member.c.member_id)
            .join(round_member, round_member.c.member_id == member.c.member_id)
            .where(
                round_member.c.version_id == r.version_id,
                round_member.c.module == MODULE_COST_CENTER,
                round_member.c.enabled.is_(True),
            )
            .order_by(member.c.code)
        ).all()
        # Imported here: capacity planning builds on this module.
        from planlayer.capacity import fte_hours, sources

        found = sources(conn, r.version_id)
        codes = dict(
            conn.execute(
                select(member.c.member_id, member.c.code).where(member.c.member_id.in_(found))
            ).all()
        )
        typed = sorted(codes[cc] for cc, (on, _) in found.items() if on)
        staffed = sorted(codes[cc] for cc, (_, on) in found.items() if on)
        hours = fte_hours(conn, r.version_id)
        capacity_on: bool = conn.execute(
            select(planning_round.c.capacity).where(planning_round.c.version_id == r.version_id)
        ).scalar_one()
        workforce: Mode | None = conn.execute(
            select(round_module.c.mode).where(
                round_module.c.version_id == r.version_id,
                round_module.c.module == MODULE_WORKFORCE,
            )
        ).scalar()
        # Imported here: personnel costs build on this module.
        from planlayer.personnel import module_on

        personnel = module_on(conn, r.version_id)
        # Imported here: capex planning builds on this module.
        from planlayer.capex import settings_of

        capex = settings_of(conn, r.version_id)
        # Imported here: sales planning builds on this module.
        from planlayer.sales import settings_of as sales_settings_of

        sales = sales_settings_of(conn, r.version_id)
        to_add: dict[str, int] | None = None
        if workforce == "positions":
            # Imported here: workforce planning builds on this module.
            from planlayer.workforce import staff_to_add

            ids = {m: c for c, _, m in enabled}
            to_add = {
                ids[m]: n for m, n in staff_to_add(conn, r.version_id, periods, list(ids)).items()
            }
    return SetupView(
        r,
        copied,
        Setup(
            default,
            rules,
            columns,
            not_planned,
            r.deadline,
            typed,
            staffed,
            hours,
            [c for c, _, _ in enabled],
            sets,
            r.grain,
            r.actuals_through,
            workforce,
            personnel,
            capex,
            sales,
            in_module,
            placed,
            default_profile,
            default_reference,
            default_even,
            capacity_on or bool(typed or staffed),
        ),
        actuals,
        len(enabled),
        enabled[0][1] if enabled else None,
        periods,
        created,
        latest_actuals(engine, user),
        to_add,
    )


def _codes(conn: Connection, table: Table, version_id: int) -> list[str]:
    return list(
        conn.execute(
            select(member.c.code)
            .join(table, table.c.account_id == member.c.member_id)
            .where(table.c.version_id == version_id, table.c.module == MODULE_COST_CENTER)
            .order_by(member.c.code)
        ).scalars()
    )


def _set_module_accounts(conn: Connection, r: RoundRef, setup: Setup) -> None:
    """Replace the module's account groups and the total lines set on accounts."""
    for table in (module_account, account_total_line):
        conn.execute(
            delete(table).where(
                table.c.version_id == r.version_id, table.c.module == MODULE_COST_CENTER
            )
        )
    groups = {_member_id(conn, ACCOUNT, code) for code in setup.module_accounts}
    if groups:
        conn.execute(
            insert(module_account),
            [
                {"version_id": r.version_id, "module": MODULE_COST_CENTER, "account_id": a}
                for a in sorted(groups)
            ],
        )
    seen: set[str] = set()
    for rule in setup.total_lines:
        if rule.account_code in seen:
            raise RoundError(tr("{code} has two total lines", code=rule.account_code))
        if rule.line not in PLACEMENTS:
            raise RoundError(tr("unknown total line {line}", line=rule.line))
        seen.add(rule.account_code)
        conn.execute(
            insert(account_total_line).values(
                version_id=r.version_id,
                module=MODULE_COST_CENTER,
                account_id=_member_id(conn, ACCOUNT, rule.account_code),
                line=rule.line,
            )
        )


def _account_sets(conn: Connection, version_id: int) -> list[AccountSet]:
    sets = {
        set_id: AccountSet(name, [], [])
        for set_id, name in conn.execute(
            select(account_set.c.set_id, account_set.c.name)
            .where(
                account_set.c.version_id == version_id,
                account_set.c.module == MODULE_COST_CENTER,
            )
            .order_by(account_set.c.name)
        )
    }
    for set_id, code in conn.execute(
        select(account_set_account.c.set_id, member.c.code)
        .join(member, member.c.member_id == account_set_account.c.account_id)
        .where(account_set_account.c.set_id.in_(sets))
        .order_by(member.c.code)
    ):
        sets[set_id].accounts.append(code)
    a = account_set_assignment
    for set_id, code in conn.execute(
        select(a.c.set_id, member.c.code)
        .join(member, member.c.member_id == a.c.member_id)
        .where(a.c.version_id == version_id, a.c.module == MODULE_COST_CENTER)
        .order_by(member.c.code)
    ):
        sets[set_id].assigned_to.append(code)
    return list(sets.values())


def save_setup(
    engine: Engine, actor: User, code: str, setup: Setup, *, clear_values: bool = False
) -> None:
    """Replace a round's setup in one transaction; any invalid part changes nothing. In an open
    round, plan values the setup clears are cleared only with ``clear_values``; without it the
    save raises ``ClearingError``, saying what it would clear."""
    actor.require_controller()
    with unit_of_work(engine, actor) as conn:
        r = get_round(conn, code, lock="update")
        if r.status == "closed":
            raise RoundError(tr("the round is closed; reopen it to change its setup"))
        clearing = Clearing(r, actor.login, clear_values)
        _set_default_form(
            conn,
            r,
            setup.default_form,
            setup.default_profile_code,
            setup.default_reference_version_code,
            setup.default_even,
        )
        conn.execute(
            delete(entry_form).where(
                entry_form.c.version_id == r.version_id,
                entry_form.c.module == MODULE_COST_CENTER,
            )
        )
        seen: set[str] = set()
        for rule in setup.entry_forms:
            if rule.account_code in seen:
                raise RoundError(tr("{code} has two entry forms", code=rule.account_code))
            seen.add(rule.account_code)
            _set_entry_form(
                conn,
                r,
                rule.account_code,
                rule.form,
                rule.profile_code,
                rule.reference_version_code,
                rule.even,
            )
        _set_comparisons(conn, r, setup.comparisons)
        now_excluded = set(
            conn.execute(
                select(member.c.code)
                .join(not_planned_account, not_planned_account.c.account_id == member.c.member_id)
                .where(not_planned_account.c.version_id == r.version_id)
            ).scalars()
        )
        for account in sorted(now_excluded - set(setup.not_planned_accounts)):
            _include(conn, r, account)
        for account in sorted(set(setup.not_planned_accounts) - now_excluded):
            _exclude(conn, r, account, clearing)
        if setup.planned_cost_centers is not None:
            # Forwarding values leave cost centers no longer planned while they still are, then
            # the forwardings are recomputed without them (ADR 0018). Imported here: forwarding
            # builds on this module.
            from planlayer.forwarding import recompute, release

            release(conn, r, _planned_codes_dropped(conn, r, setup.planned_cost_centers))
            _set_planned(conn, r, setup.planned_cost_centers)
            recompute(conn, r)
        _set_account_sets(conn, r, setup.account_sets)
        _set_module_accounts(conn, r, setup)
        _clear_outside_sets(conn, r, clearing)
        # Imported here: capacity planning builds on this module.
        from planlayer.capacity import set_sources

        if setup.capacity_workforce and setup.workforce_mode != "positions":
            raise RoundError(tr("hours from the workforce need workforce planning by positions"))
        if setup.fte_hours is not None and not 0 < setup.fte_hours < 10_000:
            raise RoundError(tr("the hours per FTE a year are between 0 and 10,000"))
        if setup.capacity_workforce and setup.fte_hours is None:
            raise RoundError(
                tr(
                    "hours from the workforce need the hours per FTE a year (Forms & columns, "
                    "Workforce planning)"
                )
            )
        wanted = {
            _member_id(conn, COST_CENTER, code, leaf=True): (
                code in setup.capacity_work_centers,
                code in setup.capacity_workforce,
            )
            for code in {*setup.capacity_work_centers, *setup.capacity_workforce}
        }
        _set_productive(conn, r, set(wanted), clearing)
        conn.execute(
            update(planning_round)
            .where(planning_round.c.version_id == r.version_id)
            .values(capacity=setup.capacity or bool(wanted))
        )
        conn.execute(
            update(round_module)
            .where(
                round_module.c.version_id == r.version_id, round_module.c.module == MODULE_CAPACITY
            )
            .values(fte_hours=setup.fte_hours)
        )
        _set_periods(conn, r, setup.grain, setup.actuals_through, clearing)
        # Imported here: workforce planning and personnel costs build on this module. Personnel
        # costs go off before positions do, and come on once the round plans them.
        from planlayer.personnel import switch
        from planlayer.workforce import set_mode

        if not setup.personnel_costs:
            switch(conn, r, actor, on=False)
        set_mode(conn, r, setup.workforce_mode)
        if setup.personnel_costs:
            switch(conn, r, actor, on=True)
        # After the workforce: hours from positions follow them.
        set_sources(conn, r, actor.login, wanted)
        # Imported here: capex planning builds on this module.
        from planlayer.capex import switch as capex_switch

        capex_switch(conn, r, actor, setup.capex)
        # Imported here: sales planning builds on this module.
        from planlayer.sales import switch as sales_switch

        sales_switch(conn, r, actor, setup.sales)
        conn.execute(
            update(planning_round)
            .where(planning_round.c.version_id == r.version_id)
            .values(deadline=setup.deadline)
        )
        clearing.check(conn)


def _set_periods(
    conn: Connection,
    r: RoundRef,
    grain: Grain,
    actuals_through: date | None,
    clearing: Clearing,
) -> None:
    """The round's grain and closed months (ADR 0015). Plan values in months it closes now are
    cleared (``Clearing``): amounts, hours and workforce values."""
    _check_periods(conn, r.kind, r.fiscal_year, grain, actuals_through)
    periods = fiscal_periods(conn, r.fiscal_year)
    before = closed_months(periods, r.actuals_through)
    closing = periods[before : closed_months(periods, actuals_through)]
    # Every module's plan values: a closed month counts its actuals only (ADR 0015).
    for fact in (fact_cost_center, fact_capacity, fact_workforce, fact_sales) if closing else ():
        clearing.clear(conn, fact.c.period.in_(closing), fact)
    conn.execute(
        update(planning_round)
        .where(planning_round.c.version_id == r.version_id)
        .values(grain=grain, actuals_through=actuals_through)
    )


def _planned_codes_dropped(conn: Connection, r: RoundRef, codes: list[str]) -> set[int]:
    """The cost centers planned in the round now that ``codes`` no longer lists."""
    wanted = {_member_id(conn, COST_CENTER, code, leaf=True) for code in codes}
    return _round_members(conn, r.version_id, MODULE_COST_CENTER, enabled=True) - wanted


def _set_planned(conn: Connection, r: RoundRef, codes: list[str]) -> None:
    """The cost centers planned in the round. One the round hasn't seen and that isn't listed
    stays without a row: not planned, and new on the status page (ADR 0007)."""
    wanted = {_member_id(conn, COST_CENTER, code, leaf=True) for code in codes}
    seen = _round_members(conn, r.version_id, MODULE_COST_CENTER, enabled=True) | _round_members(
        conn, r.version_id, MODULE_COST_CENTER, enabled=False
    )
    rows = [
        {
            "version_id": r.version_id,
            "module": MODULE_COST_CENTER,
            "member_id": m,
            "enabled": m in wanted,
        }
        for m in sorted(wanted | seen)
    ]
    for part in chunked(rows, len(rows[0])) if rows else ():
        stmt = pg_insert(round_member).values(list(part))
        conn.execute(
            stmt.on_conflict_do_update(
                index_elements=list(round_member.primary_key.columns),
                set_={"enabled": stmt.excluded.enabled},
            )
        )


def _set_account_sets(conn: Connection, r: RoundRef, sets: list[AccountSet]) -> None:
    """Replace the round's account sets and their assignments."""
    conn.execute(
        delete(account_set).where(
            account_set.c.version_id == r.version_id,
            account_set.c.module == MODULE_COST_CENTER,
        )
    )
    names: set[str] = set()
    assigned: dict[str, str] = {}
    for s in sets:
        name = s.name.strip()
        if not name:
            raise RoundError(tr("an account set needs a name"))
        if name in names:
            raise RoundError(tr("two account sets are named {name}", name=name))
        names.add(name)
        set_id = conn.execute(
            insert(account_set)
            .values(version_id=r.version_id, module=MODULE_COST_CENTER, name=name)
            .returning(account_set.c.set_id)
        ).scalar_one()
        accounts = {_member_id(conn, ACCOUNT, code) for code in s.accounts}
        if accounts:
            conn.execute(
                insert(account_set_account),
                [{"set_id": set_id, "account_id": a} for a in sorted(accounts)],
            )
        for code in s.assigned_to:
            if code in assigned:
                raise RoundError(
                    tr(
                        "{code} is assigned to {assigned} and {name}",
                        code=code,
                        assigned=assigned[code],
                        name=name,
                    )
                )
            assigned[code] = name
            conn.execute(
                insert(account_set_assignment).values(
                    version_id=r.version_id,
                    module=MODULE_COST_CENTER,
                    member_id=_member_id(conn, COST_CENTER, code),
                    set_id=set_id,
                )
            )


def _clear_outside_sets(conn: Connection, r: RoundRef, clearing: Clearing) -> None:
    """Plan values outside a cost center's account set or the module's accounts are cleared
    (``Clearing``, ADR 0014). Every cost center's values are read, not only those the
    controller's own rights reach."""
    f = fact_cost_center
    with system_rights(conn, actor=clearing.actor):
        with_values = {
            cc: set(accounts)
            for cc, accounts in conn.execute(
                select(f.c.dim_cost_center, func.array_agg(f.c.dim_account.distinct()))
                .where(f.c.version_id == r.version_id)
                .group_by(f.c.dim_cost_center)
            )
        }
    credited = set(conn.execute(select(credit_account.c.account_id)).scalars())
    written = {
        a
        for table in (forwarding_account, pay_account)
        for a in conn.execute(
            select(table.c.account_id).where(table.c.version_id == r.version_id)
        ).scalars()
    }
    module = module_accounts(conn, r.version_id)
    outside: list[tuple[int, int]] = []
    for cc, scope in account_scopes(conn, r.version_id, with_values).items():
        if scope is not None:
            outside += [(cc, a) for a in with_values[cc] - scope - credited - written]
        if module is not None:
            outside += [(cc, a) for a in with_values[cc] - module - credited - written]
    for part in chunked(sorted(set(outside)), 2):
        clearing.clear(conn, tuple_(f.c.dim_cost_center, f.c.dim_account).in_(part))


def _set_productive(conn: Connection, r: RoundRef, wanted: set[int], clearing: Clearing) -> None:
    """The round's productive cost centers (ADR 0013). One that stops being productive clears
    its planned hours, capacity lines, workforce settings and activity credits through
    ``clearing``: immediately in setup, or on confirmation in an open round (reopen first when
    submitted or approved)."""
    current = set(
        conn.execute(
            select(round_member.c.member_id).where(
                round_member.c.version_id == r.version_id,
                round_member.c.module == MODULE_CAPACITY,
                round_member.c.enabled.is_(True),
            )
        ).scalars()
    )
    removed = current - wanted
    if removed:
        # Imported here: capacity, forwarding and workflow build on rounds.
        from planlayer.capacity import drop_sources
        from planlayer.forwarding import follow, reach
        from planlayer.workflow import lock_status

        lock_status(conn, r.version_id, removed | reach(conn, r.version_id, removed))
        clearing.clear(conn, fact_capacity.c.dim_cost_center.in_(removed), f=fact_capacity)
        with system_rights(conn, actor=clearing.actor):
            if r.status == "setup":
                editable = removed
            else:
                editable = set(
                    conn.execute(
                        select(member.c.member_id).where(
                            member.c.member_id.in_(removed),
                            member.c.member_id.in_(clearing._editable(MODULE_COST_CENTER)),
                        )
                    ).scalars()
                )
            if editable:
                conn.execute(
                    delete(fact_cost_center).where(
                        fact_cost_center.c.version_id == r.version_id,
                        fact_cost_center.c.dim_cost_center.in_(editable),
                        fact_cost_center.c.dim_account.in_(select(credit_account.c.account_id)),
                    )
                )
                drop_sources(conn, r, editable)
                conn.execute(
                    delete(capacity_line).where(
                        capacity_line.c.version_id == r.version_id,
                        capacity_line.c.cost_center_id.in_(editable),
                    )
                )
        if editable:
            follow(conn, r, editable)
        locked = removed - editable
        if locked:
            # Cost centers with planned hours are already in ``clearing`` and fail in check().
            # One with lines or workforce settings only still can't be cleared while locked.
            counted = {c[1] for c in clearing.cells if c[0] == MODULE_COST_CENTER}
            rest = locked - counted
            if rest:
                with system_rights(conn, actor=clearing.actor):
                    used = union(
                        select(capacity_line.c.cost_center_id).where(
                            capacity_line.c.version_id == r.version_id,
                            capacity_line.c.cost_center_id.in_(rest),
                        ),
                        select(capacity_unit.c.cost_center_id).where(
                            capacity_unit.c.version_id == r.version_id,
                            capacity_unit.c.cost_center_id.in_(rest),
                        ),
                        select(capacity_position.c.cost_center_id).where(
                            capacity_position.c.version_id == r.version_id,
                            capacity_position.c.cost_center_id.in_(rest),
                        ),
                    ).subquery()
                    names = (
                        conn.execute(
                            select(member.c.code)
                            .where(member.c.member_id.in_(select(used.c.cost_center_id)))
                            .order_by(member.c.code)
                        )
                        .scalars()
                        .all()
                    )
                if names:
                    raise RoundError(
                        tr(
                            "capacity is set up for {names}, which is submitted, approved or not "
                            "planned; reopen first",
                            names=", ".join(names),
                        )
                    )
    if wanted:
        conn.execute(
            pg_insert(round_module)
            .values(version_id=r.version_id, module=MODULE_CAPACITY)
            .on_conflict_do_nothing()
        )
    conn.execute(
        delete(round_member).where(
            round_member.c.version_id == r.version_id,
            round_member.c.module == MODULE_CAPACITY,
        )
    )
    if wanted:
        conn.execute(
            insert(round_member),
            [
                {
                    "version_id": r.version_id,
                    "module": MODULE_CAPACITY,
                    "member_id": m,
                    "enabled": True,
                }
                for m in sorted(wanted)
            ],
        )
