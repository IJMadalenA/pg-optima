"""Gate 1 acceptance contracts for the Phase 5 evaluation CLI."""

import json
from pathlib import Path

import httpx
import psycopg
import pytest
from typer.testing import CliRunner

from pg_optima.cli.main import app
from pg_optima.config.env import Settings, get_settings

pytestmark = [pytest.mark.integration, pytest.mark.django_db]

REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET = REPO_ROOT / "evals" / "dataset" / "benchmark_queries.json"
BENCHMARK_INDEX_QUERY = (
    "SELECT count(*) FROM pg_indexes WHERE schemaname = 'public' AND indexname LIKE 'idx_bench_%'"
)
FORBIDDEN_OUTPUT = ("sk-", "postgresql://", "sandbox_ro", "sandbox_ddl")


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_eval_fake_provider_offline_reports_full_benchmark(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PGOPTIMA_LLM_API_KEY", raising=False)
    monkeypatch.setenv("PGOPTIMA_LLM_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("PGOPTIMA_LLM_TIMEOUT_S", "0.1")

    def _forbidden_send(*args: object, **kwargs: object) -> None:
        raise AssertionError("the fake provider must not use the network")

    monkeypatch.setattr(httpx.Client, "send", _forbidden_send)
    monkeypatch.setattr(httpx.AsyncClient, "send", _forbidden_send)

    result = CliRunner().invoke(
        app,
        ["eval", "--dataset", str(DATASET), "--provider", "fake"],
    )
    combined = result.stdout + result.stderr
    assert result.exit_code == 0, combined

    payload = json.loads(result.stdout)
    assert payload["provider"] == "fake"
    assert payload["total"] == 18
    assert payload["passed"] == 18
    assert payload["failed"] == 0

    metrics = payload["metrics"]
    assert metrics["route_accuracy"] == 100.0
    assert metrics["status_accuracy"] == 100.0
    assert metrics["semantic_equivalence_rate"] == 100.0
    assert metrics["optimization_success_rate"] == 100.0

    cases = payload["cases"]
    assert len(cases) == 18
    assert sum(1 for case in cases if case["status"] == "accepted") == 10
    assert sum(1 for case in cases if case["status"] == "no_improvement_found") == 2

    for forbidden in FORBIDDEN_OUTPUT:
        assert forbidden not in combined

    settings = Settings(_env_file=None)
    with psycopg.connect(settings.sandbox_ro_dsn, connect_timeout=2) as connection:
        row = connection.execute(BENCHMARK_INDEX_QUERY).fetchone()
    assert row is not None
    assert row[0] == 0


def test_eval_rejects_seventeen_case_dataset(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    data = json.loads(DATASET.read_text(encoding="utf-8"))
    data["cases"] = data["cases"][:-1]
    dataset = tmp_path / "seventeen_cases.json"
    dataset.write_text(json.dumps(data), encoding="utf-8")

    result = CliRunner().invoke(
        app,
        ["eval", "--dataset", str(dataset), "--provider", "fake"],
    )
    combined = result.stdout + result.stderr
    assert result.exit_code == 2, combined
    assert "invalid dataset" in combined.lower()


def test_eval_rejects_unknown_provider() -> None:
    result = CliRunner().invoke(
        app,
        ["eval", "--dataset", str(DATASET), "--provider", "bogus"],
    )
    combined = result.stdout + result.stderr
    assert result.exit_code == 2, combined
    assert "No such option" not in combined


def test_eval_openai_without_api_key_exits_two_with_sanitized_stderr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PGOPTIMA_LLM_API_KEY", raising=False)
    monkeypatch.setenv("PGOPTIMA_LLM_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("PGOPTIMA_LLM_TIMEOUT_S", "0.1")

    result = CliRunner().invoke(
        app,
        ["eval", "--dataset", str(DATASET), "--provider", "openai"],
    )
    combined = result.stdout + result.stderr
    assert result.exit_code == 2, combined
    assert "No such option" not in combined
    assert result.stderr.strip()
    for forbidden in FORBIDDEN_OUTPUT:
        assert forbidden not in combined
