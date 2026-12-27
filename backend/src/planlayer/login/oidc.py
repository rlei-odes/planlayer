"""Login through an OpenID Connect provider (ADR 0030): Entra ID, Keycloak, Authentik, Okta,
Zitadel, …

The authorization code flow with PKCE. ``start`` sends the browser to the provider with a fresh
state, nonce and code challenge; the provider sends it back to the callback, where ``finish``
exchanges the code at the token endpoint and reads the person from the ID token and the userinfo
endpoint. The client is public, or confidential with a client secret for a provider that
requires one (``PLANLAYER_OIDC_CLIENT_SECRET``, or the one saved on the Settings page).

The ID token's signature is checked against the keys the provider publishes at the discovery
document's ``jwks_uri`` (``jws``), then its issuer, audience, expiry and nonce. The keys are
fetched at each login, so a provider's key rotation needs nothing here.
"""

import base64
import hashlib
import json
import secrets
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import Engine, delete, func, insert, select, update

from planlayer.login import jws
from planlayer.login.identity import Identity, group_names
from planlayer.login.settings import LoginSettings
from planlayer.store.schema import oidc_login
from planlayer.texts import tr

PENDING = timedelta(minutes=10)
# Logins under way at most: each start stores one until it is taken or expires, and starting
# one needs no account. One address starts MAX_STARTS_PER_ADDRESS at most in that time, so
# filling the table takes hundreds of them.
MAX_PENDING = 10_000
MAX_STARTS_PER_ADDRESS = 30


