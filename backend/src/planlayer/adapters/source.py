"""Source adapters (ADR 0004): read a relation or query as Arrow batches, cast to a contract.

The contract schema comes from the dataset definition, never from the source's own types: a
safe cast turns values that don't fit (extra decimals, wrong types) into errors.
"""

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import pyarrow as pa
from sqlalchemy import (
    ColumnClause,
    Connection,
    Engine,
    FromClause,
    column,
    create_engine,
    func,
    select,
    table,
    text,
)

from planlayer.config import Settings
from planlayer.store.db import CONNECT_TIMEOUT
from planlayer.texts import tr


@dataclass(frozen=True)
class Relation:
    name: str
    schema: str | None = None


@dataclass(frozen=True)
class Query:
    """A query. ``within`` keeps only rows whose contract field lies in a range: (field, from,
    before), from included, before not, so timestamps late on a range's last day count. It is
    added as a filter around the query, on the column the field is mapped to, so the source
    applies it before sending rows."""

    sql: str
    within: tuple[str, Any, Any] | None = None
    limit: int | None = None  # at most this many rows, after the filter


Source = Relation | Query


@dataclass(frozen=True)
class SourceSchema:
    name: str
    relations: int  # tables, views and the like the connection may select from


@dataclass(frozen=True)
class SourceInfo:
    """Where the source connection lands, for the admin to see it works."""

    database: str
    user: str
    server: str  # the server's version
    schemas: list[SourceSchema]  # schemas the connection may use
    reaches_own: bool = False  # it may read Planlayer's own schemas: no query runs on it


@dataclass(frozen=True)
class SourceRelation:
    """A table or view the connection may select from."""

    schema: str
    name: str
    view: bool


class SourceAdapter(Protocol):
    def describe(self) -> SourceInfo:
        """Connects; raises the driver's error when it can't."""
        ...

    def relations(self, name: str | None = None) -> list[SourceRelation]:
        """The tables and views the connection may select from, by schema and name; only those
        called ``name`` when given."""
        ...

    def read(
        self, source: Source, contract: pa.Schema, columns: Mapping[str, str] | None = None
    ) -> Iterator[pa.RecordBatch]:
        """The contract's fields from ``source``, cast to the contract's types. ``columns``
        names the source column of each field; unnamed fields read a column of their name."""
        ...

    def preview(self, source: Source, limit: int) -> tuple[list[str], list[list[str | None]]]:
        """The source's column names and its first rows as text, without a contract."""
        ...


def _cast(values: pa.Array, to: pa.DataType) -> pa.Array:
    """A column cast to its contract type, refusing values that don't fit. Integers headed for
    a decimal go through a decimal wide enough for any 64-bit integer first, e.g. a headcount
    column of type integer into decimal(18, 2)."""
    if pa.types.is_decimal(to) and pa.types.is_integer(values.type):
        values = values.cast(pa.decimal128(38, 0))
    return values.cast(to, safe=True)


class SourceRefused(Exception):
    """An admin's query not run: the source connection could read Planlayer's own data."""


