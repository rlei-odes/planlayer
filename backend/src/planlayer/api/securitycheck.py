"""Row-level security checked before anything is served from the app store (store/security.py).
At start the check refuses to start the app; an app store not reachable then is checked before
the first request that reaches it, and a problem found then refuses every such request."""

import logging
import threading

from fastapi.responses import JSONResponse
from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp, Receive, Scope, Send

from planlayer.config import Settings
from planlayer.store.migrate import current_revision, head_revision
from planlayer.store.security import problems as security_problems

log = logging.getLogger(__name__)

# Answered without the app store's data: health reports reachability itself.
UNCHECKED_PATHS = ("/api/health",)


class SecurityLatch:
    """Whether row-level security was found in force; checked until it could be."""

    def __init__(self, engine: Engine, settings: Settings) -> None:
        self.engine, self.schema = engine, settings.app_schema
        self.checked = False
        self.refused: str | None = None
        self._lock = threading.Lock()

    def check(self) -> None:
        """Check now, unless done already. A problem raises RuntimeError (and is kept); an app
        store not reachable or not migrated yet leaves it to the next call."""
        with self._lock:
            if not self.checked:
                try:
                    with self.engine.connect() as conn:
                        # Before the migrations there are no tables to check yet: checked once
                        # they have run, not now for good.
                        if current_revision(conn, self.schema) != head_revision():
                            log.info("row-level security not checked yet: not migrated")
                            return
                        found = security_problems(conn, self.schema)
                except OperationalError as e:
                    log.warning(
                        "row-level security not checked, the app store isn't reachable: %s", e.orig
                    )
                    return
                self.checked = True
                if found:
                    self.refused = "row-level security doesn't apply to Planlayer: " + "; ".join(
                        found
                    )
                    log.error("%s", self.refused)
            if self.refused:
                raise RuntimeError(self.refused)


class SecurityCheck:
    """Middleware: the latch checked before an API request, until it has been."""

    def __init__(self, app: ASGIApp, latch: SecurityLatch) -> None:
        self.app, self.latch = app, latch

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if (
            scope["type"] == "http"
            and path.startswith("/api/")
            and path not in UNCHECKED_PATHS
            and (not self.latch.checked or self.latch.refused)
        ):
            try:
                await run_in_threadpool(self.latch.check)
            except RuntimeError as e:
                await JSONResponse({"detail": str(e)}, status_code=503)(scope, receive, send)
                return
        await self.app(scope, receive, send)
