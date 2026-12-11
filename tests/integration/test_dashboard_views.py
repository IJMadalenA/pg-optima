"""Acceptance tests for the Phase 6 dashboard views, templates and settings UI.

Task 4 ships the server-rendered dashboard pages. The routes and templates do
not exist yet, so these tests exercise only public URLs and assert observable
HTTP behavior. When a page is missing the failure is an assertion (404/302 or
missing content), never an import or collection error.
"""

import json
import subprocess
from datetime import timedelta
from decimal import Decimal
from typing import Any, cast
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from pg_optima.config.env import get_settings
from pg_optima.core.contracts import AuditStatus, RouteDecision
from pg_optima.features.audit_sql.models import AuditIteration, AuditRun
from pg_optima.features.dashboard.models import SystemSettings

pytestmark = [pytest.mark.integration, pytest.mark.django_db]

DASHBOARD_ROUTES = [
    "/dashboard/",
    "/dashboard/runs/",
    "/dashboard/runs/{run_id}/",
    "/dashboard/errors/",
    "/dashboard/schema/",
    "/dashboard/settings/",
]

SETTINGS_FIELDS = (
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
)

VALID_SETTINGS_DATA = {
    "router_model": "gpt-4o",
    "diagnosis_model": "gpt-4o-mini",
    "synthesis_model": "gpt-4o-mini",
    "llm_base_url": "http://127.0.0.1:9999/v1",
    "max_iterations": "1",
    "max_tokens_per_run": "1234",
    "max_cost_usd": "0.012345",
    "llm_timeout_s": "7.5",
    "run_timeout_s": "11",
    "sandbox_statement_timeout_ms": "111",
    "sandbox_index_timeout_ms": "222",
}


def _login_staff(client: Any) -> None:
    user = get_user_model().objects.create_user(
        username=f"staff-{uuid4().hex[:8]}",
        password="pw-test",
        is_staff=True,
    )
    client.force_login(user)


def _make_run(**overrides: Any) -> AuditRun:
    values: dict[str, Any] = {
        "original_sql": "SELECT 1",
        "status": AuditStatus.ACCEPTED.value,
        "route": RouteDecision.REWRITE_ONLY.value,
    }
    values.update(overrides)
    return cast(Any, AuditRun).objects.create(**values)


def _make_iteration(run: AuditRun, **overrides: Any) -> AuditIteration:
    values: dict[str, Any] = {
        "run": run,
        "iteration_number": 1,
        "candidate_sql": "SELECT 1",
        "explanation": "candidate explanation",
    }
    values.update(overrides)
    return cast(Any, AuditIteration).objects.create(**values)


def _set_created_at(run: AuditRun, value: Any) -> None:
    cast(Any, AuditRun).objects.filter(pk=run.pk).update(created_at=value)


def _body(response: Any) -> str:
    return response.content.decode()


def _cell_content(cell: Any) -> Any:
    if isinstance(cell, dict):
        assert "content" in cell, f"table cell dict is missing 'content': {cell!r}"
        return cell["content"]
    return cell


def _page_pks(response: Any) -> set[Any]:
    assert response.context is not None
    page_obj = response.context["page_obj"]
    return {obj.pk for obj in page_obj.object_list}


def _assert_unfold_shell(response: Any) -> None:
    assert response.status_code == 200, response.status_code
    template_names = [template.name for template in response.templates]
    assert "admin/base_site.html" in template_names or 'id="header"' in _body(response), (
        template_names
    )


@pytest.fixture
def dashboard_run() -> AuditRun:
    return _make_run()


@pytest.mark.parametrize("path", DASHBOARD_ROUTES)
def test_anonymous_dashboard_routes_redirect_to_admin_login(client: Any, path: str) -> None:
    response = client.get(path.format(run_id=uuid4()))

    assert response.status_code == 302
    assert "/admin/login/" in response["Location"]


@pytest.mark.parametrize("path", DASHBOARD_ROUTES)
def test_staff_can_open_dashboard_routes(client: Any, dashboard_run: AuditRun, path: str) -> None:
    _login_staff(client)

    response = client.get(path.format(run_id=dashboard_run.pk))

    assert response.status_code == 200


@pytest.mark.parametrize("path", DASHBOARD_ROUTES)
def test_staff_pages_use_the_unfold_shell(client: Any, dashboard_run: AuditRun, path: str) -> None:
    _login_staff(client)

    response = client.get(path.format(run_id=dashboard_run.pk))

    _assert_unfold_shell(response)


