"""How a round is planned (ADR 0007, ADR 0014): entry forms, comparison columns, seasonality
profiles, and accounts not planned."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from sqlalchemy import (
    Connection,
    Engine,
    delete,
    insert,
    select,
    union,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert

from planlayer.access import User
from planlayer.domain.entry_forms import FORMS, Form
from planlayer.domain.periods import (
    calendar_days,
    working_days,
)
from planlayer.domain.spreading import Profile
from planlayer.rounds.core import (
    Clearing,
    ComparisonKind,
    NotFoundError,
    RoundError,
    RoundRef,
    _member_id,
    _version_id,
    fiscal_periods,
    get_round,
)
from planlayer.store.schema import (
    ACCOUNT,
    MODULE_COST_CENTER,
    capacity_line,
    comparison,
    entry_form,
    fact_cost_center,
    installation,
    line_spread,
    not_planned_account,
    round_module,
    sales_setting,
    seasonality_profile,
    version,
)
from planlayer.store.uow import system_rights, unit_of_work
from planlayer.texts import tr


@dataclass
class Comparison:
    """A comparison column: prior-year actuals, actuals of the year, another version, or a
    projection of actuals to the full year; with the controller's note to planners, e.g.
    "January to June only"."""

    kind: ComparisonKind
    version_code: str | None = None  # kind ``version`` only
    note: str | None = None
    # A projection in a round without closed months: the last month of the prior year it
    # counts as booked. A forecast's projection uses its actuals through.
    through: date | None = None


def add_profile(engine: Engine, actor: User, code: str, name: str, profile: Profile) -> int:
    actor.require_controller()
    with unit_of_work(engine, actor) as conn:
        taken = conn.execute(
            select(seasonality_profile.c.profile_id).where(seasonality_profile.c.code == code)
        ).first()
        if taken is not None:
            raise RoundError(tr("a profile {code} exists", code=code))
        return int(
            conn.execute(
                insert(seasonality_profile)
                .values(
                    code=code, name=name, entered_as=profile.entered_as, values=list(profile.values)
                )
                .returning(seasonality_profile.c.profile_id)
            ).scalar_one()
        )


def update_profile(engine: Engine, actor: User, code: str, name: str, profile: Profile) -> None:
    """New name and values; they apply to the next spread. Months already stored stay."""
    actor.require_controller()
    with unit_of_work(engine, actor) as conn:
        changed = conn.execute(
            update(seasonality_profile)
            .where(seasonality_profile.c.code == code)
            .values(name=name, entered_as=profile.entered_as, values=list(profile.values))
        ).rowcount
        if changed == 0:
            raise NotFoundError(tr("seasonality profile {code} not found", code=code))


def delete_profile(engine: Engine, actor: User, code: str) -> None:
    """Refused while an entry form, a line or the sales spread of any round uses the profile."""
    actor.require_controller()
    with unit_of_work(engine, actor) as conn:
        profile_id = conn.execute(
            select(seasonality_profile.c.profile_id)
            .where(seasonality_profile.c.code == code)
            .with_for_update()
        ).scalar()
        if profile_id is None:
            raise NotFoundError(tr("seasonality profile {code} not found", code=code))
        users = union(
            select(entry_form.c.version_id).where(entry_form.c.profile_id == profile_id),
            select(line_spread.c.version_id).where(line_spread.c.profile_id == profile_id),
            select(round_module.c.version_id).where(round_module.c.profile_id == profile_id),
            select(capacity_line.c.version_id).where(capacity_line.c.profile_id == profile_id),
            select(sales_setting.c.version_id).where(sales_setting.c.profile_id == profile_id),
        ).subquery()
        used_by = (
            conn.execute(
                select(version.c.code)
                .where(version.c.version_id.in_(select(users.c.version_id)))
                .order_by(version.c.code)
            )
            .scalars()
            .all()
        )
        if used_by:
            raise RoundError(
                tr(
                    "profile {code} is used by round {used_by}",
                    code=code,
                    used_by=", ".join(used_by),
                )
            )
        conn.execute(
            delete(seasonality_profile).where(seasonality_profile.c.profile_id == profile_id)
        )


Preset = Literal["working_days", "calendar_days"]


def profile_preset(engine: Engine, actor: User, preset: Preset, fiscal_year: int) -> list[Decimal]:
    """Starting values for a new profile, one per fiscal month of the given year."""
    actor.require_controller()
    with unit_of_work(engine, actor) as conn:
        start = conn.execute(select(installation.c.fiscal_year_start_month)).scalar_one()
    match preset:
        case "working_days":
            days = working_days(fiscal_year, start)
        case "calendar_days":
            days = calendar_days(fiscal_year, start)
    return [Decimal(d) for d in days]


def set_entry_form(
    engine: Engine,
    actor: User,
    code: str,
    account_code: str | None,
    form: Form | None,
    profile_code: str | None = None,
    reference_version_code: str | None = None,
    even: bool = False,
) -> None:
    """Set the entry form of an account group or account, or with ``account_code`` None the
    module default. ``form`` None removes an account's own setting. ``even``: a monthly form
    spreads a typed year total evenly."""
    actor.require_controller()
    with unit_of_work(engine, actor) as conn:
        r = get_round(conn, code)
        if account_code is None:
            if form is None:
                raise RoundError(tr("the module default needs a form"))
            _set_default_form(conn, r, form, profile_code, reference_version_code, even)
        else:
            _set_entry_form(conn, r, account_code, form, profile_code, reference_version_code, even)


def _set_default_form(
    conn: Connection,
    r: RoundRef,
    form: Form,
    profile_code: str | None = None,
    reference_version_code: str | None = None,
    even: bool = False,
) -> None:
    if form not in FORMS:
        raise RoundError(tr("unknown entry form {form}", form=form))
    profile_id, reference = _basis(
        conn, tr("the default"), form, profile_code, reference_version_code, even
    )
    conn.execute(
        update(round_module)
        .where(
            round_module.c.version_id == r.version_id, round_module.c.module == MODULE_COST_CENTER
        )
        .values(default_form=form, profile_id=profile_id, reference_version_id=reference, even=even)
    )


def _basis(
    conn: Connection,
    what: str,
    form: Form,
    profile_code: str | None,
    reference_version_code: str | None,
    even: bool = False,
) -> tuple[int | None, int | None]:
    """The profile and reference version ids a form spreads by, checked against the form;
    ``even`` only on a monthly form without either."""
    profile_id = None
    if profile_code is not None:
        profile_id = conn.execute(
            select(seasonality_profile.c.profile_id).where(
                seasonality_profile.c.code == profile_code
            )
        ).scalar()
        if profile_id is None:
            raise NotFoundError(tr("seasonality profile {code} not found", code=profile_code))
    reference = _version_id(conn, reference_version_code) if reference_version_code else None
    if form == "annual_profile" and profile_id is None:
        raise RoundError(tr("{what}: a seasonality profile is needed", what=what))
    if profile_id is not None and form not in ("monthly", "annual_profile"):
        raise RoundError(tr("{what}: {form} doesn't spread by a profile", what=what, form=form))
    if reference is not None and form not in ("monthly", "annual_reference"):
        raise RoundError(tr("{what}: {form} doesn't spread by a reference", what=what, form=form))
    if profile_id is not None and reference is not None:
        raise RoundError(tr("{what}: a profile or a reference, not both", what=what))
    if even and (form != "monthly" or profile_id is not None or reference is not None):
        raise RoundError(
            tr("{what}: only a monthly form without a profile or reference is even", what=what)
        )
    return profile_id, reference


def _set_entry_form(
    conn: Connection,
    r: RoundRef,
    account_code: str,
    form: Form | None,
    profile_code: str | None,
    reference_version_code: str | None,
    even: bool = False,
) -> None:
    if form is not None and form not in FORMS:
        raise RoundError(tr("unknown entry form {form}", form=form))
    account_id = _member_id(conn, ACCOUNT, account_code)
    conn.execute(
        delete(entry_form).where(
            entry_form.c.version_id == r.version_id,
            entry_form.c.module == MODULE_COST_CENTER,
            entry_form.c.account_id == account_id,
        )
    )
    if form is None:
        return
    profile_id, reference = _basis(
        conn, account_code, form, profile_code, reference_version_code, even
    )
    conn.execute(
        insert(entry_form).values(
            version_id=r.version_id,
            module=MODULE_COST_CENTER,
            account_id=account_id,
            form=form,
            profile_id=profile_id,
            reference_version_id=reference,
            even=even,
        )
    )


def set_comparisons(engine: Engine, actor: User, code: str, columns: list[Comparison]) -> None:
    """The comparison columns, in order."""
    actor.require_controller()
    with unit_of_work(engine, actor) as conn:
        _set_comparisons(conn, get_round(conn, code), columns)


def _set_comparisons(
    conn: Connection, r: RoundRef, columns: list[Comparison], module: str = MODULE_COST_CENTER
) -> None:
    """The module's comparison columns, in order, replacing what it had."""
    rows = []
    for position, column in enumerate(columns, start=1):
        kind, other = column.kind, column.version_code
        if kind not in ("prior_year_actuals", "actuals", "version", "projection"):
            raise RoundError(tr("unknown comparison {kind}", kind=kind))
        if (kind == "version") != (other is not None):
            raise RoundError(tr("a version comparison names a version, the others don't"))
        if column.through is not None:
            if kind != "projection":
                raise RoundError(tr("only a projection counts actuals through a month"))
            if column.through not in fiscal_periods(conn, r.fiscal_year - 1):
                raise RoundError(
                    tr(
                        "a projection counts actuals through a month of the prior fiscal year, as "
                        "the first day of the month"
                    )
                )
        other_id = _version_id(conn, other) if other else None
        if other_id == r.version_id:
            raise RoundError(tr("a round can't compare with itself"))
        rows.append(
            {
                "version_id": r.version_id,
                "module": module,
                "position": position,
                "kind": kind,
                "compare_version_id": other_id,
                "note": (column.note or "").strip() or None,
                "through": column.through,
            }
        )
    conn.execute(
        delete(comparison).where(
            comparison.c.version_id == r.version_id, comparison.c.module == module
        )
    )
    if rows:
        conn.execute(insert(comparison), rows)


