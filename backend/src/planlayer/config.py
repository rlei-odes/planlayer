"""Settings, read from ``PLANLAYER_*`` environment variables (or a ``.env`` file)."""

import re
from functools import cached_property
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


class Settings(BaseSettings):
    """Three connections (T-14): app store, source and output.

    Source and output fall back to the app store URL, for installations that keep everything in
    one database.
    """

    model_config = SettingsConfigDict(env_prefix="PLANLAYER_", env_file=".env", extra="ignore")

    environment: Literal["development", "production"] = "production"

    app_database_url: SecretStr
    source_database_url: SecretStr | None = None
    output_database_url: SecretStr | None = None

    app_schema: str = "planlayer_app"
    output_schema: str = "planlayer_out"
    # Schema of the source views, until each dataset is mapped on the mapping page (E-01).
    source_schema: str = "gold"

    # A demo installation (ADR 0030): the login page lists the users and logs in as any of them
    # without a password. Never on an installation with real data.
    demo: bool = False
    # Lifetime of a login session.
    session_hours: int = Field(default=12, ge=1)
    # The address users open Planlayer at, e.g. https://plan.example.com; the OpenID Connect
    # callback is under it. Unset: the address of each request.
    public_url: str | None = None
    # The reverse proxies whose X-Forwarded-For names the user's address (comma-separated IPs or
    # networks, "*" for any): the login limit counts per address. Unset: 127.0.0.1 only.
    trusted_proxies: str | None = None

    # The key pay and the login's client secret are encrypted with (ADR 0029): 32 bytes, base64
    # (planlayer new-pay-key). Needed once the app store holds any; a lost key loses them.
    pay_key: SecretStr | None = None

    # Backups (ADR 0032): pg_dump as a role with BYPASSRLS that only reads the app store, into
    # this directory, keeping the newest backup_keep files. Unset: no backups.
    backup_database_url: SecretStr | None = None
    backup_dir: Path | None = None
    backup_keep: int = Field(default=14, ge=1)

    # The server's connections to the app store: at most this many at once; a request that finds
    # none free within 30 seconds is refused as busy. A statement that waits longer than the lock
    # timeout for a lock, or runs longer than the statement timeout, is cancelled and its
    # transaction rolled back (seconds, 0: no limit). The CLI and migrations run without limits.
    db_connections: int = Field(default=15, ge=1)
    # Server processes: a long request (a review page over the whole company) holds one, the
    # others go on serving. Each has its own db_connections.
    workers: int = Field(default=2, ge=1)
    db_lock_timeout: int = Field(default=30, ge=0)
    db_statement_timeout: int = Field(default=300, ge=0)

    # Run the scheduled sync and backup in this server (ADR 0039). Off for a server that should
    # leave them to another one; several servers with it on still run each due time once.
    scheduler: bool = True

    # Ask GitHub for the latest release, for the admins' notice of a newer version. Off for a
    # server without outbound access.
    update_check: bool = True

    # Built frontend served by the API; unset in development, where Vite serves it.
    frontend_dist: Path | None = None

    @field_validator("app_schema", "output_schema", "source_schema")
    @classmethod
    def _plain_identifier(cls, value: str) -> str:
        # Schema names end up in DDL and search paths; only unquoted lowercase identifiers.
        if not _IDENTIFIER.fullmatch(value):
            raise ValueError("must be a lowercase SQL identifier (a-z, 0-9, _), max. 63 chars")
        return value

    @field_validator("public_url")
    @classmethod
    def _plain_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        if not value.startswith(("https://", "http://")):
            raise ValueError("must start with https:// or http://")
        return value.rstrip("/")

    @property
    def development(self) -> bool:
        return self.environment == "development"

    @cached_property
    def source_url(self) -> str:
        return (self.source_database_url or self.app_database_url).get_secret_value()

    @property
    def own_schemas(self) -> tuple[str, str]:
        """Planlayer's schemas: no admin query runs on a connection that can read them."""
        return (self.app_schema, self.output_schema)

    @cached_property
    def output_url(self) -> str:
        return (self.output_database_url or self.app_database_url).get_secret_value()

    @cached_property
    def app_url(self) -> str:
        return self.app_database_url.get_secret_value()
