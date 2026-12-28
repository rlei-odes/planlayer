"""Login (ADR 0030): the first run's admin, passwords and their limit, the provider's settings,
identities matched to users, OpenID Connect against a fake provider, LDAP's API path."""

import http.server
import os
import re
import ssl
import threading
import time
from collections.abc import Iterator
from dataclasses import replace
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, update

from planlayer import access
from planlayer.api.app import create_app, first_run
from planlayer.config import Settings
from planlayer.login import identity, ldap, local, oidc, passwords
from planlayer.login import settings as login_settings
from planlayer.login.identity import Identity
from planlayer.login.settings import LoginSettings
from planlayer.store.db import create_app_engine
from planlayer.store.schema import (
    app_user,
    login_event,
    login_setting,
    oidc_login,
    pay_access_log,
)

from .test_jws import rsa_jwk, sign_rs256

PASSWORD = "correct horse battery"
ISSUER = "https://id.example.com/tenant"
CLIENT_ID = "planlayer"


@pytest.fixture
def prod(migrated: Settings) -> Settings:
    """A production-like installation: no demo, not development (Secure cookies are sent over
    the test client's https base URL)."""
    return migrated.model_copy(update={"demo": False, "environment": "production"})


@pytest.fixture
def engine(prod: Settings) -> Iterator[Engine]:
    e = create_app_engine(prod)
    yield e
    e.dispose()


def https_client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings), base_url="https://plan.example.com")


def setup_code(caplog: pytest.LogCaptureFixture) -> str:
    codes = re.findall(r"Setup code for the first admin account: ([A-Z0-9-]+)", caplog.text)
    assert codes, caplog.text
    return codes[-1]


def first_admin(client: TestClient, code: str, **values: str) -> Any:
    body = {
        "code": code,
        "login": "root",
        "display_name": "Root",
        "email": "root@x.example",
        "password": PASSWORD,
        **values,
    }
    return client.post("/api/auth/setup", json=body)


def set_method(engine: Engine, **values: str) -> None:
    with engine.begin() as conn:
        conn.execute(update(login_setting).values(**values))


# --- Settings ----------------------------------------------------------------------------------


def test_settings_problems() -> None:
    s = LoginSettings(method="oidc", oidc_issuer="http://kc.local/realms/x", oidc_client_id="c")
    assert s.problems(development=True) == []
    assert s.problems(development=False) == ["the issuer must be an https:// address"]
    ldap_s = LoginSettings(
        method="ldap", ldap_url="ldaps://dc", ldap_bind_dn="uid=x", ldap_base_dn=""
    )
    assert ldap_s.problems(development=False) == [
        "the bind DN must contain {login} once",
        "the base DN is missing",
    ]
    with pytest.raises(ValueError, match="method"):
        LoginSettings.of({"method": "saml"})
    google = LoginSettings(
        method="oidc", oidc_issuer="https://accounts.google.com", oidc_client_id="c"
    )
    assert google.problems(development=False) == ["Google needs the hosted domain"]
    assert replace(google, oidc_hosted_domain="corp.example").problems(development=False) == []


def test_a_ca_certificate_must_load() -> None:
    oidc_s = LoginSettings(method="oidc", oidc_issuer="https://id.example.com", oidc_client_id="c")
    refused = "the CA certificate is not a valid PEM certificate"
    for pem in ("-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----", "Zertifikat Ä"):
        assert replace(oidc_s, ca_pem=pem).problems(development=False) == [refused]
        with pytest.raises(oidc.LoginError, match="not a valid PEM"):
            oidc.discovery(replace(oidc_s, ca_pem=pem))
    bundle = ssl.get_default_verify_paths().cafile
    if bundle is None or not os.path.exists(bundle):
        pytest.skip("no system CA bundle to take a certificate from")
    with open(bundle) as f:
        text = f.read()
    first = text[: text.index("-----END CERTIFICATE-----") + len("-----END CERTIFICATE-----")]
    pem = first[first.index("-----BEGIN CERTIFICATE-----") :]
    assert replace(oidc_s, ca_pem=pem).problems(development=False) == []


