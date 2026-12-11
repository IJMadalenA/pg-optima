"""Acceptance tests for Task 6: read-only admin registrations and Unfold navigation.

The audit models are not registered yet and the Unfold sidebar navigation is
empty, so these tests fail on assertions (missing registry entries, permissions
that still default to ``True`` and missing sidebar links), never on imports or
collection errors.
"""

from typing import Any, cast

import pytest
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import GroupAdmin as DjangoGroupAdmin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.models import Group, User
from django.test import RequestFactory
from django.urls import NoReverseMatch, reverse
from unfold.admin import ModelAdmin as UnfoldModelAdmin
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

from pg_optima.features.audit_sql.models import AuditIteration, AuditRun
from pg_optima.features.dashboard.admin import SystemSettingsAdmin
from pg_optima.features.dashboard.models import SystemSettings

pytestmark = [pytest.mark.integration, pytest.mark.django_db]

ADMIN_NAV_LINKS = (
    "/dashboard/",
    "/dashboard/runs/",
    "/dashboard/errors/",
    "/dashboard/schema/",
    "/dashboard/settings/",
    "/admin/",
)

READ_ONLY_PERMISSIONS = (
    "has_add_permission",
    "has_change_permission",
    "has_delete_permission",
)


@pytest.fixture
def superuser() -> Any:
    return get_user_model().objects.create_superuser(
        username="admin@example.com",
        email="admin@example.com",
        password="pw-test",
    )


@pytest.fixture
def admin_client(client: Any, superuser: Any) -> Any:
    client.force_login(superuser)
    return client


@pytest.fixture
def admin_request(superuser: Any) -> Any:
    request = RequestFactory().get("/admin/")
    request.user = superuser
    return request


@pytest.fixture
def audit_run() -> Any:
    return cast(Any, AuditRun).objects.create(
        original_sql="SELECT 1",
        status="accepted",
        route="rewrite_only",
    )


@pytest.fixture
def audit_iteration(audit_run: Any) -> Any:
    return cast(Any, AuditIteration).objects.create(
        run=audit_run,
        iteration_number=1,
        candidate_sql="SELECT 1",
        explanation="baseline candidate",
    )


def _model_admin(model: Any) -> Any:
    assert model in admin.site._registry, f"{model.__name__} is not registered in the admin site"
    return admin.site._registry[model]


def _admin_url(model: Any, action: str, *args: Any) -> str:
    _model_admin(model)
    name = f"admin:{model._meta.app_label}_{model._meta.model_name}_{action}"
    try:
        return reverse(name, args=args)
    except NoReverseMatch:
        pytest.fail(f"admin URL {name!r} is not registered")


def _row_values(model: Any, pk: Any) -> dict[str, Any]:
    return model.objects.values().get(pk=pk)


def test_staff_superuser_can_open_admin_index(admin_client: Any, superuser: Any) -> None:
    assert superuser.is_staff is True
    assert superuser.is_superuser is True

    response = admin_client.get("/admin/")

    assert response.status_code == 200


@pytest.mark.parametrize(
    "model",
    [AuditRun, AuditIteration],
    ids=["audit-run", "audit-iteration"],
)
def test_audit_admin_is_registered_read_only(model: Any, admin_request: Any) -> None:
    model_admin = _model_admin(model)

    for permission in READ_ONLY_PERMISSIONS:
        allowed = getattr(model_admin, permission)(admin_request)
        assert allowed is False, (
            f"{model.__name__}Admin.{permission} must be False, got {allowed!r}"
        )


def test_system_settings_admin_is_registered_read_only(admin_request: Any) -> None:
    model_admin = _model_admin(SystemSettings)

    for permission in READ_ONLY_PERMISSIONS:
        allowed = getattr(model_admin, permission)(admin_request)
        assert allowed is False, f"SystemSettingsAdmin.{permission} must be False, got {allowed!r}"


@pytest.mark.parametrize(
    ("model", "expected_path"),
    [
        (AuditRun, "/admin/audit_sql/auditrun/"),
        (AuditIteration, "/admin/audit_sql/audititeration/"),
        (SystemSettings, "/admin/dashboard/systemsettings/"),
    ],
    ids=["audit-run", "audit-iteration", "system-settings"],
)
def test_admin_changelist_pages_load(model: Any, expected_path: str, admin_client: Any) -> None:
    url = _admin_url(model, "changelist")

    assert url == expected_path

    response = admin_client.get(url)

    assert response.status_code == 200


def test_audit_run_admin_blocks_add(admin_client: Any) -> None:
    before = cast(Any, AuditRun).objects.count()

    response = admin_client.post(
        _admin_url(AuditRun, "add"),
        {
            "original_sql": "SELECT 2",
            "status": "accepted",
            "route": "rewrite_only",
        },
    )

    assert response.status_code in (403, 302)
    assert cast(Any, AuditRun).objects.count() == before


def test_audit_run_admin_blocks_change(admin_client: Any, audit_run: Any) -> None:
    url = _admin_url(AuditRun, "change", audit_run.pk)
    before = _row_values(AuditRun, audit_run.pk)

    response = admin_client.post(
        url,
        {
            "original_sql": "SELECT 999",
            "status": "rejected",
            "route": "rewrite_only",
        },
    )

    assert response.status_code in (403, 302)
    assert _row_values(AuditRun, audit_run.pk) == before


