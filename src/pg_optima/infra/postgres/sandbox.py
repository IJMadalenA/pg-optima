"""PostgreSQL-backed sandbox executor for plan measurement and equivalence checks."""

from collections.abc import Generator, Sequence
from contextlib import contextmanager
from typing import Any, LiteralString, cast

import psycopg
import sqlglot
from psycopg import sql
from psycopg_pool import ConnectionPool
from sqlglot import exp

from pg_optima.config.env import Settings
from pg_optima.core.contracts import (
    ColumnSchema,
    EquivalenceResult,
    ForeignKeySchema,
    PlanMetrics,
    SchemaSnapshot,
    TableSchemaInfo,
)
from pg_optima.core.evaluator_rules import median_metrics
from pg_optima.core.plan_analyzer import analyze_plan
from pg_optima.core.sql_guard import validate_input_sql
from pg_optima.infra.postgres.queries import (
    COLUMNS_SQL,
    FOREIGN_KEYS_SQL,
    INDEXES_SQL,
    RELATIONS_SQL,
    STATS_SQL,
    TABLES_SQL,
)
from pg_optima.infra.protocols import (
    SandboxError,
    SandboxRuntimeError,
    SandboxSchemaMismatchError,
    SandboxTimeoutError,
)

_EXPLAIN_PREFIX = "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) "

_MULTISET_SQL = """
WITH orig AS ({original}),
     cand AS ({candidate})
SELECT 'missing_in_candidate' AS diff_type, count(*) AS cnt
FROM (SELECT * FROM orig EXCEPT ALL SELECT * FROM cand) AS m
UNION ALL
SELECT 'extra_in_candidate', count(*)
FROM (SELECT * FROM cand EXCEPT ALL SELECT * FROM orig) AS e
"""

_POSITIONAL_SQL = """
WITH orig AS ({original}),
     cand AS ({candidate}),
     orig_numbered AS (
         SELECT ROW_NUMBER() OVER () AS __pg_optima_rn, * FROM orig
     ),
     cand_numbered AS (
         SELECT ROW_NUMBER() OVER () AS __pg_optima_rn, * FROM cand
     )
SELECT 'missing_in_candidate', count(*)
FROM (SELECT * FROM orig_numbered EXCEPT ALL SELECT * FROM cand_numbered) AS m
UNION ALL
SELECT 'extra_in_candidate', count(*)
FROM (SELECT * FROM cand_numbered EXCEPT ALL SELECT * FROM orig_numbered) AS e
"""

_COUNT_SQL = """
WITH orig AS ({original}),
     cand AS ({candidate})
SELECT
    (SELECT count(*) FROM (SELECT 1 FROM orig LIMIT %s) AS o) AS original_count,
    (SELECT count(*) FROM (SELECT 1 FROM cand LIMIT %s) AS c) AS candidate_count
"""

_PREFLIGHT_SQL = "SELECT * FROM ({sql}) AS q LIMIT 0"


def translate_psycopg_error(exc: BaseException) -> SandboxError:
    if isinstance(exc, (psycopg.errors.QueryCanceled, psycopg.errors.LockNotAvailable)):
        error_type = SandboxTimeoutError
    elif isinstance(exc, psycopg.errors.DatatypeMismatch):
        error_type = SandboxSchemaMismatchError
    else:
        error_type = SandboxRuntimeError

    parts = [type(exc).__name__]
    sqlstate = getattr(exc, "sqlstate", None)
    if sqlstate:
        parts.append(f"SQLSTATE {sqlstate}")
    message_primary = getattr(getattr(exc, "diag", None), "message_primary", None)
    if message_primary:
        parts.append(str(message_primary))
    return error_type(": ".join(parts))


def _normalize_sql(value: str) -> str:
    return value.strip().removesuffix(";").strip()


def parse_single_statement(sql_text: str, *, context: str) -> exp.Expression:
    try:
        parsed = sqlglot.parse(sql_text, read="postgres")
    except sqlglot.errors.SqlglotError:
        raise SandboxRuntimeError(f"{context}: invalid SQL") from None
    statements = [
        statement
        for statement in parsed
        if statement is not None and not isinstance(statement, exp.Semicolon)
    ]
    if len(statements) != 1:
        raise SandboxRuntimeError(f"{context}: exactly one statement is required")
    statement = statements[0]
    if isinstance(statement, (exp.Transaction, exp.Commit, exp.Rollback, exp.Set)):
        raise SandboxRuntimeError(f"{context}: transaction control is not allowed")
    return cast(exp.Expression, statement)


