"""Dashboard queries and settings resolution."""

import difflib
from datetime import timedelta
from decimal import Decimal
from typing import Any

from django.db import OperationalError, ProgrammingError
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from pg_optima.config.env import Settings, get_settings
from pg_optima.core.contracts import AuditStatus
from pg_optima.features.audit_sql.models import AuditIteration, AuditRun

from .models import SystemSettings

ACCEPTED_STATUSES = (AuditStatus.ACCEPTED.value, AuditStatus.PARTIAL_IMPROVEMENT.value)
FAILED_STATUSES = (AuditStatus.FAILED.value, AuditStatus.UNRECOVERABLE_ERROR.value)


def effective_settings() -> Settings:
    base = get_settings()
    try:
        row = SystemSettings.objects.filter(pk=1).first()  # ty: ignore[missing-attribute]
    except (OperationalError, ProgrammingError):
        return base
    if row is None:
        return base
    return base.model_copy(
        update={
            "llm_router_model": row.router_model,
            "llm_diagnosis_model": row.diagnosis_model,
            "llm_synthesis_model": row.synthesis_model,
            "llm_base_url": row.llm_base_url,
            "max_iterations": row.max_iterations,
            "max_tokens_per_run": row.max_tokens_per_run,
            "max_cost_usd": row.max_cost_usd,
            "llm_timeout_s": row.llm_timeout_s,
            "run_timeout_s": row.run_timeout_s,
            "sandbox_statement_timeout_ms": row.sandbox_statement_timeout_ms,
            "sandbox_index_timeout_ms": row.sandbox_index_timeout_ms,
        }
    )


def dashboard_summary(days: int = 14) -> dict[str, Any]:
    window_start = timezone.localdate() - timedelta(days=days - 1)
    runs = AuditRun.objects.filter(created_at__date__gte=window_start)  # ty: ignore[missing-attribute]

    aggregates = runs.aggregate(
        cost_usd=Sum("estimated_cost_usd"),
        prompt_tokens=Sum("total_prompt_tokens"),
        completion_tokens=Sum("total_completion_tokens"),
    )
    totals = {
        "runs": runs.count(),
        "accepted": runs.filter(status__in=ACCEPTED_STATUSES).count(),
        "failed": runs.filter(status__in=FAILED_STATUSES).count(),
        "cost_usd": aggregates["cost_usd"] or Decimal("0"),
        "tokens": (aggregates["prompt_tokens"] or 0) + (aggregates["completion_tokens"] or 0),
    }

    trend = list(
        runs.annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(
            total=Count("id"),
            accepted=Count("id", filter=Q(status__in=ACCEPTED_STATUSES)),
            failed=Count("id", filter=Q(status__in=FAILED_STATUSES)),
        )
        .order_by("day")
    )
    status_counts = dict(runs.values_list("status").annotate(count=Count("status", distinct=True)))
    route_counts = dict(runs.exclude(route="").values_list("route").annotate(count=Count("id")))

    return {
        "totals": totals,
        "trend": trend,
        "status_counts": status_counts,
        "route_counts": route_counts,
        "recent_runs": list(runs.order_by("-created_at")[:10]),
    }


def top_slow_runs(limit: int = 5) -> list[AuditRun]:
    runs = AuditRun.objects.exclude(baseline_metrics=None).order_by("-created_at")[:1000]  # ty: ignore[missing-attribute]
    ordered = sorted(
        runs,
        key=lambda run: (run.baseline_metrics or {}).get("execution_time_ms", 0),
        reverse=True,
    )
    return ordered[:limit]


def run_metrics(run: AuditRun) -> dict[str, Any]:
    return {
        "baseline": run.baseline_metrics,
        "best": run.best_metrics,
        "buffer_reduction_pct": run.buffer_reduction_pct,
        "time_reduction_pct": run.time_reduction_pct,
    }


def error_rows() -> dict[str, Any]:
    runs = AuditRun.objects.filter(status__in=FAILED_STATUSES).order_by("-created_at")  # ty: ignore[missing-attribute]
    iterations = AuditIteration.objects.exclude(failure_code="").select_related("run")  # ty: ignore[missing-attribute]
    return {"runs": list(runs), "iterations": list(iterations)}


def sql_diff(original: str, candidate: str) -> list[str]:
    return list(difflib.unified_diff(original.splitlines(), candidate.splitlines(), lineterm=""))
