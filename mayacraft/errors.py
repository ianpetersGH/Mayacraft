"""Failure text: shared kid-facing fallback and concise technical diagnostics."""

FAILED_MESSAGE = "Something went wrong. A grown-up can look at the details."


def describe(error: Exception, limit: int = 500) -> str:
    """Format an exception for an event or API response; e.g. `describe(ValueError("bad"))`."""
    return f"{type(error).__name__}: {error}"[:limit]
