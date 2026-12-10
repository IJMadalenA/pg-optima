"""End-to-end integration tests for the Phase 3 AuditOrchestrator.

These tests use the real PostgresSandboxExecutor against the docker sandbox_db,
the real Django test database, and the deterministic FakeLLMProvider (no network).
"""

import json
import logging
from collections.abc import Mapping
from decimal import Decimal
from typing import Any, Literal, cast

import psycopg
import pytest
from pydantic import SecretStr

from pg_optima.config.env import Settings
from pg_optima.core.contracts import (
    AuditStatus,
    DiagnosticReport,
    FailureCode,
    OptimizationCandidate,
    RouteDecision,
    RouterClassification,
)
from pg_optima.features.audit_sql.repository import DjangoAuditRepository
from pg_optima.features.audit_sql.service import AuditOrchestrator
from pg_optima.infra.llm.fake import FakeLLMProvider
from pg_optima.infra.postgres.sandbox import PostgresSandboxExecutor
from pg_optima.infra.protocols import LLMProviderError, LLMUsage, SandboxTimeoutError

pytestmark = [pytest.mark.integration, pytest.mark.django_db]

TRIVIAL_SQL = "SELECT * FROM customers WHERE id = 42"
UNSAFE_SQL = "DELETE FROM orders"
GROUP_BY_SQL = "SELECT status, COUNT(*) FROM orders GROUP BY status"
ORDER_FILTER_SQL = (
    "SELECT id, total_amount FROM orders WHERE customer_id = 12345 AND status = 'paid'"
)

# Verified against the real sandbox before freezing: the redundant self-join scans
# orders twice (median 1871-3734 buffers) while the rewrite scans it once, so the
# candidate passes the buffer-reduction rule with room to spare.
REWRITE_BASELINE_SQL = (
    "SELECT o.id, o.total_amount FROM orders o "
    "JOIN orders o2 ON o2.id = o.id "
    "WHERE o.status = 'paid'"
)
REWRITE_CANDIDATE_SQL = "SELECT id, total_amount FROM orders WHERE status = 'paid'"

INDEX_SQL = "CREATE INDEX idx_p3_orders_customer_status ON orders (customer_id, status)"


@pytest.fixture
def app_settings() -> Settings:
    settings = Settings(_env_file=None, llm_api_key=SecretStr("sk-test-secret"))
    try:
        with psycopg.connect(settings.sandbox_ro_dsn, connect_timeout=2):
            pass
    except psycopg.Error as exc:
        pytest.fail(f"sandbox_db no disponible: {exc}")
    return settings


@pytest.fixture
def executor(app_settings: Settings):
    executor = PostgresSandboxExecutor(app_settings)
    try:
        yield executor
    finally:
        executor.close()


@pytest.fixture
def repository() -> DjangoAuditRepository:
    return DjangoAuditRepository()


@pytest.fixture
def ro_conn(app_settings: Settings):
    conn = psycopg.connect(app_settings.sandbox_ro_dsn, connect_timeout=2)
    try:
        yield conn
    finally:
        conn.close()


RouteLiteral = Literal[RouteDecision.REWRITE_ONLY, RouteDecision.INDEX_ADVISORY]


def _router(route: RouteLiteral = RouteDecision.REWRITE_ONLY) -> RouterClassification:
    return RouterClassification(
        route=route,
        rationale="Fake route selected deterministically for the integration test.",
    )


def _diagnosis() -> DiagnosticReport:
    return DiagnosticReport(
        bottlenecks=["Seq Scan on orders"],
        root_cause="The plan reads every order row before applying the filter.",
        recommended_strategy="Rewrite the query so the orders table is scanned only once.",
    )


def _candidate(sql: str, indexes: list[str] | None = None) -> OptimizationCandidate:
    return OptimizationCandidate(
        candidate_sql=sql,
        proposed_indexes=[] if indexes is None else indexes,
        explanation="Rewrite removes redundant work while preserving the result set.",
    )


def _usage(prompt_tokens: int = 10, completion_tokens: int = 0) -> LLMUsage:
    return LLMUsage(
        model="gpt-4o-mini",
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency_ms=5,
        cost_usd=Decimal("0"),
    )


