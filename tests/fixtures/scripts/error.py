"""Raise a deterministic build error for traceback capture."""


def build(c, brief) -> None:
    """Fail one attempt. Example: ``build(c, brief)``."""
    print("before build error")
    raise ValueError("fixture build error")
