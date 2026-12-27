"""The backend's texts for translation (ADR 0045): what ``tr``, ``plural`` and ``mark`` are given
in the source, as ``locales/en.json``. The translator's scripts (``frontend/scripts``) read it.

A comment such as ``# Translators: a date`` on the line of a text, or straight above it, goes along
as its note; where the line has several texts, ``# Translators, "On": a date`` names the one."""

import ast
import io
import json
import re
import tokenize
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from planlayer.texts import LOCALES

PACKAGE = Path(__file__).parent
ENGLISH = LOCALES / "en.json"
FUNCTIONS = ("tr", "plural", "mark")
_NOTE = re.compile(r"""#\s*Translators(?:, "(.+?)")?:\s*(.*)""")


class ExtractError(Exception):
    """A text the extraction can't read: it must be a literal in the call."""


def sources() -> Iterator[Path]:
    for path in sorted(PACKAGE.rglob("*.py")):
        if path.name != "texts.py" and "migrations" not in path.parts:
            yield path


def _literals(node: ast.expr) -> list[str] | None:
    """The texts an argument holds: a literal, or a choice between literals. None: it is computed
    (a constant marked elsewhere)."""
    match node:
        case ast.Constant(value=str(text)):
            return [text]
        case ast.IfExp(body=a, orelse=b):
            one, other = _literals(a), _literals(b)
            return None if one is None or other is None else [*one, *other]
    return None


def _notes(source: str) -> dict[int, tuple[str | None, str]]:
    """Line -> the text a note names, if it does, and the note."""
    found = {}
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.COMMENT and (note := _NOTE.match(token.string)):
            found[token.start[0]] = (note[1], note[2].strip())
    return found


def texts_of(source: str, where: str) -> dict[str, dict[str, Any]]:
    """The texts of one module: template -> {"one", "note"}, a plural under its "other" form."""
    found: dict[str, dict[str, Any]] = {}
    notes = _notes(source)
    for node in ast.walk(ast.parse(source)):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in FUNCTIONS
        ):
            continue
        place = f"{where}:{node.lineno}"
        kind = node.func.id
        given = [_literals(a) for a in (node.args[1:3] if kind == "plural" else node.args[:1])]
        if any(isinstance(a, ast.JoinedStr) for a in node.args):
            raise ExtractError(f"{place}: an f-string can't be translated; use {{placeholders}}")
        if kind == "plural":
            if len(given) != 2 or any(g is None or len(g) != 1 for g in given):
                raise ExtractError(f"{place}: plural takes its two forms as literals")
            (one,), (other,) = given[0] or [""], given[1] or [""]
            entries = {other: {"one": one}}
        elif given and given[0] is not None:
            entries = {text: {} for text in given[0]}
        elif kind == "mark":
            raise ExtractError(f"{place}: mark takes a literal")
        else:
            continue
        if any(text != text.strip() for text in entries):
            raise ExtractError(f"{place}: a text starts or ends with a space; join it outside")
        about, note = notes.get(node.lineno) or notes.get(node.lineno - 1) or (None, "")
        for template, entry in entries.items():
            known = found.setdefault(template, entry)
            if known.get("one") != entry.get("one"):
                raise ExtractError(f"{place}: also used with another singular: {template}")
            if note and about in (None, template):
                known["note"] = note
    return found


def texts() -> dict[str, dict[str, Any]]:
    """Every text of the backend, sorted, with the modules it is in."""
    found: dict[str, dict[str, Any]] = {}
    for path in sources():
        where = str(path.relative_to(PACKAGE).with_suffix(""))
        for template, entry in texts_of(path.read_text(encoding="utf-8"), where).items():
            known = found.setdefault(template, {**entry, "where": []})
            if known.get("one") != entry.get("one"):
                raise ExtractError(f"{where}: also used with another singular: {template}")
            known["where"].append(where)
            if "note" in entry:
                known["note"] = entry["note"]
    return dict(sorted(found.items()))


def catalog() -> str:
    """``en.json`` as the source has it now."""
    return json.dumps(texts(), ensure_ascii=False, indent=1) + "\n"
