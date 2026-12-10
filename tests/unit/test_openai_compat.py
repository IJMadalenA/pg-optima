"""Unit tests for the OpenAI-compatible LLM provider (phase 3, T2).

All HTTP traffic is served by `httpx.MockTransport`; no network and no real API key.
"""

import json
from collections.abc import Callable
from decimal import Decimal

import httpx
import pytest
from pydantic import SecretStr

from pg_optima.config.env import Settings
from pg_optima.core.contracts import RouteDecision, SchemaSnapshot
from pg_optima.infra.llm.openai_compat import OpenAICompatibleProvider
from pg_optima.infra.llm.pricing import UnknownModelError, calculate_cost_usd
from pg_optima.infra.protocols import LLMProviderError

SQL = "SELECT id FROM orders WHERE status = 'paid'"
ROUTE_CONTENT = json.dumps(
    {"route": "rewrite_only", "rationale": "rewrite the query with a sargable predicate"}
)
EMPTY_SCHEMA = SchemaSnapshot(tables=[])

Handler = Callable[[httpx.Request], httpx.Response]


def make_settings(**overrides: object) -> Settings:
    data: dict[str, object] = {
        "llm_base_url": "http://llm.test/v1",
        "llm_api_key": SecretStr("test-key"),
        "llm_router_model": "gpt-4o-mini",
        "llm_diagnosis_model": "gpt-4o-mini",
        "llm_synthesis_model": "gpt-4o-mini",
        "llm_timeout_s": 5.0,
    }
    data.update(overrides)
    return Settings.model_validate(data)


def make_provider(
    handler: Handler,
    sleeps: list[float],
    settings: Settings | None = None,
) -> OpenAICompatibleProvider:
    provider_settings = settings or make_settings()
    client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url=provider_settings.llm_base_url,
    )
    return OpenAICompatibleProvider(provider_settings, client=client, sleep=sleeps.append)


def completion_body(
    content: str,
    *,
    prompt_tokens: int = 12,
    completion_tokens: int = 7,
) -> dict[str, object]:
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "model": "gpt-4o-mini",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        },
    }


def test_success_sets_exact_last_usage_and_requests_json_schema() -> None:
    requests: list[httpx.Request] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        body = json.loads(request.content)
        assert body["model"] == "gpt-4o-mini"
        response_format = body["response_format"]
        assert response_format["type"] == "json_schema"
        assert response_format["json_schema"]["strict"] is True
        return httpx.Response(200, json=completion_body(ROUTE_CONTENT))

    provider = make_provider(handler, sleeps)

    classification = provider.classify_route(SQL, EMPTY_SCHEMA)

    assert classification.route is RouteDecision.REWRITE_ONLY
    assert len(requests) == 1
    assert requests[0].url.path == "/v1/chat/completions"
    assert sleeps == []

    usage = provider.last_usage
    assert usage is not None
    assert usage.model == "gpt-4o-mini"
    assert usage.prompt_tokens == 12
    assert usage.completion_tokens == 7
    assert isinstance(usage.latency_ms, int)
    assert usage.latency_ms >= 0
    assert usage.cost_usd == Decimal("0.000006")


def test_malformed_json_is_retried_once_then_succeeds() -> None:
    requests: list[httpx.Request] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        content = "this is not json" if len(requests) == 1 else ROUTE_CONTENT
        return httpx.Response(200, json=completion_body(content))

    provider = make_provider(handler, sleeps)

    classification = provider.classify_route(SQL, EMPTY_SCHEMA)

    assert classification.route is RouteDecision.REWRITE_ONLY
    assert len(requests) == 2
    assert len(sleeps) == 1


def test_malformed_json_twice_raises_after_two_requests() -> None:
    requests: list[httpx.Request] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=completion_body("still not json"))

    provider = make_provider(handler, sleeps)

    with pytest.raises(LLMProviderError):
        provider.classify_route(SQL, EMPTY_SCHEMA)

    assert len(requests) == 2
    assert len(sleeps) == 1


