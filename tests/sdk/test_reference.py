"""SDK reference tests: public coverage, part discovery and prompt-sized output."""

import ast
import inspect
from pathlib import Path

from mayacraft.sdk import reference
from mayacraft.sdk.canvas import Canvas


def test_reference_covers_public_canvas_and_parts():
    """Check the generated guide; example: test_reference_covers_public_canvas_and_parts()."""
    text = reference.render_reference()
    for name, _method in inspect.getmembers(Canvas, callable):
        if not name.startswith("_"):
            assert f"Canvas.{name}(" in text
    assert "parts.tree(kind='oak', height=7)" in text
    assert "parts.catalogue(" not in text
    assert "PartInfo" not in text
    assert 1800 < len(text) / 4 < 3000  # Approximate tokens without a tokenizer dependency.


def test_reference_imports_stay_inside_sdk_and_stdlib():
    """Check layer-safe imports; example: test_reference_imports_stay_inside_sdk_and_stdlib()."""
    tree = ast.parse(Path(reference.__file__).read_text())
    imports = [node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    assert all(
        name.startswith("mayacraft.sdk") or not name.startswith("mayacraft") for name in imports
    )
