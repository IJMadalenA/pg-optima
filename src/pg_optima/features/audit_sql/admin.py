"""Read-only admin registrations for audit runs and iterations."""

from django.contrib import admin
from django.http import HttpRequest
from unfold.admin import ModelAdmin
from unfold.decorators import display

from pg_optima.core.contracts import AuditStatus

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
        "status_label",
        "route_label",
        "created_at",
        "estimated_cost_usd",
    )
    list_filter = ("status", "route", "created_at")
    list_filter_options = {
        "status": {"label": "Estado", "horizontal": True},
        "route": {"label": "Ruta", "horizontal": True},
    }
    list_select_related = ()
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

    @display(
        description="Estado",
        label={
            AuditStatus.ACCEPTED.value: "success",
            AuditStatus.PARTIAL_IMPROVEMENT.value: "warning",
            AuditStatus.REJECTED.value: "danger",
            AuditStatus.BUDGET_EXCEEDED.value: "danger",
            AuditStatus.NO_IMPROVEMENT_FOUND.value: "info",
            AuditStatus.TRIVIAL_PASS.value: "info",
            AuditStatus.UNRECOVERABLE_ERROR.value: "danger",
            AuditStatus.FAILED.value: "danger",
        },
    )
    def status_label(self, obj: AuditRun) -> str:
        return obj.status

    @display(description="Ruta")
    def route_label(self, obj: AuditRun) -> str:
        return obj.route or "—"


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
    list_select_related = ("run",)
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
