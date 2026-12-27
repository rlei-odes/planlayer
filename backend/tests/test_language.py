"""The interface language (ADR 0045): the installation's default, set by the admin, and each
user's own choice over it."""

from dataclasses import replace

from fastapi.testclient import TestClient

from planlayer import access
from planlayer.config import Settings
from planlayer.store.db import create_app_engine
from tests.conftest import CONTROLLER, OWNER, login


def test_default_and_own_choice(client: TestClient, migrated: Settings) -> None:
    me = client.get("/api/me").json()
    assert (me["language"], me["language_default"], me["language_own"]) == ("en", "en", None)

    # Only an admin sets the default.
    german = {"language": "de-CH"}
    assert client.put("/api/settings/language", json=german).status_code == 403
    engine = create_app_engine(migrated)
    system = access.system_user(engine)
    access.create_user(
        engine, replace(system, is_admin=True), "adm@x.example", "Adm", is_admin=True
    )
    engine.dispose()
    login(client, "adm@x.example")
    response = client.put("/api/settings/language", json=german)
    assert response.status_code == 200 and response.json() == german

    # A user's own choice wins, for them alone; the others follow the default.
    login(client, CONTROLLER)
    me = client.put("/api/me/language", json={"language": "fr"}).json()
    assert (me["language"], me["language_default"], me["language_own"]) == ("fr", "de-CH", "fr")
    login(client, OWNER)
    assert client.get("/api/me").json()["language"] == "de-CH"

    # Back to the default; what is no language is refused.
    login(client, CONTROLLER)
    assert client.put("/api/me/language", json={"language": None}).json()["language"] == "de-CH"
    for bad in ("german", "de_CH", "../en", ""):
        assert client.put("/api/me/language", json={"language": bad}).status_code == 422

    # The login page shows the default before anyone is known.
    client.cookies.clear()
    assert client.get("/api/auth/options").json()["language"] == "de-CH"
