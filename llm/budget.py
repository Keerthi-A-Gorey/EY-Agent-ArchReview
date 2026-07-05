"""Per-review token budget accounting."""
from __future__ import annotations

from common.errors import BudgetExceededError


class TokenBudget:
    """Tracks token usage for a single review run."""

    def __init__(self, limit: int = 50_000) -> None:
        self._limit = limit
        self._used = 0

    @property
    def limit(self) -> int:
        return self._limit

    @property
    def used(self) -> int:
        return self._used

    @property
    def remaining(self) -> int:
        return max(0, self._limit - self._used)

    def consume(self, tokens: int) -> None:
        """Record token usage. Raises BudgetExceededError if limit is breached."""
        self._used += tokens
        if self._used > self._limit:
            raise BudgetExceededError(
                f"Token budget exceeded: used {self._used} / {self._limit}"
            )

    def check(self, tokens: int) -> None:
        """Check whether consuming `tokens` would exceed the budget."""
        if self._used + tokens > self._limit:
            raise BudgetExceededError(
                f"Requested {tokens} tokens would exceed budget "
                f"({self._used} used, {self._limit} limit)"
            )

    def summary(self) -> dict:
        return {
            "limit": self._limit,
            "used": self._used,
            "remaining": self.remaining,
            "pct_used": round(self._used / self._limit * 100, 1) if self._limit else 0,
        }
