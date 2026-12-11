"""Dashboard admin registrations."""

from django.contrib import admin
from django.http import HttpRequest
from unfold.admin import ModelAdmin

from .models import SystemSettings


@admin.register(SystemSettings)
class SystemSettingsAdmin(ModelAdmin):
    list_display = (
        "id",
        "router_model",
        "diagnosis_model",
        "synthesis_model",
        "llm_base_url",
        "max_iterations",
        "max_tokens_per_run",
        "max_cost_usd",
        "llm_timeout_s",
        "run_timeout_s",
        "sandbox_statement_timeout_ms",
        "sandbox_index_timeout_ms",
        "updated_at",
    )

    def has_add_permission(self, request: HttpRequest, obj: object | None = None) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: object | None = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: object | None = None) -> bool:
        return False
