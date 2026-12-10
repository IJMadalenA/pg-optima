"""In-memory unit tests for the AuditOrchestrator state machine (phase 3, T5/T6).

The executor and repository are local fakes: no Django, no Docker, no network.
"""

from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pg_optima.config.env import Settings
from pg_optima.core.contracts import (
    AuditStatus,
    DiagnosticReport,
    EquivalenceResult,
    FailureCode,
    OptimizationCandidate,
    PlanMetrics,
    RouteDecision,
    RouterClassification,
    SchemaSnapshot,
    TableSchemaInfo,
)
from pg_optima.features.audit_sql.service import AuditOrchestrator
from pg_optima.infra.llm.fake import FakeLLMProvider
from pg_optima.infra.protocols import LLMProvider, LLMUsage

ORIGINAL_SQL = "SELECT id FROM orders WHERE id = 1"


class FakeExecutor:
    """In-memory SandboxExecutor double that records every call."""

    def __init__(
        self,
        original_sql: str,
        baseline: PlanMetrics,
        candidate: PlanMetrics,
    ) -> None:
        self.original_sql = original_sql
        self.baseline = baseline
        self.candidate = candidate
        self.measure_calls: list[tuple[str, tuple[str, ...]]] = []
        self.equivalence_calls: list[tuple[str, str, tuple[str, ...], bool]] = []

    def introspect_tables(self, table_names: list[str]) -> SchemaSnapshot:
        return SchemaSnapshot(
            tables=[
                TableSchemaInfo(
                    table_name=name,
                    estimated_rows=1000,
                    total_size_bytes=8192,
                    columns=["id"],
                    indexes=[],
                    key_stats=[],
                )
                for name in table_names
            ]
        )

    def measure_explain(
        self,
        sql: str,
        proposed_indexes: Sequence[str] = (),
    ) -> PlanMetrics:
        self.measure_calls.append((sql, tuple(proposed_indexes)))
        if sql == self.original_sql:
            return self.baseline
        return self.candidate

    def check_equivalence(
        self,
        original_sql: str,
        candidate_sql: str,
        proposed_indexes: Sequence[str],
        preserve_order: bool,
    ) -> EquivalenceResult:
        self.equivalence_calls.append(
            (original_sql, candidate_sql, tuple(proposed_indexes), preserve_order)
        )
        return EquivalenceResult(is_equivalent=True)


class FakeRepository:
    """In-memory AuditRepository double that records persisted mappings."""

    def __init__(self) -> None:
        self.runs: list[Mapping[str, object]] = []
        self.iterations: list[tuple[UUID, Mapping[str, object]]] = []

    def save_run(self, run: Mapping[str, object]) -> None:
        self.runs.append(dict(run))

    def save_iteration(self, run_id: UUID, iteration: Mapping[str, object]) -> None:
        self.iterations.append((run_id, dict(iteration)))

    def get_run(self, run_id: UUID) -> Mapping[str, object] | None:
        for run in reversed(self.runs):
            if run.get("id") == run_id:
                return run
        return None


class NoUsageProvider:
    """Provider double that succeeds but never records `last_usage`."""

    def __init__(self) -> None:
        self.last_usage: LLMUsage | None = None

    def classify_route(self, sql: str, schema: SchemaSnapshot) -> RouterClassification:
        return make_route()

    def diagnose(
        self,
        sql: str,
        schema: SchemaSnapshot,
        baseline_metrics: PlanMetrics,
    ) -> DiagnosticReport:
        raise AssertionError("diagnose must not run when last_usage is None")

    def synthesize(self, *args: object, **kwargs: object) -> OptimizationCandidate:
        raise AssertionError("synthesize must not run when last_usage is None")


RouteLiteral = Literal[RouteDecision.REWRITE_ONLY, RouteDecision.INDEX_ADVISORY]


def make_route(route: RouteLiteral = RouteDecision.REWRITE_ONLY) -> RouterClassification:
    return RouterClassification(
        route=route,
        rationale="rewrite the query with a sargable predicate",
    )


def make_diagnosis() -> DiagnosticReport:
    return DiagnosticReport(
        bottlenecks=["Seq Scan"],
        root_cause="the predicate is not sargable for the planner",
        recommended_strategy="rewrite the predicate into a sargable form",
    )


