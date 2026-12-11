"""Unit tests for dashboard query services (phase 6, task 3)."""

from datetime import timedelta
from decimal import Decimal
from typing import Any, cast

import pytest
from django.utils import timezone

from pg_optima.core.contracts import AuditStatus, RouteDecision
from pg_optima.features.audit_sql.models import AuditIteration, AuditRun
from pg_optima.features.dashboard import services

pytestmark = pytest.mark.django_db


def _require(name: str) -> Any:
    assert hasattr(services, name), f"pg_optima.features.dashboard.services.{name} is missing"
    return getattr(services, name)


def _make_run(**overrides: Any) -> AuditRun:
    values: dict[str, Any] = {
        "original_sql": "SELECT 1",
        "status": AuditStatus.ACCEPTED.value,
        "route": RouteDecision.REWRITE_ONLY.value,
    }
    values.update(overrides)
    return cast(Any, AuditRun).objects.create(**values)


def test_dashboard_summary_without_runs_returns_zeros_and_empty_collections() -> None:
    dashboard_summary = _require("dashboard_summary")

    summary = dashboard_summary()

    assert summary["totals"] == {
        "runs": 0,
        "accepted": 0,
        "failed": 0,
        "cost_usd": Decimal("0"),
        "tokens": 0,
    }
    assert summary["trend"] == []
    assert summary["status_counts"] == {}
    assert summary["route_counts"] == {}
    assert summary["recent_runs"] == []


def test_dashboard_summary_aggregates_only_runs_inside_window() -> None:
    dashboard_summary = _require("dashboard_summary")
    now = timezone.now()
    old_day = timezone.localdate(now - timedelta(days=20))
    today = timezone.localdate(now)

    today_runs = [
        _make_run(
            status=AuditStatus.ACCEPTED.value,
            route=RouteDecision.REWRITE_ONLY.value,
            estimated_cost_usd=Decimal("0.10"),
            total_prompt_tokens=100,
            total_completion_tokens=50,
        ),
        _make_run(
            status=AuditStatus.ACCEPTED.value,
            route=RouteDecision.INDEX_ADVISORY.value,
            estimated_cost_usd=Decimal("0.20"),
            total_prompt_tokens=200,
            total_completion_tokens=100,
        ),
        _make_run(
            status=AuditStatus.PARTIAL_IMPROVEMENT.value,
            route=RouteDecision.REWRITE_ONLY.value,
            estimated_cost_usd=Decimal("0.30"),
            total_prompt_tokens=300,
            total_completion_tokens=150,
        ),
        _make_run(
            status=AuditStatus.FAILED.value,
            route=RouteDecision.INDEX_ADVISORY.value,
            estimated_cost_usd=Decimal("0.40"),
            total_prompt_tokens=400,
            total_completion_tokens=200,
        ),
        _make_run(
            status=AuditStatus.UNRECOVERABLE_ERROR.value,
            route=RouteDecision.REWRITE_ONLY.value,
            estimated_cost_usd=Decimal("0.50"),
            total_prompt_tokens=500,
            total_completion_tokens=250,
        ),
        _make_run(
            status=AuditStatus.TRIVIAL_PASS.value,
            route=RouteDecision.INDEX_ADVISORY.value,
            estimated_cost_usd=Decimal("0.60"),
            total_prompt_tokens=600,
            total_completion_tokens=300,
        ),
    ]
    for run in today_runs:
        cast(Any, AuditRun).objects.filter(pk=run.pk).update(created_at=now)

    old_run = _make_run(
        status=AuditStatus.REJECTED.value,
        route=RouteDecision.REJECTED_UNSAFE.value,
        estimated_cost_usd=Decimal("9.99"),
        total_prompt_tokens=9_999,
        total_completion_tokens=9_999,
    )
    cast(Any, AuditRun).objects.filter(pk=old_run.pk).update(created_at=now - timedelta(days=20))

    summary = dashboard_summary()

    assert summary["totals"] == {
        "runs": 6,
        "accepted": 3,
        "failed": 2,
        "cost_usd": Decimal("2.10"),
        "tokens": 3150,
    }
    assert {
        "day": today,
        "total": 6,
        "accepted": 3,
        "failed": 2,
    } in summary["trend"]
    assert all(entry["day"] != old_day for entry in summary["trend"])
    assert summary["status_counts"] == {
        AuditStatus.ACCEPTED.value: 2,
        AuditStatus.PARTIAL_IMPROVEMENT.value: 1,
        AuditStatus.FAILED.value: 1,
        AuditStatus.UNRECOVERABLE_ERROR.value: 1,
        AuditStatus.TRIVIAL_PASS.value: 1,
    }
    assert summary["route_counts"] == {
        RouteDecision.REWRITE_ONLY.value: 3,
        RouteDecision.INDEX_ADVISORY.value: 3,
    }
    recent_ids = {run.pk for run in summary["recent_runs"]}
    assert recent_ids == {run.pk for run in today_runs}
    assert old_run.pk not in recent_ids


