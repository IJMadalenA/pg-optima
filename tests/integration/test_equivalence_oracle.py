"""Integration tests for the sandbox equivalence oracle against the real sandbox_db."""

import psycopg
import pytest

from pg_optima.config.env import Settings
from pg_optima.core.contracts import FailureCode
from pg_optima.infra.postgres.sandbox import PostgresSandboxExecutor
from pg_optima.infra.protocols import SandboxSchemaMismatchError

pytestmark = pytest.mark.integration

FILTERED_ORDERS_SQL = (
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


def test_equivalent_query_with_index_passes_and_improves(executor, ro_conn) -> None:
    candidate_sql = (
        "SELECT id, total_amount FROM orders WHERE status = 'paid' AND customer_id = 12345"
    )
    proposed_indexes = [
        "CREATE INDEX idx_p2_eq_orders_customer_status ON orders (customer_id, status)"
    ]

    result = executor.check_equivalence(
        FILTERED_ORDERS_SQL, candidate_sql, proposed_indexes, preserve_order=False
    )
    assert result.is_equivalent is True
    assert result.missing_in_candidate == 0
    assert result.extra_in_candidate == 0

    baseline = executor.measure_explain(FILTERED_ORDERS_SQL)
    improved = executor.measure_explain(candidate_sql, proposed_indexes)
    assert improved.total_buffer_blocks < baseline.total_buffer_blocks

    row = ro_conn.execute(
        "SELECT to_regclass('public.idx_p2_eq_orders_customer_status')"
    ).fetchone()
    assert row is not None
    assert row[0] is None

    row = ro_conn.execute(
        "SELECT count(*) FROM pg_indexes WHERE schemaname = 'public'"
        " AND indexname = 'idx_p2_eq_orders_customer_status'"
    ).fetchone()
    assert row is not None
    assert row[0] == 0


def test_subtle_where_mismatch_fails(executor) -> None:
    result = executor.check_equivalence(
        "SELECT id FROM orders WHERE status = 'paid'",
        "SELECT id FROM orders WHERE status = 'pending'",
        [],
        preserve_order=False,
    )

    assert result.is_equivalent is False
    assert result.missing_in_candidate > 0
    assert result.extra_in_candidate > 0


def test_missing_duplicates_fails(executor) -> None:
    result = executor.check_equivalence(
        "SELECT customer_id FROM orders WHERE customer_id < 100",
        "SELECT DISTINCT customer_id FROM orders WHERE customer_id < 100",
        [],
        preserve_order=False,
    )

    assert result.is_equivalent is False
    assert result.missing_in_candidate > 0
    assert result.extra_in_candidate == 0


def test_order_check_detects_reordering(executor) -> None:
    original_sql = "SELECT id FROM (SELECT id FROM orders ORDER BY id LIMIT 100) t ORDER BY id DESC"
    candidate_sql = "SELECT id FROM (SELECT id FROM orders ORDER BY id LIMIT 100) t ORDER BY id ASC"

    result = executor.check_equivalence(original_sql, candidate_sql, [], preserve_order=True)

    assert result.is_equivalent is False
    assert result.missing_in_candidate == 0
    assert result.extra_in_candidate == 0
    assert result.order_verified is True
    assert result.error_detail == "ROW_ORDER_MISMATCH"


def test_limit_without_order_warns_and_checks_count(executor) -> None:
    sql = "SELECT * FROM (SELECT id FROM orders ORDER BY id) t LIMIT 5"

    result = executor.check_equivalence(sql, sql, [], preserve_order=True)

    assert result.warning == "NON_DETERMINISTIC_ORDER"
    assert result.is_equivalent is True
    assert result.order_verified is False


def test_disjoint_limit_without_order_is_not_equivalent(executor) -> None:
    result = executor.check_equivalence(
        "SELECT id FROM orders WHERE id <= 5 LIMIT 5",
        "SELECT id FROM orders WHERE id > 5 LIMIT 5",
        [],
        preserve_order=False,
    )

    assert result.is_equivalent is False
    assert result.missing_in_candidate > 0
    assert result.extra_in_candidate > 0
    assert result.warning == "NON_DETERMINISTIC_ORDER"


def test_same_limit_without_order_is_equivalent_but_unordered(executor) -> None:
    sql = "SELECT id FROM orders LIMIT 5"

    result = executor.check_equivalence(sql, sql, [], preserve_order=False)

    assert result.is_equivalent is True
    assert result.warning == "NON_DETERMINISTIC_ORDER"
    assert result.order_verified is False


@pytest.mark.parametrize("limit_clause", ["LIMIT ALL", "LIMIT NULL", "FETCH FIRST 5 ROWS ONLY"])
def test_limit_syntax_variants_compare_exact_multisets(executor, limit_clause) -> None:
    same_sql = f"SELECT id FROM orders WHERE id <= 5 {limit_clause}"

    same = executor.check_equivalence(same_sql, same_sql, [], preserve_order=False)
    assert same.is_equivalent is True

    disjoint = executor.check_equivalence(
        f"SELECT id FROM orders WHERE id <= 5 {limit_clause}",
        f"SELECT id FROM orders WHERE id BETWEEN 6 AND 10 {limit_clause}",
        [],
        preserve_order=False,
    )
    assert disjoint.is_equivalent is False
    assert disjoint.missing_in_candidate > 0
    assert disjoint.extra_in_candidate > 0


def test_max_rows_fail_closed(settings) -> None:
    limited_settings = Settings(_env_file=None, max_equivalence_rows=10)
    executor = PostgresSandboxExecutor(limited_settings)
    try:
        result = executor.check_equivalence(
            "SELECT id FROM orders LIMIT 100",
            "SELECT id FROM orders LIMIT 100",
            [],
            preserve_order=False,
        )
    finally:
        executor.close()

    assert result.is_equivalent is False
    assert result.warning == "MAX_EQUIVALENCE_ROWS_EXCEEDED"
    assert result.missing_in_candidate == 0
    assert result.extra_in_candidate == 0


def test_schema_type_mismatch_raises(executor) -> None:
    with pytest.raises(SandboxSchemaMismatchError) as excinfo:
        executor.check_equivalence(
            "SELECT id FROM orders",
            "SELECT status FROM orders",
            [],
            preserve_order=False,
        )

    assert excinfo.value.failure_code == FailureCode.SCHEMA_MISMATCH
