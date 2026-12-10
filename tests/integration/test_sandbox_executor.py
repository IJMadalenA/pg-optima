"""Integration tests for PostgresSandboxExecutor against the real sandbox_db."""

import psycopg
import pytest

from pg_optima.config.env import Settings
from pg_optima.core.contracts import FailureCode
from pg_optima.infra.postgres.sandbox import PostgresSandboxExecutor
from pg_optima.infra.protocols import SandboxRuntimeError, SandboxTimeoutError

pytestmark = pytest.mark.integration

ORDER_FILTER_SQL = (
    "SELECT id, total_amount FROM orders WHERE customer_id = 12345 AND status = 'paid'"
)


@pytest.fixture
def settings() -> Settings:
    settings = Settings(_env_file=None)
    try:
        with psycopg.connect(settings.sandbox_ro_dsn, connect_timeout=2):
            pass
    except psycopg.Error as exc:
        pytest.fail(f"sandbox_db no disponible: {exc}")
    return settings


@pytest.fixture
def executor(settings):
    executor = PostgresSandboxExecutor(settings)
    try:
        yield executor
    finally:
        executor.close()


@pytest.fixture
def ro_conn(settings):
    conn = psycopg.connect(settings.sandbox_ro_dsn, connect_timeout=2)
    try:
        yield conn
    finally:
        conn.close()


def test_introspect_tables_only_requested_table(executor) -> None:
    snapshot = executor.introspect_tables(["orders"])

    assert [table.table_name for table in snapshot.tables] == ["orders"]
    orders = snapshot.tables[0]
    assert orders.estimated_rows > 0
    assert orders.total_size_bytes > 0
    assert "id bigint NOT NULL" in orders.columns
    assert "paid_at timestamp with time zone" in orders.columns
    assert len(orders.indexes) == 1
    assert "orders_pkey" in orders.indexes[0]
    assert any(stat.startswith("status ") for stat in orders.key_stats)


def test_seed_marker_not_readable_by_sandbox_ro(ro_conn) -> None:
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        ro_conn.execute("SELECT * FROM seed_complete")


def test_measure_explain_returns_metrics(executor) -> None:
    metrics = executor.measure_explain(ORDER_FILTER_SQL)

    assert metrics.execution_time_ms >= 0
    assert metrics.total_buffer_blocks > 0
    assert metrics.actual_rows > 0


def test_proposed_index_improves_buffers_and_rolls_back(executor, ro_conn) -> None:
    baseline = executor.measure_explain(ORDER_FILTER_SQL)
    candidate = executor.measure_explain(
        ORDER_FILTER_SQL,
        ["CREATE INDEX idx_p2_orders_customer_status ON orders (customer_id, status)"],
    )

    assert candidate.total_buffer_blocks < baseline.total_buffer_blocks

    row = ro_conn.execute("SELECT to_regclass('public.idx_p2_orders_customer_status')").fetchone()
    assert row is not None
    assert row[0] is None

    row = ro_conn.execute(
        "SELECT count(*) FROM pg_indexes"
        " WHERE schemaname = 'public' AND indexname = 'idx_p2_orders_customer_status'"
    ).fetchone()
    assert row is not None
    assert row[0] == 0


def test_timeout_controlled_and_pool_survives(executor) -> None:
    with pytest.raises(SandboxTimeoutError) as excinfo:
        executor.measure_explain(
            "SELECT sum(i) FROM generate_series(1, 1000000000) AS s(i)"
        )

    assert excinfo.value.failure_code == FailureCode.TIMEOUT

    metrics = executor.measure_explain("SELECT count(*) FROM orders")
    assert metrics.actual_rows == 1


def test_rollback_when_query_after_index_fails(executor, ro_conn) -> None:
    with pytest.raises(SandboxRuntimeError):
        executor.measure_explain(
            "SELECT missing_col FROM orders",
            ["CREATE INDEX idx_p2_fail ON orders (status)"],
        )

    row = ro_conn.execute("SELECT to_regclass('public.idx_p2_fail')").fetchone()
    assert row is not None
    assert row[0] is None

    row = ro_conn.execute(
        "SELECT count(*) FROM pg_indexes WHERE schemaname = 'public' AND indexname = 'idx_p2_fail'"
    ).fetchone()
    assert row is not None
    assert row[0] == 0


def test_rollback_when_index_creation_fails(executor, ro_conn) -> None:
    with pytest.raises(SandboxRuntimeError):
        executor.measure_explain(
            "SELECT id FROM orders WHERE customer_id = 12345",
            [
                "CREATE INDEX idx_p2_ok ON orders (customer_id)",
                "CREATE INDEX idx_p2_bad ON orders (does_not_exist)",
            ],
        )

    for index_name in ("idx_p2_ok", "idx_p2_bad"):
        row = ro_conn.execute("SELECT to_regclass(%s)", (f"public.{index_name}",)).fetchone()
        assert row is not None
        assert row[0] is None

        row = ro_conn.execute(
            "SELECT count(*) FROM pg_indexes WHERE schemaname = 'public' AND indexname = %s",
            (index_name,),
        ).fetchone()
        assert row is not None
        assert row[0] == 0


def test_multi_statement_sql_rejected_in_measure_explain(executor, ro_conn) -> None:
    with pytest.raises(SandboxRuntimeError):
        executor.measure_explain("SELECT 1; COMMIT")

    metrics = executor.measure_explain("SELECT 1")
    assert metrics.actual_rows == 1

    with pytest.raises(SandboxRuntimeError):
        executor.measure_explain("SELECT 1; DROP TABLE orders")

    row = ro_conn.execute("SELECT count(*) FROM orders").fetchone()
    assert row is not None
    assert row[0] == 200000