def test_home_shows_summary_statuses_and_navigation_links(client: Any) -> None:
    _login_staff(client)
    accepted = _make_run(status=AuditStatus.ACCEPTED.value)
    _make_run(status=AuditStatus.FAILED.value)
    _make_run(status=AuditStatus.PARTIAL_IMPROVEMENT.value)

    response = client.get("/dashboard/")

    assert response.status_code == 200
    assert response.context is not None
    assert "summary" in response.context
    summary = response.context["summary"]
    assert summary["totals"]["runs"] == 3
    assert summary["status_counts"][AuditStatus.ACCEPTED.value] == 1
    assert summary["status_counts"][AuditStatus.FAILED.value] == 1
    assert summary["status_counts"][AuditStatus.PARTIAL_IMPROVEMENT.value] == 1

    content = _body(response)
    lower = content.lower()
    assert AuditStatus.ACCEPTED.value in lower
    assert AuditStatus.FAILED.value in lower
    assert AuditStatus.PARTIAL_IMPROVEMENT.value in lower
    for link in (
        "/dashboard/runs/",
        "/dashboard/errors/",
        "/dashboard/schema/",
        "/dashboard/settings/",
    ):
        assert link in content
    assert f"/dashboard/runs/{accepted.pk}/" in content


def test_home_without_runs_shows_eval_command_and_empty_state(client: Any) -> None:
    _login_staff(client)

    response = client.get("/dashboard/")

    assert response.status_code == 200
    assert response.context is not None
    assert response.context["summary"]["totals"]["runs"] == 0
    content = _body(response)
    lower = content.lower()
    assert "pg-optima eval" in content
    assert any(
        phrase in lower
        for phrase in ("no hay runs", "no hay ejecuciones", "todavía no hay", "aún no hay")
    )


def test_runs_list_paginates_at_25_rows(client: Any) -> None:
    _login_staff(client)
    for index in range(30):
        _make_run(original_sql=f"SELECT {index}")

    first = client.get("/dashboard/runs/")
    second = client.get("/dashboard/runs/?page=2")

    assert first.status_code == 200
    assert first.context is not None
    page_obj = first.context["page_obj"]
    assert page_obj.paginator.count == 30
    assert len(page_obj.object_list) == 25
    assert page_obj.has_next()
    assert len(_page_pks(second)) == 5


def test_runs_list_filters_by_status(client: Any) -> None:
    _login_staff(client)
    failed = _make_run(status=AuditStatus.FAILED.value)
    accepted = _make_run(status=AuditStatus.ACCEPTED.value)

    response = client.get("/dashboard/runs/?status=failed")

    assert response.status_code == 200
    assert _page_pks(response) == {failed.pk}
    assert accepted.pk not in _page_pks(response)


def test_runs_list_filters_by_route(client: Any) -> None:
    _login_staff(client)
    rewrite = _make_run(route=RouteDecision.REWRITE_ONLY.value)
    advisory = _make_run(route=RouteDecision.INDEX_ADVISORY.value)

    response = client.get("/dashboard/runs/?route=rewrite_only")

    assert response.status_code == 200
    assert _page_pks(response) == {rewrite.pk}
    assert advisory.pk not in _page_pks(response)


def test_runs_list_searches_original_sql(client: Any) -> None:
    _login_staff(client)
    orders = _make_run(original_sql="SELECT * FROM orders")
    customers = _make_run(original_sql="SELECT * FROM customers")

    response = client.get("/dashboard/runs/?q=orders")

    assert response.status_code == 200
    assert _page_pks(response) == {orders.pk}
    assert customers.pk not in _page_pks(response)


def test_runs_list_filters_by_date_range(client: Any) -> None:
    _login_staff(client)
    now = timezone.now()
    old = _make_run(original_sql="SELECT old")
    middle = _make_run(original_sql="SELECT middle")
    recent = _make_run(original_sql="SELECT recent")
    _set_created_at(old, now - timedelta(days=20))
    _set_created_at(middle, now - timedelta(days=10))
    _set_created_at(recent, now - timedelta(days=1))
    middle_day = (now - timedelta(days=10)).date().isoformat()

    response = client.get(f"/dashboard/runs/?date_from={middle_day}&date_to={middle_day}")

    assert response.status_code == 200
    assert _page_pks(response) == {middle.pk}


