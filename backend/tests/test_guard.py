"""Security headers and the refusal of cross-site writes (api/guard.py)."""

import pytest
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from planlayer.api.guard import Guard


def _ok(_: object) -> PlainTextResponse:
    return PlainTextResponse("ok")


app = Starlette(routes=[Route("/api/x", _ok, methods=["GET", "POST"]), Route("/", _ok)])
client = TestClient(Guard(app, public_url="https://plan.example.com"), base_url="http://internal")


def test_headers() -> None:
    api = client.get("/api/x")
    assert api.headers["x-frame-options"] == "DENY"
    assert api.headers["x-content-type-options"] == "nosniff"
    assert api.headers["cache-control"] == "no-store"
    page = client.get("/")
    assert page.headers["x-frame-options"] == "DENY" and "cache-control" not in page.headers


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, 200),  # not a browser: a script
        ({"sec-fetch-site": "same-origin"}, 200),
        ({"sec-fetch-site": "none"}, 200),
        ({"sec-fetch-site": "same-site"}, 403),  # a sibling subdomain
        ({"sec-fetch-site": "cross-site"}, 403),
        ({"origin": "http://internal"}, 200),  # plain HTTP: no Sec-Fetch-Site, the Origin
        ({"origin": "https://plan.example.com"}, 200),  # behind a proxy that changes the host
        ({"origin": "https://wiki.example.com"}, 403),
        ({"origin": "null"}, 403),
    ],
)
def test_writes_come_from_the_app(headers: dict[str, str], status: int) -> None:
    assert client.post("/api/x", headers=headers).status_code == status
    assert client.get("/api/x", headers=headers).status_code == 200  # reads pass
