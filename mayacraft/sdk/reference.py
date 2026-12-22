"""SDK reference: generates the LLM-facing API reference from SDK and part docstrings."""

from __future__ import annotations

import inspect
from collections.abc import Callable

from mayacraft.sdk import parts
from mayacraft.sdk.canvas import Canvas


def _entry(name: str, function: Callable[..., object]) -> str:
    signature = inspect.signature(function)
    parameters = [
        parameter.replace(annotation=inspect.Parameter.empty)
        for parameter in signature.parameters.values()
        if parameter.name not in {"self", "cls"}
    ]
    signature = signature.replace(parameters=parameters, return_annotation=inspect.Signature.empty)
    return f"### {name}{signature}\n{inspect.getdoc(function) or 'No documentation available.'}"


def parts_catalogue() -> str:
    """Render discovered part signatures and docstrings for the LLM."""
    return (
        "\n\n".join(
            _entry(f"parts.{part.name}", getattr(parts, part.name)) for part in parts.catalogue()
        )
        or "No parts are available yet."
    )


def render_reference() -> str:
    """Render the public Canvas API and part catalogue for the LLM."""
    methods = [
        _entry(f"Canvas.{name}", method)
        for name, method in inspect.getmembers(Canvas, callable)
        if not name.startswith("_")
    ]
    return "\n\n".join(
        [
            "## Canvas",
            _entry("Canvas", Canvas),
            *methods,
            "## Parts",
            parts_catalogue(),
        ]
    )
