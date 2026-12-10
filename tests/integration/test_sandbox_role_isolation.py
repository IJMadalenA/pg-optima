"""Integration tests for non-transactional effects in the sandbox executor.

The sandbox promises that every measurement runs in a transaction that is rolled
back. Sequence changes (``setval``) and direct DML/DDL are not covered by that
rollback, so the executor must either run them without write privileges or
reject them before execution.
"""

import psycopg
import pytest

from pg_optima.config.env import Settings
from pg_optima.infra.postgres.sandbox import PostgresSandboxExecutor
from pg_optima.infra.protocols import SandboxError

pytestmark = pytest.mark.integration

ROLE_INDEX = "idx_p3_role_orders_id"
DML_INDEX = "idx_p3_dml_orders_id"
DML_ALLOWED_INDEX = "idx_p3_dml_audit_events_id"
DDL_INDEX = "idx_p3_ddl_orders_id"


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


@pytest.fixture
def cleanup_indexes(settings):
    yield
    with psycopg.connect(settings.sandbox_ddl_dsn, connect_timeout=2) as conn:
        for index_name in (ROLE_INDEX, DML_INDEX, DML_ALLOWED_INDEX, DDL_INDEX):
            conn.execute(f"DROP INDEX IF EXISTS public.{index_name}")


@pytest.fixture
def orders_sequence_value(settings):
    with psycopg.connect(settings.sandbox_ddl_dsn, connect_timeout=2) as conn:
        before_row = conn.execute("SELECT last_value FROM orders_id_seq").fetchone()
        assert before_row is not None
        before = before_row[0]
    yield before
    with psycopg.connect(settings.sandbox_ddl_dsn, connect_timeout=2) as conn:
        conn.execute("SELECT setval('orders_id_seq', %s, true)", (before,))


def test_sandbox_ddl_can_assume_sandbox_ro(settings) -> None:
    with psycopg.connect(settings.sandbox_ddl_dsn, connect_timeout=2) as conn:
        conn.execute("SET LOCAL ROLE sandbox_ro")
        row = conn.execute("SELECT current_user").fetchone()

    assert row == ("sandbox_ro",)


def test_check_equivalence_cannot_persist_sequence_changes(
    executor, settings, orders_sequence_value, cleanup_indexes
) -> None:
    with pytest.raises(SandboxError):
        executor.check_equivalence(
            "SELECT id FROM orders WHERE id <= 100",
            "SELECT setval('orders_id_seq', 1, false)",
            [f"CREATE INDEX {ROLE_INDEX} ON orders (id)"],
            preserve_order=False,
        )

    with psycopg.connect(settings.sandbox_ddl_dsn, connect_timeout=2) as conn:
        after_row = conn.execute("SELECT last_value FROM orders_id_seq").fetchone()
        index_row = conn.execute(f"SELECT to_regclass('public.{ROLE_INDEX}')").fetchone()
        assert after_row is not None
        assert index_row is not None
        after = after_row[0]
        index = index_row[0]

    assert after == orders_sequence_value
    assert index is None


def test_measure_explain_rejects_direct_dml_and_keeps_rows(
    executor, ro_conn, cleanup_indexes
) -> None:
    with pytest.raises(SandboxError):
        executor.measure_explain(
            "DELETE FROM orders",
            [f"CREATE INDEX {DML_INDEX} ON orders (id)"],
        )

    row = ro_conn.execute("SELECT count(*) FROM orders").fetchone()
    assert row is not None
    assert row[0] == 200000

    index = ro_conn.execute(f"SELECT to_regclass('public.{DML_INDEX}')").fetchone()
    assert index is not None
    assert index[0] is None


def test_measure_explain_rejects_dml_the_ddl_role_can_execute(
    executor, ro_conn, cleanup_indexes
) -> None:
    # DELETE FROM orders is blocked today by a foreign key, not by the sandbox.
    # audit_events has no dependents, so only statement validation/roles stop it.
    with pytest.raises(SandboxError):
        executor.measure_explain(
            "DELETE FROM audit_events",
            [f"CREATE INDEX {DML_ALLOWED_INDEX} ON audit_events (id)"],
        )

    row = ro_conn.execute("SELECT count(*) FROM audit_events").fetchone()
    assert row is not None
    assert row[0] == 300000

    index = ro_conn.execute(f"SELECT to_regclass('public.{DML_ALLOWED_INDEX}')").fetchone()
    assert index is not None
    assert index[0] is None


def test_measure_explain_rejects_direct_ddl_and_keeps_table(
    executor, ro_conn, cleanup_indexes
) -> None:
    with pytest.raises(SandboxError):
        executor.measure_explain(
            "DROP TABLE orders",
            [f"CREATE INDEX {DDL_INDEX} ON orders (id)"],
        )

    row = ro_conn.execute("SELECT to_regclass('public.orders')").fetchone()
    assert row is not None
    assert row[0] == "orders"

    index = ro_conn.execute(f"SELECT to_regclass('public.{DDL_INDEX}')").fetchone()
    assert index is not None
    assert index[0] is None