def test_http_429_is_retried_once() -> None:
    requests: list[httpx.Request] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(429, json={"error": {"message": "rate limited"}})
        return httpx.Response(200, json=completion_body(ROUTE_CONTENT))

    provider = make_provider(handler, sleeps)

    classification = provider.classify_route(SQL, EMPTY_SCHEMA)

    assert classification.route is RouteDecision.REWRITE_ONLY
    assert len(requests) == 2
    assert len(sleeps) == 1


def test_http_5xx_is_retried_once() -> None:
    requests: list[httpx.Request] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(500, json={"error": {"message": "server error"}})
        return httpx.Response(200, json=completion_body(ROUTE_CONTENT))

    provider = make_provider(handler, sleeps)

    classification = provider.classify_route(SQL, EMPTY_SCHEMA)

    assert classification.route is RouteDecision.REWRITE_ONLY
    assert len(requests) == 2
    assert len(sleeps) == 1


def test_http_401_is_not_retried() -> None:
    requests: list[httpx.Request] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(401, json={"error": {"message": "unauthorized"}})

    provider = make_provider(handler, sleeps)

    with pytest.raises(LLMProviderError):
        provider.classify_route(SQL, EMPTY_SCHEMA)

    assert len(requests) == 1
    assert sleeps == []


def test_http_400_is_not_retried() -> None:
    requests: list[httpx.Request] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(400, json={"error": {"message": "bad request"}})

    provider = make_provider(handler, sleeps)

    with pytest.raises(LLMProviderError):
        provider.classify_route(SQL, EMPTY_SCHEMA)

    assert len(requests) == 1
    assert sleeps == []


def test_timeout_is_not_retried() -> None:
    requests: list[httpx.Request] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        raise httpx.ReadTimeout("read timed out", request=request)

    provider = make_provider(handler, sleeps)

    with pytest.raises(LLMProviderError):
        provider.classify_route(SQL, EMPTY_SCHEMA)

    assert len(requests) == 1
    assert sleeps == []


def test_unknown_model_fails_before_any_http_request() -> None:
    requests: list[httpx.Request] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=completion_body(ROUTE_CONTENT))

    with pytest.raises(UnknownModelError):
        provider = make_provider(
            handler,
            sleeps,
            settings=make_settings(llm_router_model="gpt-4o-unlisted"),
        )
        provider.classify_route(SQL, EMPTY_SCHEMA)

    assert requests == []


def test_retry_accumulates_usage_from_both_attempts() -> None:
    requests: list[httpx.Request] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(
                200,
                json=completion_body(
                    "this is not json",
                    prompt_tokens=10,
                    completion_tokens=5,
                ),
            )
        return httpx.Response(
            200,
            json=completion_body(
                ROUTE_CONTENT,
                prompt_tokens=12,
                completion_tokens=7,
            ),
        )

    provider = make_provider(handler, sleeps)

    classification = provider.classify_route(SQL, EMPTY_SCHEMA)

    assert classification.route is RouteDecision.REWRITE_ONLY
    assert len(requests) == 2
    usage = provider.last_usage
    assert usage is not None
    assert usage.prompt_tokens == 22
    assert usage.completion_tokens == 12
    assert usage.cost_usd == calculate_cost_usd("gpt-4o-mini", 10, 5) + calculate_cost_usd(
        "gpt-4o-mini", 12, 7
    )


def test_second_failure_exposes_first_attempt_usage() -> None:
    requests: list[httpx.Request] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(
                200,
                json=completion_body(
                    "this is not json",
                    prompt_tokens=10,
                    completion_tokens=5,
                ),
            )
        return httpx.Response(500, json={"error": {"message": "server error"}})

    provider = make_provider(handler, sleeps)

    with pytest.raises(LLMProviderError):
        provider.classify_route(SQL, EMPTY_SCHEMA)

    assert len(requests) == 2
    usage = provider.last_usage
    assert usage is not None
    assert usage.prompt_tokens == 10
    assert usage.completion_tokens == 5
    assert usage.cost_usd == calculate_cost_usd("gpt-4o-mini", 10, 5)