class StartLimit:
    """Logins started per client address in the last PENDING, kept in the server's memory (one
    process serves the app)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._starts: dict[str, deque[float]] = {}

    def allow(self, address: str | None, now: float | None = None) -> bool:
        """Count a start from ``address``; False when it has started too many."""
        if address is None:
            return True
        now = time.monotonic() if now is None else now
        since = now - PENDING.total_seconds()
        with self._lock:
            for a in [a for a, q in self._starts.items() if q[-1] < since]:
                del self._starts[a]  # forget addresses gone quiet
            starts = self._starts.setdefault(address, deque())
            while starts and starts[0] < since:
                starts.popleft()
            if len(starts) >= MAX_STARTS_PER_ADDRESS:
                return False
            starts.append(now)
            return True


start_limit = StartLimit()
TIMEOUT_S = 10
MAX_BODY = 1024 * 1024  # a provider's answer; discovery documents and tokens are far smaller
LEEWAY_S = 60  # clock difference accepted between Planlayer and the provider


class TooManyLogins(Exception):
    """More logins under way than are kept; nothing was stored."""


class LoginError(Exception):
    """A login that did not complete; the message says why, without secrets."""


@dataclass(frozen=True)
class Pending:
    state: str
    nonce: str
    verifier: str
    redirect_uri: str
    test_by: int | None
    settings: LoginSettings | None  # a test's settings
    result: dict[str, Any] | None


def _context(settings: LoginSettings) -> ssl.SSLContext:
    if not settings.ca_pem:
        return ssl.create_default_context()
    try:
        return ssl.create_default_context(cadata=settings.ca_pem)
    except (ssl.SSLError, ValueError, TypeError):
        raise LoginError(tr("the CA certificate is not a valid PEM certificate")) from None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Redirects are not followed: an answer comes from the address the discovery document names,
    over the connection whose certificate was verified."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def _request(
    settings: LoginSettings,
    url: str,
    *,
    form: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, Any]]:
    """A GET, or a form POST; the status and the JSON answer ({} when it isn't JSON)."""
    data = urllib.parse.urlencode(form).encode() if form is not None else None
    req = urllib.request.Request(
        url, data=data, headers={"Accept": "application/json", **(headers or {})}
    )
    host = urllib.parse.urlsplit(url).netloc
    try:
        handlers: list[urllib.request.BaseHandler] = [_NoRedirect()]
        if url.startswith("https://"):
            handlers.append(urllib.request.HTTPSHandler(context=_context(settings)))
        opener = urllib.request.build_opener(*handlers)
        with opener.open(req, timeout=TIMEOUT_S) as r:
            status, body = r.status, r.read(MAX_BODY + 1)
    except urllib.error.HTTPError as e:
        status, body = e.code, e.read(MAX_BODY + 1)
    except (urllib.error.URLError, TimeoutError, ssl.SSLError) as e:
        reason = getattr(e, "reason", e)
        raise LoginError(tr("{host} not reachable: {reason}", host=host, reason=reason)) from e
    if len(body) > MAX_BODY:
        raise LoginError(
            tr(
                "{host} answered with more than {size} KiB",
                host=host,
                size=MAX_BODY // 1024,
            )
        )
    try:
        doc = json.loads(body)
    except ValueError:
        doc = {}
    return status, doc if isinstance(doc, dict) else {}


def discovery(settings: LoginSettings) -> dict[str, Any]:
    """The provider's discovery document; it must name the configured issuer."""
    issuer = settings.oidc_issuer.rstrip("/")
    url = f"{issuer}/.well-known/openid-configuration"
    status, doc = _request(settings, url)
    if status != 200:
        raise LoginError(tr("discovery: HTTP {status} from {url}", status=status, url=url))
    if str(doc.get("issuer", "")).rstrip("/") != issuer:
        raise LoginError(
            tr(
                "discovery names the issuer {value}, not {issuer}",
                value=repr(doc.get("issuer")),
                issuer=repr(issuer),
            )
        )
    for key in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        if not doc.get(key):
            raise LoginError(tr("discovery has no {key}", key=key))
    # The endpoints use the issuer's scheme: https, or http for a development issuer only.
    allowed = {"https", urllib.parse.urlsplit(issuer).scheme}
    for key in ("authorization_endpoint", "token_endpoint", "jwks_uri", "userinfo_endpoint"):
        value = doc.get(key)
        if value is None and key == "userinfo_endpoint":
            continue
        if not isinstance(value, str) or urllib.parse.urlsplit(value).scheme not in allowed:
            raise LoginError(
                tr(
                    "discovery's {key} {value} is not an https:// address",
                    key=key,
                    value=repr(value),
                )
            )
    return doc


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def start(
    engine: Engine,
    settings: LoginSettings,
    redirect_uri: str,
    *,
    test_by: int | None = None,
) -> str:
    """The provider's login address for a new pending login. ``test_by`` (an admin's user id)
    marks a test of ``settings``, which the callback then uses instead of the ones in force."""
    # Checked before the provider is asked: a refused start costs no request to it.
    with engine.begin() as conn:
        conn.execute(delete(oidc_login).where(oidc_login.c.created_at < func.now() - PENDING))
        if conn.execute(select(func.count()).select_from(oidc_login)).scalar_one() >= MAX_PENDING:
            raise TooManyLogins(tr("too many logins are under way; try again in a few minutes"))
    doc = discovery(settings)
    state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    with engine.begin() as conn:
        conn.execute(
            insert(oidc_login).values(
                state=state,
                nonce=nonce,
                verifier=verifier,
                redirect_uri=redirect_uri,
                test_by=test_by,
                settings=settings.as_dict() if test_by is not None else None,
            )
        )
    params = {
        "response_type": "code",
        "client_id": settings.oidc_client_id,
        "redirect_uri": redirect_uri,
        "scope": settings.oidc_scopes,
        "state": state,
        "nonce": nonce,
        "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()),
        "code_challenge_method": "S256",
    }
    if settings.oidc_hosted_domain:
        # Google offers only that domain's accounts; the ID token's hd claim is still checked.
        params["hd"] = settings.oidc_hosted_domain
    return f"{doc['authorization_endpoint']}?{urllib.parse.urlencode(params)}"


def pending(engine: Engine, state: str) -> Pending | None:
    """The pending login of this state, if it hasn't expired."""
    with engine.connect() as conn:
        row = conn.execute(
            select(oidc_login).where(
                oidc_login.c.state == state, oidc_login.c.created_at > func.now() - PENDING
            )
        ).first()
    return None if row is None else _pending(row)


def take(engine: Engine, state: str) -> Pending | None:
    """The pending login of this state, used up in the same statement: of two callbacks with the
    same state, one gets it. A test's stays, for its result."""
    with engine.begin() as conn:
        row = conn.execute(
            delete(oidc_login)
            .where(
                oidc_login.c.state == state,
                oidc_login.c.created_at > func.now() - PENDING,
                oidc_login.c.test_by.is_(None),
            )
            .returning(*oidc_login.c)
        ).first()
    return None if row is None else _pending(row)


def _pending(row: Any) -> Pending:
    return Pending(
        state=row.state,
        nonce=row.nonce,
        verifier=row.verifier,
        redirect_uri=row.redirect_uri,
        test_by=row.test_by,
        settings=LoginSettings.of(row.settings) if row.settings is not None else None,
        result=row.result,
    )


def keep_result(engine: Engine, state: str, result: dict[str, Any]) -> None:
    with engine.begin() as conn:
        conn.execute(update(oidc_login).where(oidc_login.c.state == state).values(result=result))


def verified_claims(settings: LoginSettings, doc: dict[str, Any], id_token: str) -> dict[str, Any]:
    """The ID token's claims, once its signature is found to be by one of the provider's keys."""
    status, jwks = _request(settings, doc["jwks_uri"])
    if status != 200:
        raise LoginError(
            tr("the provider's keys: HTTP {status} from {url}", status=status, url=doc["jwks_uri"])
        )
    try:
        return jws.verify(id_token, jwks)
    except jws.InvalidToken as e:
        raise LoginError(tr("the ID token's signature: {reason}", reason=e)) from e


def check_claims(claims: dict[str, Any], issuer: str, client_id: str, nonce: str) -> None:
    """The ID token's issuer, audience, expiry and nonce."""
    if str(claims.get("iss", "")).rstrip("/") != issuer.rstrip("/"):
        raise LoginError(tr("the ID token's issuer is {value}", value=repr(claims.get("iss"))))
    aud = claims.get("aud")
    audiences = aud if isinstance(aud, list) else [aud]
    if client_id not in audiences or (len(audiences) > 1 and claims.get("azp") != client_id):
        raise LoginError(tr("the ID token is not for this client"))
    exp = claims.get("exp")
    if not isinstance(exp, int | float) or exp < time.time() - LEEWAY_S:
        raise LoginError(tr("the ID token has expired"))
    if not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
        # Translators: login: this attempt to log in, not a user name
        raise LoginError(tr("the ID token's nonce doesn't match this login"))
    if not claims.get("sub"):
        # Translators: subject: the token's "sub" claim; keep the term
        raise LoginError(tr("the ID token has no subject"))


def email_verified(claims: dict[str, Any]) -> bool:
    """Whether the e-mail counts as verified: the claim is true, or the provider sends none (Entra
    ID by default). Anything else ("false", 0) is unverified."""
    raw = claims.get("email_verified", True)
    return raw is True or (isinstance(raw, str) and raw.lower() == "true")


def claim_groups(raw: Any) -> list[str]:
    """The groups in a groups claim: a list of names, one name, or an object keyed by name.
    Zitadel sends its project roles as ``{"<role>": {"<org id>": "<org domain>"}}``, at times
    wrapped in a list; the role names are the keys."""
    match raw:
        case None | "":
            return []
        case dict():
            return [str(k) for k in raw]
        case list():
            return [g for item in raw for g in claim_groups(item)]
        case _:
            return [str(raw)]


def _text(claims: dict[str, Any], name: str) -> str | None:
    value = claims.get(name) if name else None
    return value.strip() if isinstance(value, str) and value.strip() else None


def finish(
    settings: LoginSettings, p: Pending, code: str, secret: str | None
) -> tuple[Identity, list[str]]:
    """Exchange the code of the pending login ``p``, with the client secret if there is one:
    the identity and the claims' names."""
    doc = discovery(settings)
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": p.redirect_uri,
        "code_verifier": p.verifier,
    }
    headers: dict[str, str] = {}
    if secret:
        basic = f"{urllib.parse.quote(settings.oidc_client_id)}:{urllib.parse.quote(secret)}"
        headers["Authorization"] = "Basic " + base64.b64encode(basic.encode()).decode()
    else:
        form["client_id"] = settings.oidc_client_id
    status, tokens = _request(settings, doc["token_endpoint"], form=form, headers=headers)
    if status != 200:
        error = tokens.get("error_description") or tokens.get("error") or ""
        raise LoginError(
            tr("token endpoint: HTTP {status} {error}", status=status, error=str(error)[:300])
        )
    id_token = tokens.get("id_token")
    if not isinstance(id_token, str):
        raise LoginError(tr("the token response has no ID token: is openid among the scopes?"))
    claims = verified_claims(settings, doc, id_token)
    check_claims(claims, doc["issuer"], settings.oidc_client_id, p.nonce)
    # The ID token's own hd, before userinfo is merged in: Google sets it for Workspace accounts
    # only, so a personal account with the same e-mail domain doesn't pass.
    if settings.oidc_hosted_domain and (
        str(claims.get("hd", "")).lower() != settings.oidc_hosted_domain.lower()
    ):
        raise LoginError(
            tr(
                "the ID token's hosted domain is {value}, not {expected}",
                value=repr(claims.get("hd")),
                expected=repr(settings.oidc_hosted_domain),
            )
        )
    # The userinfo endpoint may carry claims the ID token leaves out (groups, e-mail); it must
    # name the same subject. The ID token's own claims win. Without its answer the login fails:
    # the roles its groups give would otherwise be taken away.
    access_token = tokens.get("access_token")
    if doc.get("userinfo_endpoint") and isinstance(access_token, str):
        status, info = _request(
            settings, doc["userinfo_endpoint"], headers={"Authorization": f"Bearer {access_token}"}
        )
        if status != 200:
            raise LoginError(
                tr("the userinfo endpoint answered {status}; try again", status=status)
            )
        if info.get("sub") != claims["sub"]:
            raise LoginError(tr("the userinfo endpoint names another subject than the ID token"))
        claims = {**info, **claims}
    login = _text(claims, settings.oidc_login_claim)
    if login is None:
        raise LoginError(
            tr(
                "no {claim} claim; the claims are {claims}",
                claim=repr(settings.oidc_login_claim),
                claims=", ".join(sorted(claims)),
            )
        )
    raw = claims.get(settings.oidc_groups_claim) if settings.oidc_groups_claim else None
    groups = claim_groups(raw)
    identity = Identity(
        key=f"oidc:{doc['issuer'].rstrip('/')} {claims['sub']}",
        login=login,
        display_name=_text(claims, settings.oidc_name_claim) or login,
        email=_text(claims, settings.oidc_email_claim),
        email_verified=email_verified(claims),
        groups=group_names(groups),
    )
    return identity, sorted(claims)