def _orchestrator(
    provider: FakeLLMProvider,
    executor: Any,
    repository: DjangoAuditRepository,
    settings: Settings,
) -> AuditOrchestrator:
    return AuditOrchestrator(provider, executor, repository, settings)


class CountingExecutor:
    """Delegating spy around the real executor that records every sandbox call."""

    def __init__(self, inner: PostgresSandboxExecutor) -> None:
        self._inner = inner
        self.introspect_calls: list[list[str]] = []
        self.measure_calls: list[tuple[str, list[str]]] = []
        self.equivalence_calls: list[tuple[str, str, list[str]]] = []

    def introspect_tables(self, table_names: list[str]):
        self.introspect_calls.append(list(table_names))
        return self._inner.introspect_tables(table_names)

    def measure_explain(self, sql: str, proposed_indexes=()):
        self.measure_calls.append((sql, list(proposed_indexes)))
        return self._inner.measure_explain(sql, proposed_indexes)

    def check_equivalence(
        self,
        original_sql: str,
        candidate_sql: str,
        proposed_indexes,
        preserve_order: bool,
    ):
        self.equivalence_calls.append((original_sql, candidate_sql, list(proposed_indexes)))
        return self._inner.check_equivalence(
            original_sql, candidate_sql, proposed_indexes, preserve_order
        )


class CandidateTimeoutExecutor:
    """Delegating executor whose baseline works and whose candidate measurement times out."""

    def __init__(self, inner: PostgresSandboxExecutor) -> None:
        self._inner = inner
        self.measure_calls = 0

    def introspect_tables(self, table_names: list[str]):
        return self._inner.introspect_tables(table_names)

    def measure_explain(self, sql: str, proposed_indexes=()):
        self.measure_calls += 1
        if self.measure_calls > 1:
            raise SandboxTimeoutError("candidate measurement timed out")
        return self._inner.measure_explain(sql, proposed_indexes)

    def check_equivalence(
        self,
        original_sql: str,
        candidate_sql: str,
        proposed_indexes,
        preserve_order: bool,
    ):
        return self._inner.check_equivalence(
            original_sql, candidate_sql, proposed_indexes, preserve_order
        )


def test_unsafe_sql_rejected_with_zero_tokens(
    app_settings: Settings,
    executor: PostgresSandboxExecutor,
    repository: DjangoAuditRepository,
) -> None:
    spy = CountingExecutor(executor)
    provider = FakeLLMProvider(
        route=_router(),
        diagnosis=_diagnosis(),
        candidates=[_candidate(REWRITE_CANDIDATE_SQL)],
        usage=_usage(),
    )

    result = _orchestrator(provider, spy, repository, app_settings).run(UNSAFE_SQL)

    assert result.status == AuditStatus.REJECTED
    assert result.original_sql == UNSAFE_SQL
    assert result.total_prompt_tokens == 0
    assert result.total_completion_tokens == 0
    assert result.iterations == []
    # AuditResult has no failure_code field: the guard code is surfaced in error_message.
    assert FailureCode.POLICY_VIOLATION.value in (result.error_message or "").lower()

    assert provider.calls == []
    assert spy.measure_calls == []
    assert spy.equivalence_calls == []
    assert spy.introspect_calls == []

    persisted = repository.get_run(result.run_id)
    assert persisted is not None
    assert persisted["status"] == AuditStatus.REJECTED.value
    assert persisted["original_sql"] == UNSAFE_SQL
    assert FailureCode.POLICY_VIOLATION.value in str(persisted["error_message"]).lower()


