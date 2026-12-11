"""Dataset loading, fake-provider evaluation and aggregate reporting."""

import json
from collections import Counter
from collections.abc import Callable, Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path
from statistics import median
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict

from pg_optima.config.env import Settings
from pg_optima.core.contracts import (
    AuditStatus,
    DiagnosticReport,
    OptimizationCandidate,
    RouteDecision,
    RouterClassification,
)
from pg_optima.features.audit_sql.service import AuditResult
from pg_optima.infra.llm.fake import FakeLLMProvider
from pg_optima.infra.protocols import AuditRepository, LLMUsage, SandboxExecutor

_CATEGORIES = {"security", "trivial", "rewrite_only", "index_advisory", "trap"}
_CATEGORY_COUNTS = {
    "security": 3,
    "trivial": 3,
    "rewrite_only": 5,
    "index_advisory": 5,
    "trap": 2,
}
_STATUSES = {status.value for status in AuditStatus}
_ROUTES = {route.value for route in RouteDecision}
_FAKE_ROUTES = {RouteDecision.REWRITE_ONLY.value, RouteDecision.INDEX_ADVISORY.value}
_EXPECTATIONS: dict[str, tuple[set[str], set[str]]] = {
    "security": ({"rejected"}, {"rejected_unsafe"}),
    "trivial": ({"trivial_pass"}, {"trivial_pass"}),
    "rewrite_only": ({"accepted", "partial_improvement"}, {"rewrite_only"}),
    "index_advisory": ({"accepted", "partial_improvement"}, {"index_advisory"}),
    "trap": (
        {"no_improvement_found", "partial_improvement"},
        {"rewrite_only", "index_advisory"},
    ),
}
_ACCEPTED_STATUSES = {"accepted", "partial_improvement"}
_OPTIMIZABLE_CATEGORIES = {"rewrite_only", "index_advisory"}
_STRICT_CASE_COUNT = 18
_FAKE_KEYS = {"route", "diagnosis", "candidate_sql", "proposed_indexes", "usage"}
_DIAGNOSIS_KEYS = {"bottlenecks", "root_cause", "recommended_strategy"}
_USAGE_KEYS = {"model", "prompt_tokens", "completion_tokens", "latency_ms", "cost_usd"}


class DatasetError(ValueError):
    """Raised when a dataset cannot be parsed or fails strict validation."""