class PostgresSource:
    """Reads through SQLAlchemy Core with a server-side cursor, in batches.

    Admin-entered queries run only on a connection that can't use Planlayer's own schemas
    (``own_schemas``): read-only and a timeout don't stop a query from reading the app store, or
    from setting the app's session variables and reading past row-level security. A source in the
    app store's database therefore connects as a role of its own (install.sql's source role)."""

    def __init__(
        self,
        url: str,
        batch_rows: int = 50_000,
        timeout_s: int = 600,
        own_schemas: Sequence[str] = (),
    ) -> None:
        self.engine: Engine = create_engine(
            url, pool_pre_ping=True, connect_args={"connect_timeout": CONNECT_TIMEOUT}
        )
        self.batch_rows = batch_rows
        self.timeout_s = timeout_s
        self.own_schemas = list(own_schemas)

    def reaches_own_schemas(self, conn: Connection) -> list[str]:
        """Planlayer's schemas in the source's database that the connection's role may use."""
        if not self.own_schemas:
            return []
        return list(
            conn.execute(
                text(
                    "SELECT nspname FROM pg_namespace WHERE nspname = ANY(:own)"
                    " AND has_schema_privilege(oid, 'USAGE') ORDER BY nspname"
                ),
                {"own": self.own_schemas},
            ).scalars()
        )

    def _read_only(self, conn: Connection, timeout_s: int) -> None:
        """Admin-entered queries run read-only, time out (ADR 0012), and only where they can't
        reach Planlayer's own data."""
        conn.execute(text("SET TRANSACTION READ ONLY"))
        if reached := self.reaches_own_schemas(conn):
            raise SourceRefused(
                tr(
                    "the source connection's role can read Planlayer's own schema {reached}, so no "
                    "query runs on it: connect PLANLAYER_SOURCE_DATABASE_URL as a role that reads "
                    "only the source (the source role of install.sql)",
                    reached=reached[0],
                )
            )
        conn.execute(select(func.set_config("statement_timeout", f"{timeout_s}s", True)))

    @staticmethod
    def _origin(source: Source) -> FromClause:
        if isinstance(source, Relation):
            return table(source.name, schema=source.schema)
        # A semicolon at the end would close the statement inside the subquery.
        return text(source.sql.strip().rstrip(";")).columns().subquery("src")

    def describe(self) -> SourceInfo:
        with self.engine.connect() as conn:
            row = conn.execute(
                text("SELECT current_database(), current_user, current_setting('server_version')")
            ).one()
            # Tables, views, materialized views, foreign and partitioned tables, without the
            # partitions of the latter.
            schemas = conn.execute(
                text(
                    "SELECT n.nspname, count(c.oid) FILTER ("
                    "  WHERE c.relkind IN ('r', 'v', 'm', 'f', 'p') AND NOT c.relispartition"
                    "  AND has_table_privilege(c.oid, 'SELECT'))"
                    " FROM pg_namespace n LEFT JOIN pg_class c ON c.relnamespace = n.oid"
                    " WHERE has_schema_privilege(n.oid, 'USAGE')"
                    " AND n.nspname NOT LIKE 'pg\\_%' AND n.nspname <> 'information_schema'"
                    " GROUP BY n.nspname ORDER BY n.nspname"
                )
            ).all()
            version = str(row[2]).split()[0]  # 18.6, not its build
            return SourceInfo(
                row[0],
                row[1],
                f"PostgreSQL {version}",
                [SourceSchema(name, int(count)) for name, count in schemas],
                bool(self.reaches_own_schemas(conn)),
            )

    def relations(self, name: str | None = None) -> list[SourceRelation]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT n.nspname, c.relname, c.relkind IN ('v', 'm')"
                    " FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
                    " WHERE c.relkind IN ('r', 'v', 'm', 'f', 'p') AND NOT c.relispartition"
                    " AND has_schema_privilege(n.oid, 'USAGE')"
                    " AND has_table_privilege(c.oid, 'SELECT')"
                    " AND n.nspname NOT LIKE 'pg\\_%' AND n.nspname <> 'information_schema'"
                    " AND (CAST(:name AS text) IS NULL OR c.relname = :name)"
                    " ORDER BY n.nspname, c.relname"
                ),
                {"name": name},
            ).all()
        return [SourceRelation(s, n, bool(v)) for s, n, v in rows]

    def read(
        self, source: Source, contract: pa.Schema, columns: Mapping[str, str] | None = None
    ) -> Iterator[pa.RecordBatch]:
        names: Sequence[str] = contract.names
        mapped = columns or {}
        # Columns built at runtime: SQLAlchemy's generics can't type the row shape.
        stmt = select(  # type: ignore[var-annotated]
            *[column(mapped.get(n, n)).label(n) for n in names]
        ).select_from(self._origin(source))
        if isinstance(source, Query) and source.within is not None:
            name, start, before = source.within
            col: ColumnClause[Any] = column(mapped.get(name, name))
            stmt = stmt.where(col >= start, col < before)
        if isinstance(source, Query) and source.limit is not None:
            stmt = stmt.limit(source.limit)
        with self.engine.begin() as conn:
            self._read_only(conn, self.timeout_s)
            result = conn.execution_options(stream_results=True, yield_per=self.batch_rows).execute(
                stmt
            )
            for chunk in result.partitions():
                by_column = list(zip(*chunk, strict=True))
                arrays = [
                    _cast(pa.array(values, from_pandas=False), field.type)
                    if values
                    else pa.array([], field.type)
                    for values, field in zip(by_column, contract, strict=True)
                ]
                yield pa.RecordBatch.from_arrays(arrays, schema=contract)

    def dispose(self) -> None:
        self.engine.dispose()

    def preview(self, source: Source, limit: int) -> tuple[list[str], list[list[str | None]]]:
        stmt = select(text("*")).select_from(self._origin(source)).limit(limit)
        with self.engine.begin() as conn:
            self._read_only(conn, 30)
            result = conn.execution_options(stream_results=True).execute(stmt)
            names = list(result.keys())
            # At most ``limit`` rows taken, whatever the query's text does to the LIMIT.
            rows = [[None if v is None else str(v) for v in row] for row in result.fetchmany(limit)]
        return names, rows


def create_source(settings: Settings) -> PostgresSource:
    """The source of an installation, refusing admin queries where they'd reach Planlayer's own
    schemas."""
    return PostgresSource(settings.source_url, own_schemas=settings.own_schemas)
