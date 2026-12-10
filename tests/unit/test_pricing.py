"""Unit tests for exact LLM pricing and usage accounting (phase 3, T1)."""

import dataclasses
from decimal import Decimal

import pytest

from pg_optima.infra.llm.pricing import (
    ModelPrice,
    UnknownModelError,
    calculate_cost_usd,
    get_price,
)
from pg_optima.infra.protocols import LLMUsage


def test_price_table_matches_frozen_values() -> None:
    assert get_price("gpt-4o-mini") == ModelPrice(
        input_per_1m=Decimal("0.15"),
        output_per_1m=Decimal("0.60"),
    )
    assert get_price("gpt-4o") == ModelPrice(
        input_per_1m=Decimal("2.50"),
        output_per_1m=Decimal("10.00"),
    )


def test_one_million_prompt_tokens_costs_exact_input_price() -> None:
    assert calculate_cost_usd("gpt-4o-mini", 1_000_000, 0) == Decimal("0.15")
    assert calculate_cost_usd("gpt-4o", 1_000_000, 0) == Decimal("2.50")


def test_one_million_completion_tokens_costs_exact_output_price() -> None:
    assert calculate_cost_usd("gpt-4o-mini", 0, 1_000_000) == Decimal("0.60")
    assert calculate_cost_usd("gpt-4o", 0, 1_000_000) == Decimal("10.00")


def test_cost_is_decimal_exact_for_small_token_counts() -> None:
    cost = calculate_cost_usd("gpt-4o-mini", 12, 0)

    assert isinstance(cost, Decimal)
    assert cost == Decimal("0.0000018")
    assert cost != Decimal(str(12 * 0.15)) / Decimal(1_000_000)


def test_cost_combines_prompt_and_completion_tokens() -> None:
    cost = calculate_cost_usd("gpt-4o", 3, 7)

    assert isinstance(cost, Decimal)
    assert cost == Decimal("0.0000775")


def test_zero_tokens_cost_zero() -> None:
    assert calculate_cost_usd("gpt-4o-mini", 0, 0) == Decimal("0")
    assert calculate_cost_usd("gpt-4o", 0, 0) == Decimal("0")


@pytest.mark.parametrize(
    ("prompt_tokens", "completion_tokens"),
    [(-1, 0), (0, -1), (-3, -7)],
)
def test_negative_tokens_raise(prompt_tokens: int, completion_tokens: int) -> None:
    with pytest.raises(ValueError):
        calculate_cost_usd("gpt-4o-mini", prompt_tokens, completion_tokens)


def test_unknown_model_price_raises_unknown_model_error() -> None:
    with pytest.raises(UnknownModelError):
        get_price("gpt-5-unlisted")


def test_unknown_model_cost_raises_unknown_model_error() -> None:
    with pytest.raises(UnknownModelError):
        calculate_cost_usd("gpt-5-unlisted", 1, 1)


def test_unknown_model_error_is_a_value_error() -> None:
    assert issubclass(UnknownModelError, ValueError)


def make_usage(**overrides: object) -> LLMUsage:
    data: dict[str, object] = {
        "model": "gpt-4o-mini",
        "prompt_tokens": 10,
        "completion_tokens": 5,
        "latency_ms": 3,
        "cost_usd": Decimal("0.0000045"),
    }
    data.update(overrides)
    return LLMUsage(**data)  # type: ignore[arg-type]


def test_llm_usage_is_frozen() -> None:
    usage = make_usage()

    with pytest.raises(dataclasses.FrozenInstanceError):
        usage.prompt_tokens = 11  # ty: ignore[invalid-assignment]


@pytest.mark.parametrize(
    "overrides",
    [
        {"model": ""},
        {"prompt_tokens": -1},
        {"completion_tokens": -1},
        {"latency_ms": -1},
        {"cost_usd": Decimal("-0.01")},
        {"cost_usd": Decimal("NaN")},
        {"cost_usd": Decimal("Infinity")},
    ],
)
def test_llm_usage_rejects_invalid_values(overrides: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        make_usage(**overrides)


def test_llm_usage_accepts_zero_values() -> None:
    usage = make_usage(prompt_tokens=0, completion_tokens=0, latency_ms=0, cost_usd=Decimal("0"))

    assert usage.prompt_tokens == 0
    assert usage.completion_tokens == 0
    assert usage.latency_ms == 0
    assert usage.cost_usd == Decimal("0")
