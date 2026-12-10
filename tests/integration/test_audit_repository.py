"""Integration tests for the Django-backed audit repository and migrations."""

from collections.abc import Mapping
from decimal import Decimal
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from django.core.management import call_command
from django.db import connection

from pg_optima.features.audit_sql.models import AuditIteration, AuditRun
from pg_optima.features.audit_sql.repository import DjangoAuditRepository

pytestmark = pytest.mark.django_db

ORIGINAL_SQL = "SELECT id FROM orders WHERE status = 'paid'"


def _run_mapping(run_id: UUID, **overrides: object) -> dict[str, object]:
    mapping: dict[str, object] = {
        "id": run_id,
        "original_sql": ORIGINAL_SQL,
        "route": "rewrite_only",
        "status": "accepted",
        "baseline_metrics": {"execution_time_ms": 12.5, "total_buffer_blocks": 1871},
        "best_candidate_sql": ORIGINAL_SQL,
        "best_proposed_indexes": [],
        "best_metrics": {"execution_time_ms": 6.5, "total_buffer_blocks": 935},
        "buffer_reduction_pct": 50.0,
        "time_reduction_pct": 48.0,
        "total_prompt_tokens": 100,
        "total_completion_tokens": 25,
        "estimated_cost_usd": Decimal("0.000123"),
        "total_latency_ms": 250,
        "error_message": "",
    }
    mapping.update(overrides)
    return mapping


def _iteration_mapping(iteration_number: int, **overrides: object) -> dict[str, object]:
    mapping: dict[str, object] = {
        "iteration_number": iteration_number,
        "candidate_sql": f"SELECT id FROM orders WHERE status = 'paid' AND id < {iteration_number}",
        "proposed_indexes": [],
        "explanation": f"Candidate produced in iteration {iteration_number}.",
        "equivalence_passed": True,
        "performance_passed": False,
        "failure_code": "insufficient_gain",
        "feedback_detail": f"feedback {iteration_number}",
        "candidate_metrics": {
            "execution_time_ms": 10.0 + iteration_number,
            "total_buffer_blocks": 1000,
        },
        "prompt_tokens": 60,
        "completion_tokens": 0,
        "latency_ms": 100 + iteration_number,
    }
    mapping.update(overrides)
    return mapping


def test_save_run_upserts_by_id() -> None:
    repository = DjangoAuditRepository()
    run_id = uuid4()

    repository.save_run(_run_mapping(run_id))
    repository.save_run(_run_mapping(run_id, status="partial_improvement", total_prompt_tokens=200))

    assert cast(Any, AuditRun).objects.filter(pk=run_id).count() == 1

    persisted = repository.get_run(run_id)
    assert persisted is not None
    assert persisted["id"] == run_id
    assert persisted["original_sql"] == ORIGINAL_SQL
    assert persisted["route"] == "rewrite_only"
    assert persisted["status"] == "partial_improvement"
    baseline_metrics = cast(Mapping[str, object], persisted["baseline_metrics"])
    assert baseline_metrics["total_buffer_blocks"] == 1871
    assert persisted["best_candidate_sql"] == ORIGINAL_SQL
    assert persisted["best_proposed_indexes"] == []
    assert persisted["buffer_reduction_pct"] == 50.0
    assert persisted["time_reduction_pct"] == 48.0
    assert persisted["total_prompt_tokens"] == 200
    assert persisted["total_completion_tokens"] == 25
    assert persisted["estimated_cost_usd"] == Decimal("0.000123")
    assert persisted["total_latency_ms"] == 250
    assert persisted["iterations"] == []


def test_save_iteration_upserts_and_get_run_orders_iterations() -> None:
    repository = DjangoAuditRepository()
    run_id = uuid4()
    repository.save_run(_run_mapping(run_id))

    repository.save_iteration(run_id, _iteration_mapping(2))
    repository.save_iteration(run_id, _iteration_mapping(1))
    repository.save_iteration(
        run_id,
        _iteration_mapping(1, equivalence_passed=False, feedback_detail="updated feedback"),
    )

    assert cast(Any, AuditIteration).objects.filter(run_id=run_id).count() == 2

    persisted = repository.get_run(run_id)
    assert persisted is not None
    iterations = cast(list[Mapping[str, object]], persisted["iterations"])
    assert [item["iteration_number"] for item in iterations] == [1, 2]

    first = iterations[0]
    assert first["candidate_sql"] == "SELECT id FROM orders WHERE status = 'paid' AND id < 1"
    assert first["proposed_indexes"] == []
    assert first["equivalence_passed"] is False
    assert first["performance_passed"] is False
    assert first["failure_code"] == "insufficient_gain"
    assert first["feedback_detail"] == "updated feedback"
    candidate_metrics = cast(Mapping[str, object], first["candidate_metrics"])
    assert candidate_metrics["total_buffer_blocks"] == 1000
    assert first["prompt_tokens"] == 60
    assert first["completion_tokens"] == 0
    assert first["latency_ms"] == 101

    second = iterations[1]
    assert second["feedback_detail"] == "feedback 2"
    assert second["latency_ms"] == 102


def test_migrations_create_audit_tables_without_pending_changes() -> None:
    tables = connection.introspection.table_names()
    assert cast(Any, AuditRun)._meta.db_table in tables
    assert cast(Any, AuditIteration)._meta.db_table in tables

    try:
        call_command("makemigrations", "--check", "--dry-run", verbosity=0)
    except SystemExit as exc:
        pytest.fail(f"makemigrations --check exited with code {exc.code}: pending model changes")