def set_account_planned(
    engine: Engine, actor: User, code: str, account_code: str, planned: bool
) -> None:
    """Mark an account planned or not planned in a round (ADR 0014). In an open round, not
    planned is refused while any cost center has plan values on it."""
    actor.require_controller()
    with unit_of_work(engine, actor) as conn, system_rights(conn, actor=actor.login):
        r = get_round(conn, code)
        if planned:
            _include(conn, r, account_code)
        else:
            clearing = Clearing(r, actor.login)
            _exclude(conn, r, account_code, clearing)
            clearing.check(conn)


def _exclude(conn: Connection, r: RoundRef, account_code: str, clearing: Clearing) -> None:
    """Mark an account not planned; its plan values are cleared with it (``Clearing``)."""
    account_id = _member_id(conn, ACCOUNT, account_code, leaf=True)
    clearing.clear(conn, fact_cost_center.c.dim_account == account_id)
    conn.execute(
        pg_insert(not_planned_account)
        .values(version_id=r.version_id, module=MODULE_COST_CENTER, account_id=account_id)
        .on_conflict_do_nothing()
    )


def _include(conn: Connection, r: RoundRef, account_code: str) -> None:
    account_id = _member_id(conn, ACCOUNT, account_code, leaf=True)
    conn.execute(
        delete(not_planned_account).where(
            not_planned_account.c.version_id == r.version_id,
            not_planned_account.c.module == MODULE_COST_CENTER,
            not_planned_account.c.account_id == account_id,
        )
    )


@dataclass
class ProfileRow:
    code: str
    name: str
    entered_as: str
    values: list[Decimal]


def profiles(engine: Engine) -> list[ProfileRow]:
    with engine.connect() as conn:
        return [
            ProfileRow(r.code, r.name, r.entered_as, list(r.values))
            for r in conn.execute(select(seasonality_profile).order_by(seasonality_profile.c.code))
        ]
