"""Build a small marker and print a counter that resets in each fresh process."""

from mayacraft.sdk.canvas import Canvas

_calls = 0


def build(c: Canvas, brief: dict) -> None:
    """Place the brief's marker. Example: ``build(c, {"seed": 7})``."""
    global _calls
    _calls += 1
    print(f"build stdout: call {_calls}, seed {brief['seed']}")
    c.set(1, 0, 2, "stone")
