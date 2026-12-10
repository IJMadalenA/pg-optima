"""Trailing semicolon/comment handling from the sandbox up to the audit flow."""

from collections.abc import Mapping
from decimal import Decimal
from uuid import UUID

import psycopg
import pytest
from pydantic import SecretStr

from pg_optima.config.env import Settings
from pg_optima.core.contracts import (
    AuditStatus,
    DiagnosticReport,
    OptimizationCandidate,
    RouteDecision,
    RouterClassification,
)
from pg_optima.features.audit_sql.service import AuditOrchestrator
from pg_optima.infra.llm.fake import FakeLLMProvider
from pg_optima.infra.postgres.sandbox import PostgresSandboxExecutor
from pg_optima.infra.protocols import LLMUsage

pytestmark = pytest.mark.integration

COMMENTED_SQL = "SELECT 1; -- nota"


class InMemoryRepository:
    """AuditRepository double in the style of tests/unit/test_audit_orchestrator_unit.py."""

    def __init__(self) -> None:
        self.runs: list[Mapping[str, object]] = []
        self.iterations: list[tuple[UUID, Mapping[str, object]]] = []

    def save_run(self, run: Mapping[str, object]) -> None:
        self.runs.append(dict(run))

    def save_iteration(self, run_id: UUID, iteration: Mapping[str, object]) -> None:
        self.iterations.append((run_id, dict(iteration)))

    def get_run(self, run_id: UUID) -> Mapping[str, object] | None:
        for run in reversed(self.runs):
            if run.get("id") == run_id:
                return run
        return None


@pytest.fixture
def settings() -> Settings:
    settings = Settings(_env_file=None, llm_api_key=SecretStr("sk-test-secret"))
    try:
        with psycopg.connect(settings.sandbox_ro_dsn, connect_timeout=2):
            pass
    except psycopg.Error as exc:
        pytest.fail(f"sandbox_db no disponible: {exc}")
    return settings


@pytest.fixture
def executor(settings):
    executor = PostgresSandboxExecutor(settings)
    try:
        yield executor
    finally:
        executor.close()


def test_measure_explain_accepts_trailing_comment(executor) -> None:
    metrics = executor.measure_explain(COMMENTED_SQL)

    assert metrics.actual_rows == 1


def test_audit_with_trailing_comment_is_not_unrecoverable(settings, executor) -> None:
    provider = FakeLLMProvider(
        route=RouterClassification(
            route=RouteDecision.REWRITE_ONLY,
            rationale="Deterministic fake route for the semicolon regression.",
        ),
        diagnosis=DiagnosticReport(
            bottlenecks=["Result"],
            root_cause="Constant query has no table access.",
            recommended_strategy="Keep the query as is.",
        ),
        candidates=[
            OptimizationCandidate(
                candidate_sql=COMMENTED_SQL,
                proposed_indexes=[],
                explanation="Identical candidate; the query is already trivial.",
            )
        ],
        usage=LLMUsage(
            model="gpt-4o-mini",
            prompt_tokens=1,
            completion_tokens=0,
            latency_ms=0,
            cost_usd=Decimal("0"),
        ),
    )
    orchestrator = AuditOrchestrator(provider, executor, InMemoryRepository(), settings)

    result = orchestrator.run(COMMENTED_SQL, max_iterations=1)

    assert result.status is not AuditStatus.UNRECOVERABLE_ERROR
    assert result.baseline_metrics is not None
