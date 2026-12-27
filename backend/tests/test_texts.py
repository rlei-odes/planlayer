"""The backend's texts in the reader's language (ADR 0045): what the code may not do, the catalogs,
and a request's language."""

import ast
import json
import re
from contextvars import ContextVar

import pytest
from fastapi.testclient import TestClient

from planlayer import texts
from planlayer.database_texts import KNOWN, from_database
from planlayer.extract import ENGLISH, PACKAGE, ExtractError, catalog, sources, texts_of
from planlayer.texts import LOCALES, Text, and_list, english, plural, tr

# The command line, its data for development, and modules whose errors are a programmer's or an
# operator's: they stay English.
ENGLISH_ONLY = {
    "cli.py", "config.py", "devdata.py", "devgoals.py", "demo.py", "backup.py", "typescript.py",
    "extract.py",
}  # fmt: skip
# Errors no user reads as such.
INTERNAL = {"ValueError", "TypeError", "RuntimeError", "AssertionError", "SchemaMissingError"}
BIND_DN = "the bind DN must contain {login} once"
PLACEHOLDER = re.compile(r"\{\w+\}")


def use(monkeypatch: pytest.MonkeyPatch, entries: dict[str, object], *, speak: bool = True) -> None:
    """A German catalog of these entries, spoken from here on unless a request is to ask for it."""
    monkeypatch.setattr(texts, "_catalog", lambda code: entries if code == "de-CH" else {})
    monkeypatch.setattr(texts, "_languages", lambda: frozenset({"en", "de-CH"}))
    if speak:
        monkeypatch.setattr(texts, "_language", ContextVar("language", default="de-CH"))


def test_messages_are_wrapped() -> None:
    """A user's error takes its text from ``tr`` or ``plural``, never as a literal; and nothing is
    translated on import, before there is a reader: a constant is marked."""
    wrong = []
    for path in sources():
        if path.name in ENGLISH_ONLY:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        where = path.relative_to(PACKAGE)
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call)):
                continue
            name = getattr(node.exc.func, "id", getattr(node.exc.func, "attr", ""))
            for a in node.exc.args:
                literal = isinstance(a, ast.Constant) and isinstance(a.value, str)
                if name not in INTERNAL and name[0].isupper() and (
                    literal or isinstance(a, ast.JoinedStr)
                ):  # fmt: skip
                    wrong.append(f"{where}:{node.lineno}: {name} without tr")
        stack: list[ast.AST] = list(tree.body)
        while stack:
            node = stack.pop()
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
                continue
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("tr", "plural"):
                wrong.append(f"{where}:{node.lineno}: translated on import; use mark")
            stack.extend(ast.iter_child_nodes(node))
    assert wrong == []


def test_messages_get_the_values_they_name() -> None:
    wrong = []
    for path in sources():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (
                isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("tr", "plural")
            ):
                continue
            given = {k.arg for k in node.keywords}
            counted = {"count"} if getattr(node.func, "id", "") == "plural" else set()
            for a in node.args:
                for text in ast.walk(a):
                    if isinstance(text, ast.Constant) and isinstance(text.value, str):
                        named = {p[1:-1] for p in PLACEHOLDER.findall(text.value)}
                        # The bind DN's own {login}, which the text shows as such.
                        if named - counted != given and text.value != BIND_DN:
                            wrong.append(f"{path.name}:{node.lineno}: {text.value}")
    assert wrong == []


def test_the_english_catalog_is_current() -> None:
    assert ENGLISH.read_text(encoding="utf-8") == catalog(), (
        "locales/en.json is out of date: run `npm run i18n:extract` in frontend/"
    )


