"""Browser-facing protections every response and request gets.

Headers: the app isn't framed (clickjacking), browsers don't guess content types, and no API
answer (pay, plan values) is kept in a cache.

Cross-site writes: the session cookie is ``SameSite=Lax``, which a sibling subdomain of the same
site still gets. A write to the API (anything but GET, HEAD, OPTIONS) is therefore taken only
from the app's own origin: by ``Sec-Fetch-Site``, which browsers send over HTTPS, else by
``Origin``: against ``PLANLAYER_PUBLIC_URL``, scheme included, else against the request's host.
A request with neither (a script, the command line) isn't a browser's cross-site request and
passes.
"""

from urllib.parse import urlsplit

from starlette.types import ASGIApp, Message, Receive, Scope, Send

HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"same-origin"),
]
API_HEADERS = [(b"cache-control", b"no-store")]
READS = {"GET", "HEAD", "OPTIONS"}


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}".lower()


class Guard:
    def __init__(self, app: ASGIApp, public_url: str | None = None) -> None:
        self.app = app
        self.public = _origin(public_url) if public_url else None

    def _cross_site(self, scope: Scope) -> bool:
        headers: dict[str, str] = {
            k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]
        }
        site = headers.get("sec-fetch-site")
        if site is not None:
            return site not in ("same-origin", "none")
        origin = headers.get("origin")
        if origin is None:
            return False
        origin = origin.lower()
        if self.public:
            # The app's own origin is known, scheme included: http:// isn't the https:// app.
            return origin != self.public
        return urlsplit(origin).netloc != headers.get("host", "").lower()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        api = scope["path"].startswith("/api/")
        if api and scope["method"] not in READS and self._cross_site(scope):
            await send(
                {
                    "type": "http.response.start",
                    "status": 403,
                    "headers": [(b"content-type", b"application/json"), *HEADERS],
                }
            )
            body = b'{"detail":"refused: the request comes from another site"}'
            await send({"type": "http.response.body", "body": body})
            return
        extra = HEADERS + (API_HEADERS if api else [])

        async def with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                present = {k.lower() for k, _ in message.get("headers", [])}
                message["headers"] = [
                    *message.get("headers", []),
                    *((k, v) for k, v in extra if k not in present),
                ]
            await send(message)

        await self.app(scope, receive, with_headers)