def test_audit_run_admin_blocks_delete(admin_client: Any, audit_run: Any) -> None:
    response = admin_client.post(
        _admin_url(AuditRun, "delete", audit_run.pk),
        {"post": "yes"},
    )

    assert response.status_code in (403, 302)
    assert cast(Any, AuditRun).objects.filter(pk=audit_run.pk).exists()


def test_audit_iteration_admin_blocks_add(admin_client: Any, audit_run: Any) -> None:
    before = cast(Any, AuditIteration).objects.count()

    response = admin_client.post(
        _admin_url(AuditIteration, "add"),
        {
            "run": str(audit_run.pk),
            "iteration_number": "2",
            "candidate_sql": "SELECT 2",
            "explanation": "candidate explanation",
        },
    )

    assert response.status_code in (403, 302)
    assert cast(Any, AuditIteration).objects.count() == before


def test_audit_iteration_admin_blocks_change(admin_client: Any, audit_iteration: Any) -> None:
    url = _admin_url(AuditIteration, "change", audit_iteration.pk)
    before = _row_values(AuditIteration, audit_iteration.pk)

    response = admin_client.post(
        url,
        {
            "run": str(audit_iteration.run_id),
            "iteration_number": "3",
            "candidate_sql": "SELECT 999",
            "explanation": "changed explanation",
        },
    )

    assert response.status_code in (403, 302)
    assert _row_values(AuditIteration, audit_iteration.pk) == before


def test_audit_iteration_admin_blocks_delete(admin_client: Any, audit_iteration: Any) -> None:
    response = admin_client.post(
        _admin_url(AuditIteration, "delete", audit_iteration.pk),
        {"post": "yes"},
    )

    assert response.status_code in (403, 302)
    assert cast(Any, AuditIteration).objects.filter(pk=audit_iteration.pk).exists()


def test_admin_index_exposes_dashboard_navigation(admin_client: Any) -> None:
    response = admin_client.get("/admin/")

    assert response.status_code == 200

    html = response.content.decode()
    missing = [path for path in ADMIN_NAV_LINKS if f'href="{path}"' not in html]
    assert missing == [], f"admin sidebar is missing links: {missing}"


def test_authenticated_non_staff_cannot_open_admin_index(client: Any) -> None:
    user = get_user_model().objects.create_user(
        username="user@example.com",
        password="pw-test",
        is_staff=False,
    )
    client.force_login(user)

    response = client.get("/admin/")

    assert response.status_code in (302, 403)


def test_system_settings_link_is_visible_on_admin_index(admin_client: Any) -> None:
    expected_url = _admin_url(SystemSettings, "changelist")

    response = admin_client.get("/admin/")

    assert response.status_code == 200
    assert f'href="{expected_url}"' in response.content.decode()


def test_system_settings_admin_uses_unfold() -> None:
    assert issubclass(SystemSettingsAdmin, UnfoldModelAdmin)


def test_user_and_group_admin_use_unfold() -> None:
    user_admin = _model_admin(User)
    group_admin = _model_admin(Group)

    assert isinstance(user_admin, UnfoldModelAdmin)
    assert isinstance(user_admin, DjangoUserAdmin)
    assert isinstance(group_admin, UnfoldModelAdmin)
    assert isinstance(group_admin, DjangoGroupAdmin)


def test_user_admin_uses_unfold_password_forms() -> None:
    user_admin_class = type(_model_admin(User))

    assert user_admin_class.form is UserChangeForm
    assert user_admin_class.add_form is UserCreationForm
    assert user_admin_class.change_password_form is AdminPasswordChangeForm


def test_audit_run_admin_uses_unfold_display_config(audit_run: Any) -> None:
    model_admin = _model_admin(AuditRun)

    for name in ("status_label", "route_label"):
        assert name in model_admin.list_display, f"AuditRunAdmin.list_display is missing {name}"
        assert callable(getattr(model_admin, name, None)), f"AuditRunAdmin.{name} must be callable"

    assert model_admin.status_label(audit_run) == audit_run.status
    assert model_admin.route_label(audit_run) == audit_run.route

    options = getattr(model_admin, "list_filter_options", {})
    for field in ("status", "route"):
        field_options = options.get(field, {})
        assert field_options.get("horizontal") is True, (
            f"list_filter_options[{field!r}] must set horizontal=True, got {field_options!r}"
        )


def test_audit_iteration_admin_uses_select_related() -> None:
    model_admin = _model_admin(AuditIteration)

    assert model_admin.list_select_related == ("run",)


@pytest.mark.parametrize("path", ["/admin/auth/user/", "/admin/auth/group/"])
def test_staff_superuser_can_open_auth_admin_pages(admin_client: Any, path: str) -> None:
    response = admin_client.get(path)

    assert response.status_code == 200


def test_staff_superuser_can_open_user_password_change(admin_client: Any, superuser: Any) -> None:
    url = reverse("admin:auth_user_password_change", args=[superuser.pk])

    response = admin_client.get(url)

    assert response.status_code == 200


@pytest.mark.parametrize("path", ["/admin/auth/user/", "/admin/auth/group/"])
def test_anonymous_auth_admin_pages_redirect_to_login(client: Any, path: str) -> None:
    response = client.get(path)

    assert response.status_code == 302
    assert "/admin/login/" in response["Location"]


def test_anonymous_user_password_change_redirects_to_login(client: Any, superuser: Any) -> None:
    url = reverse("admin:auth_user_password_change", args=[superuser.pk])

    response = client.get(url)

    assert response.status_code == 302
    assert "/admin/login/" in response["Location"]
