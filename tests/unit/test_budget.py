"""Unit tests for `pg_optima.core.budget` (phase 1, Task 5)."""

import dataclasses
from decimal import Decimal

import pytest

from pg_optima.core.budget import BudgetTracker


def test_can_afford_at_exact_limits() -> None:
    tracker = BudgetTracker(
        max_tokens=100,
        max_cost_usd=Decimal("1.00"),
        used_tokens=90,
        used_cost_usd=Decimal("0.90"),
    )

    assert tracker.can_afford(10, Decimal("0.10")) is True


def test_can_afford_rejects_token_overflow() -> None:
    tracker = BudgetTracker(
        max_tokens=100,
        max_cost_usd=Decimal("1.00"),
        used_tokens=90,
        used_cost_usd=Decimal("0.00"),
    )

    assert tracker.can_afford(11, Decimal("0.00")) is False


def test_can_afford_rejects_cost_overflow() -> None:
    tracker = BudgetTracker(
        max_tokens=100,
        max_cost_usd=Decimal("0.10"),
        used_tokens=0,
        used_cost_usd=Decimal("0.00"),
    )

    assert tracker.can_afford(0, Decimal("0.15")) is False


def test_can_afford_fail_closed_on_missing_cost() -> None:
    tracker = BudgetTracker(max_tokens=100, max_cost_usd=Decimal("1.00"))

    assert tracker.can_afford(1, None) is False


@pytest.mark.parametrize(
    ("estimated_tokens", "estimated_cost_usd"),
    [
        (-1, Decimal("0.01")),
        (1, Decimal("-0.01")),
        (1, Decimal("NaN")),
    ],
)
def test_can_afford_fail_closed_on_negative_estimates(
    estimated_tokens: int,
    estimated_cost_usd: Decimal,
) -> None:
    tracker = BudgetTracker(max_tokens=100, max_cost_usd=Decimal("1.00"))

    assert tracker.can_afford(estimated_tokens, estimated_cost_usd) is False


def test_charge_returns_new_tracker() -> None:
    original = BudgetTracker(
        max_tokens=100,
        max_cost_usd=Decimal("1.00"),
        used_tokens=10,
        used_cost_usd=Decimal("0.10"),
    )

    charged = original.charge(
        prompt_tokens=5,
        completion_tokens=7,
        cost_usd=Decimal("0.05"),
    )

    assert charged is not original
    assert original.used_tokens == 10
    assert original.used_cost_usd == Decimal("0.10")
    assert charged.used_tokens == 22
    assert charged.used_cost_usd == Decimal("0.15")
    assert charged.max_tokens == original.max_tokens
    assert charged.max_cost_usd == original.max_cost_usd


def test_charge_accumulates_decimal_exactly() -> None:
    original = BudgetTracker(
        max_tokens=1000,
        max_cost_usd=Decimal("1.00"),
        used_cost_usd=Decimal("0.1"),
    )

    charged = original.charge(0, 0, Decimal("0.2"))

    assert charged.used_cost_usd == Decimal("0.3")
    assert Decimal("0.1") + Decimal("0.2") == Decimal("0.3")


@pytest.mark.parametrize(
    ("prompt_tokens", "completion_tokens", "cost_usd"),
    [
        (-1, 0, Decimal("0.00")),
        (0, -1, Decimal("0.00")),
        (0, 0, Decimal("-0.01")),
    ],
)
def test_charge_rejects_negative_values(
    prompt_tokens: int,
    completion_tokens: int,
    cost_usd: Decimal,
) -> None:
    tracker = BudgetTracker(max_tokens=100, max_cost_usd=Decimal("1.00"))

    with pytest.raises(ValueError):
        tracker.charge(prompt_tokens, completion_tokens, cost_usd)


@pytest.mark.parametrize(
    "cost_usd",
    [Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity")],
)
def test_charge_rejects_non_finite_decimal(cost_usd: Decimal) -> None:
    tracker = BudgetTracker(max_tokens=100, max_cost_usd=Decimal("1.00"))

    with pytest.raises(ValueError):
        tracker.charge(0, 0, cost_usd)


def test_remaining_values_are_exact() -> None:
    tracker = BudgetTracker(
        max_tokens=100,
        max_cost_usd=Decimal("0.50"),
        used_tokens=30,
        used_cost_usd=Decimal("0.20"),
    )

    assert tracker.remaining_tokens == 70
    assert tracker.remaining_cost_usd == Decimal("0.30")


def test_remaining_values_never_negative() -> None:
    tracker = BudgetTracker(
        max_tokens=10,
        max_cost_usd=Decimal("0.10"),
        used_tokens=15,
        used_cost_usd=Decimal("0.15"),
    )

    assert tracker.remaining_tokens == 0
    assert tracker.remaining_cost_usd == Decimal("0")


@pytest.mark.parametrize(
    "overrides",
    [
        {"max_tokens": -1},
        {"max_cost_usd": Decimal("-0.01")},
        {"used_tokens": -1},
        {"used_cost_usd": Decimal("-0.01")},
    ],
)
def test_construction_rejects_negative_limits(overrides: dict[str, object]) -> None:
    data: dict[str, object] = {
        "max_tokens": 100,
        "max_cost_usd": Decimal("1.00"),
        "used_tokens": 0,
        "used_cost_usd": Decimal("0"),
    }
    data.update(overrides)

    with pytest.raises(ValueError):
        BudgetTracker(**data)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "overrides",
    [
        {"max_cost_usd": Decimal("NaN")},
        {"used_cost_usd": Decimal("Infinity")},
    ],
)
def test_construction_rejects_non_finite_values(
    overrides: dict[str, object],
) -> None:
    data: dict[str, object] = {
        "max_tokens": 100,
        "max_cost_usd": Decimal("1.00"),
        "used_tokens": 0,
        "used_cost_usd": Decimal("0"),
    }
    data.update(overrides)

    with pytest.raises(ValueError):
        BudgetTracker(**data)  # type: ignore[arg-type]


def test_defaults_are_zero() -> None:
    tracker = BudgetTracker(max_tokens=10, max_cost_usd=Decimal("0.10"))

    assert tracker.used_tokens == 0
    assert tracker.used_cost_usd == Decimal("0")


def test_zero_limits_are_valid() -> None:
    tracker = BudgetTracker(max_tokens=0, max_cost_usd=Decimal("0"))

    assert tracker.can_afford(0, Decimal("0")) is True
    charged = tracker.charge(0, 0, Decimal("0"))
    assert charged.used_tokens == 0
    assert charged.used_cost_usd == Decimal("0")


def test_tracker_is_frozen() -> None:
    tracker = BudgetTracker(max_tokens=10, max_cost_usd=Decimal("0.10"))

    with pytest.raises(dataclasses.FrozenInstanceError):
        tracker.used_tokens = 1  # ty: ignore[invalid-assignment]


def test_charge_zero_values_allowed() -> None:
    tracker = BudgetTracker(max_tokens=10, max_cost_usd=Decimal("0.10"))

    charged = tracker.charge(0, 0, Decimal("0"))

    assert charged.used_tokens == tracker.used_tokens
    assert charged.used_cost_usd == tracker.used_cost_usd
