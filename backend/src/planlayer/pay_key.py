"""HR's copy of the pay key (ADR 0029). The key stays in the server's environment; the app only
lets HR take a copy and records that HR keeps one.

Until an HR user confirms a copy of the current key, HR may show the key, to keep it in a password
manager; each showing is in the server log. HR confirms by entering the copy back, which must be
the current key. From then on the app never shows the key again; a new key needs a new copy."""

import logging
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Engine, func, select, update

from planlayer import crypto
from planlayer.access import AccessError, User
from planlayer.store.schema import installation
from planlayer.store.uow import unit_of_work
from planlayer.texts import tr

log = logging.getLogger("planlayer.pay_key")


class PayKeyCopyError(ValueError):
    """The copy can't be shown or confirmed as asked."""


@dataclass(frozen=True)
class PayKeyStatus:
    set: bool  # PLANLAYER_PAY_KEY is set
    copy_by: str | None  # the HR user who confirmed a copy of the current key
    copy_at: datetime | None

    @property
    def copied(self) -> bool:
        return self.copy_by is not None


def status(engine: Engine, user: User) -> PayKeyStatus:
    """For admins and HR."""
    if not (user.is_admin or user.is_hr):
        raise AccessError(tr("only admins and HR see the pay key's state"))
    with unit_of_work(engine, user) as conn:
        row = conn.execute(
            select(
                installation.c.pay_key_copy_id,
                installation.c.pay_key_copy_by,
                installation.c.pay_key_copy_at,
            )
        ).one()
    current = crypto.current_key_id()
    if current is None:
        return PayKeyStatus(False, None, None)
    if row.pay_key_copy_id != current:
        return PayKeyStatus(True, None, None)
    return PayKeyStatus(True, row.pay_key_copy_by, row.pay_key_copy_at)


def show(engine: Engine, user: User) -> str:
    """The key, for HR to copy, while nobody confirmed a copy of it."""
    user.require_hr()
    s = status(engine, user)
    if not s.set:
        raise PayKeyCopyError(tr("the server has no pay key (PLANLAYER_PAY_KEY)"))
    if s.copied:
        raise PayKeyCopyError(
            tr("{copy_by} keeps a copy already; the app doesn't show it again", copy_by=s.copy_by)
        )
    log.warning("pay key shown to %s", user.login)
    return crypto.current_key_text()


def confirm(engine: Engine, user: User, copy: str) -> PayKeyStatus:
    """Record that HR keeps a copy; ``copy`` must be the current key."""
    user.require_hr()
    if not crypto.is_current(copy):
        raise PayKeyCopyError(tr("that isn't the server's pay key; check the copy"))
    with unit_of_work(engine, user) as conn:
        conn.execute(
            update(installation).values(
                pay_key_copy_id=crypto.current_key_id(),
                pay_key_copy_by=user.login,
                pay_key_copy_at=func.now(),
            )
        )
    log.warning("pay key copy confirmed by %s", user.login)
    return status(engine, user)
