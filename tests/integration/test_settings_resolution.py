"""Acceptance tests for SystemSettings, effective settings and optional max_iterations.

The dashboard models/services do not exist yet, so every test asserts that the
target module is importable before importing it lazily. That keeps collection
clean while the RED failure stays a real assertion.
"""

import importlib
import importlib.util
import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from django.db import OperationalError
from django.test import Client, override_settings
from pydantic import ValidationError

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
from pg_optima.infra.protocols import LLMUsage

pytestmark = [pytest.mark.integration, pytest.mark.django_db]

REWRITE_BASELINE_SQL = (
    "SELECT o.id, o.total_amount FROM orders o "
    "JOIN orders o2 ON o2.id = o.id "
    "WHERE o.status = 'paid'"
)
REWRITE_CANDIDATE_SQL = "SELECT id, total_amount FROM orders WHERE status = 'paid'"

EFFECTIVE_FIELDS = (
    "llm_router_model",
    "llm_diagnosis_model",
    "llm_synthesis_model",
    "llm_base_url",
    "max_iterations",
    "max_tokens_per_run",
    "max_cost_usd",
    "llm_timeout_s",
    "run_timeout_s",
    "sandbox_statement_timeout_ms",
    "sandbox_index_timeout_ms",
)


def _dashboard_module(name: str) -> Any:
    module_name = f"pg_optima.features.dashboard.{name}"
    assert importlib.util.find_spec(module_name) is not None, f"{module_name} is missing"
    return importlib.import_module(module_name)


