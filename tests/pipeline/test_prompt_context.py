"""Prompt context guards: recorded offline exchanges retain the SDK and budgets."""

import inspect
import json
import re
from pathlib import Path

import pytest

from mayacraft.config import Config
from mayacraft.models import Brief, BuildRequest, Component, Footprint, Spawn
from mayacraft.palette import parse_id
from mayacraft.palette.summary import palette_summary
from mayacraft.pipeline import design, plan
from mayacraft.pipeline.context import JobContext
from mayacraft.providers.fake import FakeProvider
from mayacraft.sdk import parts, shapes
from mayacraft.sdk.canvas import Canvas

_SCRIPT = "def build(c, brief):\n    pass\n"
_FIXTURE = Path(__file__).parents[1] / "fixtures" / "llm" / "generic" / "1-plan.json"


def _recorded_prompt(job_dir, stage):
    exchange = json.loads((job_dir / "llm" / f"1-{stage}.json").read_text())
    assert exchange["error"] is None
    (message,) = exchange["messages"]
    assert message["role"] == "user"
    return message["content"]


@pytest.mark.parametrize("size_class", ["small", "medium", "big", "huge"])
def test_design_context_fits_budget_and_covers_sdk(tmp_path, size_class):
    """Guard each design size; e.g. test_design_context_fits_budget_and_covers_sdk(tmp, 'big')."""
    config = Config()
    side = getattr(config.limits.max_side, size_class)
    height = getattr(config.limits.max_height, size_class)
    brief = Brief(
        title="Pink courtyard",
        summary="A pink castle courtyard with an oak beam",
        size_class=size_class,
        footprint=Footprint(side, side, height),
        basemap="grass",
        scale="Walk through its gate",
        orientation="Gate faces north",
        components=[Component("gate", "Carve a doorway", ["pink_concrete"])],
        palette=["pink_concrete", "oak_log[axis=x]"],
        spawn=Spawn(side // 2, 2, "south"),
        seed=7,
        budget=Footprint(side, side, height),
    )
    (tmp_path / "brief.json").write_text(json.dumps(brief.to_dict()))
    provider = FakeProvider([f"```python\n{_SCRIPT}```\n"])
    design.run(JobContext(tmp_path, config, provider, request=BuildRequest("test")))
    prompt = _recorded_prompt(tmp_path, "design")
    assert len(prompt) <= 80_000  # ~4 characters per token
    catalogue = parts.catalogue()
    assert catalogue
    for part in catalogue:
        assert f"parts.{part.name}(" in prompt
    for name, _method in inspect.getmembers(Canvas, callable):
        if not name.startswith("_"):
            assert f"Canvas.{name}(" in prompt
    for name, function in inspect.getmembers(shapes, inspect.isfunction):
        if not name.startswith("_") and function.__module__ == shapes.__name__:
            assert f"Canvas.{name}(" in prompt
    assert palette_summary() in prompt
    for block in brief.palette:
        block_id = re.escape(parse_id(block).name)
        assert re.search(rf"(?:^|[:,] ){block_id}(?=\[|,|$)", prompt, re.MULTILINE)
    assert (tmp_path / "build.py").read_text() == _SCRIPT
    assert len(provider.calls) == 1


def test_plan_context_fits_budget(tmp_path):
    """Guard the recorded plan prompt; e.g. test_plan_context_fits_budget(tmp)."""
    provider = FakeProvider([_FIXTURE.read_text()])
    ctx = JobContext(tmp_path, Config(), provider, request=BuildRequest("a pink courtyard"))
    plan.run(ctx)
    prompt = _recorded_prompt(tmp_path, "plan")
    assert len(prompt) <= 80_000  # ~4 characters per token
    assert len(provider.calls) == 1
    assert (tmp_path / "brief.json").is_file()