def test_runs_list_filters_by_iteration_failure_code(client: Any) -> None:
    _login_staff(client)
    timed_out = _make_run(original_sql="SELECT timeout")
    syntax_error = _make_run(original_sql="SELECT syntax")
    _make_iteration(timed_out, iteration_number=1, failure_code="timeout")
    _make_iteration(syntax_error, iteration_number=1, failure_code="syntax_error")

    response = client.get("/dashboard/runs/?failure_code=timeout")

    assert response.status_code == 200
    assert _page_pks(response) == {timed_out.pk}
    assert syntax_error.pk not in _page_pks(response)


def test_runs_list_pagination_links_keep_active_filters(client: Any) -> None:
    _login_staff(client)
    for index in range(30):
        _make_run(status=AuditStatus.FAILED.value, original_sql=f"SELECT {index}")

    response = client.get("/dashboard/runs/?status=failed")

    assert response.status_code == 200
    content = _body(response)
    assert "page=2" in content
    assert "status=failed" in content


def test_run_detail_shows_sql_diff_metrics_indexes_and_iterations(client: Any) -> None:
    _login_staff(client)
    original_sql = "SELECT * FROM orders WHERE id = 1"
    candidate_sql = "SELECT id FROM orders WHERE id = 1"
    index_sql = "CREATE INDEX idx_orders_id ON orders (id)"
    run = _make_run(
        original_sql=original_sql,
        status=AuditStatus.PARTIAL_IMPROVEMENT.value,
        best_candidate_sql=candidate_sql,
        best_proposed_indexes=[index_sql],
        baseline_metrics={"execution_time_ms": 911, "shared_hit_blocks": 877},
        best_metrics={"execution_time_ms": 233, "shared_hit_blocks": 144},
        buffer_reduction_pct=83.6,
        time_reduction_pct=74.4,
    )
    _make_iteration(
        run,
        iteration_number=1,
        candidate_sql="SELECT id FROM orders WHERE id = 1",
        explanation="first attempt",
        failure_code="timeout",
        feedback_detail="candidate timed out after 30s",
    )
    _make_iteration(
        run,
        iteration_number=2,
        candidate_sql=candidate_sql,
        explanation="second attempt",
        equivalence_passed=True,
        performance_passed=True,
    )

    response = client.get(f"/dashboard/runs/{run.pk}/")

    assert response.status_code == 200
    content = _body(response)
    assert original_sql in content
    assert candidate_sql in content
    assert f"-{original_sql}" in content or f"- {original_sql}" in content
    assert f"+{candidate_sql}" in content or f"+ {candidate_sql}" in content
    for metric in ("911", "877", "233", "144"):
        assert metric in content
    assert index_sql in content
    assert "timeout" in content
    assert "candidate timed out after 30s" in content


def test_run_detail_returns_404_for_an_unknown_uuid(client: Any) -> None:
    _login_staff(client)

    response = client.get(f"/dashboard/runs/{uuid4()}/")

    assert response.status_code == 404


def test_run_detail_escapes_original_sql(client: Any) -> None:
    _login_staff(client)
    original_sql = "SELECT * FROM orders WHERE note = '<script>alert(1)</script>'"
    run = _make_run(original_sql=original_sql)

    response = client.get(f"/dashboard/runs/{run.pk}/")

    assert response.status_code == 200
    content = _body(response)
    assert "<script>alert(1)</script>" not in content
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in content


