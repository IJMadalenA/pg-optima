"""Contract tests for the Phase 4 audit HTTP API.

These tests exercise the public HTTP surface with the real sandbox and app
database. The orchestrator is replaced through a Django settings factory so no
network or real LLM is involved.
"""

import json
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from django.test import Client, override_settings
from pydantic import SecretStr

from pg_optima.config.env import Settings
from pg_optima.core.contracts import (
    AuditStatus,
    DiagnosticReport,
    OptimizationCandidate,
    RouteDecision,
    RouterClassification,
)
from pg_optima.features.audit_sql.models import AuditRun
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
LEAK_MARKERS = ("sk-test-secret", "sandbox_ro", "sandbox_ddl", "postgresql://")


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
                    rationale="Deterministic fake route for the phase 4 contract tests.",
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
            orchestrator = AuditOrchestrator(provider, executor, DjangoAuditRepository(), settings)
            return orchestrator.run(sql, **kwargs)
        finally:
            executor.close()


def _fake_orchestrator_factory() -> _FakeOrchestrator:
    return _FakeOrchestrator()


class _PingFalseExecutor:
    def ping(self) -> bool:
        return False


class _PingRaisesExecutor:
    def ping(self) -> bool:
        raise RuntimeError("sandbox is down")


def _false_ping_factory() -> _PingFalseExecutor:
    return _PingFalseExecutor()


def _raising_ping_factory() -> _PingRaisesExecutor:
    return _PingRaisesExecutor()


def _client() -> Client:
    return Client(raise_request_exception=False)


def _post(client: Client, payload: dict[str, Any]) -> Any:
    return client.post(
        "/api/v1/audits",
        data=json.dumps(payload),
        content_type="application/json",
    )


def _json(response: Any) -> Any:
    content_type = response.headers.get("Content-Type", "")
    assert content_type.startswith("application/json"), (
        f"expected a JSON response, got {content_type!r}: {response.content[:400]!r}"
    )
    return response.json()


def _audit_run(run_id: str) -> AuditRun:
    return cast(Any, AuditRun).objects.get(pk=UUID(run_id))


def test_health_returns_ok_with_real_databases() -> None:
    response = _client().get("/api/v1/health")

    assert response.status_code == 200, response.content[:400]
    assert _json(response) == {
        "status": "ok",
        "app_db": "ok",
        "sandbox_db": "ok",
    }


@override_settings(PGOPTIMA_EXECUTOR_FACTORY=_false_ping_factory)
def test_health_returns_503_when_sandbox_ping_is_false() -> None:
    response = _client().get("/api/v1/health")

    assert response.status_code == 503, response.content[:400]
    assert _json(response) == {
        "status": "degraded",
        "app_db": "ok",
        "sandbox_db": "error",
    }


@override_settings(PGOPTIMA_EXECUTOR_FACTORY=_raising_ping_factory)
def test_health_returns_503_when_sandbox_ping_raises() -> None:
    response = _client().get("/api/v1/health")

    assert response.status_code == 503, response.content[:400]
    assert _json(response) == {
        "status": "degraded",
        "app_db": "ok",
        "sandbox_db": "error",
    }


@override_settings(PGOPTIMA_ORCHESTRATOR_FACTORY=_fake_orchestrator_factory)
def test_post_audit_accepted_persists_run() -> None:
    response = _post(_client(), {"sql": ACCEPTED_BASELINE_SQL})

    assert response.status_code == 200, response.content[:400]
    body = _json(response)
    assert body["status"] == AuditStatus.ACCEPTED.value
    assert body["route"] == RouteDecision.REWRITE_ONLY.value
    assert body["original_sql"] == ACCEPTED_BASELINE_SQL
    assert body["best_candidate_sql"] == ACCEPTED_CANDIDATE_SQL
    assert len(body["iterations"]) == 1
    assert body["iterations"][0]["candidate_sql"] == ACCEPTED_CANDIDATE_SQL

    run_id = body["run_id"]
    assert UUID(run_id)
    stored = _audit_run(run_id)
    assert stored.status == AuditStatus.ACCEPTED.value
    assert stored.route == RouteDecision.REWRITE_ONLY.value
    assert stored.best_candidate_sql == ACCEPTED_CANDIDATE_SQL


@override_settings(PGOPTIMA_ORCHESTRATOR_FACTORY=_fake_orchestrator_factory)
def test_post_unsafe_sql_returns_rejected_run_without_500() -> None:
    response = _post(_client(), {"sql": UNSAFE_SQL})

    assert response.status_code == 200, response.content[:400]
    body = _json(response)
    assert body["status"] == AuditStatus.REJECTED.value
    assert body["route"] == RouteDecision.REJECTED_UNSAFE.value
    assert body["iterations"] == []

    stored = _audit_run(body["run_id"])
    assert stored.status == AuditStatus.REJECTED.value
    assert stored.route == RouteDecision.REJECTED_UNSAFE.value


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"sql": ""},
        {"sql": "   "},
        {"sql": "SELECT 1", "max_iterations": 0},
        {"sql": "SELECT 1", "max_iterations": 6},
        {"sql": "SELECT 1", "max_cost_usd": 0},
        {"sql": "SELECT 1", "max_cost_usd": -1},
        {"sql": "SELECT 1", "unexpected": True},
    ],
)
@override_settings(PGOPTIMA_ORCHESTRATOR_FACTORY=_fake_orchestrator_factory)
def test_post_rejects_invalid_payload(payload: dict[str, Any]) -> None:
    response = _post(_client(), payload)

    assert response.status_code == 422, response.content[:400]


