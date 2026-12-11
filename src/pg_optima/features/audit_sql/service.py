"""Deterministic audit orchestration state machine."""

import json
import logging
import time
from dataclasses import dataclass, field
from decimal import Decimal
from uuid import UUID, uuid4

import sqlglot
from sqlglot.errors import SqlglotError

from pg_optima.config.env import Settings
from pg_optima.core.budget import BudgetTracker
from pg_optima.core.contracts import (
    AuditStatus,
    EquivalenceResult,
    EvaluationFeedback,
    FailureCode,
    OptimizationCandidate,
    PlanMetrics,
    RouteDecision,
)
from pg_optima.core.evaluator_rules import evaluate_performance, select_best_candidate
from pg_optima.core.plan_analyzer import is_trivial_plan
from pg_optima.core.sql_guard import validate_input_sql, validate_proposed_indexes
from pg_optima.infra.protocols import (
    AuditRepository,
    LLMProvider,
    LLMProviderError,
    LLMUsage,
    SandboxError,
    SandboxQueryExecutor,
    SandboxTimeoutError,
)

_LOGGER_NAME = "pg_optima.audit"
_MAX_ITERATIONS_CEILING = 5


def clamp_max_iterations(value: int) -> int:
    return min(max(value, 1), _MAX_ITERATIONS_CEILING)


@dataclass(frozen=True)
class AuditIterationResult:
    iteration_number: int
    candidate_sql: str
    proposed_indexes: list[str]
    explanation: str
    equivalence_passed: bool
    performance_passed: bool
    failure_code: FailureCode | None
    feedback_detail: str
    candidate_metrics: PlanMetrics | None
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int


@dataclass(frozen=True)
class AuditResult:
    run_id: UUID
    status: AuditStatus
    route: RouteDecision | None
    original_sql: str
    baseline_metrics: PlanMetrics | None
    best_candidate_sql: str
    best_proposed_indexes: list[str]
    best_metrics: PlanMetrics | None
    buffer_reduction_pct: float | None
    time_reduction_pct: float | None
    total_prompt_tokens: int
    total_completion_tokens: int
    estimated_cost_usd: Decimal
    total_latency_ms: int
    error_message: str
    iterations: list[AuditIterationResult]


@dataclass
class _RunState:
    run_id: UUID
    original_sql: str
    status: AuditStatus = AuditStatus.FAILED
    route: RouteDecision | None = None
    baseline_metrics: PlanMetrics | None = None
    best_candidate_sql: str = ""
    best_proposed_indexes: list[str] = field(default_factory=list)
    best_metrics: PlanMetrics | None = None
    buffer_reduction_pct: float | None = None
    time_reduction_pct: float | None = None
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    estimated_cost_usd: Decimal = Decimal("0")
    total_latency_ms: int = 0
    error_message: str = ""
    iterations: list[AuditIterationResult] = field(default_factory=list)


class _BudgetExceeded(RuntimeError):
    """Internal signal: the run must stop before any further provider call."""


class _PersistentTimeout(RuntimeError):
    """Internal signal: consecutive candidate timeouts make the run unrecoverable."""


class _RunTimeout(RuntimeError):
    """Internal signal: the global run deadline expired."""


def _ast_policy_failure(
    candidate: OptimizationCandidate,
    allowed_tables: list[str],
    allowed_refs: set[tuple[str, str]],
    route: RouteDecision,
) -> tuple[FailureCode, str] | None:
    sql_guard = validate_input_sql(candidate.candidate_sql)
    if not sql_guard.ok:
        return sql_guard.failure_code or FailureCode.POLICY_VIOLATION, sql_guard.detail
    candidate_refs = {(ref.schema, ref.name) for ref in sql_guard.table_refs}
    for schema, name in sorted(candidate_refs):
        if schema.lower() in {"pg_catalog", "information_schema"}:
            return FailureCode.POLICY_VIOLATION, f"table not allowed: {schema}.{name}"
    extra = sorted(candidate_refs - allowed_refs)
    if extra:
        return FailureCode.POLICY_VIOLATION, f"table not allowed: {extra[0][0]}.{extra[0][1]}"
    index_guard = validate_proposed_indexes(
        candidate.proposed_indexes, set(allowed_tables), route, allowed_refs=allowed_refs
    )
    if not index_guard.ok:
        return index_guard.failure_code or FailureCode.POLICY_VIOLATION, index_guard.detail
    return None


def _normalize_sql(sql: str) -> str:
    return sql.strip().removesuffix(";").strip()