def test_translations_keep_their_placeholders() -> None:
    known = json.loads(ENGLISH.read_text(encoding="utf-8"))
    for path in LOCALES.glob("*.json"):
        if path == ENGLISH:
            continue
        for template, entry in json.loads(path.read_text(encoding="utf-8")).items():
            if template not in known:
                continue
            assert ("forms" in entry) == ("one" in known[template]), template
            # The forms texts.plural knows; a language with more needs its rule there.
            assert set(entry.get("forms", {})) <= {"one", "other"}, template
            shown = entry["forms"]["other"] if "forms" in entry else entry["text"]
            assert set(PLACEHOLDER.findall(shown)) == set(PLACEHOLDER.findall(template)), template


def test_only_literals_are_extracted() -> None:
    assert texts_of('tr("a" if x else "b")\ntr(LABEL[k])', "m") == {"a": {}, "b": {}}
    noted = texts_of('# Translators: a date\nplural(n, "{count} x", "{count} xs")', "m")
    assert noted == {"{count} xs": {"one": "{count} x", "note": "a date"}}
    named = texts_of('# Translators, "On": a date\nf(tr("On"), tr("By"))', "m")
    assert named == {"On": {"note": "a date"}, "By": {}}
    for source in ('tr(f"no {x}")', "mark(x)", 'plural(n, a, "b")'):
        with pytest.raises(ExtractError):
            texts_of(source, "m")


def test_a_text_knows_its_english(monkeypatch: pytest.MonkeyPatch) -> None:
    use(monkeypatch, {
        "submitted": {"text": "eingereicht"},
        "the cost center is {status}": {"text": "die Kostenstelle ist {status}"},
        "{items} and {last}": {"text": "{items} und {last}"},
        "{count} cells": {"forms": {"one": "{count} Zelle", "other": "{count} Zellen"}},
    })  # fmt: skip
    shown = tr("the cost center is {status}", status=tr("submitted"))
    assert shown == "die Kostenstelle ist eingereicht"
    assert english(shown) == english(ValueError(shown)) == "the cost center is submitted"
    assert [plural(n, "{count} cell", "{count} cells") for n in (0, 1, 2)] == [
        "0 Zellen", "1 Zelle", "2 Zellen",
    ]  # fmt: skip
    assert english(plural(1, "{count} cell", "{count} cells")) == "1 cell"
    assert and_list(["a", "b", "c"]) == "a, b und c"
    assert tr("not translated {x}", x="{y}") == "not translated {y}"


def test_database_refusals_are_translated(monkeypatch: pytest.MonkeyPatch) -> None:
    use(monkeypatch, {
        "approved": {"text": "genehmigt"},
        "the cost center is {status}": {"text": "die Kostenstelle ist {status}"},
    })  # fmt: skip
    raised = Exception("plan values are locked: the cost center is approved\nCONTEXT: PL/pgSQL")
    locked = from_database(raised)
    assert locked == "die Kostenstelle ist genehmigt"
    assert english(locked) == "the cost center is approved"
    assert from_database(Exception("something new")) == Text("something new", "something new")


def test_known_refusals_are_the_triggers() -> None:
    """Each listed refusal is one a migration raises, word for word."""
    joined = ""
    for path in (p for p in (PACKAGE / "store").rglob("*") if p.suffix in (".py", ".sql")):
        joined += re.sub(r"'\s*\n\s*'", "", path.read_text(encoding="utf-8")).replace("''", "'")
    for template in KNOWN:
        parts = [p for p in PLACEHOLDER.split(template) if p.strip()]
        assert all(p in joined for p in parts), template


def test_a_request_is_answered_in_its_language(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, {
        "planning round {code} not found": {"text": "Planungsrunde {code} nicht gefunden"},
    }, speak=False)  # fmt: skip

    def asked(language: str | None) -> str:
        headers = {"Accept-Language": language} if language else {}
        answer = client.get("/api/rounds/NONE/setup", headers=headers)
        return str(answer.json()["detail"])

    assert asked("de-CH") == "Planungsrunde NONE nicht gefunden"
    assert asked("ja,de-CH;q=0.5") == asked(None) == "planning round NONE not found"
