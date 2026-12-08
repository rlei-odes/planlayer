"""Engine for the app store."""

from sqlalchemy import Engine, create_engine

from planlayer import crypto
from planlayer.config import Settings
from planlayer.store.schema import APP_SCHEMA

# Connections the server keeps open while idle; the rest of ``db_connections`` opens on demand.
_KEPT_OPEN = 5
# How long a request waits for a free connection before it is refused as busy.
POOL_WAIT_SECONDS = 30


# Seconds to wait for a database connection before giving up: an unreachable server (a
# warehouse being restarted, a firewall that drops packets) fails a request or job instead of
# holding it.
CONNECT_TIMEOUT = 10


def create_app_engine(settings: Settings, *, server: bool = False) -> Engine:
    """Engine for ``planlayer_app``, with the symbolic schema mapped to the configured one. Sets
    the key the sealed columns use (ADR 0029). The server's engine has a bounded pool and lock
    and statement timeouts, so an overloaded database refuses requests instead of holding them
    without end."""
    crypto.configure(settings.pay_key)
    if not server:
        engine = create_engine(settings.app_url, pool_pre_ping=True)
    else:
        kept = min(_KEPT_OPEN, settings.db_connections)
        engine = create_engine(
            settings.app_url,
            pool_pre_ping=True,
            pool_size=kept,
            max_overflow=settings.db_connections - kept,
            pool_timeout=POOL_WAIT_SECONDS,
            connect_args={
                "connect_timeout": CONNECT_TIMEOUT,
                "options": f"-c lock_timeout={settings.db_lock_timeout * 1000}"
                f" -c statement_timeout={settings.db_statement_timeout * 1000}",
            },
        )
    return engine.execution_options(schema_translate_map={APP_SCHEMA: settings.app_schema})
