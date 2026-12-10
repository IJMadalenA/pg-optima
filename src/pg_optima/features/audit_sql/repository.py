from collections.abc import Mapping
from uuid import UUID

from pg_optima.features.audit_sql.models import AuditIteration, AuditRun

_RUN_FIELDS = frozenset(
    {
        "original_sql",
        "route",
        "status",
        "baseline_metrics",
        "best_candidate_sql",
        "best_proposed_indexes",
        "best_metrics",
        "buffer_reduction_pct",
        "time_reduction_pct",
        "total_prompt_tokens",
        "total_completion_tokens",
        "estimated_cost_usd",
        "total_latency_ms",
        "error_message",
    }
)

_ITERATION_FIELDS = frozenset(
    {
        "iteration_number",
        "candidate_sql",
        "proposed_indexes",
        "explanation",
        "equivalence_passed",
        "performance_passed",
        "failure_code",
        "feedback_detail",
        "candidate_metrics",
        "prompt_tokens",
        "completion_tokens",
        "latency_ms",
    }
)


def _defaults(mapping: Mapping[str, object], fields: frozenset[str]) -> dict[str, object]:
    return {key: value for key, value in mapping.items() if key in fields}


class DjangoAuditRepository:
    """Django ORM implementation of ``AuditRepository`` with upsert semantics."""

    def save_run(self, run: Mapping[str, object]) -> None:
        run_id = run.get("id")
        if run_id is None:
            raise ValueError("run mapping requires 'id'")
        AuditRun.objects.update_or_create(  # ty: ignore[missing-attribute]
            id=run_id, defaults=_defaults(run, _RUN_FIELDS)
        )

    def save_iteration(self, run_id: UUID, iteration: Mapping[str, object]) -> None:
        iteration_number = iteration.get("iteration_number")
        if iteration_number is None:
            raise ValueError("iteration mapping requires 'iteration_number'")
        defaults = _defaults(iteration, _ITERATION_FIELDS)
        defaults.pop("iteration_number")
        AuditIteration.objects.update_or_create(  # ty: ignore[missing-attribute]
            run_id=run_id, iteration_number=iteration_number, defaults=defaults
        )

    def list_runs(
        self,
        *,
        limit: int,
        offset: int,
        status: str | None = None,
        route: str | None = None,
    ) -> tuple[list[Mapping[str, object]], int]:
        queryset = AuditRun.objects.all()  # ty: ignore[missing-attribute]
        if status is not None:
            queryset = queryset.filter(status=status)
        if route is not None:
            queryset = queryset.filter(route=route)
        total = queryset.count()
        runs = queryset.order_by("-created_at")[offset : offset + limit]
        items: list[Mapping[str, object]] = [
            {
                "id": run.id,
                "original_sql": run.original_sql,
                "route": run.route,
                "status": run.status,
                "created_at": run.created_at,
                "estimated_cost_usd": run.estimated_cost_usd,
            }
            for run in runs
        ]
        return items, total

    def get_run(self, run_id: UUID) -> Mapping[str, object] | None:
        run = AuditRun.objects.filter(pk=run_id).first()  # ty: ignore[missing-attribute]
        if run is None:
            return None
        return {
            "id": run.id,
            "original_sql": run.original_sql,
            "route": run.route,
            "status": run.status,
            "baseline_metrics": run.baseline_metrics,
            "best_candidate_sql": run.best_candidate_sql,
            "best_proposed_indexes": run.best_proposed_indexes,
            "best_metrics": run.best_metrics,
            "buffer_reduction_pct": run.buffer_reduction_pct,
            "time_reduction_pct": run.time_reduction_pct,
            "total_prompt_tokens": run.total_prompt_tokens,
            "total_completion_tokens": run.total_completion_tokens,
            "estimated_cost_usd": run.estimated_cost_usd,
            "total_latency_ms": run.total_latency_ms,
            "error_message": run.error_message,
            "created_at": run.created_at,
            "iterations": [
                {
                    "id": iteration.id,
                    "run_id": iteration.run_id,
                    "iteration_number": iteration.iteration_number,
                    "candidate_sql": iteration.candidate_sql,
                    "proposed_indexes": iteration.proposed_indexes,
                    "explanation": iteration.explanation,
                    "equivalence_passed": iteration.equivalence_passed,
                    "performance_passed": iteration.performance_passed,
                    "failure_code": iteration.failure_code,
                    "feedback_detail": iteration.feedback_detail,
                    "candidate_metrics": iteration.candidate_metrics,
                    "prompt_tokens": iteration.prompt_tokens,
                    "completion_tokens": iteration.completion_tokens,
                    "latency_ms": iteration.latency_ms,
                    "created_at": iteration.created_at,
                }
                for iteration in run.iterations.order_by("iteration_number")
            ],
        }
