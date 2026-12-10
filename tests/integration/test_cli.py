"""Contract tests for the Phase 4 Typer CLI.

The CLI must reuse the same orchestration graph as the HTTP API. The fake
orchestrator is injected through Django settings; no network is used.
"""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from django.test import override_settings
from pydantic import SecretStr
from typer.testing import CliRunner

from pg_optima.cli.main import app
from pg_optima.config.env import Settings, get_settings
from pg_optima.core.contracts import (
    AuditStatus,
    DiagnosticReport,
    OptimizationCandidate,
    RouteDecision,
    RouterClassification,
)
from pg_optima.features.audit_sql.repository import DjangoAuditRepository
from pg_optima.features.audit_sql.service import AuditOrchestrator
from pg_optima.infra.llm.fake import FakeLLMProvider
from pg_optima.infra.postgres.sandbox import PostgresSandboxExecutor

pytestmark = [pytest.mark.integration, pytest.mark.django_db]

ACCEPTED_BASELINE_SQL = (
    "SELECT o.id, o.total_amount FROM orders o "
    "JOIN orders o2 ON o2.id = o.id "
    "WHERE o.status = 'paid'"
)
ACCEPTED_CANDIDATE_SQL = "SELECT id, total_amount FROM orders WHERE status = 'paid'"
UNSAFE_SQL = "DELETE FROM orders"


def _settings() -> Settings:
    return Settings(_env_file=None, llm_api_key=SecretStr("sk-test-secret"))


class _FakeOrchestrator:
    """Builds the real graph per run with the deterministic fake provider."""

    def run(self, sql: str, **kwargs: Any) -> Any:
        settings = _settings()
        executor = PostgresSandboxExecutor(settings)
        try:
            provider = FakeLLMProvider(
                route=RouterClassification(
                    route=RouteDecision.REWRITE_ONLY,
                    rationale="Deterministic fake route for the phase 4 CLI tests.",
                ),
                diagnosis=DiagnosticReport(
                    bottlenecks=["Seq Scan on orders"],
                    root_cause="The plan reads every order row before applying the filter.",
                    recommended_strategy=(
                        "Rewrite the query so the orders table is scanned only once."
                    ),
                ),
                candidates=[
                    OptimizationCandidate(
                        candidate_sql=ACCEPTED_CANDIDATE_SQL,
                        proposed_indexes=[],
                        explanation=(
                            "Rewrite removes the redundant self-join without changing rows."
                        ),
                    )
                ],
            )
            orchestrator = AuditOrchestrator(
                provider, executor, DjangoAuditRepository(), settings
            )
            return orchestrator.run(sql, **kwargs)
        finally:
            executor.close()


def _fake_orchestrator_factory() -> _FakeOrchestrator:
    return _FakeOrchestrator()


def _write_dataset(path: Path, cases: list[dict[str, Any]]) -> Path:
    path.write_text(json.dumps(cases), encoding="utf-8")
    return path


def test_inspect_schema_prints_orders_snapshot() -> None:
    result = CliRunner().invoke(app, ["inspect-schema", "--tables", "orders"])

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["tables"][0]["table_name"] == "orders"


@override_settings(PGOPTIMA_ORCHESTRATOR_FACTORY=_fake_orchestrator_factory)
def test_audit_with_injected_orchestrator_returns_json() -> None:
    result = CliRunner().invoke(app, ["audit", "--sql", ACCEPTED_BASELINE_SQL])

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["status"] == AuditStatus.ACCEPTED.value
    assert payload["run_id"]
    assert payload["best_candidate_sql"] == ACCEPTED_CANDIDATE_SQL

    version = CliRunner().invoke(app, ["version"])
    assert version.exit_code == 0, version.output


def test_audit_without_api_key_exits_one_with_sanitized_stderr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PGOPTIMA_LLM_API_KEY", raising=False)
    monkeypatch.setenv("PGOPTIMA_LLM_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("PGOPTIMA_LLM_TIMEOUT_S", "0.1")
    get_settings.cache_clear()
    try:
        result = CliRunner().invoke(app, ["audit", "--sql", "SELECT id FROM orders LIMIT 1"])
    finally:
        get_settings.cache_clear()

    assert result.exit_code == 1, result.output
    combined = result.stdout + result.stderr
    lowered = combined.lower()
    assert "api_key" in lowered or "api key" in lowered, combined
    assert "sk-" not in combined
    assert "postgresql://" not in combined


@override_settings(PGOPTIMA_ORCHESTRATOR_FACTORY=_fake_orchestrator_factory)
def test_eval_reports_passing_dataset(tmp_path: Path) -> None:
    dataset = _write_dataset(
        tmp_path / "passing.json",
        [
            {"id": "unsafe", "sql": UNSAFE_SQL, "expected_status": "rejected"},
            {
                "id": "accepted",
                "sql": ACCEPTED_BASELINE_SQL,
                "expected_status": "accepted",
            },
        ],
    )

    result = CliRunner().invoke(app, ["eval", "--dataset", str(dataset)])

    assert result.exit_code == 0, result.output
    summary = json.loads(result.stdout)
    assert summary["dataset"] == str(dataset)
    assert summary["total"] == 2
    assert summary["passed"] == 2
    assert summary["failed"] == 0
    assert len(summary["cases"]) == 2


@override_settings(PGOPTIMA_ORCHESTRATOR_FACTORY=_fake_orchestrator_factory)
def test_eval_reports_failures_with_exit_one(tmp_path: Path) -> None:
    dataset = _write_dataset(
        tmp_path / "failing.json",
        [
            {
                "id": "wrong-expectation",
                "sql": UNSAFE_SQL,
                "expected_status": "accepted",
            }
        ],
    )

    result = CliRunner().invoke(app, ["eval", "--dataset", str(dataset)])

    assert result.exit_code == 1, result.output
    summary = json.loads(result.stdout)
    assert summary["total"] == 1
    assert summary["failed"] >= 1
    assert summary["passed"] == 0


def test_eval_invalid_dataset_exits_two_and_command_exists(tmp_path: Path) -> None:
    dataset = _write_dataset(
        tmp_path / "invalid.json",
        [{"id": "missing-sql"}],
    )

    result = CliRunner().invoke(app, ["eval", "--dataset", str(dataset)])

    combined = result.stdout + result.stderr
    assert result.exit_code == 2, result.output
    assert "No such command" not in combined, combined