def make_candidate(
    sql: str = "SELECT id FROM orders WHERE id = 2",
    indexes: Sequence[str] = (),
) -> OptimizationCandidate:
    return OptimizationCandidate(
        candidate_sql=sql,
        proposed_indexes=list(indexes),
        explanation="rewrite the predicate so the planner can use it",
    )


def make_metrics(*, buffers: int, time_ms: float) -> PlanMetrics:
    return PlanMetrics(
        execution_time_ms=time_ms,
        planning_time_ms=1.0,
        shared_hit_blocks=buffers,
        shared_read_blocks=0,
        temp_read_blocks=0,
        temp_written_blocks=0,
        actual_rows=10,
        has_large_seq_scan=False,
    )


def make_usage(
    *,
    prompt_tokens: int = 10,
    completion_tokens: int = 5,
    cost_usd: str = "0.0001",
) -> LLMUsage:
    return LLMUsage(
        model="gpt-4o-mini",
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency_ms=1,
        cost_usd=Decimal(cost_usd),
    )


def make_settings(**overrides: object) -> Settings:
    data: dict[str, object] = {
        "llm_api_key": None,
        "llm_router_model": "gpt-4o-mini",
        "llm_diagnosis_model": "gpt-4o-mini",
        "llm_synthesis_model": "gpt-4o-mini",
        "max_tokens_per_run": 10_000,
        "max_cost_usd": Decimal("10.00"),
        "run_timeout_s": 60,
    }
    data.update(overrides)
    return Settings.model_validate(data)


def make_orchestrator(
    provider: LLMProvider,
    executor: FakeExecutor,
    repository: FakeRepository,
    settings: Settings | None = None,
) -> AuditOrchestrator:
    return AuditOrchestrator(provider, executor, repository, settings or make_settings())


def test_insufficient_gain_returns_partial_improvement_with_best_candidate() -> None:
    baseline = make_metrics(buffers=100, time_ms=100.0)
    improved = make_metrics(buffers=90, time_ms=100.0)
    candidate_sql = "SELECT id FROM orders WHERE id = 2"
    executor = FakeExecutor(ORIGINAL_SQL, baseline, improved)
    repository = FakeRepository()
    provider = FakeLLMProvider(
        route=make_route(),
        diagnosis=make_diagnosis(),
        candidates=[make_candidate(candidate_sql)],
        usage=make_usage(),
    )

    result = make_orchestrator(provider, executor, repository).run(ORIGINAL_SQL, max_iterations=1)

    assert result.status == AuditStatus.PARTIAL_IMPROVEMENT
    assert result.best_candidate_sql == candidate_sql
    assert result.best_metrics is not None
    assert result.best_metrics.total_buffer_blocks == 90
    assert result.original_sql == ORIGINAL_SQL


def test_unexpected_provider_exception_returns_failed_without_leaking_message() -> None:
    secret = "sk-live-super-secret"
    executor = FakeExecutor(
        ORIGINAL_SQL,
        make_metrics(buffers=100, time_ms=100.0),
        make_metrics(buffers=90, time_ms=100.0),
    )
    provider = FakeLLMProvider(
        route=make_route(),
        diagnosis=make_diagnosis(),
        candidates=[make_candidate()],
        usage=make_usage(),
        failures={"classify_route": ValueError(secret)},
    )

    result = make_orchestrator(provider, executor, FakeRepository()).run(
        ORIGINAL_SQL, max_iterations=1
    )

    assert result.status == AuditStatus.FAILED
    assert result.error_message is not None
    assert "ValueError" in result.error_message
    assert secret not in result.error_message


def test_missing_last_usage_returns_unrecoverable_error() -> None:
    executor = FakeExecutor(
        ORIGINAL_SQL,
        make_metrics(buffers=100, time_ms=100.0),
        make_metrics(buffers=90, time_ms=100.0),
    )
    provider = NoUsageProvider()

    result = make_orchestrator(provider, executor, FakeRepository()).run(
        ORIGINAL_SQL, max_iterations=1
    )

    assert result.status == AuditStatus.UNRECOVERABLE_ERROR
    assert result.iterations == []


