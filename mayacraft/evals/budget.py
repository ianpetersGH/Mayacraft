"""Eval budget: stops a batch when its time runs out or after a provider failure."""

import re
from time import monotonic

from mayacraft.providers.base import ProviderError


class BudgetExhausted(ProviderError):
    """The batch's time ran out before a prompt; e.g. ``BudgetExhausted('budget')``."""


class Budget:
    """A batch's wall-clock budget, checked between prompts; e.g. ``Budget(7200)``."""

    def __init__(self, seconds: float):
        self.deadline = monotonic() + seconds
        self.failure: Exception | None = None

    def check(self) -> None:
        """Raise the failure that stopped the batch, or BudgetExhausted once time is up."""
        if self.failure is None and monotonic() >= self.deadline:
            self.failure = BudgetExhausted("eval wall-clock budget exhausted")
        if self.failure is not None:
            raise self.failure

    def stop_on_provider_error(self, error: Exception) -> bool:
        """Stop the batch if error is (or was raised from) a ProviderError; say whether."""
        for cause in (error, error.__cause__, error.__context__):
            if isinstance(cause, ProviderError):
                self.failure = self.failure or cause
                return True
        return False


def abort_summary(error: Exception | None) -> dict[str, str] | None:
    """Classify what stopped a batch for run.json; e.g. ``{"class": "quota", ...}``."""
    if error is None:
        return None
    label, message = "provider", str(error)
    if isinstance(error, BudgetExhausted):
        label = "budget"
    else:
        for name, pattern in (
            ("auth", r"login|auth|401|403"),
            ("quota", r"quota|rate[ -]limit|429|usage[ -]limit"),
            ("timeout", r"timed? out|timeout"),
        ):
            if re.search(pattern, message, re.I):
                label = name
                break
    return {"class": label, "message": message[:300]}
