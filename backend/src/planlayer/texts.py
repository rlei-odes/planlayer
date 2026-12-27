"""Texts for the user in the interface's language (ADR 0045).

A message is a template with its values: ``tr("no active user {login}", login=login)``. The page
sends its language with each request (``Accept-Language``, set by ``RequestLanguage``); a
scheduled job, the command line and a client that sends none get English. The translations are in
``locales/<language>.json``, keyed by the English template; one that is missing shows in English.

A constant evaluated on import is marked with ``mark`` and translated where it is used:
``tr(LABEL[kind])``. ``planlayer extract-texts`` collects the templates (``planlayer.extract``).
"""

import json
import re
from collections.abc import Mapping
from contextvars import ContextVar
from functools import cache
from pathlib import Path
from typing import Any

from starlette.types import ASGIApp, Receive, Scope, Send

ENGLISH = "en"
LOCALES = Path(__file__).with_name("locales")

_language: ContextVar[str] = ContextVar("language", default=ENGLISH)

_PLACEHOLDER = re.compile(r"\{(\w+)\}")

# The whole numbers a language counts as one thing, where that isn't 1 only.
_ONE: dict[str, tuple[int, ...]] = {"fr": (0, 1)}


class Text(str):
    """A text in the reader's language that knows its English, for the log."""

    english: str

    def __new__(cls, shown: str, english: str) -> "Text":
        text = super().__new__(cls, shown)
        text.english = english
        return text


def mark(template: str) -> str:
    """A template kept as a constant: collected for translation, translated by ``tr`` when used."""
    return template


def tr(template: str, **values: object) -> Text:
    """The text in the reader's language, its values filled in."""
    entry = _catalog(_language.get()).get(template)
    shown = entry["text"] if entry and "text" in entry else template
    return Text(_fill(shown, values), _fill(template, values, english=True))


def plural(count: int, one: str, other: str, **values: object) -> Text:
    """The form for ``count``, which both templates may name as ``{count}``."""
    values = {"count": count, **values}
    language = _language.get()
    source = one if count == 1 else other
    entry = _catalog(language).get(other)
    forms = entry.get("forms") if entry else None
    shown = source
    if forms:
        one_thing = count in _ONE.get(language, (1,))
        shown = (forms.get("one") if one_thing else None) or forms["other"]
    return Text(_fill(shown, values), _fill(source, values, english=True))


def english(message: object) -> str:
    """A message as the log records it: in English, whoever caused it."""
    if isinstance(message, BaseException) and len(message.args) == 1:
        message = message.args[0]
    return message.english if isinstance(message, Text) else str(message)


def and_list(items: list[str]) -> Text:
    """ "sales, order intake and hours", as the language joins them."""
    if len(items) < 2:
        only = items[0] if items else ""
        return Text(only, english(only))
    return tr("{items} and {last}", items=joined(items[:-1]), last=items[-1])


def joined(items: list[str], separator: str = ", ") -> Text:
    """Texts joined, their English kept."""
    return Text(separator.join(items), separator.join(english(i) for i in items))


def _fill(template: str, values: Mapping[str, object], english: bool = False) -> str:
    def value(match: re.Match[str]) -> str:
        if match[1] not in values:
            return match[0]
        v = values[match[1]]
        return v.english if english and isinstance(v, Text) else str(v)

    return _PLACEHOLDER.sub(value, template)


@cache
def _catalog(language: str) -> dict[str, dict[str, Any]]:
    path = LOCALES / f"{language}.json"
    if language == ENGLISH or not path.exists():
        return {}
    entries: dict[str, dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    return entries


@cache
def _languages() -> frozenset[str]:
    return frozenset(p.stem for p in LOCALES.glob("*.json"))


class RequestLanguage:
    """Sets the language of each request: the one the page shows, which it names first in
    ``Accept-Language``."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        header = dict(scope["headers"]).get(b"accept-language", b"").decode("latin-1")
        asked = re.split(r"[,;]", header, maxsplit=1)[0].strip()
        token = _language.set(asked if asked in _languages() else ENGLISH)
        try:
            await self.app(scope, receive, send)
        finally:
            _language.reset(token)