def test_usage_overshoot_after_exact_charge_stops_before_next_call() -> None:
    executor = FakeExecutor(
        ORIGINAL_SQL,
        make_metrics(buffers=100, time_ms=100.0),
        make_metrics(buffers=90, time_ms=100.0),
    )
    usage = make_usage(prompt_tokens=60, completion_tokens=0, cost_usd="0.01")
    provider = FakeLLMProvider(
        route=make_route(),
        diagnosis=make_diagnosis(),
        candidates=[make_candidate()],
        usage=usage,
    )
    settings = make_settings(max_tokens_per_run=100, max_cost_usd=Decimal("10.00"))

    result = make_orchestrator(provider, executor, FakeRepository(), settings).run(
        ORIGINAL_SQL, max_iterations=3
    )

    assert result.status == AuditStatus.BUDGET_EXCEEDED
    assert [call.method for call in provider.calls] == ["classify_route", "diagnose"]
    assert result.total_prompt_tokens == 120
    assert result.total_completion_tokens == 0
    assert result.estimated_cost_usd == Decimal("0.02")
    assert result.iterations == []


def test_max_iterations_99_is_clamped_to_five_synthesis_calls() -> None:
    baseline = make_metrics(buffers=100, time_ms=100.0)
    executor = FakeExecutor(ORIGINAL_SQL, baseline, baseline)
    candidate = make_candidate("SELECT id FROM orders WHERE id = 1 AND 1 = 1")
    provider = FakeLLMProvider(
        route=make_route(),
        diagnosis=make_diagnosis(),
        candidates=[candidate],
        usage=make_usage(),
    )

    result = make_orchestrator(provider, executor, FakeRepository()).run(
        ORIGINAL_SQL, max_iterations=99
    )

    assert result.status == AuditStatus.NO_IMPROVEMENT_FOUND
    assert len(result.iterations) == 5
    assert [iteration.iteration_number for iteration in result.iterations] == [1, 2, 3, 4, 5]
    assert [call.method for call in provider.calls].count("synthesize") == 5


def test_index_advisory_disabled_turns_index_candidate_into_policy_violation() -> None:
    candidate_sql = "SELECT id FROM orders WHERE status = 'paid' AND id > 0"
    index_sql = "CREATE INDEX idx_orders_status ON orders (status)"
    executor = FakeExecutor(
        ORIGINAL_SQL,
        make_metrics(buffers=100, time_ms=100.0),
        make_metrics(buffers=90, time_ms=100.0),
    )
    provider = FakeLLMProvider(
        route=make_route(RouteDecision.INDEX_ADVISORY),
        diagnosis=make_diagnosis(),
        candidates=[make_candidate(candidate_sql, indexes=[index_sql])],
        usage=make_usage(),
    )

    result = make_orchestrator(provider, executor, FakeRepository()).run(
        ORIGINAL_SQL,
        max_iterations=1,
        allow_index_advisory=False,
    )

    assert result.route == RouteDecision.REWRITE_ONLY
    assert len(result.iterations) == 1
    assert result.iterations[0].failure_code == FailureCode.POLICY_VIOLATION
    assert executor.equivalence_calls == []
    assert all(indexes == () for _, indexes in executor.measure_calls)


def test_candidate_table_outside_original_tables_is_policy_violation() -> None:
    original_sql = "SELECT id FROM orders"
    executor = FakeExecutor(
        original_sql,
        make_metrics(buffers=100, time_ms=100.0),
        make_metrics(buffers=50, time_ms=50.0),
    )
    provider = FakeLLMProvider(
        route=make_route(),
        diagnosis=make_diagnosis(),
        candidates=[make_candidate("SELECT id FROM customers")],
        usage=make_usage(),
    )

    result = make_orchestrator(provider, executor, FakeRepository()).run(
        original_sql, max_iterations=1
    )

    assert len(result.iterations) == 1
    assert result.iterations[0].failure_code == FailureCode.POLICY_VIOLATION
    assert executor.equivalence_calls == []


def test_comment_only_candidate_is_not_partial_improvement() -> None:
    original_sql = "SELECT id FROM orders"
    noop_sql = "SELECT id FROM orders /* noop */"
    executor = FakeExecutor(
        original_sql,
        make_metrics(buffers=100, time_ms=100.0),
        make_metrics(buffers=90, time_ms=100.0),
    )
    provider = FakeLLMProvider(
        route=make_route(),
        diagnosis=make_diagnosis(),
        candidates=[make_candidate(noop_sql)],
        usage=make_usage(),
    )

    result = make_orchestrator(provider, executor, FakeRepository()).run(
        original_sql, max_iterations=1
    )

    assert result.status == AuditStatus.NO_IMPROVEMENT_FOUND
    assert result.best_candidate_sql == ""