@override_settings(PGOPTIMA_ORCHESTRATOR_FACTORY=_fake_orchestrator_factory)
def test_get_audit_detail_includes_iterations() -> None:
    client = _client()
    created = _post(client, {"sql": ACCEPTED_BASELINE_SQL})
    assert created.status_code == 200, created.content[:400]
    run_id = _json(created)["run_id"]

    response = client.get(f"/api/v1/audits/{run_id}")

    assert response.status_code == 200, response.content[:400]
    body = _json(response)
    assert body["run_id"] == run_id
    assert body["status"] == AuditStatus.ACCEPTED.value
    assert body["route"] == RouteDecision.REWRITE_ONLY.value
    assert body["original_sql"] == ACCEPTED_BASELINE_SQL
    assert len(body["iterations"]) == 1
    iteration = body["iterations"][0]
    assert iteration["iteration_number"] == 1
    assert iteration["candidate_sql"] == ACCEPTED_CANDIDATE_SQL
    assert iteration["equivalence_passed"] is True
    assert iteration["performance_passed"] is True


def test_get_missing_audit_returns_exact_404() -> None:
    response = _client().get(f"/api/v1/audits/{uuid4()}")

    assert response.status_code == 404
    assert _json(response) == {"detail": "audit run not found"}


def test_get_audit_with_invalid_uuid_returns_422() -> None:
    response = _client().get("/api/v1/audits/not-a-uuid")

    assert response.status_code == 422, response.content[:400]


@override_settings(PGOPTIMA_ORCHESTRATOR_FACTORY=_fake_orchestrator_factory)
def test_list_audits_paginates_and_filters() -> None:
    client = _client()
    rejected = _post(client, {"sql": UNSAFE_SQL})
    accepted = _post(client, {"sql": ACCEPTED_BASELINE_SQL})
    assert rejected.status_code == 200, rejected.content[:400]
    assert accepted.status_code == 200, accepted.content[:400]

    response = client.get("/api/v1/audits")

    assert response.status_code == 200, response.content[:400]
    body = _json(response)
    assert set(body) == {"items", "total", "limit", "offset"}
    assert body["total"] == 2
    assert body["limit"] == 20
    assert body["offset"] == 0
    assert len(body["items"]) == 2
    assert set(body["items"][0]) == {
        "run_id",
        "status",
        "route",
        "original_sql",
        "created_at",
        "estimated_cost_usd",
    }
    created_at = [item["created_at"] for item in body["items"]]
    assert created_at == sorted(created_at, reverse=True)

    page = _json(client.get("/api/v1/audits?limit=1&offset=1"))
    assert page["total"] == 2
    assert page["limit"] == 1
    assert page["offset"] == 1
    assert len(page["items"]) == 1

    by_status = _json(client.get("/api/v1/audits?status=rejected"))
    assert by_status["total"] == 1
    assert by_status["items"][0]["status"] == AuditStatus.REJECTED.value

    by_route = _json(client.get("/api/v1/audits?route=rejected_unsafe"))
    assert by_route["total"] == 1
    assert by_route["items"][0]["route"] == RouteDecision.REJECTED_UNSAFE.value


@pytest.mark.parametrize(
    "query",
    [
        "limit=0",
        "limit=101",
        "offset=-1",
        "status=inventado",
        "route=inventada",
    ],
)
def test_list_audits_rejects_invalid_query(query: str) -> None:
    response = _client().get(f"/api/v1/audits?{query}")

    assert response.status_code == 422, response.content[:400]


@override_settings(PGOPTIMA_ORCHESTRATOR_FACTORY=_fake_orchestrator_factory)
def test_api_responses_do_not_leak_credentials() -> None:
    client = _client()
    health = client.get("/api/v1/health")
    created = _post(client, {"sql": UNSAFE_SQL})
    assert created.status_code == 200, created.content[:400]
    run_id = _json(created)["run_id"]
    detail = client.get(f"/api/v1/audits/{run_id}")
    listing = client.get("/api/v1/audits")

    responses = [health, created, detail, listing]
    assert [response.status_code for response in responses] == [200, 200, 200, 200], [
        response.content[:400] for response in responses
    ]
    for response in responses:
        text = response.content.decode("utf-8", errors="replace")
        for marker in LEAK_MARKERS:
            assert marker not in text, f"response leaked {marker!r}: {text[:400]!r}"


class _ExplodingOrchestrator:
    def run(self, sql: str, **kwargs: Any) -> Any:
        raise AssertionError("provider/orchestrator must not be called for NUL input")


def _exploding_orchestrator_factory() -> _ExplodingOrchestrator:
    return _ExplodingOrchestrator()


@override_settings(PGOPTIMA_ORCHESTRATOR_FACTORY=_exploding_orchestrator_factory)
def test_post_nul_byte_returns_422_without_provider_call() -> None:
    response = _post(_client(), {"sql": "SELECT 1\u0000"})

    assert response.status_code == 422, response.content[:400]
    body = response.content.decode("utf-8", errors="replace")
    assert "sk-" not in body
    assert "postgresql://" not in body
