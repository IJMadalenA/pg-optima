"""Unit tests for max_iterations resolution (phase 6, task 2)."""

import inspect
from collections.abc import Mapping, Sequence
from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import ValidationError

from pg_optima.config.env import Settings
from pg_optima.core.contracts import (
    DiagnosticReport,
    EquivalenceResult,
    OptimizationCandidate,
    PlanMetrics,
    RouteDecision,
    RouterClassification,
    SchemaSnapshot,
)
from pg_optima.evals.runner import run_fake_dataset
from pg_optima.features.audit_sql.schemas import AuditRequest
from pg_optima.features.audit_sql.service import AuditOrchestrator
from pg_optima.infra.llm.fake import FakeLLMProvider
from pg_optima.infra.protocols import LLMUsage

ORIGINAL_SQL = (
    "SELECT o.id, o.total_amount FROM orders o "
    "JOIN orders o2 ON o2.id = o.id "
    "WHERE o.status = 'paid'"
)

CANDIDATE_SQLS = (
    "SELECT id, total_amount FROM orders WHERE status = 'paid'",
    "SELECT id, total_amount FROM orders WHERE status = 'paid' AND id > 0",
    "SELECT id, total_amount FROM orders WHERE status = 'paid' AND id > 1",
)


def _metrics() -> PlanMetrics:
    return PlanMetrics(
        execution_time_ms=100.0,
        planning_time_ms=1.0,
        shared_hit_blocks=100,
        shared_read_blocks=0,
        temp_read_blocks=0,
        temp_written_blocks=0,
        actual_rows=500,
        has_large_seq_scan=True,
        bottleneck_nodes=["Seq Scan on orders"],
    )


class FakeExecutor:
    def introspect_tables(self, table_names: list[str]) -> SchemaSnapshot:
        return SchemaSnapshot(tables=[])

    def measure_explain(
        self,
        sql: str,
        proposed_indexes: Sequence[str] = (),
    ) -> PlanMetrics:
        return _metrics()

    def check_equivalence(
        self,
        original_sql: str,
        candidate_sql: str,
        proposed_indexes: Sequence[str],
        preserve_order: bool,
    ) -> EquivalenceResult:
        return EquivalenceResult(is_equivalent=True)


class RecordingRepository:
    def __init__(self) -> None:
        self.runs: list[Mapping[str, object]] = []
        self.iterations: list[tuple[UUID, Mapping[str, object]]] = []

    def save_run(self, run: Mapping[str, object]) -> None:
        self.runs.append(dict(run))

    def save_iteration(self, run_id: UUID, iteration: Mapping[str, object]) -> None:
        self.iterations.append((run_id, dict(iteration)))

    def get_run(self, run_id: UUID) -> Mapping[str, object] | None:
        return None


def _make_provider() -> FakeLLMProvider:
    return FakeLLMProvider(
        route=RouterClassification(
            route=RouteDecision.REWRITE_ONLY,
            rationale="rewrite the query into a simpler sargable form",
        ),
        diagnosis=DiagnosticReport(
            bottlenecks=["Seq Scan on orders"],
            root_cause="The plan reads every order row before applying the filter.",
            recommended_strategy="Rewrite the query so the orders table is scanned once.",
        ),
        candidates=[
            OptimizationCandidate(
                candidate_sql=sql,
                explanation="Candidate removes the redundant self-join without changing rows.",
            )
            for sql in CANDIDATE_SQLS
        ],
        usage=LLMUsage(
            model="gpt-4o-mini",
            prompt_tokens=10,
            completion_tokens=5,
            latency_ms=1,
            cost_usd=Decimal("0.0001"),
        ),
    )


def _synthesize_count(provider: FakeLLMProvider) -> int:
    return sum(1 for call in provider.calls if call.method == "synthesize")


def _run(settings: Settings, max_iterations: int | None = None) -> FakeLLMProvider:
    provider = _make_provider()
    orchestrator = AuditOrchestrator(
        provider,
        FakeExecutor(),
        RecordingRepository(),
        settings,
    )
    if max_iterations is None:
        orchestrator.run(ORIGINAL_SQL)
    else:
        orchestrator.run(ORIGINAL_SQL, max_iterations=max_iterations)
    return provider


def test_run_inherits_settings_max_iterations_when_omitted() -> None:
    settings = Settings(_env_file=None, max_iterations=1)
    assert getattr(settings, "max_iterations", None) == 1, "Settings.max_iterations missing"

    provider = _run(settings)

    assert _synthesize_count(provider) == 1


def test_explicit_max_iterations_wins_over_settings() -> None:
    settings = Settings(_env_file=None, max_iterations=3)

    provider = _run(settings, max_iterations=1)

    assert _synthesize_count(provider) == 1


def test_explicit_max_iterations_is_clamped_to_five() -> None:
    settings = Settings(_env_file=None, max_iterations=3)

    provider = _run(settings, max_iterations=99)

    assert _synthesize_count(provider) == 5


def test_audit_request_defaults_max_iterations_to_none() -> None:
    request = AuditRequest.model_validate({"sql": "SELECT 1"})

    assert request.max_iterations is None


def test_audit_request_keeps_explicit_max_iterations() -> None:
    request = AuditRequest.model_validate({"sql": "SELECT 1", "max_iterations": 2})

    assert request.max_iterations == 2


def test_audit_request_rejects_out_of_range_max_iterations() -> None:
    for value in (0, 6):
        with pytest.raises(ValidationError):
            AuditRequest.model_validate({"sql": "SELECT 1", "max_iterations": value})


def test_run_fake_dataset_inherits_max_iterations_default() -> None:
    parameter = inspect.signature(run_fake_dataset).parameters["max_iterations"]

    assert parameter.default is None