def test_trivial_query_short_circuits(
    app_settings: Settings,
    executor: PostgresSandboxExecutor,
    repository: DjangoAuditRepository,
) -> None:
    provider = FakeLLMProvider(
        route=_router(),
        diagnosis=_diagnosis(),
        candidates=[_candidate(REWRITE_CANDIDATE_SQL)],
        usage=_usage(),
    )

    result = _orchestrator(provider, executor, repository, app_settings).run(TRIVIAL_SQL)

    assert result.status == AuditStatus.TRIVIAL_PASS
    assert result.original_sql == TRIVIAL_SQL
    assert result.total_prompt_tokens == 0
    assert result.total_completion_tokens == 0
    assert provider.calls == []

    persisted = repository.get_run(result.run_id)
    assert persisted is not None
    assert persisted["status"] == AuditStatus.TRIVIAL_PASS.value
    assert persisted["original_sql"] == TRIVIAL_SQL
    assert persisted["total_prompt_tokens"] == 0
    assert persisted["total_completion_tokens"] == 0


def test_rewrite_accepted_iteration_one(
    app_settings: Settings,
    executor: PostgresSandboxExecutor,
    repository: DjangoAuditRepository,
) -> None:
    provider = FakeLLMProvider(
        route=_router(RouteDecision.REWRITE_ONLY),
        diagnosis=_diagnosis(),
        candidates=[_candidate(REWRITE_CANDIDATE_SQL)],
        usage=_usage(),
    )

    result = _orchestrator(provider, executor, repository, app_settings).run(
        REWRITE_BASELINE_SQL, max_iterations=3
    )

    assert result.status == AuditStatus.ACCEPTED
    assert result.route == RouteDecision.REWRITE_ONLY
    assert result.best_candidate_sql == REWRITE_CANDIDATE_SQL
    assert result.best_proposed_indexes == []
    assert result.buffer_reduction_pct is not None
    assert result.time_reduction_pct is not None
    buffer_path = result.buffer_reduction_pct >= 20.0 and result.time_reduction_pct >= -5.0
    time_path = result.time_reduction_pct >= 25.0 and result.buffer_reduction_pct >= -5.0
    assert buffer_path or time_path

    assert len(result.iterations) == 1
    iteration = result.iterations[0]
    assert iteration.iteration_number == 1
    assert iteration.equivalence_passed is True
    assert iteration.performance_passed is True
    assert not iteration.failure_code

    persisted = repository.get_run(result.run_id)
    assert persisted is not None
    assert persisted["status"] == AuditStatus.ACCEPTED.value
    assert persisted["original_sql"] == REWRITE_BASELINE_SQL
    assert persisted["best_candidate_sql"] == REWRITE_CANDIDATE_SQL
    iterations = cast(list[Mapping[str, object]], persisted["iterations"])
    assert len(iterations) == 1
    assert iterations[0]["iteration_number"] == 1


def test_semantic_failure_then_correction(
    app_settings: Settings,
    executor: PostgresSandboxExecutor,
    repository: DjangoAuditRepository,
) -> None:
    # The first candidate wrongly adds a customer filter, so the result multiset differs.
    wrong_candidate = (
        "SELECT id, total_amount FROM orders WHERE status = 'paid' AND customer_id = 12345"
    )
    provider = FakeLLMProvider(
        route=_router(RouteDecision.REWRITE_ONLY),
        diagnosis=_diagnosis(),
        candidates=[_candidate(wrong_candidate), _candidate(REWRITE_CANDIDATE_SQL)],
        usage=_usage(),
    )

    result = _orchestrator(provider, executor, repository, app_settings).run(
        REWRITE_BASELINE_SQL, max_iterations=2
    )

    assert result.status == AuditStatus.ACCEPTED
    assert result.best_candidate_sql == REWRITE_CANDIDATE_SQL
    assert len(result.iterations) == 2

    first, second = result.iterations
    assert first.iteration_number == 1
    assert first.equivalence_passed is False
    assert first.performance_passed is False
    assert first.failure_code == FailureCode.SEMANTIC_MISMATCH
    assert second.iteration_number == 2
    assert second.equivalence_passed is True
    assert second.performance_passed is True

    synthesis_calls = [call for call in provider.calls if call.method == "synthesize"]
    assert len(synthesis_calls) == 2
    first_feedback = list(synthesis_calls[1].feedback or [])
    assert len(first_feedback) == 1
    assert first_feedback[0].passed is False
    assert first_feedback[0].failure_code == FailureCode.SEMANTIC_MISMATCH

    persisted = repository.get_run(result.run_id)
    assert persisted is not None
    assert persisted["status"] == AuditStatus.ACCEPTED.value
    iterations = cast(list[Mapping[str, object]], persisted["iterations"])
    assert [item["iteration_number"] for item in iterations] == [1, 2]
    assert iterations[0]["failure_code"] == FailureCode.SEMANTIC_MISMATCH.value


