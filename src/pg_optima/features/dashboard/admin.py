"""Dashboard admin registrations."""

from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin as BaseGroupAdmin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group, User
from django.http import HttpRequest
from unfold.admin import ModelAdmin
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

from .models import SystemSettings


admin.site.unregister(User)
admin.site.unregister(Group)


@admin.register(User)
class UserAdmin(BaseUserAdmin, ModelAdmin):
    form = UserChangeForm
    add_form = UserCreationForm
    change_password_form = AdminPasswordChangeForm


@admin.register(Group)
class GroupAdmin(BaseGroupAdmin, ModelAdmin):
    pass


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
