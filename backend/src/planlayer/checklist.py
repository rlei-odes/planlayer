"""The admin's setup checklist on Home: what a new installation still needs before planning
starts, each step read from the installation's state, so the list follows what is done wherever
it was done. Home shows it to admins while a step is open. The schedules and the pay key are
optional: an installation may run without them for a while, so an admin can put them off, and
Home stops asking for them."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import Engine, and_, exists, func, select, update

from planlayer import jobs, pay_key
from planlayer.access import User
from planlayer.config import Settings
from planlayer.login import settings as login_settings
from planlayer.store.schema import (
    app_user,
    dataset_mapping,
    installation,
    job_schedule,
    sync_run,
)
from planlayer.store.uow import unit_of_work
from planlayer.texts import tr

Step = Literal["connections", "login", "users", "sync", "schedules", "pay_key"]

OPTIONAL: frozenset[Step] = frozenset({"schedules", "pay_key"})


class ChecklistError(ValueError):
    pass


@dataclass(frozen=True)
class Item:
    step: Step
    done: bool
    later: bool = False  # an optional step the admins put off
    # Where the step is done, when that depends on the state: the first sync starts on the
    # master data's Sources while no dataset is mapped, then on its Sync.
    tab: str | None = None

    @property
    def optional(self) -> bool:
        return self.step in OPTIONAL

    @property
    def open(self) -> bool:
        """Still asked for: neither done nor put off."""
        return not self.done and not self.later


def set_later(engine: Engine, user: User, step: Step, later: bool) -> None:
    """Put an optional step off, or ask for it again."""
    user.require_admin()
    if step not in OPTIONAL:
        raise ChecklistError(
            tr("{step} is needed before planning starts; it can't wait", step=step)
        )
    with unit_of_work(engine, user) as conn:
        current = installation.c.setup_later
        conn.execute(
            update(installation).values(
                setup_later=func.array_append(func.array_remove(current, step), step)
                if later
                else func.array_remove(current, step)
            )
        )


def items(
    engine: Engine, user: User, settings: Settings, connections_ok: Callable[[], bool]
) -> list[Item]:
    """The steps in order. ``connections_ok`` connects to the three databases; it is called only
    until a sync has run, which shows they answer, so Home doesn't connect on every load."""
    user.require_admin()
    with unit_of_work(engine, user) as conn:
        u = app_user
        active = and_(u.c.is_system.is_(False), u.c.disabled.is_(False))
        local_others = conn.execute(
            select(
                exists().where(active, u.c.password_hash.is_not(None), u.c.user_id != user.user_id)
            )
        ).scalar_one()
        roles = all(
            conn.execute(select(exists().where(active, role))).scalar_one()
            for role in (u.c.is_controller, u.c.is_hr)
        )
        synced = conn.execute(
            select(exists().where(sync_run.c.finished_at.is_not(None)))
        ).scalar_one()
        mapped = conn.execute(select(exists().select_from(dataset_mapping))).scalar_one()
        enabled = set(
            conn.execute(select(job_schedule.c.job).where(job_schedule.c.enabled)).scalars()
        )
        later = set(conn.execute(select(installation.c.setup_later)).scalar_one())
    method, _ = login_settings.load(engine)
    key = pay_key.status(engine, user)
    steps: list[Item] = [
        Item("login", method.method != "none" or local_others),
        Item("users", roles),
        Item("sync", synced, tab="sync" if mapped else "sources"),
        Item(
            "schedules",
            "sync" in enabled and "backup" in enabled and jobs.backup_configured(settings),
            "schedules" in later,
        ),
        Item("pay_key", key.set and key.copied, "pay_key" in later),
    ]
    return [Item("connections", synced or connections_ok()), *steps]