def test_index_advisory_real_index_and_rollback(
    app_settings: Settings,
    executor: PostgresSandboxExecutor,
    repository: DjangoAuditRepository,
    ro_conn: psycopg.Connection[Any],
) -> None:
    provider = FakeLLMProvider(
        route=_router(RouteDecision.INDEX_ADVISORY),
        diagnosis=_diagnosis(),
        candidates=[_candidate(ORDER_FILTER_SQL, indexes=[INDEX_SQL])],
        usage=_usage(),
    )

    result = _orchestrator(provider, executor, repository, app_settings).run(
        ORDER_FILTER_SQL, max_iterations=1
    )

    assert result.status == AuditStatus.ACCEPTED
    assert result.route == RouteDecision.INDEX_ADVISORY
    assert result.best_candidate_sql == ORDER_FILTER_SQL
    assert result.best_proposed_indexes == [INDEX_SQL]
    assert result.buffer_reduction_pct is not None
    assert result.buffer_reduction_pct >= 20.0

    persisted = repository.get_run(result.run_id)
    assert persisted is not None
    assert persisted["status"] == AuditStatus.ACCEPTED.value
    assert persisted["best_proposed_indexes"] == [INDEX_SQL]

    row = ro_conn.execute("SELECT to_regclass('public.idx_p3_orders_customer_status')").fetchone()
    assert row is not None
    assert row[0] is None

    row = ro_conn.execute(
        "SELECT count(*) FROM pg_indexes"
        " WHERE schemaname = 'public' AND indexname = 'idx_p3_orders_customer_status'"
    ).fetchone()
    assert row is not None
    assert row[0] == 0


def test_budget_exceeded_before_synthesis(
    app_settings: Settings,
    executor: PostgresSandboxExecutor,
    repository: DjangoAuditRepository,
) -> None:
    provider = FakeLLMProvider(
        route=_router(RouteDecision.REWRITE_ONLY),
        diagnosis=_diagnosis(),
        candidates=[_candidate(GROUP_BY_SQL)],
        usage=_usage(prompt_tokens=60, completion_tokens=0),
    )

    result = _orchestrator(provider, executor, repository, app_settings).run(
        GROUP_BY_SQL, max_iterations=3, max_tokens_per_run=120
    )

    assert result.status == AuditStatus.BUDGET_EXCEEDED
    assert [call.method for call in provider.calls] == ["classify_route", "diagnose"]
    assert result.total_prompt_tokens == 120
    assert result.total_completion_tokens == 0
    assert result.total_prompt_tokens + result.total_completion_tokens == 120
    assert result.iterations == []

    persisted = repository.get_run(result.run_id)
    assert persisted is not None
    assert persisted["status"] == AuditStatus.BUDGET_EXCEEDED.value
    assert persisted["total_prompt_tokens"] == 120
    assert persisted["total_completion_tokens"] == 0
    assert persisted["iterations"] == []


def test_no_improvement_found_keeps_original(
    app_settings: Settings,
    executor: PostgresSandboxExecutor,
    repository: DjangoAuditRepository,
) -> None:
    provider = FakeLLMProvider(
        route=_router(RouteDecision.REWRITE_ONLY),
        diagnosis=_diagnosis(),
        candidates=[_candidate(GROUP_BY_SQL)],
        usage=_usage(),
    )

    result = _orchestrator(provider, executor, repository, app_settings).run(
        GROUP_BY_SQL, max_iterations=2
    )

    assert result.status == AuditStatus.NO_IMPROVEMENT_FOUND
    assert result.best_candidate_sql == ""
    assert len(result.iterations) == 2
    for iteration in result.iterations:
        assert iteration.equivalence_passed is True
        assert iteration.performance_passed is False
        assert iteration.failure_code == FailureCode.INSUFFICIENT_GAIN

    persisted = repository.get_run(result.run_id)
    assert persisted is not None
    assert persisted["status"] == AuditStatus.NO_IMPROVEMENT_FOUND.value
    assert persisted["original_sql"] == GROUP_BY_SQL
    assert persisted["best_candidate_sql"] == ""