def test_dashboard_summary_recent_runs_returns_newest_ten_in_descending_order() -> None:
    dashboard_summary = _require("dashboard_summary")
    now = timezone.now()
    runs = []
    for index in range(12):
        run = _make_run(original_sql=f"SELECT {index}")
        cast(Any, AuditRun).objects.filter(pk=run.pk).update(
            created_at=now - timedelta(minutes=index)
        )
        runs.append(run)

    summary = dashboard_summary()

    assert len(summary["recent_runs"]) == 10
    assert [run.pk for run in summary["recent_runs"]] == [run.pk for run in runs[:10]]


def test_top_slow_runs_orders_by_execution_time_and_skips_missing_baseline() -> None:
    top_slow_runs = _require("top_slow_runs")
    times = [10, 70, 30, 60, 20, 50]
    runs = [_make_run(baseline_metrics={"execution_time_ms": ms}) for ms in times]
    _make_run(baseline_metrics=None)

    slow_runs = top_slow_runs()

    assert [run.pk for run in slow_runs] == [
        runs[1].pk,
        runs[3].pk,
        runs[5].pk,
        runs[2].pk,
        runs[4].pk,
    ]


def test_top_slow_runs_respects_limit() -> None:
    top_slow_runs = _require("top_slow_runs")
    slow = _make_run(baseline_metrics={"execution_time_ms": 30})
    slower = _make_run(baseline_metrics={"execution_time_ms": 20})
    slowest = _make_run(baseline_metrics={"execution_time_ms": 40})

    result = top_slow_runs(limit=2)

    assert [run.pk for run in result] == [slowest.pk, slow.pk]
    assert slower.pk not in {run.pk for run in result}


def test_run_metrics_mirrors_stored_metrics() -> None:
    run_metrics = _require("run_metrics")
    baseline = {"execution_time_ms": 120, "shared_hit_blocks": 50}
    best = {"execution_time_ms": 40, "shared_hit_blocks": 10}
    run = _make_run(
        baseline_metrics=baseline,
        best_metrics=best,
        buffer_reduction_pct=80.0,
        time_reduction_pct=66.7,
    )

    metrics = run_metrics(run)

    assert set(metrics) == {
        "baseline",
        "best",
        "buffer_reduction_pct",
        "time_reduction_pct",
    }
    assert metrics["baseline"] == baseline
    assert metrics["best"] == best
    assert metrics["buffer_reduction_pct"] == 80.0
    assert metrics["time_reduction_pct"] == 66.7


def test_run_metrics_handles_missing_metrics() -> None:
    run_metrics = _require("run_metrics")
    run = _make_run(
        baseline_metrics=None,
        best_metrics=None,
        buffer_reduction_pct=None,
        time_reduction_pct=None,
    )

    metrics = run_metrics(run)

    assert metrics["baseline"] is None
    assert metrics["best"] is None
    assert metrics["buffer_reduction_pct"] is None
    assert metrics["time_reduction_pct"] is None


def test_error_rows_returns_failed_runs_and_iterations_with_failure_code() -> None:
    error_rows = _require("error_rows")
    failed_run = _make_run(status=AuditStatus.FAILED.value)
    unrecoverable_run = _make_run(status=AuditStatus.UNRECOVERABLE_ERROR.value)
    accepted_run = _make_run(status=AuditStatus.ACCEPTED.value)
    failed_iteration = cast(Any, AuditIteration).objects.create(
        run=accepted_run,
        iteration_number=1,
        candidate_sql="SELECT 2",
        explanation="",
        failure_code="syntax_error",
    )
    cast(Any, AuditIteration).objects.create(
        run=accepted_run,
        iteration_number=2,
        candidate_sql="SELECT 3",
        explanation="",
        failure_code="",
    )

    rows = error_rows()

    assert {run.pk for run in rows["runs"]} == {failed_run.pk, unrecoverable_run.pk}
    assert {iteration.pk for iteration in rows["iterations"]} == {failed_iteration.pk}
    assert rows["iterations"][0].run_id == accepted_run.pk


def test_sql_diff_returns_empty_list_for_equal_sql() -> None:
    sql_diff = _require("sql_diff")

    assert sql_diff("SELECT id FROM users", "SELECT id FROM users") == []


def test_sql_diff_marks_removed_and_added_lines() -> None:
    sql_diff = _require("sql_diff")

    diff = sql_diff("SELECT id FROM users", "SELECT name FROM users")

    assert diff is not None
    assert any(line.startswith("-") and "SELECT id" in line for line in diff)
    assert any(line.startswith("+") and "SELECT name" in line for line in diff)
    assert any(line.startswith("@@") for line in diff)
