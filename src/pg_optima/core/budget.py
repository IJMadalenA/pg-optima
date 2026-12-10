"""Immutable token and cost budget accounting."""

from dataclasses import dataclass, replace
from decimal import Decimal


@dataclass(frozen=True)
class BudgetTracker:
    max_tokens: int
    max_cost_usd: Decimal
    used_tokens: int = 0
    used_cost_usd: Decimal = Decimal("0")

    def __post_init__(self) -> None:
        if self.max_tokens < 0 or self.used_tokens < 0:
            raise ValueError("token budgets must be non-negative")
        if not self.max_cost_usd.is_finite() or not self.used_cost_usd.is_finite():
            raise ValueError("cost budgets must be finite")
        if self.max_cost_usd < 0 or self.used_cost_usd < 0:
            raise ValueError("cost budgets must be non-negative")

    def can_afford(
        self,
        estimated_tokens: int,
        estimated_cost_usd: Decimal | None,
    ) -> bool:
        if estimated_cost_usd is None:
            return False
        if not estimated_cost_usd.is_finite():
            return False
        if estimated_tokens < 0 or estimated_cost_usd < 0:
            return False
        return (
            self.used_tokens + estimated_tokens <= self.max_tokens
            and self.used_cost_usd + estimated_cost_usd <= self.max_cost_usd
        )

    def charge(
        self,
        prompt_tokens: int,
        completion_tokens: int,
        cost_usd: Decimal,
    ) -> "BudgetTracker":
        if prompt_tokens < 0 or completion_tokens < 0:
            raise ValueError("token charges must be non-negative")
        if not cost_usd.is_finite() or cost_usd < 0:
            raise ValueError("cost charges must be finite and non-negative")
        return replace(
            self,
            used_tokens=self.used_tokens + prompt_tokens + completion_tokens,
            used_cost_usd=self.used_cost_usd + cost_usd,
        )

    @property
    def remaining_tokens(self) -> int:
        return max(0, self.max_tokens - self.used_tokens)

    @property
    def remaining_cost_usd(self) -> Decimal:
        return max(Decimal("0"), self.max_cost_usd - self.used_cost_usd)