def test_settings_round_trip_through_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    pem = "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----"
    s = LoginSettings(
        method="ldap",
        ldap_url="ldaps://dc01.corp.example:636",
        ldap_bind_dn="{login}@corp.example",
        ldap_base_dn="DC=corp,DC=example",
        ldap_login_attribute="sAMAccountName",
        ca_pem=pem,
        admin_group="Planlayer Admins",
        oidc_issuer="ignored, not the method",
    )
    text = s.env()
    assert "OIDC" not in text
    assert 'PLANLAYER_LOGIN_ADMIN_GROUP="Planlayer Admins"' in text
    for line in text.splitlines():
        name, _, value = line.partition("=")
        if value.startswith('"'):
            value = value[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        monkeypatch.setenv(name, value)
    assert login_settings.from_env() == replace(s, oidc_issuer="")


def test_settings_from_the_environment_win(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = replace(access.system_user(engine), is_admin=True)
    monkeypatch.setenv("PLANLAYER_LOGIN_METHOD", "oidc")
    monkeypatch.setenv("PLANLAYER_LOGIN_OIDC_ISSUER", ISSUER)
    s, from_env = login_settings.load(engine)
    assert from_env and s.oidc_issuer == ISSUER and s.oidc_login_claim == "preferred_username"
    with pytest.raises(ValueError, match="environment"):
        login_settings.save(engine, admin, LoginSettings(), development=False)


def test_variables_without_the_method_fill_in_a_draft(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved = login_settings.stored(engine)
    assert login_settings.suggested(saved) is None
    monkeypatch.setenv("PLANLAYER_LOGIN_OIDC_ISSUER", ISSUER)
    monkeypatch.setenv("PLANLAYER_LOGIN_ADMIN_GROUP", "admins")
    draft = login_settings.suggested(saved)
    assert draft == replace(saved, method="oidc", oidc_issuer=ISSUER, admin_group="admins")
    assert login_settings.load(engine) == (saved, False)  # a draft only, nothing in force
    # Once a method is saved, the page shows what is saved, not the variables.
    set_method(engine, method="ldap", ldap_url="ldaps://dc", ldap_bind_dn="uid={login}")
    assert login_settings.suggested(login_settings.stored(engine)) is None


# --- First run ---------------------------------------------------------------------------------


def test_first_run_creates_a_local_admin(
    prod: Settings, engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("WARNING", "planlayer.login")
    with https_client(prod) as client:
        assert client.get("/api/auth/options").json() == {
            "demo": False,
            "setup": True,
            "oidc": None,
            "ldap": False,
            "language": "en",
        }
        code = setup_code(caplog)
        assert first_admin(client, "AAAA-BBBB-CCCC-DDDD").status_code == 422
        assert first_admin(client, code, password="short").status_code == 422
        response = first_admin(client, code.lower().replace("-", ""))
        assert response.status_code == 200, response.text
        assert response.json()["is_admin"] is True
        assert "secure" in response.headers["set-cookie"].lower()
        assert client.get("/api/me").json()["login"] == "root"
        assert client.get("/api/auth/options").json()["setup"] is False
        # The code is used up, and an admin can log in now.
        assert first_admin(client, code, login="second").status_code == 422
    with engine.connect() as conn:
        outcomes = conn.execute(
            select(login_event.c.method, login_event.c.outcome).order_by(login_event.c.event_id)
        ).all()
    assert outcomes == [("setup", "failed")] * 2 + [("setup", "success"), ("setup", "failed")]


def test_each_start_issues_a_new_setup_code(
    prod: Settings, engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    """`planlayer serve` renews the code once per start, before its workers start."""
    caplog.set_level("WARNING", "planlayer.login")
    first_run(engine, prod)
    with https_client(prod) as client:
        first = setup_code(caplog)
        client.get("/api/auth/options")  # the page asking doesn't replace it
        assert setup_code(caplog) == first
    first_run(engine, prod)
    with https_client(prod) as client:
        second = setup_code(caplog)
        assert second != first
        assert first_admin(client, first).status_code == 422
        assert first_admin(client, second).status_code == 200


def test_setup_code_command(prod: Settings, engine: Engine) -> None:
    s = LoginSettings()
    code = local.ensure_code(engine, s, renew=True)
    assert code is not None and local.ensure_code(engine, s) is None  # kept, not reissued
    again = local.ensure_code(engine, s, renew=True)
    assert again is not None and again != code
    with https_client(prod) as client:
        assert first_admin(client, code).status_code == 422
    with https_client(prod) as client:
        new = local.ensure_code(engine, s, renew=True)
        assert new is not None
        assert first_admin(client, new).status_code == 200
    assert local.ensure_code(engine, s, renew=True) is None  # an admin can log in now


def test_first_run_while_a_provider_gives_no_admin(engine: Engine) -> None:
    s = LoginSettings(method="oidc", oidc_issuer=ISSUER, oidc_client_id=CLIENT_ID)
    assert local.needed(engine, s)
    assert not local.needed(engine, replace(s, admin_group="admins"))


# --- Passwords ---------------------------------------------------------------------------------


def test_password_hashes() -> None:
    stored = passwords.hash_password(PASSWORD)
    assert stored.startswith("scrypt$") and PASSWORD not in stored
    assert passwords.verify(PASSWORD, stored)
    assert not passwords.verify(PASSWORD + "!", stored)
    assert passwords.hash_password(PASSWORD) != stored  # salted


def test_password_login_and_its_limit(prod: Settings, engine: Engine) -> None:
    admin = replace(access.system_user(engine), is_admin=True)
    access.create_user(engine, admin, "eva", "Eva", is_controller=True)
    local.set_password(engine, "Eva", PASSWORD)
    eva = next(u for u in access.users(engine) if u.login == "eva")
    assert (eva.local, eva.provider) == (True, None)
    with https_client(prod) as client:
        ok = client.post("/api/auth/login", json={"login": "EVA", "password": PASSWORD})
        assert ok.status_code == 200 and ok.json()["is_controller"] is True
        for _ in range(5):
            bad = client.post("/api/auth/login", json={"login": "eva", "password": "wrong"})
            assert bad.status_code == 401
        blocked = client.post("/api/auth/login", json={"login": "eva", "password": PASSWORD})
        assert blocked.status_code == 429
        unknown = client.post("/api/auth/login", json={"login": "nobody", "password": PASSWORD})
        assert unknown.status_code == 401
        assert client.post("/api/auth/demo-login", json={"login": "eva"}).status_code == 404


def test_a_disabled_user_cant_log_in(prod: Settings, engine: Engine) -> None:
    admin = replace(access.system_user(engine), is_admin=True)
    access.create_user(engine, admin, "eva", "Eva")
    local.set_password(engine, "eva", PASSWORD)
    access.update_user(engine, admin, "eva", disabled=True)
    with https_client(prod) as client:
        r = client.post("/api/auth/login", json={"login": "eva", "password": PASSWORD})
        assert r.status_code == 401
    with pytest.raises(access.UserError):
        local.set_password(engine, "eva", PASSWORD)


def test_a_user_of_the_login_provider_has_no_local_password(prod: Settings, engine: Engine) -> None:
    """Linked to the provider, an older local password no longer opens the account, and an admin
    can't give it one; the command line, the way back in, unlinks it."""
    admin = replace(access.system_user(engine), is_admin=True)
    access.create_user(engine, admin, "eva", "Eva")
    local.set_password(engine, "eva", PASSWORD)
    with engine.begin() as conn:
        conn.execute(update(app_user).where(app_user.c.login == "eva").values(identity="oidc:x 1"))
    eva = next(u for u in access.users(engine) if u.login == "eva")
    assert (eva.local, eva.provider) == (False, "oidc")
    with https_client(prod) as client:
        r = client.post("/api/auth/login", json={"login": "eva", "password": PASSWORD})
        assert r.status_code == 401
    with pytest.raises(access.UserError, match="login provider"):
        access.set_password(engine, admin, "eva", PASSWORD)
    local.set_password(engine, "eva", PASSWORD)
    assert local.check_password(engine, "eva", PASSWORD) == "eva"


def test_a_password_set_for_hr_is_in_the_pay_access_log(engine: Engine) -> None:
    admin = replace(access.system_user(engine), is_admin=True, login="root")
    access.create_user(engine, admin, "hanna", "Hanna", is_hr=True)
    access.create_user(engine, admin, "eva", "Eva")
    access.set_password(engine, admin, "hanna", PASSWORD)
    access.set_password(engine, admin, "eva", PASSWORD)
    with engine.connect() as conn:
        logged = conn.execute(
            select(pay_access_log.c.action, app_user.c.login)
            .join(app_user, app_user.c.user_id == pay_access_log.c.user_id)
            .where(pay_access_log.c.action == "hr_password_set")
        ).all()
    assert logged == [("hr_password_set", "hanna")]


def test_a_password_change_ends_other_sessions_and_has_a_limit(
    prod: Settings, engine: Engine
) -> None:
    admin = replace(access.system_user(engine), is_admin=True)
    access.create_user(engine, admin, "eva", "Eva")
    local.set_password(engine, "eva", PASSWORD)
    new = PASSWORD + "-new"
    with https_client(prod) as here, https_client(prod) as elsewhere:
        for c in (here, elsewhere):
            c.post("/api/auth/login", json={"login": "eva", "password": PASSWORD})
        changed = here.put("/api/me/password", json={"current": PASSWORD, "new": new})
        assert changed.status_code == 200, changed.text
        assert here.get("/api/me").status_code == 200
        assert elsewhere.get("/api/me").status_code == 401
        wrong = {"current": "guess", "new": PASSWORD}
        codes = [here.put("/api/me/password", json=wrong).status_code for _ in range(6)]
        assert codes == [422] * 5 + [429]


# --- Identities --------------------------------------------------------------------------------


def person(**values: Any) -> Identity:
    base: dict[str, Any] = {
        "key": "oidc:https://id.example.com 123",
        "login": "Anna@Corp.Example",
        "display_name": "Anna",
        "email": "anna@x.example",
    }
    return Identity(**(base | values))


def roles(engine: Engine, login: str) -> tuple[bool, bool, bool, bool]:
    with engine.connect() as conn:
        r = conn.execute(
            select(
                app_user.c.is_admin,
                app_user.c.is_controller,
                app_user.c.is_viewer,
                app_user.c.is_hr,
            ).where(app_user.c.login == login)
        ).one()
    return tuple(r)  # type: ignore[return-value]


def test_a_first_login_creates_a_user_without_roles(engine: Engine) -> None:
    s = LoginSettings(method="oidc")
    assert identity.preview(engine, s, person()) == "a new user anna@corp.example"
    assert identity.resolve(engine, s, person()) == "anna@corp.example"
    assert roles(engine, "anna@corp.example") == (False, False, False, False)
    # Found by the identity from then on, though the provider renames the login.
    assert identity.resolve(engine, s, person(login="anna.k@corp.example")) == "anna@corp.example"
    listed = {u.login: u for u in access.users(engine)}
    assert (listed["anna@corp.example"].local, listed["anna@corp.example"].provider) == (
        False,
        "oidc",
    )


def test_matched_by_login_then_by_verified_email(engine: Engine) -> None:
    admin = replace(access.system_user(engine), is_admin=True)
    access.create_user(engine, admin, "anna", "Anna", "Anna@X.example", is_controller=True)
    s = LoginSettings(method="oidc")
    # An unverified e-mail isn't matched: a new user.
    unverified = person(key="oidc:x 1", login="a1", email_verified=False)
    assert identity.resolve(engine, s, unverified) == "a1"
    with engine.connect() as conn:
        kept = conn.execute(select(app_user.c.email).where(app_user.c.login == "a1")).scalar()
    assert kept is None
    assert identity.resolve(engine, s, person(key="oidc:x 2", login="a2")) == "anna"
    assert roles(engine, "anna") == (False, True, False, False)  # roles stay
    # Linked to the first identity: another one with the same e-mail is refused.
    with pytest.raises(identity.Refused, match="another identity"):
        identity.resolve(engine, s, person(key="oidc:x 3", login="a3"))


def test_two_matches_are_refused(engine: Engine) -> None:
    admin = replace(access.system_user(engine), is_admin=True)
    access.create_user(engine, admin, "anna", "Anna")
    access.create_user(engine, admin, "anna2", "Anna", "anna@x.example")
    with pytest.raises(identity.Refused, match="two different users"):
        identity.resolve(engine, LoginSettings(method="oidc"), person(login="anna"))


def test_groups_admit_and_set_roles(engine: Engine) -> None:
    s = LoginSettings(
        method="ldap",
        allowed_group="planlayer",
        admin_group="cn=pl-admins,ou=groups,dc=x",
        controller_group="/finance",
    )
    outsider = person(groups=identity.group_names(["staff"]))
    with pytest.raises(identity.Refused, match="allowed group"):
        identity.resolve(engine, s, outsider)
    groups = identity.group_names(
        ["CN=Planlayer,OU=Groups,DC=x", "cn=pl-admins,ou=groups,dc=x", "/Finance"]
    )
    login = identity.resolve(engine, s, person(groups=groups))
    assert roles(engine, login) == (True, True, False, False)
    # At the next login without the groups, the roles they set are gone; viewer and HR,
    # without a group, are the Users page's.
    access.update_user(
        engine, replace(access.system_user(engine), is_admin=True), login, is_hr=True
    )
    identity.resolve(engine, s, person(groups=identity.group_names(["planlayer"])))
    assert roles(engine, login) == (False, False, False, True)


def test_a_disabled_user_is_refused(engine: Engine) -> None:
    admin = replace(access.system_user(engine), is_admin=True)
    access.create_user(engine, admin, "anna@corp.example", "Anna")
    access.update_user(engine, admin, "anna@corp.example", disabled=True)
    with pytest.raises(identity.Refused, match="disabled"):
        identity.resolve(engine, LoginSettings(method="oidc"), person())


# --- OpenID Connect, against a fake provider ----------------------------------------------------


KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def jwt(claims: dict[str, Any]) -> str:
    """An ID token signed with KEY, as the provider's JWK set (``jwks``) publishes it."""
    return sign_rs256(KEY, {"alg": "RS256", "kid": "k1"}, claims)


def jwks() -> dict[str, Any]:
    return {"keys": [rsa_jwk(KEY.public_key(), kid="k1")]}


class Provider:
    """Discovery, token and userinfo endpoints, answering as a provider would."""

    def __init__(self) -> None:
        self.nonce = ""
        self.claims: dict[str, Any] = {}
        self.token_forms: list[dict[str, str]] = []
        self.token_headers: list[dict[str, str]] = []
        self.issuer = ISSUER  # the one last asked for its discovery document
        self.endpoints: dict[str, str] = {}  # discovery's endpoints changed
        self.jwks: tuple[int, dict[str, Any]] = (200, jwks())
        self.id_token: str | None = None  # instead of one signed with KEY
        self.userinfo: tuple[int, dict[str, Any]] = (
            200,
            {"sub": "u-1", "email": "anna@x.example", "groups": ["/planlayer"]},
        )

    def __call__(
        self,
        _: LoginSettings,
        url: str,
        *,
        form: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        if url.endswith("/.well-known/openid-configuration"):
            self.issuer = url.removesuffix("/.well-known/openid-configuration")
            return 200, {
                "issuer": self.issuer,
                "authorization_endpoint": f"{self.issuer}/authorize",
                "token_endpoint": f"{self.issuer}/token",
                "userinfo_endpoint": f"{self.issuer}/userinfo",
                "jwks_uri": f"{self.issuer}/jwks",
            } | self.endpoints
        if url.endswith("/jwks"):
            return self.jwks
        if url.endswith("/token"):
            assert form is not None
            self.token_forms.append(form)
            self.token_headers.append(headers or {})
            if form["code"] != "good-code":
                return 400, {"error": "invalid_grant"}
            claims = {
                "iss": self.issuer,
                "aud": CLIENT_ID,
                "exp": time.time() + 300,
                "nonce": self.nonce,
                "sub": "u-1",
                "preferred_username": "anna@corp.example",
                "name": "Anna Keller",
            } | self.claims
            return 200, {"id_token": self.id_token or jwt(claims), "access_token": "at"}
        if url.endswith("/userinfo"):
            return self.userinfo
        return 404, {}


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch, engine: Engine) -> Provider:
    p = Provider()
    monkeypatch.setattr(oidc, "_request", p)
    monkeypatch.setattr(oidc, "start_limit", oidc.StartLimit())  # each test's own count
    set_method(
        engine, method="oidc", oidc_issuer=ISSUER, oidc_client_id=CLIENT_ID, oidc_label="Microsoft"
    )
    return p


def nonce_of(engine: Engine, state: str) -> str:
    with engine.connect() as conn:
        nonce: str = conn.execute(
            select(oidc_login.c.nonce).where(oidc_login.c.state == state)
        ).scalar_one()
    return nonce


def go_to_provider(client: TestClient, provider: Provider, engine: Engine) -> str:
    r = client.get("/api/auth/oidc/login", follow_redirects=False)
    assert r.status_code == 303, r.text
    url = urlsplit(r.headers["location"])
    assert f"{url.scheme}://{url.netloc}{url.path}" == f"{ISSUER}/authorize"
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert q["client_id"] == CLIENT_ID and q["code_challenge_method"] == "S256"
    assert q["redirect_uri"] == "https://plan.example.com/api/auth/oidc/callback"
    provider.nonce = nonce_of(engine, q["state"])
    return q["state"]


@pytest.mark.parametrize(
    ("claims", "verified"),
    [
        ({"email_verified": True}, True),
        ({"email_verified": "true"}, True),
        ({}, True),
        ({"email_verified": False}, False),
        ({"email_verified": "false"}, False),
        ({"email_verified": 0}, False),
        ({"email_verified": None}, False),
    ],
)
def test_oidc_email_verified(claims: dict[str, Any], verified: bool) -> None:
    assert oidc.email_verified(claims) is verified


def test_oidc_login(prod: Settings, engine: Engine, provider: Provider) -> None:
    with https_client(prod) as client:
        assert client.get("/api/auth/options").json()["oidc"] == "Microsoft"
        state = go_to_provider(client, provider, engine)
        r = client.get(
            f"/api/auth/oidc/callback?state={state}&code=good-code", follow_redirects=False
        )
        assert r.status_code == 303 and r.headers["location"] == "/"
        me = client.get("/api/me").json()
        assert (me["login"], me["display_name"], me["email"]) == (
            "anna@corp.example",
            "Anna Keller",
            "anna@x.example",
        )
        # PKCE: the verifier goes with the code; a public client names itself.
        form = provider.token_forms[-1]
        assert form["client_id"] == CLIENT_ID and len(form["code_verifier"]) > 40
        # The state is used up.
        again = client.get(
            f"/api/auth/oidc/callback?state={state}&code=good-code", follow_redirects=False
        )
        assert "login_error" in again.headers["location"]


ZITADEL_ROLES = "urn:zitadel:iam:org:project:roles"


@pytest.mark.parametrize(
    ("raw", "groups"),
    [
        (None, []),
        ("", []),
        ("planlayer", ["planlayer"]),
        (["/planlayer", "admins"], ["/planlayer", "admins"]),
        # Zitadel's project roles: an object keyed by role, at times wrapped in a list.
        (
            {"planlayer-admin": {"1234": "acme.zitadel.cloud"}, "viewer": {}},
            ["planlayer-admin", "viewer"],
        ),
        ([{"planlayer-admin": {"1234": "acme.zitadel.cloud"}}], ["planlayer-admin"]),
    ],
)
def test_oidc_claim_groups(raw: Any, groups: list[str]) -> None:
    assert oidc.claim_groups(raw) == groups


def test_oidc_login_with_zitadel_roles(prod: Settings, engine: Engine, provider: Provider) -> None:
    set_method(engine, oidc_groups_claim=ZITADEL_ROLES, admin_group="planlayer-admin")
    provider.userinfo = (
        200,
        {
            "sub": "u-1",
            "email": "anna@x.example",
            "email_verified": True,
            ZITADEL_ROLES: {"planlayer-admin": {"287": "acme.zitadel.cloud"}},
        },
    )
    provider.claims = {"aud": [CLIENT_ID, "project-287"], "azp": CLIENT_ID}
    with https_client(prod) as client:
        state = go_to_provider(client, provider, engine)
        client.get(f"/api/auth/oidc/callback?state={state}&code=good-code")
        assert client.get("/api/me").json()["is_admin"] is True


@pytest.mark.parametrize(
    ("userinfo", "error"),
    [
        ((503, {}), "userinfo endpoint answered 503"),
        ((200, {"sub": "u-2", "groups": ["/planlayer"]}), "another subject"),
    ],
)
def test_oidc_login_fails_without_the_userinfo(
    prod: Settings,
    engine: Engine,
    provider: Provider,
    userinfo: tuple[int, dict[str, Any]],
    error: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Groups may come from userinfo only: a login without it would lose its roles."""
    provider.userinfo = userinfo
    with https_client(prod) as client:
        state = go_to_provider(client, provider, engine)
        r = client.get(
            f"/api/auth/oidc/callback?state={state}&code=good-code", follow_redirects=False
        )
        assert "login_error" in r.headers["location"]
        assert client.get("/api/me").status_code == 401
    assert error in caplog.text


def test_logins_under_way_are_capped(
    prod: Settings, engine: Engine, provider: Provider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(oidc, "MAX_PENDING", 2)
    with https_client(prod) as client:
        go_to_provider(client, provider, engine)
        go_to_provider(client, provider, engine)
        r = client.get("/api/auth/oidc/login", follow_redirects=False)
        assert "Too+many+logins" in r.headers["location"]


def test_one_address_starts_a_limited_number_of_logins() -> None:
    limit = oidc.StartLimit()
    assert all(limit.allow("10.0.0.1", now=0) for _ in range(oidc.MAX_STARTS_PER_ADDRESS))
    assert not limit.allow("10.0.0.1", now=1)
    assert limit.allow("10.0.0.2", now=1)  # another address
    assert limit.allow("10.0.0.1", now=oidc.PENDING.total_seconds() + 1)  # later again


def test_oidc_callback_needs_the_browser_that_started_it(
    prod: Settings, engine: Engine, provider: Provider
) -> None:
    """Login CSRF: someone else's callback link, their state and code, logs no one in here."""
    with https_client(prod) as attacker, https_client(prod) as victim:
        state = go_to_provider(attacker, provider, engine)
        cookie = attacker.cookies.get("planlayer_oidc_state", path="/api/auth/oidc")
        assert cookie == state
        r = victim.get(
            f"/api/auth/oidc/callback?state={state}&code=good-code", follow_redirects=False
        )
        assert "login_error" in r.headers["location"]
        assert victim.get("/api/me").status_code == 401
        assert provider.token_forms == []  # refused before the provider was asked


def test_a_pending_login_is_taken_once(engine: Engine, provider: Provider) -> None:
    s = LoginSettings(method="oidc", oidc_issuer=ISSUER, oidc_client_id=CLIENT_ID)
    url = oidc.start(engine, s, "https://plan.example.com/api/auth/oidc/callback")
    state = parse_qs(urlsplit(url).query)["state"][0]
    assert oidc.take(engine, state) is not None
    assert oidc.take(engine, state) is None


@pytest.mark.parametrize(
    ("claims", "error"),
    [
        ({"aud": "someone-else"}, "not for this client"),
        ({"iss": "https://evil.example"}, "issuer"),
        ({"exp": time.time() - 3600}, "expired"),
        ({"nonce": "replayed"}, "nonce"),
    ],
)
def test_oidc_id_token_checks(
    prod: Settings,
    engine: Engine,
    provider: Provider,
    claims: dict[str, Any],
    error: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    provider.claims = claims
    with https_client(prod) as client:
        state = go_to_provider(client, provider, engine)
        r = client.get(
            f"/api/auth/oidc/callback?state={state}&code=good-code", follow_redirects=False
        )
        assert "login_error" in r.headers["location"]
        assert client.get("/api/me").status_code == 401
    assert error in caplog.text


FORGER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.mark.parametrize(
    ("case", "error"),
    [
        ("forged", "doesn't match"),
        ("keys unavailable", "provider's keys: HTTP 503"),
        ("key rotated away", "none of the provider's keys"),
    ],
)
def test_oidc_id_token_signature(
    prod: Settings,
    engine: Engine,
    provider: Provider,
    case: str,
    error: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with https_client(prod) as client:
        state = go_to_provider(client, provider, engine)
        match case:
            case "forged":
                # Valid claims, signed by a key the provider doesn't publish, under its key id.
                claims = {"iss": ISSUER, "aud": CLIENT_ID, "exp": time.time() + 300, "sub": "u-1"}
                provider.id_token = sign_rs256(
                    FORGER, {"alg": "RS256", "kid": "k1"}, claims | {"nonce": provider.nonce}
                )
            case "keys unavailable":
                provider.jwks = (503, {})
            case "key rotated away":
                provider.jwks = (200, {"keys": []})
        r = client.get(
            f"/api/auth/oidc/callback?state={state}&code=good-code", follow_redirects=False
        )
        assert "login_error" in r.headers["location"]
        assert client.get("/api/me").status_code == 401
    assert error in caplog.text


def test_discovery_needs_the_provider_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    p = Provider()
    real = p.__call__

    def without_jwks(*args: Any, **kwargs: Any) -> tuple[int, dict[str, Any]]:
        status, doc = real(*args, **kwargs)
        return status, {k: v for k, v in doc.items() if k != "jwks_uri"}

    monkeypatch.setattr(oidc, "_request", without_jwks)
    s = LoginSettings(method="oidc", oidc_issuer=ISSUER, oidc_client_id=CLIENT_ID)
    with pytest.raises(oidc.LoginError, match="no jwks_uri"):
        oidc.discovery(s)


@pytest.mark.parametrize(
    ("claims", "logs_in"),
    [
        ({"hd": "Corp.Example"}, True),
        ({"hd": "other.example"}, False),
        ({}, False),  # a personal account: Google sends no hd
    ],
)
def test_oidc_hosted_domain(
    prod: Settings,
    engine: Engine,
    provider: Provider,
    claims: dict[str, Any],
    logs_in: bool,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with engine.begin() as conn:
        conn.execute(update(login_setting).values(oidc_hosted_domain="corp.example"))
    provider.claims = claims
    with https_client(prod) as client:
        r = client.get("/api/auth/oidc/login", follow_redirects=False)
        q = {k: v[0] for k, v in parse_qs(urlsplit(r.headers["location"]).query).items()}
        assert q["hd"] == "corp.example"
        provider.nonce = nonce_of(engine, q["state"])
        client.get(f"/api/auth/oidc/callback?state={q['state']}&code=good-code")
        assert (client.get("/api/me").status_code == 200) is logs_in
    assert logs_in or "hosted domain" in caplog.text


def test_oidc_test_with_unsaved_settings(
    prod: Settings, engine: Engine, provider: Provider
) -> None:
    admin = replace(access.system_user(engine), is_admin=True)
    access.create_user(engine, admin, "root", "Root", is_admin=True)
    local.set_password(engine, "root", PASSWORD)
    set_method(engine, method="none")
    with https_client(prod) as client:
        client.post("/api/auth/login", json={"login": "root", "password": PASSWORD})
        page = client.get("/api/settings/login").json()
        assert page["settings"]["method"] == "none" and page["from_env"] is False
        draft = page["settings"] | {
            "method": "oidc",
            "oidc_issuer": ISSUER,
            "oidc_client_id": CLIENT_ID,
            "admin_group": "planlayer",
        }
        r = client.post("/api/settings/login/test-oidc", json={"settings": draft})
        assert r.status_code == 200, r.text
        start = urlsplit(r.json()["url"])
        state = parse_qs(start.query)["state"][0]
        provider.nonce = nonce_of(engine, state)
        back = client.get(
            f"/api/auth/oidc/callback?state={state}&code=good-code", follow_redirects=False
        )
        assert back.status_code == 200 and "planlayerLoginTest" in back.text
        assert f"/?login_test={state}#settings" in back.text  # without a popup: back to Settings
        assert r.json()["state"] == state
        result = client.get(f"/api/settings/login/test-oidc/{state}").json()
        assert result["ok"] is True, result
        steps = {s["label"]: s["detail"] for s in result["steps"]}
        assert steps["Logs in as"] == "a new user anna@corp.example"
        assert steps["Roles"] == "admin: yes"
        assert result["groups"] == ["planlayer"]
        again = client.get(
            f"/api/auth/oidc/callback?state={state}&code=good-code", follow_redirects=False
        )
        assert "login_error" in again.headers["location"]  # a test's callback is answered once
        assert "PLANLAYER_LOGIN_METHOD=oidc" in result["env"]
        assert f"PLANLAYER_LOGIN_OIDC_ISSUER={ISSUER}" in result["env"]
        # Nothing saved, no session made: still the admin, still no method.
        assert client.get("/api/me").json()["login"] == "root"
        assert client.get("/api/settings/login").json()["settings"]["method"] == "none"
        saved = client.put("/api/settings/login", json=draft)
        assert saved.status_code == 200 and saved.json()["settings"]["method"] == "oidc"
        insecure = draft | {"oidc_issuer": "http://id.example.com"}
        assert client.put("/api/settings/login", json=insecure).status_code == 422


def _run_test(client: TestClient, engine: Engine, provider: Provider, issuer: str) -> Any:
    draft = client.get("/api/settings/login").json()["settings"] | {"oidc_issuer": issuer}
    r = client.post("/api/settings/login/test-oidc", json={"settings": draft})
    assert r.status_code == 200, r.text
    state = r.json()["state"]
    provider.nonce = nonce_of(engine, state)
    client.get(f"/api/auth/oidc/callback?state={state}&code=good-code", follow_redirects=False)
    return client.get(f"/api/settings/login/test-oidc/{state}").json()


def test_the_client_secret_goes_to_the_saved_issuer_only(
    prod: Settings, engine: Engine, provider: Provider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A test of another issuer, whose discovery could name any token endpoint, gets no secret."""
    monkeypatch.setenv(login_settings.CLIENT_SECRET_ENV, "s3cret")
    admin = replace(access.system_user(engine), is_admin=True)
    access.create_user(engine, admin, "root", "Root", is_admin=True)
    local.set_password(engine, "root", PASSWORD)
    with https_client(prod) as client:
        assert client.post(
            "/api/auth/login", json={"login": "root", "password": PASSWORD}
        ).is_success
        other = _run_test(client, engine, provider, "https://elsewhere.example.com")
        assert "Authorization" not in provider.token_headers[-1]
        steps = {s["label"]: s["detail"] for s in other["steps"]}
        assert steps["Client secret"] == "not sent: save the issuer first"
        _run_test(client, engine, provider, ISSUER)
        assert provider.token_headers[-1]["Authorization"].startswith("Basic ")
        # Before any issuer is saved, the environment's secret goes to no issuer a test names.
        set_method(engine, method="none", oidc_issuer="")
        _run_test(client, engine, provider, ISSUER)
        assert "Authorization" not in provider.token_headers[-1]


@pytest.mark.parametrize(
    "endpoints",
    [
        {"token_endpoint": "http://id.example.com/token"},
        {"userinfo_endpoint": "http://id.example.com/userinfo"},
        {"authorization_endpoint": "javascript:alert(1)"},
    ],
)
def test_discovery_endpoints_use_https(
    monkeypatch: pytest.MonkeyPatch, endpoints: dict[str, str]
) -> None:
    p = Provider()
    p.endpoints = endpoints
    monkeypatch.setattr(oidc, "_request", p)
    s = LoginSettings(method="oidc", oidc_issuer=ISSUER, oidc_client_id=CLIENT_ID)
    with pytest.raises(oidc.LoginError, match="https://"):
        oidc.discovery(s)


def test_provider_answers_are_not_redirected_and_have_a_size(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/moved":
                self.send_response(302)
                self.send_header("Location", "http://169.254.169.254/latest")
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"x" * (oidc.MAX_BODY + 1))

        def log_message(self, *_: Any) -> None:
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    s = LoginSettings(method="oidc", oidc_issuer=base, oidc_client_id=CLIENT_ID)
    try:
        assert oidc._request(s, f"{base}/moved") == (302, {})
        with pytest.raises(oidc.LoginError, match="more than 1024 KiB"):
            oidc._request(s, f"{base}/big")
    finally:
        server.shutdown()


def test_login_settings_are_for_admins(client: TestClient) -> None:
    """The slice's client is logged in as the controller."""
    assert client.get("/api/settings/login").status_code == 403


# --- LDAP: the API around the directory (the directory itself: test_login_ldap.py) --------------


def test_ldap_password_login(
    prod: Settings, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_method(
        engine,
        method="ldap",
        ldap_url="ldaps://dc.example",
        ldap_bind_dn="uid={login},ou=people,dc=x",
        ldap_base_dn="dc=x",
    )

    def bind(_: LoginSettings, login: str, password: str) -> ldap.Bound:
        if login == "down":
            raise ldap.LoginError("dc.example not reachable")
        if password != PASSWORD:
            return ldap.Bound("uid=x", None, [])
        found = Identity(key=f"ldap:uid={login},dc=x", login=login, display_name="Luca")
        return ldap.Bound(f"uid={login}", found, ["uid", "cn"])

    monkeypatch.setattr(ldap, "bind", bind)
    with https_client(prod) as client:
        assert client.get("/api/auth/options").json()["ldap"] is True
        r = client.post("/api/auth/login", json={"login": "luca", "password": PASSWORD})
        assert r.status_code == 200 and r.json()["display_name"] == "Luca"
        assert (
            client.post("/api/auth/login", json={"login": "luca", "password": "x"}).status_code
            == 401
        )
        assert (
            client.post("/api/auth/login", json={"login": "down", "password": "x"}).status_code
            == 503
        )


def test_connections_for_admins(client: TestClient, engine: Engine) -> None:
    """The slice's client is the controller; the app store is the test schema."""
    assert client.get("/api/settings/connections").status_code == 403
    admin = replace(access.system_user(engine), is_admin=True)
    access.create_user(engine, admin, "root", "Root", is_admin=True)
    client.post("/api/auth/demo-login", json={"login": "root"})
    found = {c["role"]: c for c in client.get("/api/settings/connections").json()}
    assert set(found) == {"app", "source", "output"}
    assert all(c["ok"] and c["server"].startswith("PostgreSQL ") for c in found.values())
    assert found["app"]["user"] == "planlayer_test" and found["output"]["shared"] is True
    assert "planlayer_test@" not in str(found)  # parts, never the URL with its password


def test_login_log_records_logouts_ended_sessions_and_repeated_failures(
    prod: Settings, engine: Engine
) -> None:
    admin = replace(access.system_user(engine), is_admin=True)
    access.create_user(engine, admin, "root", "Root Admin", is_admin=True)
    access.create_user(engine, admin, "eva", "Eva Planner", is_controller=True)
    local.set_password(engine, "root", PASSWORD)
    local.set_password(engine, "eva", PASSWORD)

    with https_client(prod) as eva_client:
        # Three failed attempts for eva flag repeated failures at a glance.
        for _ in range(3):
            assert (
                eva_client.post(
                    "/api/auth/login", json={"login": "eva", "password": "wrong"}
                ).status_code
                == 401
            )
        # Successful login, then explicit logout.
        assert (
            eva_client.post(
                "/api/auth/login", json={"login": "eva", "password": PASSWORD}
            ).status_code
            == 200
        )
        # Non-admins cannot read the login log.
        assert eva_client.get("/api/login-events").status_code == 403
        assert eva_client.post("/api/auth/logout").status_code == 200
        # Log in again so disabling eva ends an active session.
        assert (
            eva_client.post(
                "/api/auth/login", json={"login": "eva", "password": PASSWORD}
            ).status_code
            == 200
        )

    with https_client(prod) as admin_client:
        assert (
            admin_client.post(
                "/api/auth/login", json={"login": "root", "password": PASSWORD}
            ).status_code
            == 200
        )
        assert admin_client.patch("/api/users/eva", json={"disabled": True}).status_code == 200

        log_all = admin_client.get("/api/login-events").json()
        assert any(f["login"] == "eva" and f["failures"] == 3 for f in log_all["repeated_failures"])
        outcomes = [(e["login"], e["method"], e["outcome"], e["detail"]) for e in log_all["events"]]
        assert ("eva", "session", "logout", None) in outcomes
        assert ("eva", "session", "ended", "disabled by root") in outcomes

        # Filtering by outcome and login narrows the list.
        only_failures = admin_client.get(
            "/api/login-events", params={"outcome": "failures", "login": "eva"}
        ).json()
        assert len(only_failures["events"]) == 3
        assert all(
            e["outcome"] == "failed" and e["login"] == "eva" for e in only_failures["events"]
        )

        only_sessions = admin_client.get(
            "/api/login-events", params={"outcome": "sessions", "login": "eva"}
        ).json()
        assert {e["outcome"] for e in only_sessions["events"]} == {"logout", "ended"}