def test_errors_page_shows_persisted_failures_and_feedback(
    client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    _login_staff(client)
    failed = _make_run(
        status=AuditStatus.FAILED.value,
        original_sql="SELECT failed",
        error_message="sandbox connection refused",
    )
    unrecoverable = _make_run(
        status=AuditStatus.UNRECOVERABLE_ERROR.value,
        original_sql="SELECT unrecoverable",
        error_message="unexpected orchestrator crash",
    )
    iteration_run = _make_run(
        status=AuditStatus.ACCEPTED.value,
        original_sql="SELECT iteration",
    )
    _make_iteration(
        iteration_run,
        failure_code="policy_violation",
        feedback_detail="proposed index touches a forbidden table",
    )

    def _forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the errors page must only read persisted rows")

    monkeypatch.setattr(subprocess, "run", _forbidden)
    monkeypatch.setattr(subprocess, "Popen", _forbidden)

    response = client.get("/dashboard/errors/")

    assert response.status_code == 200
    content = _body(response)
    lower = content.lower()
    assert "failed" in lower
    assert "unrecoverable_error" in lower
    assert "sandbox connection refused" in content
    assert "unexpected orchestrator crash" in content
    assert "policy_violation" in content
    assert "proposed index touches a forbidden table" in content
    assert f"/dashboard/runs/{failed.pk}/" in content
    assert f"/dashboard/runs/{unrecoverable.pk}/" in content


def test_settings_page_renders_every_editable_field(client: Any) -> None:
    _login_staff(client)

    response = client.get("/dashboard/settings/")

    assert response.status_code == 200
    content = _body(response)
    for field in SETTINGS_FIELDS:
        assert f'name="{field}"' in content
    assert 'name="llm_api_key"' not in content


def test_settings_page_never_exposes_the_api_key(
    client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    _login_staff(client)
    monkeypatch.setenv("PGOPTIMA_LLM_API_KEY", "sk-test-secret")
    get_settings.cache_clear()
    try:
        response = client.get("/dashboard/settings/")
    finally:
        get_settings.cache_clear()

    assert response.status_code == 200
    content = _body(response)
    assert "sk-test-secret" not in content
    assert "PGOPTIMA_LLM_API_KEY" not in content
    assert "configurada" in content.lower()


def test_settings_valid_post_persists_the_row(client: Any) -> None:
    _login_staff(client)

    response = client.post("/dashboard/settings/", VALID_SETTINGS_DATA)

    assert response.status_code in (200, 302)
    row = cast(Any, SystemSettings).objects.get(pk=1)
    assert row.router_model == "gpt-4o"
    assert row.diagnosis_model == "gpt-4o-mini"
    assert row.synthesis_model == "gpt-4o-mini"
    assert row.llm_base_url == "http://127.0.0.1:9999/v1"
    assert row.max_iterations == 1
    assert row.max_tokens_per_run == 1234
    assert row.max_cost_usd == Decimal("0.012345")
    assert row.llm_timeout_s == 7.5
    assert row.run_timeout_s == 11
    assert row.sandbox_statement_timeout_ms == 111
    assert row.sandbox_index_timeout_ms == 222


def test_settings_invalid_model_does_not_change_the_row(client: Any) -> None:
    _login_staff(client)
    SystemSettings.load()
    cast(Any, SystemSettings).objects.filter(pk=1).update(
        router_model="gpt-4o-mini", max_iterations=2
    )
    invalid_data = {**VALID_SETTINGS_DATA, "router_model": "modelo-inexistente"}

    response = client.post("/dashboard/settings/", invalid_data)

    assert response.status_code == 200
    content = _body(response)
    assert "unknown model" in content.lower()
    assert "modelo-inexistente" in content
    row = cast(Any, SystemSettings).objects.get(pk=1)
    assert row.router_model == "gpt-4o-mini"
    assert row.max_iterations == 2


def test_schema_page_is_available_to_staff(client: Any) -> None:
    _login_staff(client)

    response = client.get("/dashboard/schema/")

    assert response.status_code == 200
    lower = _body(response).lower()
    assert "schema" in lower or "esquema" in lower


def test_home_exposes_unfold_component_context(client: Any) -> None:
    _login_staff(client)
    run = _make_run(original_sql="SELECT unfold_table_marker")

    response = client.get("/dashboard/")

    assert response.status_code == 200
    assert response.context is not None

    assert "recent_runs_table" in response.context
    table = response.context["recent_runs_table"]
    assert isinstance(table, dict)
    headers = table.get("headers")
    assert isinstance(headers, list)
    assert headers, "recent_runs_table.headers must not be empty"
    rows = table.get("rows")
    assert isinstance(rows, list)
    assert len(rows) == 1
    cells = [_cell_content(cell) for cell in rows[0]]
    rendered_row = " ".join(str(cell) for cell in cells)
    assert "SELECT unfold_table_marker" in rendered_row
    assert f"/dashboard/runs/{run.pk}/" in rendered_row

    assert "trend_chart" in response.context
    chart_raw = response.context["trend_chart"]
    assert isinstance(chart_raw, str)
    chart = json.loads(chart_raw)
    assert {"labels", "datasets"} <= set(chart)
    assert isinstance(chart["labels"], list)
    assert isinstance(chart["datasets"], list)
    day_label = timezone.localdate(run.created_at).isoformat()
    assert any(day_label in str(label) for label in chart["labels"])
    assert any(1 in dataset.get("data", []) for dataset in chart["datasets"])
