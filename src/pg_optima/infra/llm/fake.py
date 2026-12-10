"""Deterministic in-memory LLMProvider for tests and local runs."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from pg_optima.core.contracts import (
    DiagnosticReport,
    EvaluationFeedback,
    OptimizationCandidate,
    PlanMetrics,
    RouteDecision,
    RouterClassification,
    SchemaSnapshot,
)
from pg_optima.infra.protocols import LLMProviderError, LLMUsage

DEFAULT_USAGE = LLMUsage(
    model="gpt-4o-mini",
    prompt_tokens=1,
    completion_tokens=0,
    latency_ms=0,
    cost_usd=Decimal("0"),
)


@dataclass(frozen=True)
class FakeCall:
    method: str
    feedback: tuple[EvaluationFeedback, ...] = ()


class FakeLLMProvider:
    """Canned provider: no network, no Django, deterministic per call."""

    def __init__(
        self,
        *,
        route: RouterClassification,
        diagnosis: DiagnosticReport,
        candidates: Sequence[OptimizationCandidate],
        usage: LLMUsage | Sequence[LLMUsage] = DEFAULT_USAGE,
        failures: Mapping[str, Exception] | None = None,
    ) -> None:
        self._route = route
        self._diagnosis = diagnosis
        self._candidates = tuple(candidates)
        self._usages = tuple(usage) if isinstance(usage, Sequence) else (usage,)
        self._failures = dict(failures) if failures is not None else {}
        self._usage_index = 0
        self._candidate_index = 0
        self.calls: list[FakeCall] = []
        self._last_usage: LLMUsage | None = None

    @property
    def last_usage(self) -> LLMUsage | None:
        return self._last_usage

    def classify_route(self, sql: str, schema: SchemaSnapshot) -> RouterClassification:
        self._fail_if_configured("classify_route")
        self._record("classify_route")
        return self._route

    def diagnose(
        self,
        sql: str,
        schema: SchemaSnapshot,
        baseline_metrics: PlanMetrics,
    ) -> DiagnosticReport:
        self._fail_if_configured("diagnose")
        self._record("diagnose")
        return self._diagnosis

    def synthesize(
        self,
        sql: str,
        schema: SchemaSnapshot,
        diagnosis: DiagnosticReport,
        route: RouteDecision,
        feedback: Sequence[EvaluationFeedback] = (),
    ) -> OptimizationCandidate:
        self._fail_if_configured("synthesize")
        if not self._candidates:
            raise LLMProviderError("no candidates configured")
        index = min(self._candidate_index, len(self._candidates) - 1)
        self._candidate_index += 1
        self._record("synthesize", feedback=tuple(feedback))
        return self._candidates[index]

    def _fail_if_configured(self, method: str) -> None:
        error = self._failures.get(method)
        if error is not None:
            raise error

    def _record(
        self,
        method: str,
        feedback: tuple[EvaluationFeedback, ...] = (),
    ) -> None:
        index = min(self._usage_index, len(self._usages) - 1)
        self._usage_index += 1
        self._last_usage = self._usages[index]
        self.calls.append(FakeCall(method=method, feedback=feedback))