def _validated_sql(value: str) -> LiteralString:
    # Static assertion only: every value comes from SQL already accepted by sql_guard.
    return cast(LiteralString, value)


class PostgresSandboxExecutor:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._closed = False
        self._ro_pool: ConnectionPool = ConnectionPool(
            settings.sandbox_ro_dsn, min_size=1, max_size=4, timeout=10, open=True
        )
        self._ddl_pool: ConnectionPool = ConnectionPool(
            settings.sandbox_ddl_dsn, min_size=1, max_size=4, timeout=10, open=True
        )

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._ro_pool.close()
        self._ddl_pool.close()

    def ping(self, timeout_s: float = 1.0) -> bool:
        try:
            with self._ro_pool.connection(timeout=timeout_s) as connection:
                ro_row = connection.execute("SELECT 1").fetchone()
            with self._ddl_pool.connection(timeout=timeout_s) as connection:
                ddl_row = connection.execute("SELECT 1").fetchone()
        except Exception:
            return False
        return ro_row is not None and ddl_row is not None

    def __enter__(self) -> "PostgresSandboxExecutor":
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    @contextmanager
    def _borrow(self, pool: ConnectionPool) -> Generator[psycopg.Connection[Any]]:
        connection = pool.getconn()
        try:
            yield connection
        finally:
            connection.rollback()
            pool.putconn(connection)

    def _configure(self, connection: psycopg.Connection[Any], timeout_ms: int, *, ro: bool) -> None:
        if ro:
            connection.execute("SET TRANSACTION READ ONLY")
        connection.execute("SELECT set_config('statement_timeout', %s, true)", (str(timeout_ms),))
        connection.execute("SELECT set_config('lock_timeout', %s, true)", (str(timeout_ms),))
        connection.execute("SELECT set_config('search_path', 'pg_catalog, public', true)")

    def list_tables(self) -> list[str]:
        try:
            with self._borrow(self._ro_pool) as connection:
                rows = connection.execute(TABLES_SQL).fetchall()
        except psycopg.Error as exc:
            raise translate_psycopg_error(exc) from None
        return [str(row[0]) for row in rows]

    def introspect_tables(self, table_names: list[str]) -> SchemaSnapshot:
        if not table_names:
            return SchemaSnapshot(tables=[])
        names = list(table_names)
        try:
            with self._borrow(self._ro_pool) as connection:
                relations = connection.execute(RELATIONS_SQL, (names,)).fetchall()
                columns = connection.execute(COLUMNS_SQL, (names,)).fetchall()
                indexes = connection.execute(INDEXES_SQL, (names,)).fetchall()
                stats = connection.execute(STATS_SQL, (names,)).fetchall()
                foreign_keys = connection.execute(FOREIGN_KEYS_SQL, (names,)).fetchall()
        except psycopg.Error as exc:
            raise translate_psycopg_error(exc) from None

        column_map: dict[str, list[str]] = {}
        detail_map: dict[str, list[ColumnSchema]] = {}
        for relname, attname, format_type, attnotnull, default_expr, _attnum in columns:
            definition = f"{attname} {format_type}"
            if attnotnull:
                definition += " NOT NULL"
            table_name = str(relname)
            column_map.setdefault(table_name, []).append(definition)
            detail_map.setdefault(table_name, []).append(
                ColumnSchema(
                    name=str(attname),
                    data_type=str(format_type),
                    nullable=not attnotnull,
                    default=None if default_expr is None else str(default_expr),
                )
            )

        index_map: dict[str, list[str]] = {}
        for relname, _indexname, indexdef in indexes:
            index_map.setdefault(str(relname), []).append(str(indexdef))

        stats_map: dict[str, list[str]] = {}
        for relname, attname, n_distinct, null_frac in stats:
            stats_map.setdefault(str(relname), []).append(
                f"{attname} n_distinct={n_distinct} null_frac={null_frac}"
            )

        fk_groups: dict[tuple[str, str, str], dict[str, list[str]]] = {}
        for (
            relname,
            conname,
            column_name,
            referenced_table,
            referenced_column,
            _ordinality,
        ) in foreign_keys:
            group = fk_groups.setdefault(
                (str(relname), str(conname), str(referenced_table)),
                {"columns": [], "referenced_columns": []},
            )
            group["columns"].append(str(column_name))
            group["referenced_columns"].append(str(referenced_column))

        foreign_key_map: dict[str, list[ForeignKeySchema]] = {}
        for (relname, conname, referenced_table), group in fk_groups.items():
            foreign_key_map.setdefault(relname, []).append(
                ForeignKeySchema(
                    name=conname,
                    columns=group["columns"],
                    referenced_table=referenced_table,
                    referenced_columns=group["referenced_columns"],
                )
            )

        tables = [
            TableSchemaInfo(
                table_name=str(relname),
                estimated_rows=max(0, round(float(reltuples))),
                total_size_bytes=int(total_size),
                columns=column_map.get(str(relname), []),
                indexes=index_map.get(str(relname), []),
                key_stats=stats_map.get(str(relname), []),
                column_details=detail_map.get(str(relname), []),
                foreign_keys=foreign_key_map.get(str(relname), []),
            )
            for relname, reltuples, total_size in relations
        ]
        return SchemaSnapshot(tables=tables)

    def measure_explain(self, sql: str, proposed_indexes: Sequence[str] = ()) -> PlanMetrics:
        normalized = _normalize_sql(sql)
        parse_single_statement(normalized, context="measure_explain")
        if proposed_indexes:
            try:
                with self._borrow(self._ddl_pool) as connection:
                    self._configure(connection, self._settings.sandbox_index_timeout_ms, ro=False)
                    self._apply_indexes(connection, proposed_indexes)
                    return self._measure(
                        connection, normalized, self._settings.sandbox_statement_timeout_ms
                    )
            except psycopg.Error as exc:
                raise translate_psycopg_error(exc) from None

        try:
            with self._borrow(self._ro_pool) as connection:
                self._configure(connection, self._settings.sandbox_statement_timeout_ms, ro=True)
                return self._measure(
                    connection, normalized, self._settings.sandbox_statement_timeout_ms
                )
        except psycopg.Error as exc:
            raise translate_psycopg_error(exc) from None

    def check_equivalence(
        self,
        original_sql: str,
        candidate_sql: str,
        proposed_indexes: Sequence[str],
        preserve_order: bool,
    ) -> EquivalenceResult:
        original = _normalize_sql(original_sql)
        candidate = _normalize_sql(candidate_sql)
        parse_single_statement(original, context="original_sql")
        parse_single_statement(candidate, context="candidate_sql")
        if proposed_indexes:
            try:
                with self._borrow(self._ddl_pool) as connection:
                    self._configure(connection, self._settings.sandbox_index_timeout_ms, ro=False)
                    self._apply_indexes(connection, proposed_indexes)
                    return self._compare(connection, original, candidate, preserve_order)
            except psycopg.Error as exc:
                raise translate_psycopg_error(exc) from None

        try:
            with self._borrow(self._ro_pool) as connection:
                self._configure(connection, self._settings.sandbox_statement_timeout_ms, ro=True)
                return self._compare(connection, original, candidate, preserve_order)
        except psycopg.Error as exc:
            raise translate_psycopg_error(exc) from None

    def _apply_indexes(
        self, connection: psycopg.Connection[Any], proposed_indexes: Sequence[str]
    ) -> None:
        seen_tables: set[str] = set()
        for index_sql in proposed_indexes:
            expression = parse_single_statement(index_sql, context="proposed_index")
            if not isinstance(expression, exp.Create) or expression.args.get("kind") != "INDEX":
                raise SandboxRuntimeError("proposed_index: only CREATE INDEX is allowed")
            connection.execute(_validated_sql(index_sql))
            table = expression.find(exp.Table)
            if table is None or not table.name or table.name in seen_tables:
                continue
            seen_tables.add(table.name)
            connection.execute(sql.SQL("ANALYZE {}").format(sql.Identifier(table.name)))
        connection.execute("SET LOCAL ROLE sandbox_ro")

    def _reset_session(self, connection: psycopg.Connection[Any], timeout_ms: int) -> None:
        connection.execute("SELECT pg_advisory_unlock_all()")
        connection.execute("RESET ALL")
        connection.execute("SET LOCAL ROLE sandbox_ro")
        connection.execute("SELECT set_config('statement_timeout', %s, true)", (str(timeout_ms),))
        connection.execute("SELECT set_config('lock_timeout', %s, true)", (str(timeout_ms),))
        connection.execute("SELECT set_config('search_path', 'pg_catalog, public', true)")

    def _measure(
        self,
        connection: psycopg.Connection[Any],
        sql_text: str,
        timeout_ms: int | None = None,
    ) -> PlanMetrics:
        timeout = self._settings.sandbox_statement_timeout_ms if timeout_ms is None else timeout_ms
        runs: list[PlanMetrics] = []
        for attempt in range(4):
            self._reset_session(connection, timeout)
            row = connection.execute(  # nosec B608 - SQL validated by sql_guard upstream
                _validated_sql(f"{_EXPLAIN_PREFIX}{sql_text}")
            ).fetchone()
            if row is None:
                raise SandboxRuntimeError("EXPLAIN returned no rows")
            metrics = analyze_plan(row[0])
            if attempt > 0:
                runs.append(metrics)
        self._reset_session(connection, timeout)
        return median_metrics(runs)

    def _compare(
        self,
        connection: psycopg.Connection[Any],
        original: str,
        candidate: str,
        preserve_order: bool,
    ) -> EquivalenceResult:
        self._require_matching_schema(connection, original, candidate)

        max_rows = self._settings.max_equivalence_rows
        limit = max_rows + 1
        row = connection.execute(
            _validated_sql(_COUNT_SQL.format(original=original, candidate=candidate)),
            (limit, limit),
        ).fetchone()
        if row is None:
            raise SandboxRuntimeError("row guard returned no rows")
        original_count = int(row[0])
        candidate_count = int(row[1])
        if original_count > max_rows or candidate_count > max_rows:
            return EquivalenceResult(is_equivalent=False, warning="MAX_EQUIVALENCE_ROWS_EXCEEDED")

        guard = validate_input_sql(original)
        missing, extra = self._diff(connection, _MULTISET_SQL, original, candidate)
        order_verified = False
        if missing == 0 and extra == 0 and preserve_order and guard.has_top_level_order_by:
            positional_missing, positional_extra = self._diff(
                connection, _POSITIONAL_SQL, original, candidate
            )
            order_verified = True
            if positional_missing or positional_extra:
                return EquivalenceResult(
                    is_equivalent=False,
                    missing_in_candidate=missing,
                    extra_in_candidate=extra,
                    order_verified=True,
                    error_detail="ROW_ORDER_MISMATCH",
                )

        return EquivalenceResult(
            is_equivalent=missing == 0 and extra == 0,
            missing_in_candidate=missing,
            extra_in_candidate=extra,
            order_verified=order_verified,
            warning="NON_DETERMINISTIC_ORDER" if guard.has_limit_without_order else None,
        )

    def _require_matching_schema(
        self,
        connection: psycopg.Connection[Any],
        original: str,
        candidate: str,
    ) -> None:
        original_types = self._column_types(connection, original)
        candidate_types = self._column_types(connection, candidate)
        if original_types != candidate_types:
            raise SandboxSchemaMismatchError(
                "schema mismatch:"
                f" original columns={len(original_types)},"
                f" candidate columns={len(candidate_types)}"
            )

    def _column_types(
        self, connection: psycopg.Connection[Any], sql_text: str
    ) -> tuple[int | None, ...]:
        cursor = connection.execute(_validated_sql(_PREFLIGHT_SQL.format(sql=sql_text)))
        return tuple(column.type_code for column in cursor.description or ())

    def _diff(
        self,
        connection: psycopg.Connection[Any],
        template: str,
        original: str,
        candidate: str,
    ) -> tuple[int, int]:
        rows = connection.execute(
            _validated_sql(template.format(original=original, candidate=candidate))
        ).fetchall()
        counts = {str(diff_type): int(count) for diff_type, count in rows}
        return counts.get("missing_in_candidate", 0), counts.get("extra_in_candidate", 0)
