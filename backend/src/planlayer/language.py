"""The interface language (ADR 0045): the installation's default, set by the admin, and each
user's own choice over it. Which languages exist is the frontend's to say
(``frontend/src/locales/languages.json``): a language it doesn't have shows in English."""

from dataclasses import dataclass
from typing import Annotated

from pydantic import Field
from sqlalchemy import Engine, select, update

from planlayer.access import User
from planlayer.store.schema import app_user, installation
from planlayer.store.uow import unit_of_work

# A language, with a region where its spelling or formats differ: "fr", "de-CH".
Language = Annotated[str, Field(pattern=r"^[a-z]{2,3}(-[A-Z]{2})?$", max_length=6)]


@dataclass(frozen=True)
class UserLanguage:
    default: str
    own: str | None  # None takes the installation's

    @property
    def effective(self) -> str:
        return self.own or self.default


def default(engine: Engine) -> str:
    """The installation's language; the login page reads it before anyone is known."""
    with engine.connect() as conn:
        return str(conn.execute(select(installation.c.language)).scalar_one())


def of_user(engine: Engine, user: User) -> UserLanguage:
    with unit_of_work(engine, user) as conn:
        own = conn.execute(
            select(app_user.c.language).where(app_user.c.user_id == user.user_id)
        ).scalar_one()
    return UserLanguage(default(engine), own)


def set_default(engine: Engine, user: User, value: str) -> None:
    user.require_admin()
    with unit_of_work(engine, user) as conn:
        conn.execute(update(installation).values(language=value))


def set_own(engine: Engine, user: User, value: str | None) -> None:
    """Any user's own choice, for themselves only."""
    with unit_of_work(engine, user) as conn:
        conn.execute(
            update(app_user).where(app_user.c.user_id == user.user_id).values(language=value)
        )