def _ast_equivalent(left: str, right: str) -> bool:
    try:
        left_ast = sqlglot.parse_one(left, read="postgres")
        right_ast = sqlglot.parse_one(right, read="postgres")
    except SqlglotError:
        return _normalize_sql(left) == _normalize_sql(right)
    return left_ast.sql(dialect="postgres", comments=False) == right_ast.sql(
        dialect="postgres", comments=False
    )


def _sandbox_detail(exc: SandboxError) -> str:
    return f"{type(exc).__name__}: {exc}"


def _equivalence_detail(result: EquivalenceResult) -> str:
    detail = (
        f"missing_in_candidate={result.missing_in_candidate}, "
        f"extra_in_candidate={result.extra_in_candidate}, "
        f"order_verified={result.order_verified}"
    )
    if result.warning:
        detail = f"{detail}, warning={result.warning}"
    if result.error_detail:
        detail = f"{detail}, error_detail={result.error_detail}"
    return detail


def _iteration_result(
    iteration_number: int,
    candidate: OptimizationCandidate,
    usage: LLMUsage,
    *,
    equivalence_passed: bool,
    performance_passed: bool,
    failure_code: FailureCode | None,
    feedback_detail: str,
    candidate_metrics: PlanMetrics | None,
) -> AuditIterationResult:
    return AuditIterationResult(
        iteration_number=iteration_number,
        candidate_sql=candidate.candidate_sql,
        proposed_indexes=list(candidate.proposed_indexes),
        explanation=candidate.explanation,
        equivalence_passed=equivalence_passed,
        performance_passed=performance_passed,
        failure_code=failure_code,
        feedback_detail=feedback_detail,
        candidate_metrics=candidate_metrics,
        prompt_tokens=usage.prompt_tokens,
        completion_tokens=usage.completion_tokens,
        latency_ms=usage.latency_ms,
    )


