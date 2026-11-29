"""The Planlayer server for a load test: the app as `planlayer serve` runs it, with an optional
delay on every SQL statement, as a database across a network adds one round trip to each.
Settings come from the PLANLAYER_* environment, as for the server; the workers from
PLANLAYER_WORKERS unless given.

    cd backend && uv run python ../tools/loadtest/serve.py --port 8100 --db-rtt-ms 1
"""

import argparse
import os
import time
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI
from sqlalchemy import event

from planlayer.api.app import create_app
from planlayer.config import Settings

DELAY = "LOADTEST_DB_RTT_MS"


def app() -> FastAPI:
    """The app of one worker, with the delay its environment asks for."""
    created = create_app()
    delay = float(os.environ.get(DELAY, "0")) / 1000
    if delay > 0:
        # The app store's engine only: the source and output aren't part of a planning day.
        @event.listens_for(created.state.engine, "before_cursor_execute")
        def network(*_: Any) -> None:
            time.sleep(delay)

    return created


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8100)
    parser.add_argument("--workers", type=int, help="server processes (default: the setting)")
    parser.add_argument(
        "--db-rtt-ms", type=float, default=0.0, help="delay per SQL statement, in milliseconds"
    )
    args = parser.parse_args()
    os.environ[DELAY] = str(args.db_rtt_ms)  # the workers inherit it

    # Connections kept open as a reverse proxy keeps them (nginx: 75 s): with uvicorn's 5 s, a
    # client reusing a connection the server just closed fails, which browsers retry silently.
    uvicorn.run(
        "serve:app",
        factory=True,
        app_dir=str(Path(__file__).parent),
        host=args.host,
        port=args.port,
        workers=args.workers or Settings().workers,  # type: ignore[call-arg]
        log_level="warning",
        timeout_keep_alive=75,
    )


if __name__ == "__main__":
    main()