class EvalCase(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    id: str = ""
    category: str = ""
    sql: str
    expected_status: str | None = None
    expected_route: str | None = None
    fake: dict[str, Any] | None = None


class CaseResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    id: str
    category: str
    expected_status: str | None
    expected_route: str | None
    status: str | None
    route: str | None
    passed: bool
    iterations: int
    prompt_tokens: int
    completion_tokens: int
    cost_usd: str
    buffer_reduction_pct: float | None
    time_reduction_pct: float | None
    equivalence_verified: bool
    error: str


class EvalReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    dataset: str
    provider: str
    total: int
    passed: int
    failed: int
    route_accuracy: float
    status_accuracy: float
    accepted: int
    partial_improvement: int
    no_improvement_found: int
    rejected: int
    trivial_pass: int
    semantic_equivalence_rate: float
    optimization_success_rate: float
    median_buffer_reduction_pct: float | None
    median_time_reduction_pct: float | None
    avg_iterations: float
    total_prompt_tokens: int
    total_completion_tokens: int
    total_tokens: int
    avg_tokens: float
    estimated_cost_usd: str
    errors: list[str]
    cases: list[CaseResult]


def _invalid(context: str, detail: str) -> DatasetError:
    return DatasetError(f"{context}: {detail}")


def _extract_cases(payload: object) -> list[object]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("cases", "queries"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
        raise DatasetError("dataset must contain a 'cases' or 'queries' list")
    raise DatasetError("dataset must be a list or an object with 'cases' or 'queries'")


def _require_text(value: object, context: str, *, min_length: int = 1) -> str:
    if not isinstance(value, str) or len(value) < min_length:
        raise _invalid(context, f"expected a string of at least {min_length} characters")
    return value


def _parse_cost(value: object, context: str) -> Decimal:
    if isinstance(value, bool):
        raise _invalid(context, "cost_usd must be a non-negative number")
    if isinstance(value, Decimal):
        cost = value
    elif isinstance(value, str):
        try:
            cost = Decimal(value)
        except InvalidOperation:
            raise _invalid(context, "cost_usd must be a non-negative number") from None
    elif isinstance(value, (int, float)):
        cost = Decimal(str(value))
    else:
        raise _invalid(context, "cost_usd must be a non-negative number")
    if not cost.is_finite() or cost < 0:
        raise _invalid(context, "cost_usd must be a non-negative number")
    return cost


def _parse_usage(value: object, context: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _invalid(context, "usage must be an object")
    if not set(value) >= _USAGE_KEYS:
        raise _invalid(
            context,
            "usage requires model, prompt_tokens, completion_tokens, latency_ms and cost_usd",
        )
    model = _require_text(value.get("model"), context)
    tokens: dict[str, int] = {}
    for name in ("prompt_tokens", "completion_tokens", "latency_ms"):
        token_value = value.get(name)
        if isinstance(token_value, bool) or not isinstance(token_value, int) or token_value < 0:
            raise _invalid(context, f"{name} must be a non-negative integer")
        tokens[name] = token_value
    return {
        "model": model,
        "prompt_tokens": tokens["prompt_tokens"],
        "completion_tokens": tokens["completion_tokens"],
        "latency_ms": tokens["latency_ms"],
        "cost_usd": _parse_cost(value.get("cost_usd"), context),
    }


def _parse_diagnosis(value: object, context: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _invalid(context, "diagnosis must be an object")
    if not set(value) >= _DIAGNOSIS_KEYS:
        raise _invalid(
            context, "diagnosis requires bottlenecks, root_cause and recommended_strategy"
        )
    bottlenecks = value.get("bottlenecks")
    if not isinstance(bottlenecks, list) or not 1 <= len(bottlenecks) <= 5:
        raise _invalid(context, "diagnosis.bottlenecks must contain 1 to 5 entries")
    if any(not isinstance(item, str) or not item.strip() for item in bottlenecks):
        raise _invalid(context, "diagnosis.bottlenecks entries must be non-empty strings")
    root_cause = _require_text(value.get("root_cause"), context, min_length=15)
    if len(root_cause) > 800:
        raise _invalid(context, "diagnosis.root_cause must be at most 800 characters")
    recommended = _require_text(value.get("recommended_strategy"), context, min_length=15)
    if len(recommended) > 800:
        raise _invalid(context, "diagnosis.recommended_strategy must be at most 800 characters")
    return {
        "bottlenecks": list(bottlenecks),
        "root_cause": root_cause,
        "recommended_strategy": recommended,
    }


def _parse_fake(value: object, context: str, *, strict: bool) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _invalid(context, "fake must be an object")
    keys = set(value)
    if strict and keys != _FAKE_KEYS:
        raise _invalid(
            context,
            "fake must contain exactly route, diagnosis, candidate_sql, proposed_indexes and usage",
        )
    if not keys >= _FAKE_KEYS:
        raise _invalid(
            context, "fake requires route, diagnosis, candidate_sql, proposed_indexes and usage"
        )
    route = value.get("route")
    if not isinstance(route, str) or route not in _FAKE_ROUTES:
        raise _invalid(context, "fake.route must be rewrite_only or index_advisory")
    candidate_sql = _require_text(value.get("candidate_sql"), context, min_length=10)
    indexes = value.get("proposed_indexes")
    if not isinstance(indexes, list) or len(indexes) > 2:
        raise _invalid(context, "fake.proposed_indexes must be a list with at most 2 entries")
    if any(not isinstance(item, str) for item in indexes):
        raise _invalid(context, "fake.proposed_indexes entries must be strings")
    return {
        "route": route,
        "diagnosis": _parse_diagnosis(value.get("diagnosis"), context),
        "candidate_sql": candidate_sql,
        "proposed_indexes": list(indexes),
        "usage": _parse_usage(value.get("usage"), context),
    }


def _validate_expectations(
    *,
    context: str,
    category: str,
    expected_status: str | None,
    expected_route: str | None,
    strict: bool,
) -> None:
    if expected_status is not None and expected_status not in _STATUSES:
        raise _invalid(context, "expected_status is not a valid audit status")
    if expected_route is not None and expected_route not in _ROUTES:
        raise _invalid(context, "expected_route is not a valid route")
    if strict and (expected_status is None or expected_route is None):
        raise _invalid(context, "expected_status and expected_route are required")
    if not category or (expected_status is None and expected_route is None):
        return
    allowed_statuses, allowed_routes = _EXPECTATIONS[category]
    if expected_status is not None and expected_status not in allowed_statuses:
        raise _invalid(context, f"expected_status is not valid for category {category}")
    if expected_route is not None and expected_route not in allowed_routes:
        raise _invalid(context, f"expected_route is not valid for category {category}")


def _parse_case(
    item: object,
    index: int,
    *,
    strict: bool,
    seen_ids: set[str],
) -> EvalCase:
    context = f"case {index}"
    if not isinstance(item, dict):
        raise _invalid(context, "each case must be an object")
    case_id = item.get("id", "")
    if case_id is None:
        case_id = ""
    if not isinstance(case_id, str):
        raise _invalid(context, "id must be a string")
    context = f"case {index} ({case_id or 'unnamed'})"
    if strict:
        if not case_id.strip():
            raise _invalid(context, "id is required")
        if case_id in seen_ids:
            raise _invalid(context, "id must be unique")
        seen_ids.add(case_id)
    category = item.get("category", "")
    if category is None:
        category = ""
    if not isinstance(category, str):
        raise _invalid(context, "category must be a string")
    if category and category not in _CATEGORIES:
        raise _invalid(context, "category is not a valid benchmark category")
    if strict and not category:
        raise _invalid(context, "category is required")
    sql = _require_text(item.get("sql"), context)
    expected_status = item.get("expected_status")
    if expected_status is not None and not isinstance(expected_status, str):
        raise _invalid(context, "expected_status must be a string")
    expected_route = item.get("expected_route")
    if expected_route is not None and not isinstance(expected_route, str):
        raise _invalid(context, "expected_route must be a string")
    _validate_expectations(
        context=context,
        category=category,
        expected_status=expected_status,
        expected_route=expected_route,
        strict=strict,
    )
    fake_raw = item.get("fake")
    if fake_raw is None:
        if strict:
            raise _invalid(context, "fake configuration is required")
        fake = None
    else:
        fake = _parse_fake(fake_raw, context, strict=strict)
    return EvalCase(
        id=case_id,
        category=category,
        sql=sql,
        expected_status=expected_status,
        expected_route=expected_route,
        fake=fake,
    )


def load_cases(path: Path, *, strict: bool = False) -> list[EvalCase]:
    """Load and validate a benchmark dataset from JSON."""
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise DatasetError(f"cannot read dataset: {type(exc).__name__}") from None
    except json.JSONDecodeError:
        raise DatasetError("dataset is not valid JSON") from None
    raw_cases = _extract_cases(payload)
    seen_ids: set[str] = set()
    cases = [
        _parse_case(item, index, strict=strict, seen_ids=seen_ids)
        for index, item in enumerate(raw_cases)
    ]
    if strict:
        if len(cases) != _STRICT_CASE_COUNT:
            raise DatasetError(
                f"strict dataset requires exactly {_STRICT_CASE_COUNT} cases, found {len(cases)}"
            )
        counts = Counter(case.category for case in cases)
        for category, expected in _CATEGORY_COUNTS.items():
            if counts[category] != expected:
                raise DatasetError(
                    f"strict dataset requires {expected} {category} cases, found {counts[category]}"
                )
    return cases


def _cost_of(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def build_fake_provider(case: EvalCase) -> FakeLLMProvider:
    """Build the deterministic, offline provider described by ``case.fake``."""
    if case.fake is None:
        raise ValueError(f"case {case.id} has no fake configuration")
    fake = case.fake
    route = cast(
        Literal[RouteDecision.REWRITE_ONLY, RouteDecision.INDEX_ADVISORY],
        RouteDecision(fake["route"]),
    )
    diagnosis_raw = fake["diagnosis"]
    diagnosis = DiagnosticReport(
        bottlenecks=list(diagnosis_raw["bottlenecks"]),
        root_cause=diagnosis_raw["root_cause"],
        recommended_strategy=diagnosis_raw["recommended_strategy"],
    )
    candidate = OptimizationCandidate(
        candidate_sql=fake["candidate_sql"],
        proposed_indexes=list(fake["proposed_indexes"]),
        explanation=f"Deterministic fake candidate for benchmark case {case.id or 'unknown'}.",
    )
    usage_raw = fake["usage"]
    usage = LLMUsage(
        model=usage_raw["model"],
        prompt_tokens=usage_raw["prompt_tokens"],
        completion_tokens=usage_raw["completion_tokens"],
        latency_ms=usage_raw["latency_ms"],
        cost_usd=_cost_of(usage_raw["cost_usd"]),
    )
    return FakeLLMProvider(
        route=RouterClassification(
            route=route,
            rationale=f"Deterministic fake route for benchmark case {case.id or 'unknown'}.",
        ),
        diagnosis=diagnosis,
        candidates=[candidate],
        usage=usage,
    )


def _passed(case: EvalCase, status: str | None, route: str | None) -> bool:
    if case.expected_status is None and case.expected_route is None:
        return status not in {"failed", "unrecoverable_error"}
    return (case.expected_status is None or case.expected_status == status) and (
        case.expected_route is None or case.expected_route == route
    )


def _case_result(case: EvalCase, result: AuditResult) -> CaseResult:
    status = result.status.value
    route = result.route.value if result.route is not None else None
    return CaseResult(
        id=case.id,
        category=case.category,
        expected_status=case.expected_status,
        expected_route=case.expected_route,
        status=status,
        route=route,
        passed=_passed(case, status, route),
        iterations=len(result.iterations),
        prompt_tokens=result.total_prompt_tokens,
        completion_tokens=result.total_completion_tokens,
        cost_usd=f"{result.estimated_cost_usd:.6f}",
        buffer_reduction_pct=result.buffer_reduction_pct,
        time_reduction_pct=result.time_reduction_pct,
        equivalence_verified=any(item.equivalence_passed for item in result.iterations),
        error="",
    )


def _failed_case_result(case: EvalCase, exc: Exception) -> CaseResult:
    return CaseResult(
        id=case.id,
        category=case.category,
        expected_status=case.expected_status,
        expected_route=case.expected_route,
        status=None,
        route=None,
        passed=False,
        iterations=0,
        prompt_tokens=0,
        completion_tokens=0,
        cost_usd="0.000000",
        buffer_reduction_pct=None,
        time_reduction_pct=None,
        equivalence_verified=False,
        error=f"{case.id}: {type(exc).__name__}",
    )


def evaluate_cases(
    cases: Sequence[EvalCase],
    run_case: Callable[[EvalCase], AuditResult],
    *,
    dataset: str = "",
    provider: str = "fake",
) -> EvalReport:
    """Run every case and aggregate the phase 5 metrics."""
    results: list[CaseResult] = []
    for case in cases:
        try:
            results.append(_case_result(case, run_case(case)))
        except Exception as exc:
            results.append(_failed_case_result(case, exc))

    total = len(results)
    passed = sum(1 for result in results if result.passed)
    status_counts = Counter(result.status for result in results)
    status_expected = [result for result in results if result.expected_status is not None]
    route_expected = [result for result in results if result.expected_route is not None]
    semantic_cases = [result for result in results if result.status in _ACCEPTED_STATUSES]
    optimizable = [result for result in results if result.category in _OPTIMIZABLE_CATEGORIES]
    buffer_values = [
        result.buffer_reduction_pct
        for result in semantic_cases
        if result.buffer_reduction_pct is not None
    ]
    time_values = [
        result.time_reduction_pct
        for result in semantic_cases
        if result.time_reduction_pct is not None
    ]
    total_prompt = sum(result.prompt_tokens for result in results)
    total_completion = sum(result.completion_tokens for result in results)
    total_tokens = total_prompt + total_completion
    total_cost = sum((Decimal(result.cost_usd) for result in results), Decimal("0"))
    return EvalReport(
        dataset=dataset,
        provider=provider,
        total=total,
        passed=passed,
        failed=total - passed,
        route_accuracy=(
            100.0
            if not route_expected
            else sum(1 for result in route_expected if result.route == result.expected_route)
            / len(route_expected)
            * 100.0
        ),
        status_accuracy=(
            100.0
            if not status_expected
            else sum(1 for result in status_expected if result.status == result.expected_status)
            / len(status_expected)
            * 100.0
        ),
        accepted=status_counts["accepted"],
        partial_improvement=status_counts["partial_improvement"],
        no_improvement_found=status_counts["no_improvement_found"],
        rejected=status_counts["rejected"],
        trivial_pass=status_counts["trivial_pass"],
        semantic_equivalence_rate=(
            100.0
            if not semantic_cases
            else sum(1 for result in semantic_cases if result.equivalence_verified)
            / len(semantic_cases)
            * 100.0
        ),
        optimization_success_rate=(
            100.0
            if not optimizable
            else sum(1 for result in optimizable if result.status in _ACCEPTED_STATUSES)
            / len(optimizable)
            * 100.0
        ),
        median_buffer_reduction_pct=median(buffer_values) if buffer_values else None,
        median_time_reduction_pct=median(time_values) if time_values else None,
        avg_iterations=(sum(result.iterations for result in results) / total if total else 0.0),
        total_prompt_tokens=total_prompt,
        total_completion_tokens=total_completion,
        total_tokens=total_tokens,
        avg_tokens=total_tokens / total if total else 0.0,
        estimated_cost_usd=f"{total_cost:.6f}",
        errors=[result.error for result in results if result.error],
        cases=results,
    )


def run_fake_dataset(
    cases: Sequence[EvalCase],
    *,
    dataset: str,
    settings: Settings,
    executor: SandboxExecutor,
    repository: AuditRepository,
    max_iterations: int | None = None,
) -> EvalReport:
    """Run the benchmark through the real orchestrator with fake providers."""
    from pg_optima.features.audit_sql.service import AuditOrchestrator

    def run_case(case: EvalCase) -> AuditResult:
        provider = build_fake_provider(case)
        orchestrator = AuditOrchestrator(provider, executor, repository, settings)
        return orchestrator.run(case.sql, max_iterations=max_iterations)

    return evaluate_cases(cases, run_case, dataset=dataset, provider="fake")


def report_to_dict(report: EvalReport) -> dict[str, Any]:
    """Return the report as a JSON-safe mapping."""
    return report.model_dump(mode="json")