class AuditOrchestrator:
    """Runs the fixed audit graph and persists every stage incrementally."""

    def __init__(
        self,
        provider: LLMProvider,
        executor: SandboxQueryExecutor,
        repository: AuditRepository,
        settings: Settings,
        logger: logging.Logger | None = None,
    ) -> None:
        self._provider = provider
        self._executor = executor
        self._repository = repository
        self._settings = settings
        self._logger = logger if logger is not None else logging.getLogger(_LOGGER_NAME)

    def run(
        self,
        sql: str,
        *,
        max_iterations: int | None = None,
        allow_index_advisory: bool = True,
        max_tokens_per_run: int | None = None,
        max_cost_usd: Decimal | None = None,
    ) -> AuditResult:
        requested_iterations = (
            self._settings.max_iterations if max_iterations is None else max_iterations
        )
        state = _RunState(run_id=uuid4(), original_sql=sql)
        budget = BudgetTracker(
            max_tokens=(
                max_tokens_per_run
                if max_tokens_per_run is not None
                else self._settings.max_tokens_per_run
            ),
            max_cost_usd=(
                max_cost_usd if max_cost_usd is not None else self._settings.max_cost_usd
            ),
        )
        deadline = time.monotonic() + self._settings.run_timeout_s
        try:
            self._execute(
                state,
                budget,
                deadline,
                clamp_max_iterations(requested_iterations),
                allow_index_advisory,
            )
        except _BudgetExceeded:
            state.status = AuditStatus.BUDGET_EXCEEDED
        except _PersistentTimeout:
            state.status = AuditStatus.UNRECOVERABLE_ERROR
            state.error_message = "persistent sandbox timeout"
        except _RunTimeout:
            state.status = AuditStatus.UNRECOVERABLE_ERROR
            state.error_message = "run deadline exceeded"
        except LLMProviderError as exc:
            state.status = AuditStatus.UNRECOVERABLE_ERROR
            state.error_message = str(exc)
        except SandboxError as exc:
            state.status = AuditStatus.UNRECOVERABLE_ERROR
            state.error_message = f"{exc.failure_code.value}: sandbox failure"
        except Exception as exc:
            state.status = AuditStatus.FAILED
            state.error_message = type(exc).__name__
        self._persist(state)
        self._log(state, "FINAL", status=state.status.value)
        return self._result(state)

    def _execute(
        self,
        state: _RunState,
        budget: BudgetTracker,
        deadline: float,
        max_iterations: int,
        allow_index_advisory: bool,
    ) -> None:
        self._check_deadline(deadline)
        guard = validate_input_sql(state.original_sql)
        if not guard.ok:
            failure_code = guard.failure_code or FailureCode.POLICY_VIOLATION
            state.status = AuditStatus.REJECTED
            state.route = RouteDecision.REJECTED_UNSAFE
            state.error_message = f"{failure_code.value}: {guard.detail}"
            self._log(state, "SQL_GUARD", status=failure_code.value)
            self._persist(state)
            return
        self._log(state, "SQL_GUARD", status="ok")
        self._persist(state)
        allowed_refs = {(ref.schema, ref.name) for ref in guard.table_refs}

        self._check_deadline(deadline)
        baseline = self._executor.measure_explain(state.original_sql)
        state.baseline_metrics = baseline
        if is_trivial_plan(baseline):
            state.status = AuditStatus.TRIVIAL_PASS
            state.route = RouteDecision.TRIVIAL_PASS
            self._log(state, "BASELINE_EXPLAIN", status=AuditStatus.TRIVIAL_PASS.value)
            self._persist(state)
            return
        self._log(state, "BASELINE_EXPLAIN", status="ok")
        self._persist(state)

        self._check_deadline(deadline)
        schema = self._executor.introspect_tables(guard.tables)
        self._log(state, "SCHEMA_INTROSPECTION", status="ok")

        self._check_deadline(deadline)
        self._require_budget(budget)
        classification = self._provider.classify_route(state.original_sql, schema)
        budget, _ = self._consume_usage(state, budget, "LLM_ROUTER")
        route = classification.route if allow_index_advisory else RouteDecision.REWRITE_ONLY
        state.route = route
        self._persist(state)

        self._check_deadline(deadline)
        self._require_budget(budget)
        diagnosis = self._provider.diagnose(state.original_sql, schema, baseline)
        budget, _ = self._consume_usage(state, budget, "LLM_DIAGNOSIS")
        self._persist(state)

        feedback_history: list[EvaluationFeedback] = []
        valid_candidates: list[tuple[OptimizationCandidate, PlanMetrics]] = []
        consecutive_timeouts = 0

        for iteration_number in range(1, max_iterations + 1):
            self._check_deadline(deadline)
            self._require_budget(budget)
            candidate = self._provider.synthesize(
                state.original_sql,
                schema,
                diagnosis,
                route,
                feedback_history,
            )
            budget, usage = self._consume_usage(
                state, budget, "LLM_SYNTHESIS", iteration=iteration_number
            )

            gate_failure = _ast_policy_failure(candidate, guard.tables, allowed_refs, route)
            if gate_failure is not None:
                failure_code, detail = gate_failure
                consecutive_timeouts = 0
                feedback_history.append(
                    EvaluationFeedback(passed=False, failure_code=failure_code, detail=detail)
                )
                self._log(
                    state,
                    "GATE_AST_POLICY",
                    status=failure_code.value,
                    iteration=iteration_number,
                )
                self._record_iteration(
                    state,
                    _iteration_result(
                        iteration_number,
                        candidate,
                        usage,
                        equivalence_passed=False,
                        performance_passed=False,
                        failure_code=failure_code,
                        feedback_detail=detail,
                        candidate_metrics=None,
                    ),
                )
                continue
            self._log(state, "GATE_AST_POLICY", status="passed", iteration=iteration_number)

            self._check_deadline(deadline)
            try:
                equivalence = self._executor.check_equivalence(
                    state.original_sql,
                    candidate.candidate_sql,
                    candidate.proposed_indexes,
                    guard.has_top_level_order_by,
                )
            except SandboxError as exc:
                failure_code = exc.failure_code
                consecutive_timeouts = (
                    consecutive_timeouts + 1 if isinstance(exc, SandboxTimeoutError) else 0
                )
                detail = _sandbox_detail(exc)
                feedback_history.append(
                    EvaluationFeedback(passed=False, failure_code=failure_code, detail=detail)
                )
                self._log(
                    state,
                    "GATE_EQUIVALENCE",
                    status=failure_code.value,
                    iteration=iteration_number,
                )
                self._record_iteration(
                    state,
                    _iteration_result(
                        iteration_number,
                        candidate,
                        usage,
                        equivalence_passed=False,
                        performance_passed=False,
                        failure_code=failure_code,
                        feedback_detail=detail,
                        candidate_metrics=None,
                    ),
                )
                if isinstance(exc, SandboxTimeoutError) and consecutive_timeouts >= 2:
                    raise _PersistentTimeout from exc
                continue

            if not equivalence.is_equivalent:
                detail = _equivalence_detail(equivalence)
                consecutive_timeouts = 0
                feedback_history.append(
                    EvaluationFeedback(
                        passed=False,
                        failure_code=FailureCode.SEMANTIC_MISMATCH,
                        detail=detail,
                    )
                )
                self._log(
                    state,
                    "GATE_EQUIVALENCE",
                    status=FailureCode.SEMANTIC_MISMATCH.value,
                    iteration=iteration_number,
                )
                self._record_iteration(
                    state,
                    _iteration_result(
                        iteration_number,
                        candidate,
                        usage,
                        equivalence_passed=False,
                        performance_passed=False,
                        failure_code=FailureCode.SEMANTIC_MISMATCH,
                        feedback_detail=detail,
                        candidate_metrics=None,
                    ),
                )
                continue
            self._log(state, "GATE_EQUIVALENCE", status="passed", iteration=iteration_number)

            self._check_deadline(deadline)
            try:
                candidate_metrics = self._executor.measure_explain(
                    candidate.candidate_sql, candidate.proposed_indexes
                )
            except SandboxError as exc:
                failure_code = exc.failure_code
                consecutive_timeouts = (
                    consecutive_timeouts + 1 if isinstance(exc, SandboxTimeoutError) else 0
                )
                detail = _sandbox_detail(exc)
                feedback_history.append(
                    EvaluationFeedback(passed=False, failure_code=failure_code, detail=detail)
                )
                self._log(
                    state,
                    "GATE_PERFORMANCE",
                    status=failure_code.value,
                    iteration=iteration_number,
                )
                self._record_iteration(
                    state,
                    _iteration_result(
                        iteration_number,
                        candidate,
                        usage,
                        equivalence_passed=True,
                        performance_passed=False,
                        failure_code=failure_code,
                        feedback_detail=detail,
                        candidate_metrics=None,
                    ),
                )
                if isinstance(exc, SandboxTimeoutError) and consecutive_timeouts >= 2:
                    raise _PersistentTimeout from exc
                continue

            consecutive_timeouts = 0
            feedback = evaluate_performance(baseline, candidate_metrics)
            performance_status = (
                "passed"
                if feedback.passed
                else feedback.failure_code.value
                if feedback.failure_code
                else "failed"
            )
            self._log(
                state,
                "GATE_PERFORMANCE",
                status=performance_status,
                iteration=iteration_number,
            )
            self._record_iteration(
                state,
                _iteration_result(
                    iteration_number,
                    candidate,
                    usage,
                    equivalence_passed=True,
                    performance_passed=feedback.passed,
                    failure_code=feedback.failure_code,
                    feedback_detail=feedback.detail,
                    candidate_metrics=candidate_metrics,
                ),
            )
            if feedback.passed:
                if not candidate.proposed_indexes and _ast_equivalent(
                    candidate.candidate_sql, state.original_sql
                ):
                    feedback_history.append(
                        EvaluationFeedback(
                            passed=False,
                            failure_code=FailureCode.INSUFFICIENT_GAIN,
                            detail="candidate is AST-equivalent to the original SQL",
                        )
                    )
                    continue
                state.status = AuditStatus.ACCEPTED
                state.best_candidate_sql = candidate.candidate_sql
                state.best_proposed_indexes = list(candidate.proposed_indexes)
                state.best_metrics = candidate_metrics
                state.buffer_reduction_pct = feedback.buffer_reduction_pct
                state.time_reduction_pct = feedback.time_reduction_pct
                self._persist(state)
                break
            if not _ast_equivalent(candidate.candidate_sql, state.original_sql):
                valid_candidates.append((candidate, candidate_metrics))
            feedback_history.append(feedback)
        else:
            best = select_best_candidate(baseline, [metrics for _, metrics in valid_candidates])
            if best is None:
                state.status = AuditStatus.NO_IMPROVEMENT_FOUND
            else:
                best_candidate = next(
                    candidate for candidate, metrics in valid_candidates if metrics is best
                )
                best_feedback = evaluate_performance(baseline, best)
                state.status = AuditStatus.PARTIAL_IMPROVEMENT
                state.best_candidate_sql = best_candidate.candidate_sql
                state.best_proposed_indexes = list(best_candidate.proposed_indexes)
                state.best_metrics = best
                state.buffer_reduction_pct = best_feedback.buffer_reduction_pct
                state.time_reduction_pct = best_feedback.time_reduction_pct
            self._persist(state)

    def _check_deadline(self, deadline: float) -> None:
        if time.monotonic() >= deadline:
            raise _RunTimeout

    @staticmethod
    def _require_budget(budget: BudgetTracker) -> None:
        if budget.remaining_tokens <= 0 or budget.remaining_cost_usd <= 0:
            raise _BudgetExceeded

    def _consume_usage(
        self,
        state: _RunState,
        budget: BudgetTracker,
        phase: str,
        *,
        iteration: int | None = None,
    ) -> tuple[BudgetTracker, LLMUsage]:
        usage = self._provider.last_usage
        if usage is None:
            raise LLMProviderError(f"{phase}: provider did not report usage")
        budget = budget.charge(usage.prompt_tokens, usage.completion_tokens, usage.cost_usd)
        state.total_prompt_tokens += usage.prompt_tokens
        state.total_completion_tokens += usage.completion_tokens
        state.estimated_cost_usd += usage.cost_usd
        state.total_latency_ms += usage.latency_ms
        self._log(state, phase, status="ok", usage=usage, iteration=iteration)
        if budget.used_tokens > budget.max_tokens or budget.used_cost_usd > budget.max_cost_usd:
            raise _BudgetExceeded
        return budget, usage

    def _record_iteration(self, state: _RunState, iteration: AuditIterationResult) -> None:
        state.iterations.append(iteration)
        self._repository.save_iteration(
            state.run_id,
            {
                "iteration_number": iteration.iteration_number,
                "candidate_sql": iteration.candidate_sql,
                "proposed_indexes": list(iteration.proposed_indexes),
                "explanation": iteration.explanation,
                "equivalence_passed": iteration.equivalence_passed,
                "performance_passed": iteration.performance_passed,
                "failure_code": (iteration.failure_code.value if iteration.failure_code else ""),
                "feedback_detail": iteration.feedback_detail,
                "candidate_metrics": (
                    iteration.candidate_metrics.model_dump()
                    if iteration.candidate_metrics is not None
                    else None
                ),
                "prompt_tokens": iteration.prompt_tokens,
                "completion_tokens": iteration.completion_tokens,
                "latency_ms": iteration.latency_ms,
            },
        )
        self._persist(state)

    def _persist(self, state: _RunState) -> None:
        self._repository.save_run(
            {
                "id": state.run_id,
                "original_sql": state.original_sql,
                "route": state.route.value if state.route is not None else "",
                "status": state.status.value,
                "baseline_metrics": (
                    state.baseline_metrics.model_dump()
                    if state.baseline_metrics is not None
                    else None
                ),
                "best_candidate_sql": state.best_candidate_sql,
                "best_proposed_indexes": list(state.best_proposed_indexes),
                "best_metrics": (
                    state.best_metrics.model_dump() if state.best_metrics is not None else None
                ),
                "buffer_reduction_pct": state.buffer_reduction_pct,
                "time_reduction_pct": state.time_reduction_pct,
                "total_prompt_tokens": state.total_prompt_tokens,
                "total_completion_tokens": state.total_completion_tokens,
                "estimated_cost_usd": state.estimated_cost_usd,
                "total_latency_ms": state.total_latency_ms,
                "error_message": state.error_message,
            }
        )

    @staticmethod
    def _result(state: _RunState) -> AuditResult:
        return AuditResult(
            run_id=state.run_id,
            status=state.status,
            route=state.route,
            original_sql=state.original_sql,
            baseline_metrics=state.baseline_metrics,
            best_candidate_sql=state.best_candidate_sql,
            best_proposed_indexes=list(state.best_proposed_indexes),
            best_metrics=state.best_metrics,
            buffer_reduction_pct=state.buffer_reduction_pct,
            time_reduction_pct=state.time_reduction_pct,
            total_prompt_tokens=state.total_prompt_tokens,
            total_completion_tokens=state.total_completion_tokens,
            estimated_cost_usd=state.estimated_cost_usd,
            total_latency_ms=state.total_latency_ms,
            error_message=state.error_message,
            iterations=list(state.iterations),
        )

    def _log(
        self,
        state: _RunState,
        phase: str,
        *,
        status: str,
        usage: LLMUsage | None = None,
        iteration: int | None = None,
    ) -> None:
        payload: dict[str, object] = {
            "run_id": str(state.run_id),
            "phase": phase,
            "status": status,
        }
        if usage is not None:
            payload["model"] = usage.model
            payload["prompt_tokens"] = usage.prompt_tokens
            payload["completion_tokens"] = usage.completion_tokens
            payload["latency_ms"] = usage.latency_ms
            payload["cost_usd"] = str(usage.cost_usd)
        if iteration is not None:
            payload["iteration"] = iteration
        self._logger.info(json.dumps(payload))
