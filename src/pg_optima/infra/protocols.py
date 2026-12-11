from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from pg_optima.core.contracts import (
    DiagnosticReport,
    EquivalenceResult,
    EvaluationFeedback,
    FailureCode,
    OptimizationCandidate,
    PlanMetrics,
    RouteDecision,
    RouterClassification,
    SchemaSnapshot,
)


class SandboxQueryExecutor(Protocol):
    def introspect_tables(self, table_names: list[str]) -> SchemaSnapshot: ...

    def measure_explain(self, sql: str, proposed_indexes: Sequence[str] = ()) -> PlanMetrics: ...

    def check_equivalence(
        self,
        original_sql: str,
        candidate_sql: str,
        proposed_indexes: Sequence[str],
        preserve_order: bool,
    ) -> EquivalenceResult: ...


class SandboxExecutor(SandboxQueryExecutor, Protocol):
    def list_tables(self) -> list[str]: ...


class SandboxError(RuntimeError):
    failure_code: FailureCode = FailureCode.RUNTIME_ERROR


class SandboxTimeoutError(SandboxError):
    failure_code = FailureCode.TIMEOUT


class SandboxRuntimeError(SandboxError):
    failure_code = FailureCode.RUNTIME_ERROR


class SandboxSchemaMismatchError(SandboxError):
    failure_code = FailureCode.SCHEMA_MISMATCH


@dataclass(frozen=True)
class LLMUsage:
    """Exact usage accounting for one provider call."""

    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    cost_usd: Decimal

    def __post_init__(self) -> None:
        if not self.model.strip():
            raise ValueError("model must not be empty")
        for name in ("prompt_tokens", "completion_tokens", "latency_ms"):
            value = getattr(self, name)
            if not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a non-negative int")
        if not self.cost_usd.is_finite() or self.cost_usd < 0:
            raise ValueError("cost_usd must be finite and non-negative")


class LLMProviderError(RuntimeError):
    """Provider failure that does not leak request or response payloads."""


class LLMProvider(Protocol):
    """Implementación real y Fake en Fase 3. Espejo de core/prompts.py."""

    @property
    def last_usage(self) -> LLMUsage | None: ...

    def classify_route(self, sql: str, schema: SchemaSnapshot) -> RouterClassification: ...

    def diagnose(
        self, sql: str, schema: SchemaSnapshot, baseline_metrics: PlanMetrics
    ) -> DiagnosticReport: ...

    def synthesize(
        self,
        sql: str,
        schema: SchemaSnapshot,
        diagnosis: DiagnosticReport,
        route: RouteDecision,
        feedback: Sequence[EvaluationFeedback] = (),
    ) -> OptimizationCandidate: ...


class AuditRepository(Protocol):
    """Tipado fuerte contra modelos Django en Fase 3/4; no se implementa en Fase 2.

    Mapping keys mirror the Django fields:
    - ``save_run``: ``id``, ``original_sql``, ``route``, ``status``,
      ``baseline_metrics``, ``best_candidate_sql``, ``best_proposed_indexes``,
      ``best_metrics``, ``buffer_reduction_pct``, ``time_reduction_pct``,
      ``total_prompt_tokens``, ``total_completion_tokens``, ``estimated_cost_usd``,
      ``total_latency_ms``, ``error_message``. Upsert by ``id``.
    - ``save_iteration``: ``iteration_number``, ``candidate_sql``, ``proposed_indexes``,
      ``explanation``, ``equivalence_passed``, ``performance_passed``, ``failure_code``,
      ``feedback_detail``, ``candidate_metrics``, ``prompt_tokens``, ``completion_tokens``,
      ``latency_ms``. Upsert by ``(run_id, iteration_number)``.
    - ``get_run``: the run mapping plus ``iterations``, ordered by ``iteration_number``.
    """

    def save_run(self, run: Mapping[str, object]) -> None: ...

    def save_iteration(self, run_id: UUID, iteration: Mapping[str, object]) -> None: ...

    def get_run(self, run_id: UUID) -> Mapping[str, object] | None: ...