def test_zero_budget_rejects_before_any_provider_call(
    app_settings: Settings,
    executor: PostgresSandboxExecutor,
    repository: DjangoAuditRepository,
) -> None:
    provider = FakeLLMProvider(
        route=_router(RouteDecision.REWRITE_ONLY),
        diagnosis=_diagnosis(),
        candidates=[_candidate(GROUP_BY_SQL)],
        usage=_usage(prompt_tokens=60),
    )

    result = _orchestrator(provider, executor, repository, app_settings).run(
        GROUP_BY_SQL, max_iterations=3, max_tokens_per_run=0
    )

    assert result.status == AuditStatus.BUDGET_EXCEEDED
    assert provider.calls == []
    assert result.total_prompt_tokens == 0
    assert result.total_completion_tokens == 0
    assert result.iterations == []

    persisted = repository.get_run(result.run_id)
    assert persisted is not None
    assert persisted["status"] == AuditStatus.BUDGET_EXCEEDED.value
    assert persisted["iterations"] == []


def test_router_failure_persists_unrecoverable_run(
    app_settings: Settings,
    executor: PostgresSandboxExecutor,
    repository: DjangoAuditRepository,
) -> None:
    provider = FakeLLMProvider(
        route=_router(RouteDecision.REWRITE_ONLY),
        diagnosis=_diagnosis(),
        candidates=[_candidate(GROUP_BY_SQL)],
        usage=_usage(),
        failures={"classify_route": LLMProviderError("boom")},
    )

    result = _orchestrator(provider, executor, repository, app_settings).run(
        GROUP_BY_SQL, max_iterations=2
    )

    assert result.status == AuditStatus.UNRECOVERABLE_ERROR
    assert result.iterations == []
    assert result.total_prompt_tokens == 0
    assert result.total_completion_tokens == 0
    assert all(call.method != "diagnose" for call in provider.calls)
    assert all(call.method != "synthesize" for call in provider.calls)

    persisted = repository.get_run(result.run_id)
    assert persisted is not None
    assert persisted["status"] == AuditStatus.UNRECOVERABLE_ERROR.value
    assert persisted["original_sql"] == GROUP_BY_SQL
    assert persisted["iterations"] == []


def test_diagnosis_failure_persists_router_usage(
    app_settings: Settings,
    executor: PostgresSandboxExecutor,
    repository: DjangoAuditRepository,
) -> None:
    provider = FakeLLMProvider(
        route=_router(RouteDecision.REWRITE_ONLY),
        diagnosis=_diagnosis(),
        candidates=[_candidate(GROUP_BY_SQL)],
        usage=[_usage(prompt_tokens=11), _usage(prompt_tokens=22)],
        failures={"diagnose": LLMProviderError("boom")},
    )

    result = _orchestrator(provider, executor, repository, app_settings).run(
        GROUP_BY_SQL, max_iterations=2
    )

    assert result.status == AuditStatus.UNRECOVERABLE_ERROR
    assert result.total_prompt_tokens == 11
    assert result.total_completion_tokens == 0
    assert result.iterations == []
    assert all(call.method != "synthesize" for call in provider.calls)

    persisted = repository.get_run(result.run_id)
    assert persisted is not None
    assert persisted["status"] == AuditStatus.UNRECOVERABLE_ERROR.value
    assert persisted["total_prompt_tokens"] == 11
    assert persisted["total_completion_tokens"] == 0
    assert persisted["iterations"] == []


