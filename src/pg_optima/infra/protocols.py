from collections.abc import Mapping, Sequence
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


class SandboxExecutor(Protocol):
    def introspect_tables(self, table_names: list[str]) -> SchemaSnapshot: ...

    def measure_explain(self, sql: str, proposed_indexes: Sequence[str] = ()) -> PlanMetrics: ...

    def check_equivalence(
        self,
        original_sql: str,
        candidate_sql: str,
        proposed_indexes: Sequence[str],
        preserve_order: bool,
    ) -> EquivalenceResult: ...


class SandboxError(RuntimeError):
    failure_code: FailureCode = FailureCode.RUNTIME_ERROR


class SandboxTimeoutError(SandboxError):
    failure_code = FailureCode.TIMEOUT


class SandboxRuntimeError(SandboxError):
    failure_code = FailureCode.RUNTIME_ERROR


class SandboxSchemaMismatchError(SandboxError):
    failure_code = FailureCode.SCHEMA_MISMATCH


class LLMProvider(Protocol):
    """Implementación real y Fake en Fase 3. Espejo de core/prompts.py."""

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
    """Tipado fuerte contra modelos Django en Fase 3/4; no se implementa en Fase 2."""

    def save_run(self, run: Mapping[str, object]) -> None: ...

    def save_iteration(self, run_id: UUID, iteration: Mapping[str, object]) -> None: ...

    def get_run(self, run_id: UUID) -> Mapping[str, object] | None: ...
