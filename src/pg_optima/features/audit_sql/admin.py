"""Read-only admin registrations for audit runs and iterations."""

from django.contrib import admin
from django.http import HttpRequest
from unfold.admin import ModelAdmin

from .models import AuditIteration, AuditRun


class _ReadOnlyAdmin(ModelAdmin):
    def has_add_permission(self, request: HttpRequest, obj: object | None = None) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: object | None = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: object | None = None) -> bool:
        return False


@admin.register(AuditRun)
class AuditRunAdmin(_ReadOnlyAdmin):
    list_display = (
        "id",
        "status",
        "route",
        "created_at",
        "estimated_cost_usd",
        "total_latency_ms",
    )
    list_filter = ("status", "route", "created_at")
    search_fields = ("original_sql", "id")
    ordering = ("-created_at",)
    readonly_fields = (
        "id",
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
        "created_at",
    )


@admin.register(AuditIteration)
class AuditIterationAdmin(_ReadOnlyAdmin):
    list_display = (
        "iteration_number",
        "run",
        "failure_code",
        "equivalence_passed",
        "performance_passed",
        "latency_ms",
    )
    list_filter = ("failure_code", "equivalence_passed", "performance_passed")
    search_fields = ("candidate_sql", "explanation")
    ordering = ("run", "iteration_number")
    readonly_fields = (
        "id",
        "run",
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
        "created_at",
    )