def test_persistent_candidate_timeout_is_unrecoverable(
    app_settings: Settings,
    executor: PostgresSandboxExecutor,
    repository: DjangoAuditRepository,
) -> None:
    timeout_executor = CandidateTimeoutExecutor(executor)
    provider = FakeLLMProvider(
        route=_router(RouteDecision.REWRITE_ONLY),
        diagnosis=_diagnosis(),
        candidates=[_candidate(GROUP_BY_SQL)],
        usage=_usage(),
    )

    result = _orchestrator(provider, timeout_executor, repository, app_settings).run(
        GROUP_BY_SQL, max_iterations=2
    )

    assert timeout_executor.measure_calls == 3  # one baseline + two candidate timeouts
    assert result.status == AuditStatus.UNRECOVERABLE_ERROR
    assert len(result.iterations) == 2
    for iteration in result.iterations:
        assert iteration.equivalence_passed is True
        assert iteration.performance_passed is False
        assert iteration.failure_code == FailureCode.TIMEOUT

    persisted = repository.get_run(result.run_id)
    assert persisted is not None
    assert persisted["status"] == AuditStatus.UNRECOVERABLE_ERROR.value
    iterations = cast(list[Mapping[str, object]], persisted["iterations"])
    assert [item["failure_code"] for item in iterations] == [
        FailureCode.TIMEOUT.value,
        FailureCode.TIMEOUT.value,
    ]


def test_index_advisory_disabled_blocks_indexes(
    app_settings: Settings,
    executor: PostgresSandboxExecutor,
    repository: DjangoAuditRepository,
    ro_conn: psycopg.Connection[Any],
) -> None:
    spy = CountingExecutor(executor)
    provider = FakeLLMProvider(
        route=_router(RouteDecision.INDEX_ADVISORY),
        diagnosis=_diagnosis(),
        candidates=[_candidate(ORDER_FILTER_SQL, indexes=[INDEX_SQL])],
        usage=_usage(),
    )

    result = _orchestrator(provider, spy, repository, app_settings).run(
        ORDER_FILTER_SQL, max_iterations=1, allow_index_advisory=False
    )

    assert result.status != AuditStatus.ACCEPTED
    assert result.best_proposed_indexes == []
    assert len(result.iterations) == 1
    iteration = result.iterations[0]
    assert iteration.failure_code == FailureCode.POLICY_VIOLATION
    assert iteration.equivalence_passed is False
    assert iteration.performance_passed is False

    assert spy.measure_calls  # the baseline measurement still happened
    assert all(indexes == [] for _, indexes in spy.measure_calls)
    assert all(indexes == [] for _, _, indexes in spy.equivalence_calls)

    persisted = repository.get_run(result.run_id)
    assert persisted is not None
    assert persisted["status"] != AuditStatus.ACCEPTED.value
    assert persisted["best_proposed_indexes"] == []
    iterations = cast(list[Mapping[str, object]], persisted["iterations"])
    assert iterations[0]["failure_code"] == FailureCode.POLICY_VIOLATION.value

    row = ro_conn.execute("SELECT to_regclass('public.idx_p3_orders_customer_status')").fetchone()
    assert row is not None
    assert row[0] is None

    row = ro_conn.execute(
        "SELECT count(*) FROM pg_indexes"
        " WHERE schemaname = 'public' AND indexname = 'idx_p3_orders_customer_status'"
    ).fetchone()
    assert row is not None
    assert row[0] == 0


def test_logs_are_json_without_secrets(
    app_settings: Settings,
    executor: PostgresSandboxExecutor,
    repository: DjangoAuditRepository,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="pg_optima.audit")
    provider = FakeLLMProvider(
        route=_router(),
        diagnosis=_diagnosis(),
        candidates=[_candidate(REWRITE_CANDIDATE_SQL)],
        usage=_usage(),
    )

    result = _orchestrator(provider, executor, repository, app_settings).run(UNSAFE_SQL)

    records = [record for record in caplog.records if record.name == "pg_optima.audit"]
    assert records
    for record in records:
        body = record.getMessage()
        payload = json.loads(body)
        assert {"run_id", "phase", "status"} <= set(payload)
        for forbidden in ("sk-", "postgresql://", "password"):
            assert forbidden not in body

    persisted = repository.get_run(result.run_id)
    assert persisted is not None
    assert persisted["status"] == AuditStatus.REJECTED.value
