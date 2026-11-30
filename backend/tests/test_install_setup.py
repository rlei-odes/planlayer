"""A new installation's setup: the admin's checklist on Home, local passwords set by an admin
and changed by their user, and HR's copy of the pay key (ADR 0029)."""

from fastapi.testclient import TestClient

from planlayer.login.local import check_password

from .conftest import NOBODY, PAY_KEY, login

ADMIN = "adm@x.example"
HR = "hr@x.example"
PASSWORD = "correct horse battery"


def add_admin(client: TestClient) -> None:
    from dataclasses import replace

    from planlayer import access

    engine = client.app.state.engine  # type: ignore[attr-defined]
    admin = replace(access.system_user(engine), is_admin=True)
    access.create_user(engine, admin, ADMIN, "Adm", is_admin=True)
    login(client, ADMIN)


def steps(client: TestClient) -> dict[str, bool] | None:
    setup = client.get("/api/home").json()["setup"]
    return None if setup is None else {s["step"]: s["done"] for s in setup}


def test_the_admin_sees_what_setup_still_needs(client: TestClient) -> None:
    add_admin(client)
    # The slice is synced: the connections answer. Nobody has a password, HR is missing, nothing
    # is scheduled, and HR keeps no copy of the pay key.
    assert steps(client) == {
        "connections": True,
        "login": False,
        "users": False,
        "sync": True,
        "schedules": False,
        "pay_key": False,
    }
    hr = {"login": HR, "display_name": "HR", "is_hr": True, "password": PASSWORD}
    assert client.post("/api/users", json=hr).status_code == 200
    after = steps(client)
    assert after is not None and after["login"] and after["users"]
    login(client, NOBODY)
    assert client.get("/api/home").json()["setup"] is None  # admins only


def sync_tab(client: TestClient) -> str | None:
    tab: str | None = {s["step"]: s for s in client.get("/api/home").json()["setup"]}["sync"]["tab"]
    return tab


def test_the_first_sync_opens_where_it_is_done(client: TestClient) -> None:
    add_admin(client)
    assert sync_tab(client) == "sync"  # the slice's datasets are mapped
    for d in client.get("/api/datasets").json():
        if d["mapping"]:
            assert client.delete(f"/api/datasets/{d['dataset']}/mapping").status_code == 200
    assert sync_tab(client) == "sources"  # nothing mapped: the queries come first


def test_local_passwords(client: TestClient) -> None:
    add_admin(client)
    short = {"login": HR, "display_name": "HR", "password": "short"}
    assert client.post("/api/users", json=short).status_code == 422
    assert client.post("/api/users", json={**short, "password": PASSWORD}).status_code == 200
    # The admin sets a new one for a user without a password.
    reset = client.put(f"/api/users/{NOBODY}/password", json={"password": PASSWORD})
    assert reset.status_code == 200
    engine = client.app.state.engine  # type: ignore[attr-defined]
    assert check_password(engine, NOBODY, PASSWORD) == NOBODY
    login(client, NOBODY)
    assert client.get("/api/me").json()["local_password"] is True
    # The user changes it, giving the current one.
    wrong = {"current": "not the password", "new": "another long password"}
    assert client.put("/api/me/password", json=wrong).status_code == 422
    right = {"current": PASSWORD, "new": "another long password"}
    assert client.put("/api/me/password", json=right).status_code == 200
    assert check_password(engine, NOBODY, "another long password") == NOBODY
    # Only admins set others' passwords.
    assert client.put(f"/api/users/{HR}/password", json={"password": PASSWORD}).status_code == 403


def test_hr_keeps_a_copy_of_the_pay_key(client: TestClient) -> None:
    add_admin(client)
    hr = {"login": HR, "display_name": "HR", "is_hr": True, "password": PASSWORD}
    client.post("/api/users", json=hr)
    assert client.post("/api/settings/pay-key/show").status_code == 403  # the admin isn't HR
    login(client, HR)
    assert client.get("/api/home").json()["pay_key_copy"] is True
    assert client.post("/api/settings/pay-key/show").json() == {"key": PAY_KEY}
    wrong = client.post("/api/settings/pay-key/copy", json={"key": "bm90IHRoZSBrZXk="})
    assert wrong.status_code == 422
    confirmed = client.post("/api/settings/pay-key/copy", json={"key": PAY_KEY}).json()
    assert confirmed["set"] and confirmed["copy_by"] == HR
    # Kept: the app doesn't show it again, and HR's task is done.
    assert client.post("/api/settings/pay-key/show").status_code == 422
    assert client.get("/api/home").json()["pay_key_copy"] is False
    login(client, ADMIN)
    assert client.get("/api/settings/pay-key").json()["copy_by"] == HR
    assert steps(client) is not None and steps(client)["pay_key"]  # type: ignore[index]


def test_optional_steps_can_wait(client: TestClient) -> None:
    add_admin(client)
    hr = {"login": HR, "display_name": "HR", "is_hr": True, "password": PASSWORD}
    client.post("/api/users", json=hr)
    # Login and users are done; the schedules and the pay key are open, and optional.
    setup = {s["step"]: s for s in client.get("/api/home").json()["setup"]}
    assert setup["schedules"]["optional"] and not setup["users"]["optional"]
    assert client.put("/api/setup/sync/later", json={"later": True}).status_code == 422
    for step in ("schedules", "pay_key"):
        assert client.put(f"/api/setup/{step}/later", json={"later": True}).status_code == 200
    assert client.get("/api/home").json()["setup"] is None  # nothing left to ask for
    assert client.put("/api/setup/pay_key/later", json={"later": False}).status_code == 200
    after = steps(client)
    assert after is not None and not after["pay_key"]
