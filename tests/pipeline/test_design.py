"""Design stage tests: fake completions, prompt inputs and executable worked examples."""

import json
import re

import pytest

from mayacraft.models import Brief, BuildRequest
from mayacraft.palette import load_palette
from mayacraft.palette.summary import palette_summary
from mayacraft.pipeline import design
from mayacraft.pipeline.context import JobContext
from mayacraft.sdk.canvas import Canvas
from mayacraft.sdk.reference import render_reference

_SCRIPT = (
    "from mayacraft.sdk.canvas import Canvas\n\n"
    "def build(c: Canvas, brief: dict) -> None:\n    pass\n"
)


def _brief(size_class):
    return {
        "title": "A child's castle",
        "summary": "A pink castle with a courtyard",
        "size_class": size_class,
        "footprint": {"w": 48, "d": 48, "h": 32},
        "basemap": "grass",
        "scale": "Walk through its gate",
        "orientation": "Gate faces north",
        "components": [{"name": "gate", "how": "Carve a doorway", "materials": ["pink_concrete"]}],
        "palette": ["pink_concrete", "oak_log[axis=x]"],
        "spawn": {"x": 24, "z": 2, "facing": "south"},
        "seed": 7,
    }


def _fake_helpers(monkeypatch, response):
    calls = []

    def complete(ctx, stage, messages, *, json_schema=None):
        calls.append((ctx, stage, messages, json_schema))
        return response

    monkeypatch.setattr(design.llm, "complete", complete)
    return calls


@pytest.mark.parametrize(
    ("size_class", "expected", "excluded"),
    [
        ("small", ("tiny-flower-turtle", "garden-blue-clubhouse"), "village-lantern-green"),
        ("medium", ("tiny-flower-turtle", "garden-blue-clubhouse"), "village-lantern-green"),
        ("big", ("garden-blue-clubhouse", "village-lantern-green"), "tiny-flower-turtle"),
        ("huge", ("garden-blue-clubhouse", "village-lantern-green"), "tiny-flower-turtle"),
    ],
)
def test_stage_writes_first_python_block_and_complete_prompt(
    tmp_path, monkeypatch, size_class, expected, excluded
):
    """Exercise design offline.

    Example: test_stage_writes_first_python_block_and_complete_prompt(...).
    """
    (tmp_path / "brief.json").write_text(json.dumps(_brief(size_class)))
    calls = _fake_helpers(
        monkeypatch, f"Here it is.\n```PYTHON\n{_SCRIPT}```\n```python\nwrong\n```"
    )
    ctx = JobContext(tmp_path, None, None, request=BuildRequest("test"))
    design.run(ctx)
    assert (tmp_path / "build.py").read_text() == _SCRIPT
    assert len(calls) == 1
    assert calls[0][0] is ctx
    assert calls[0][1] == "design"
    assert calls[0][3] is None
    (message,) = calls[0][2]
    assert message["role"] == "user"
    prompt = message["content"]
    for term in (
        "A child's castle",
        '"seed": 7',
        "Canvas.box(",
        "mayacraft.sdk",
        "itertools",
        "numpy",
        "+x east",
        "Return one fenced",
        "pure deterministic",
        "parts.tree",
    ):
        assert term in prompt
    assert palette_summary() in prompt
    assert render_reference() in prompt
    positions = []
    for example_id in expected:
        example = design._EXAMPLES_DIR / example_id
        raw = json.loads((example / "brief.json").read_text())
        heading = f"### {example_id} ({raw['size_class']})"
        positions.append(prompt.index(heading))
        compact = json.dumps(raw, separators=(",", ":"), ensure_ascii=False)
        assert f"```json\n{compact}\n```" in prompt
        assert f"```python\n{(example / 'build.py').read_text()}\n```" in prompt
    assert positions == sorted(positions)
    assert excluded not in prompt
    assert prompt.count("```python") == 2
    assert not any(path.name.startswith("canvas") for path in tmp_path.iterdir())