def test_sibling_scope_cte_cannot_hide_table_expansion() -> None:
    original_sql = "SELECT id FROM orders"
    candidate_sql = (
        "SELECT id FROM customers "
        "UNION ALL "
        "SELECT id FROM (WITH customers AS (SELECT 1 AS id) SELECT id FROM customers) AS x"
    )
    executor = FakeExecutor(
        original_sql,
        make_metrics(buffers=100, time_ms=100.0),
        make_metrics(buffers=50, time_ms=50.0),
    )
    provider = FakeLLMProvider(
        route=make_route(),
        diagnosis=make_diagnosis(),
        candidates=[make_candidate(candidate_sql)],
        usage=make_usage(),
    )

    result = make_orchestrator(provider, executor, FakeRepository()).run(
        original_sql, max_iterations=1
    )

    assert result.iterations[0].failure_code == FailureCode.POLICY_VIOLATION
    assert executor.equivalence_calls == []


def test_comment_only_candidate_with_noisy_gain_is_not_accepted() -> None:
    original_sql = "SELECT id FROM orders"
    noop_sql = "SELECT id FROM orders /* noop */"
    executor = FakeExecutor(
        original_sql,
        make_metrics(buffers=100, time_ms=100.0),
        make_metrics(buffers=50, time_ms=50.0),
    )
    provider = FakeLLMProvider(
        route=make_route(),
        diagnosis=make_diagnosis(),
        candidates=[make_candidate(noop_sql)],
        usage=make_usage(),
    )

    result = make_orchestrator(provider, executor, FakeRepository()).run(
        original_sql, max_iterations=1
    )

    assert result.status is not AuditStatus.ACCEPTED
    assert result.status == AuditStatus.NO_IMPROVEMENT_FOUND


def test_schema_qualified_candidate_table_is_policy_violation() -> None:
    original_sql = "SELECT id FROM orders"
    executor = FakeExecutor(
        original_sql,
        make_metrics(buffers=100, time_ms=100.0),
        make_metrics(buffers=50, time_ms=50.0),
    )
    provider = FakeLLMProvider(
        route=make_route(),
        diagnosis=make_diagnosis(),
        candidates=[make_candidate("SELECT id FROM secret.orders")],
        usage=make_usage(),
    )

    result = make_orchestrator(provider, executor, FakeRepository()).run(
        original_sql, max_iterations=1
    )

    assert result.iterations[0].failure_code == FailureCode.POLICY_VIOLATION
    assert executor.equivalence_calls == []


def test_unquoted_uppercase_candidate_table_is_not_rejected() -> None:
    original_sql = "SELECT id FROM orders"
    executor = FakeExecutor(
        original_sql,
        make_metrics(buffers=100, time_ms=100.0),
        make_metrics(buffers=50, time_ms=50.0),
    )
    provider = FakeLLMProvider(
        route=make_route(),
        diagnosis=make_diagnosis(),
        candidates=[make_candidate("SELECT id FROM ORDERS")],
        usage=make_usage(),
    )

    result = make_orchestrator(provider, executor, FakeRepository()).run(
        original_sql, max_iterations=1
    )

    assert result.iterations[0].failure_code is None
    assert executor.equivalence_calls != []


def test_schema_qualified_index_is_policy_violation() -> None:
    original_sql = "SELECT id FROM orders"
    index_sql = "CREATE INDEX idx_secret_orders_id ON secret.orders (id)"

    class IndexMetricsExecutor(FakeExecutor):
        def measure_explain(
            self, sql: str, proposed_indexes: Sequence[str] = ()
        ) -> PlanMetrics:
            if proposed_indexes:
                self.measure_calls.append((sql, tuple(proposed_indexes)))
                return self.candidate
            return super().measure_explain(sql, proposed_indexes)

    executor = IndexMetricsExecutor(
        original_sql,
        make_metrics(buffers=100, time_ms=100.0),
        make_metrics(buffers=50, time_ms=50.0),
    )
    provider = FakeLLMProvider(
        route=make_route(RouteDecision.INDEX_ADVISORY),
        diagnosis=make_diagnosis(),
        candidates=[make_candidate(original_sql, indexes=[index_sql])],
        usage=make_usage(),
    )

    result = make_orchestrator(provider, executor, FakeRepository()).run(
        original_sql,
        max_iterations=1,
        allow_index_advisory=True,
    )

    assert result.iterations[0].failure_code == FailureCode.POLICY_VIOLATION
    assert executor.equivalence_calls == []