@pytest.fixture
def env_settings(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setenv("PGOPTIMA_LLM_API_KEY", "sk-test-secret")
    get_settings.cache_clear()
    try:
        yield get_settings()
    finally:
        get_settings.cache_clear()


def test_effective_settings_without_row_returns_env_settings(env_settings: Settings) -> None:
    models = _dashboard_module("models")
    services = _dashboard_module("services")
    models.SystemSettings.objects.all().delete()

    effective = services.effective_settings()

    for field in EFFECTIVE_FIELDS:
        assert getattr(effective, field) == getattr(env_settings, field), field
    assert effective.llm_api_key == env_settings.llm_api_key
    assert effective.llm_api_key is not None
    assert effective.llm_api_key.get_secret_value() == "sk-test-secret"


def test_effective_settings_row_overrides_all_non_secret_fields(env_settings: Settings) -> None:
    models = _dashboard_module("models")
    services = _dashboard_module("services")
    row = models.SystemSettings.load()
    row.router_model = "gpt-4o"
    row.diagnosis_model = "gpt-4o"
    row.synthesis_model = "gpt-4o"
    row.llm_base_url = "http://127.0.0.1:9999/v1"
    row.max_iterations = 1
    row.max_tokens_per_run = 1234
    row.max_cost_usd = Decimal("0.012345")
    row.llm_timeout_s = 7.5
    row.run_timeout_s = 11
    row.sandbox_statement_timeout_ms = 111
    row.sandbox_index_timeout_ms = 222
    row.save()

    effective = services.effective_settings()

    assert isinstance(effective, Settings)
    assert effective.llm_router_model == "gpt-4o"
    assert effective.llm_diagnosis_model == "gpt-4o"
    assert effective.llm_synthesis_model == "gpt-4o"
    assert effective.llm_base_url == "http://127.0.0.1:9999/v1"
    assert effective.max_iterations == 1
    assert effective.max_tokens_per_run == 1234
    assert effective.max_cost_usd == Decimal("0.012345")
    assert effective.llm_timeout_s == 7.5
    assert effective.run_timeout_s == 11
    assert effective.sandbox_statement_timeout_ms == 111
    assert effective.sandbox_index_timeout_ms == 222
    assert effective.llm_api_key == env_settings.llm_api_key
    assert effective.llm_api_key is not None
    assert effective.llm_api_key.get_secret_value() == "sk-test-secret"


def test_effective_settings_falls_back_when_database_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    models = _dashboard_module("models")
    services = _dashboard_module("services")
    base = get_settings()

    def _raise(*args: object, **kwargs: object) -> None:
        raise OperationalError("database unavailable")

    monkeypatch.setattr(models.SystemSettings.objects, "filter", _raise)

    effective = services.effective_settings()

    for field in EFFECTIVE_FIELDS:
        assert getattr(effective, field) == getattr(base, field), field
    assert effective.llm_api_key == base.llm_api_key


class _DummyProvider:
    def close(self) -> None:
        pass


class _DummyExecutor:
    def close(self) -> None:
        pass


class _DummyRepository:
    pass


def test_orchestrator_scope_uses_effective_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    models = _dashboard_module("models")
    _dashboard_module("services")
    row = models.SystemSettings.load()
    row.max_iterations = 1
    row.max_tokens_per_run = 1234
    row.save()

    import pg_optima.composition as composition

    built: dict[str, Settings] = {}

    def _build_provider(settings: Settings) -> _DummyProvider:
        built["provider"] = settings
        return _DummyProvider()

    def _build_executor(settings: Settings) -> _DummyExecutor:
        built["executor"] = settings
        return _DummyExecutor()

    monkeypatch.setattr(composition, "build_provider", _build_provider)
    monkeypatch.setattr(composition, "build_executor", _build_executor)
    monkeypatch.setattr(composition, "build_repository", lambda: _DummyRepository())

    with composition.orchestrator_scope() as orchestrator:
        assert hasattr(orchestrator._settings, "max_iterations"), (
            "Settings.max_iterations is missing"
        )
        assert orchestrator._settings.max_iterations == 1
        assert orchestrator._settings.max_tokens_per_run == 1234
        assert built["provider"].max_iterations == 1
        assert built["executor"].max_iterations == 1


def test_settings_default_includes_max_iterations(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PGOPTIMA_MAX_ITERATIONS", raising=False)
    assert getattr(Settings(_env_file=None), "max_iterations", None) == 3

    monkeypatch.setenv("PGOPTIMA_MAX_ITERATIONS", "4")
    assert getattr(Settings(_env_file=None), "max_iterations", None) == 4

    with pytest.raises(ValidationError):
        Settings(_env_file=None, max_iterations=0)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, max_iterations=6)


@dataclass(frozen=True)
class _MinimalAuditResult:
    run_id: UUID
    status: AuditStatus
    route: RouteDecision | None
    original_sql: str
    baseline_metrics: None
    best_candidate_sql: str
    best_proposed_indexes: list[str]
    best_metrics: None
    buffer_reduction_pct: float | None
    time_reduction_pct: float | None
    total_prompt_tokens: int
    total_completion_tokens: int
    estimated_cost_usd: Decimal
    total_latency_ms: int
    error_message: str
    iterations: list[Any]


_CAPTURED_RUNS: list[dict[str, Any]] = []


class _RecordingOrchestrator:
    def run(self, sql: str, **kwargs: Any) -> _MinimalAuditResult:
        _CAPTURED_RUNS.append({"sql": sql, **kwargs})
        return _MinimalAuditResult(
            run_id=uuid4(),
            status=AuditStatus.ACCEPTED,
            route=RouteDecision.REWRITE_ONLY,
            original_sql=sql,
            baseline_metrics=None,
            best_candidate_sql="SELECT 1",
            best_proposed_indexes=[],
            best_metrics=None,
            buffer_reduction_pct=None,
            time_reduction_pct=None,
            total_prompt_tokens=0,
            total_completion_tokens=0,
            estimated_cost_usd=Decimal("0"),
            total_latency_ms=0,
            error_message="",
            iterations=[],
        )


def _recording_orchestrator_factory() -> _RecordingOrchestrator:
    return _RecordingOrchestrator()


def _post(client: Client, payload: dict[str, Any]) -> Any:
    return client.post(
        "/api/v1/audits",
        data=json.dumps(payload),
        content_type="application/json",
    )


@override_settings(PGOPTIMA_ORCHESTRATOR_FACTORY=_recording_orchestrator_factory)
def test_api_max_iterations_is_optional() -> None:
    _CAPTURED_RUNS.clear()
    client = Client(raise_request_exception=False)

    omitted = _post(client, {"sql": "SELECT 1"})
    assert omitted.status_code == 200, omitted.content[:400]
    assert _CAPTURED_RUNS[0]["max_iterations"] is None

    explicit = _post(client, {"sql": "SELECT 1", "max_iterations": 2})
    assert explicit.status_code == 200, explicit.content[:400]
    assert _CAPTURED_RUNS[1]["max_iterations"] == 2

    for invalid in (0, 6):
        rejected = _post(client, {"sql": "SELECT 1", "max_iterations": invalid})
        assert rejected.status_code == 422, rejected.content[:400]
    assert len(_CAPTURED_RUNS) == 2


def test_settings_row_affects_next_run_via_effective_settings() -> None:
    models = _dashboard_module("models")
    services = _dashboard_module("services")
    row = models.SystemSettings.load()
    row.max_iterations = 1
    row.save()
    settings = services.effective_settings()

    provider = FakeLLMProvider(
        route=RouterClassification(
            route=RouteDecision.REWRITE_ONLY,
            rationale="Deterministic fake route for the settings resolution test.",
        ),
        diagnosis=DiagnosticReport(
            bottlenecks=["Seq Scan on orders"],
            root_cause="The plan reads every order row before applying the filter.",
            recommended_strategy="Rewrite the query so the orders table is scanned only once.",
        ),
        candidates=[
            OptimizationCandidate(
                candidate_sql=REWRITE_CANDIDATE_SQL,
                proposed_indexes=[],
                explanation="Rewrite removes the redundant self-join without changing rows.",
            ),
            OptimizationCandidate(
                candidate_sql=REWRITE_BASELINE_SQL,
                proposed_indexes=[],
                explanation="Second candidate would only be used with more iterations.",
            ),
            OptimizationCandidate(
                candidate_sql=REWRITE_BASELINE_SQL,
                proposed_indexes=[],
                explanation="Third candidate would only be used with more iterations.",
            ),
        ],
        usage=LLMUsage(
            model="gpt-4o-mini",
            prompt_tokens=10,
            completion_tokens=0,
            latency_ms=1,
            cost_usd=Decimal("0"),
        ),
    )
    executor = PostgresSandboxExecutor(settings)
    try:
        orchestrator = AuditOrchestrator(provider, executor, DjangoAuditRepository(), settings)
        result = orchestrator.run(REWRITE_BASELINE_SQL, max_iterations=None)
    finally:
        executor.close()

    assert len(result.iterations) == 1
    assert [call.method for call in provider.calls].count("synthesize") == 1
