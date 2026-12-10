"""Contract tests for provider configuration errors surfaced over HTTP.

The composition layer must validate the API key and the model names before any
network access. These tests assert the sanitized 503 contract without importing
the composition module itself.
"""

import json
from typing import Any

import pytest
from django.test import Client

from pg_optima.config.env import get_settings

pytestmark = [pytest.mark.integration, pytest.mark.django_db]

VALID_SQL = "SELECT id FROM orders LIMIT 1"


def _post() -> Any:
    client = Client(raise_request_exception=False)
    return client.post(
        "/api/v1/audits",
        data=json.dumps({"sql": VALID_SQL}),
        content_type="application/json",
    )


def _detail(response: Any) -> str:
    content_type = response.headers.get("Content-Type", "")
    assert content_type.startswith("application/json"), (
        f"expected a JSON error response, got {content_type!r}: {response.content[:400]!r}"
    )
    body = response.json()
    assert set(body) == {"detail"}
    detail = body["detail"]
    assert isinstance(detail, str)
    return detail


def test_post_without_api_key_returns_503_sanitized(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PGOPTIMA_LLM_API_KEY", raising=False)
    monkeypatch.setenv("PGOPTIMA_LLM_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("PGOPTIMA_LLM_TIMEOUT_S", "0.1")
    get_settings.cache_clear()
    try:
        response = _post()
    finally:
        get_settings.cache_clear()

    assert response.status_code == 503, response.content[:400]
    detail = _detail(response)
    lowered = detail.lower()
    assert "api_key" in lowered or "api key" in lowered, detail
    assert "sk-" not in detail
    assert "postgresql://" not in detail


def test_post_with_unknown_model_returns_503_without_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PGOPTIMA_LLM_API_KEY", "sk-test-secret")
    monkeypatch.setenv("PGOPTIMA_LLM_ROUTER_MODEL", "modelo-inexistente")
    monkeypatch.setenv("PGOPTIMA_LLM_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("PGOPTIMA_LLM_TIMEOUT_S", "0.1")
    get_settings.cache_clear()
    try:
        response = _post()
    finally:
        get_settings.cache_clear()

    assert response.status_code == 503, response.content[:400]
    detail = _detail(response)
    assert "modelo-inexistente" in detail, detail
    assert "unknown model" in detail.lower(), detail
    assert "sk-test-secret" not in detail
    assert "postgresql://" not in detail
