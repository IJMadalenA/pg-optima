"""Exact USD pricing for supported LLM models."""

from dataclasses import dataclass
from decimal import Decimal

_TOKENS_PER_PRICE_UNIT = Decimal(1_000_000)


@dataclass(frozen=True)
class ModelPrice:
    input_per_1m: Decimal
    output_per_1m: Decimal


PRICE_TABLE: dict[str, ModelPrice] = {
    "gpt-4o-mini": ModelPrice(
        input_per_1m=Decimal("0.15"),
        output_per_1m=Decimal("0.60"),
    ),
    "gpt-4o": ModelPrice(
        input_per_1m=Decimal("2.50"),
        output_per_1m=Decimal("10.00"),
    ),
}


class UnknownModelError(ValueError):
    """Raised when a model has no entry in the price table."""


def get_price(model: str) -> ModelPrice:
    try:
        return PRICE_TABLE[model]
    except KeyError:
        raise UnknownModelError(f"unknown model: {model}") from None


def calculate_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> Decimal:
    if prompt_tokens < 0 or completion_tokens < 0:
        raise ValueError("token counts must be non-negative")
    price = get_price(model)
    total = (
        Decimal(prompt_tokens) * price.input_per_1m
        + Decimal(completion_tokens) * price.output_per_1m
    )
    return total / _TOKENS_PER_PRICE_UNIT
