"""End-to-end acceptance test for the Phase 6 admin dashboard.

Exercises the real app database, the docker compose sandbox database, the
Django test client and one real audit orchestration.
"""

from collections.abc import Iterator
from decimal import Decimal
from typing import Any, cast

import psycopg
import pytest
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.test import override_settings

from pg_optima.config.env import get_settings
from pg_optima.core.contracts import (
    DiagnosticReport,
    OptimizationCandidate,
    RouteDecision,
    RouterClassification,
)
from pg_optima.features.audit_sql.repository import DjangoAuditRepository
from pg_optima.features.audit_sql.service import AuditOrchestrator
from pg_optima.features.dashboard.models import SystemSettings
from pg_optima.features.dashboard.services import effective_settings
from pg_optima.infra.llm.fake import FakeLLMProvider
from pg_optima.infra.postgres.sandbox import PostgresSandboxExecutor
from pg_optima.infra.protocols import LLMUsage

pytestmark = [pytest.mark.integration, pytest.mark.django_db]

# Same statements as the settings-resolution acceptance test: the self-join is
# semantically equivalent to the rewrite and measurably slower.
REWRITE_BASELINE_SQL = (
    "SELECT o.id, o.total_amount FROM orders o "
    "JOIN orders o2 ON o2.id = o.id "
    "WHERE o.status = 'paid'"
)
REWRITE_CANDIDATE_SQL = "SELECT id, total_amount FROM orders WHERE status = 'paid'"

API_KEY = "sk-test-secret"
FORBIDDEN_BODY_FRAGMENTS = (API_KEY, "postgresql://", "sandbox_ro", "sandbox_ddl")
DASHBOARD_PAGES = (
    "/dashboard/",
    "/dashboard/runs/",
    "/dashboard/errors/",
    "/dashboard/schema/",
    "/dashboard/settings/",
    "/admin/",
)
UNFOLD_STATIC_CANDIDATES = ("unfold/css/styles.css", "unfold/js/app.js")


@pytest.fixture
def configured_api_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("PGOPTIMA_LLM_API_KEY", API_KEY)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_dashboard_end_to_end(client: Any, configured_api_key: None) -> None:
    login_page = client.get("/admin/login/")
    assert login_page.status_code == 200
    assert b"pg-optima" in login_page.content

    anonymous_dashboard = client.get("/dashboard/")
    assert anonymous_dashboard.status_code == 302
    assert "/admin/login/" in anonymous_dashboard["Location"]

    user = get_user_model().objects.create_superuser(
        username="admin@example.com",
        email="admin@example.com",
        password="pw-test",
    )
    assert user.is_staff is True
    assert user.is_superuser is True
    assert client.login(username="admin@example.com", password="pw-test")

    for path in DASHBOARD_PAGES:
        response = client.get(path)
        assert response.status_code == 200, path

    row = cast(Any, SystemSettings.load())
    row.max_iterations = 1
    row.save()
    try:
        settings = effective_settings()
        assert settings.max_iterations == 1
        provider = FakeLLMProvider(
            route=RouterClassification(
                route=RouteDecision.REWRITE_ONLY,
                rationale="Deterministic fake route for the dashboard e2e test.",
            ),
            diagnosis=DiagnosticReport(
                bottlenecks=["Seq Scan on orders"],
                root_cause="The plan reads every order row before applying the filter.",
                recommended_strategy="Rewrite the query so orders is scanned only once.",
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
                    explanation="Second candidate is only reachable with more iterations.",
                ),
                OptimizationCandidate(
                    candidate_sql=REWRITE_BASELINE_SQL,
                    proposed_indexes=[],
                    explanation="Third candidate is only reachable with more iterations.",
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
    finally:
        row.max_iterations = 3
        row.save()

    assert len(result.iterations) == 1
    assert [call.method for call in provider.calls].count("synthesize") == 1
    assert result.iterations[0].equivalence_passed is True
    assert result.iterations[0].performance_passed is True

    detail_path = f"/dashboard/runs/{result.run_id}/"
    detail = client.get(detail_path)
    assert detail.status_code == 200

    for path in (*DASHBOARD_PAGES, detail_path):
        body = client.get(path).content.decode()
        for fragment in FORBIDDEN_BODY_FRAGMENTS:
            assert fragment not in body, (path, fragment)

    with psycopg.connect(get_settings().sandbox_ro_dsn, connect_timeout=2) as connection:
        orders_count = connection.execute("SELECT count(*) FROM orders").fetchone()
        benchmark_indexes = connection.execute(
            "SELECT count(*) FROM pg_indexes "
            "WHERE schemaname = 'public' AND indexname LIKE 'idx_bench_%'"
        ).fetchone()
    assert orders_count is not None
    assert orders_count[0] == 200_000
    assert benchmark_indexes is not None
    assert benchmark_indexes[0] == 0

    # The project wires staticfiles.serve directly, and Django forces
    # DEBUG=False during tests, so enable the debug server for these GETs.
    with override_settings(DEBUG=True):
        mermaid = client.get("/static/dashboard/vendor/mermaid.min.js")
        assert mermaid.status_code == 200
        assert len(b"".join(mermaid.streaming_content)) > 100_000

        unfold_asset = next(
            (
                candidate
                for candidate in UNFOLD_STATIC_CANDIDATES
                if finders.find(candidate) is not None
            ),
            None,
        )
        assert unfold_asset is not None, "no vendored Unfold static asset found"
        unfold_response = client.get(f"/static/{unfold_asset}")
        assert unfold_response.status_code == 200

    schema_body = client.get("/dashboard/schema/").content.decode()
    assert "erDiagram" in schema_body

    settings_body = client.get("/dashboard/settings/").content.decode()
    assert "configurada" in settings_body
    assert "no configurada" not in settings_body
    assert API_KEY not in settings_body
