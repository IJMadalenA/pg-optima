"""Session-state isolation for the pooled sandbox executor.

``measure_explain`` borrows connections from recycled pools and relies on a
rollback to undo its work. Session-level GUCs and advisory locks survive a
rollback, so the executor must reset them before returning the connection.
"""

import psycopg
import pytest
from psycopg_pool import ConnectionPool

from pg_optima.config.env import Settings
from pg_optima.infra.postgres.sandbox import PostgresSandboxExecutor

pytestmark = pytest.mark.integration

ADVISORY_LOCK_KEY = 424242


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
    # The default pool may grow on demand, making "the session used by
    # measure_explain" ambiguous. Pin it to one session for this contract test.
    executor._ro_pool.close()
    executor._ro_pool = ConnectionPool(
        settings.sandbox_ro_dsn, min_size=1, max_size=1, timeout=10, open=True
    )
    try:
        yield executor
    finally:
        executor.close()


def _session_snapshot(executor: PostgresSandboxExecutor) -> tuple[int, str, str]:
    with executor._ro_pool.connection() as conn:
        pid_row = conn.execute("SELECT pg_backend_pid()").fetchone()
        work_mem_row = conn.execute("SHOW work_mem").fetchone()
        seqscan_row = conn.execute("SHOW enable_seqscan").fetchone()
    assert pid_row is not None
    assert work_mem_row is not None
    assert seqscan_row is not None
    return pid_row[0], work_mem_row[0], seqscan_row[0]


def test_measure_explain_does_not_leak_session_gucs(executor) -> None:
    """Characterization, not RED: rollback already reverts transactional GUCs."""
    # The RO pool is created with min_size=1 and the calls are sequential, so
    # every checkout below returns the same backend that `measure_explain` uses.
    pid_before, work_mem_before, seqscan_before = _session_snapshot(executor)

    executor.measure_explain("SELECT set_config('work_mem', '64MB', false)")
    executor.measure_explain("SELECT set_config('enable_seqscan', 'off', false)")

    pid_after, work_mem_after, seqscan_after = _session_snapshot(executor)

    assert pid_after == pid_before, "pool handed out a different session; GUC check is vacuous"
    assert work_mem_after == work_mem_before
    assert seqscan_after == seqscan_before


def test_measure_resets_gucs_between_runs(executor, settings) -> None:
    # The pooled test above cannot be RED: SET/set_config are transactional and
    # _borrow rolls back. Calling _measure directly on one connection exposes
    # the session state that must be reset between two measurement runs.
    with psycopg.connect(settings.sandbox_ro_dsn, connect_timeout=2) as conn:
        work_row = conn.execute("SHOW work_mem").fetchone()
        seq_row = conn.execute("SHOW enable_seqscan").fetchone()
        assert work_row is not None
        assert seq_row is not None
        before_work_mem, before_seqscan = work_row[0], seq_row[0]

        executor._measure(conn, "SELECT set_config('work_mem', '64MB', false)")
        executor._measure(conn, "SELECT set_config('enable_seqscan', 'off', false)")

        after_work_row = conn.execute("SHOW work_mem").fetchone()
        after_seq_row = conn.execute("SHOW enable_seqscan").fetchone()
        assert after_work_row is not None
        assert after_seq_row is not None
        after_work_mem, after_seqscan = after_work_row[0], after_seq_row[0]

    assert after_work_mem == before_work_mem
    assert after_seqscan == before_seqscan


def test_measure_explain_does_not_leak_advisory_locks(executor, settings) -> None:
    with executor._ro_pool.connection() as conn:
        conn.execute("SELECT pg_advisory_unlock_all()")

    try:
        executor.measure_explain(f"SELECT pg_advisory_lock({ADVISORY_LOCK_KEY})")

        with psycopg.connect(settings.sandbox_ddl_dsn, connect_timeout=2) as conn:
            row = conn.execute(
                "SELECT count(*) FROM pg_locks"
                " WHERE locktype = 'advisory' AND objid = 424242"
            ).fetchone()
        assert row is not None
        assert row[0] == 0
    finally:
        # Session advisory locks survive rollback: never leave one behind on a
        # pooled connection, even when the assertion above fails.
        with executor._ro_pool.connection() as conn:
            conn.execute("SELECT pg_advisory_unlock_all()")