@pytest.mark.parametrize("size_class", ["small", "medium", "big", "huge"])
@pytest.mark.parametrize(
    ("available", "small_medium", "big_huge"),
    [
        (("huge", "big", "small", "medium"), ("small", "medium"), ("medium", "big")),
        (("big", "small"), ("small",), ("small", "big")),
        (("medium", "small"), ("small", "medium"), ("medium",)),
        (("small",), ("small",), ("small",)),
        (("huge", "big"), (), ("big",)),
        ((), (), ()),
    ],
)
def test_file_examples_choose_classes_with_smaller_fallback(
    tmp_path, monkeypatch, size_class, available, small_medium, big_huge
):
    """Choose discovered sizes and sorted ids.

    Example: test_file_examples_choose_classes_with_smaller_fallback(...).
    """
    root = tmp_path / "examples"
    root.mkdir()
    for size in available:
        for prefix in ("z", "a"):
            example = root / f"{prefix}-{size}"
            example.mkdir()
            (example / "brief.json").write_text(json.dumps(_brief(size)))
            (example / "build.py").write_text(_SCRIPT)
    (root / "README.md").write_text("not an example directory")
    monkeypatch.setattr(design, "_EXAMPLES_DIR", root)
    prompt_examples = design._examples(size_class)
    selected = small_medium if size_class in {"small", "medium"} else big_huge
    expected = [(f"{prefix}-{size}", size) for size in selected for prefix in ("a", "z")]
    assert re.findall(r"^### ([\w-]+) \((\w+)\)$", prompt_examples, re.MULTILINE) == expected
    for example_id, size in expected:
        compact = json.dumps(_brief(size), separators=(",", ":"), ensure_ascii=False)
        assert f"```json\n{compact}\n```" in prompt_examples
        assert f"```python\n{_SCRIPT}\n```" in prompt_examples
        assert prompt_examples.count(f"### {example_id} ({size})") == 1


@pytest.mark.parametrize("previous", [False, True])
def test_unfenced_response_never_writes_build(tmp_path, monkeypatch, previous):
    """Reject missing fences; example: test_unfenced_response_never_writes_build(tmp, mp, False)."""
    (tmp_path / "brief.json").write_text(json.dumps(_brief("small")))
    if previous:
        (tmp_path / "build.py").write_text("previous")
    _fake_helpers(monkeypatch, "No usable fenced code")
    with pytest.raises(ValueError, match="Python block"):
        design.run(JobContext(tmp_path, None, None, request=BuildRequest("test")))
    assert (tmp_path / "build.py").exists() is previous
    if previous:
        assert (tmp_path / "build.py").read_text() == "previous"


def test_write_error_propagates(tmp_path, monkeypatch):
    """Propagate persistence failures; example: test_write_error_propagates(tmp, mp)."""
    (tmp_path / "brief.json").write_text(json.dumps(_brief("small")))
    (tmp_path / "build.py").mkdir()
    _fake_helpers(monkeypatch, f"```python\n{_SCRIPT}```")
    with pytest.raises(IsADirectoryError):
        design.run(JobContext(tmp_path, None, None, request=BuildRequest("test")))


@pytest.mark.parametrize(
    "example", sorted(design._EXAMPLES_DIR.glob("*/brief.json")), ids=lambda path: path.parent.name
)
def test_worked_examples_build_with_valid_palette(example):
    """Run SDK examples offline.

    Example: test_worked_examples_build_with_valid_palette(example_path).
    """
    brief = Brief.from_dict(json.loads(example.read_text())).to_dict()
    dimensions = brief["footprint"]
    code = (example.parent / "build.py").read_text()
    namespace = {}
    exec(code, namespace)
    canvas = Canvas(dimensions["w"], dimensions["d"], dimensions["h"])
    namespace["build"](canvas, brief)
    assert canvas.count() > 0
    assert canvas.clipped == 0
    palette = load_palette()
    for block in canvas.blocks[1:]:  # Only index zero is the untouched sentinel.
        palette.resolve(block)
