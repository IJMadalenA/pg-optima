"""OpenAI-compatible chat-completions provider with strict JSON schemas."""

import time
from collections.abc import Callable, Sequence
from typing import TypeVar

import httpx
from pydantic import BaseModel

from pg_optima.config.env import Settings
from pg_optima.core.contracts import (
    DiagnosticReport,
    EvaluationFeedback,
    OptimizationCandidate,
    PlanMetrics,
    RouteDecision,
    RouterClassification,
    SchemaSnapshot,
)
from pg_optima.core.prompts import (
    build_diagnosis_messages,
    build_router_messages,
    build_synthesis_messages,
)
from pg_optima.infra.llm.pricing import calculate_cost_usd, get_price
from pg_optima.infra.protocols import LLMProviderError, LLMUsage

_RETRY_BACKOFF_S = 0.25
_ModelT = TypeVar("_ModelT", bound=BaseModel)


class _RetryableError(Exception):
    """Internal marker for failures eligible for the single retry."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _accumulate_usage(total: LLMUsage | None, usage: LLMUsage) -> LLMUsage:
    if total is None:
        return usage
    return LLMUsage(
        model=usage.model,
        prompt_tokens=total.prompt_tokens + usage.prompt_tokens,
        completion_tokens=total.completion_tokens + usage.completion_tokens,
        latency_ms=total.latency_ms + usage.latency_ms,
        cost_usd=total.cost_usd + usage.cost_usd,
    )


class OpenAICompatibleProvider:
    """LLMProvider backed by any OpenAI-compatible ``/chat/completions`` endpoint."""

    def __init__(
        self,
        settings: Settings,
        *,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._settings = settings
        self._sleep = sleep
        self._owns_client = client is None
        self._client = client if client is not None else httpx.Client()
        self._last_usage: LLMUsage | None = None
        self._accumulated_usage: LLMUsage | None = None

    @property
    def last_usage(self) -> LLMUsage | None:
        return self._last_usage

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def classify_route(self, sql: str, schema: SchemaSnapshot) -> RouterClassification:
        return self._complete(
            self._settings.llm_router_model,
            build_router_messages(sql, schema),
            RouterClassification,
        )

    def diagnose(
        self,
        sql: str,
        schema: SchemaSnapshot,
        baseline_metrics: PlanMetrics,
    ) -> DiagnosticReport:
        return self._complete(
            self._settings.llm_diagnosis_model,
            build_diagnosis_messages(sql, schema, baseline_metrics),
            DiagnosticReport,
        )

    def synthesize(
        self,
        sql: str,
        schema: SchemaSnapshot,
        diagnosis: DiagnosticReport,
        route: RouteDecision,
        feedback: Sequence[EvaluationFeedback] = (),
    ) -> OptimizationCandidate:
        return self._complete(
            self._settings.llm_synthesis_model,
            build_synthesis_messages(sql, schema, diagnosis, route, feedback),
            OptimizationCandidate,
        )

    def _complete(
        self,
        model: str,
        messages: list[dict[str, str]],
        response_model: type[_ModelT],
    ) -> _ModelT:
        self._last_usage = None
        self._accumulated_usage = None
        get_price(model)
        body: dict[str, object] = {
            "model": model,
            "messages": messages,
            "temperature": 0,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": response_model.__name__,
                    "strict": True,
                    "schema": response_model.model_json_schema(),
                },
            },
        }
        try:
            return self._post_once(model, body, response_model)
        except _RetryableError:
            self._sleep(_RETRY_BACKOFF_S)
        try:
            return self._post_once(model, body, response_model)
        except _RetryableError as exc:
            self._last_usage = self._accumulated_usage
            raise LLMProviderError(exc.message) from exc
        except LLMProviderError:
            self._last_usage = self._accumulated_usage
            raise

    def _post_once(
        self,
        model: str,
        body: dict[str, object],
        response_model: type[_ModelT],
    ) -> _ModelT:
        start = time.perf_counter()
        try:
            response = self._client.post(
                f"{self._settings.llm_base_url.rstrip('/')}/chat/completions",
                json=body,
                headers=self._headers(),
                timeout=self._settings.llm_timeout_s,
            )
        except httpx.TimeoutException as exc:
            raise LLMProviderError(f"llm request timed out: {type(exc).__name__}") from exc
        except httpx.HTTPError as exc:
            raise LLMProviderError(f"llm request failed: {type(exc).__name__}") from exc

        latency_ms = round((time.perf_counter() - start) * 1000)
        status = response.status_code
        if not 200 <= status < 300:
            if status == 429 or 500 <= status < 600:
                raise _RetryableError(f"llm http status {status}")
            raise LLMProviderError(f"llm http status {status}")

        try:
            payload = response.json()
            prompt_tokens = payload["usage"]["prompt_tokens"]
            completion_tokens = payload["usage"]["completion_tokens"]
            usage = LLMUsage(
                model=model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                latency_ms=latency_ms,
                cost_usd=calculate_cost_usd(model, prompt_tokens, completion_tokens),
            )
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise _RetryableError(f"invalid llm response: {type(exc).__name__}") from exc
        self._accumulated_usage = _accumulate_usage(self._accumulated_usage, usage)

        try:
            result = response_model.model_validate_json(payload["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise _RetryableError(f"invalid llm response: {type(exc).__name__}") from exc

        self._last_usage = self._accumulated_usage
        return result

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        api_key = self._settings.llm_api_key
        if api_key is not None:
            headers["Authorization"] = f"Bearer {api_key.get_secret_value()}"
        return headers
