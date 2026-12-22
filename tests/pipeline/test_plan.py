"""Plan stage tests: strict briefs, request fidelity and offline prompt inputs."""

import copy
import json
import re
from dataclasses import fields, replace

import pytest

from mayacraft.config import Config, LimitsConfig, SizeBudget
from mayacraft.models import Brief, BuildRequest, Component, Footprint, Spawn
from mayacraft.palette.summary import palette_summary
from mayacraft.pipeline import plan
from mayacraft.pipeline.context import JobContext
from mayacraft.sdk.animals import KINDS
from mayacraft.sdk.parts import catalogue


@pytest.fixture
def plan_job(tmp_path, monkeypatch):
    response = {
        "title": "Pink Castle",
        "summary": "A pink castle with a dragon.",
        "size_class": "medium",
        "footprint": {"w": 60, "d": 55, "h": 40},
        "basemap": "grass",
        "scale": "Walls 12 blocks high.",
        "orientation": "Gate faces south.",
        "components": [{"name": "castle", "how": "boxes", "materials": ["pink_concrete"]}],
        "palette": ["pink_concrete"],
        "spawn": {"x": 30, "z": 50, "facing": "north"},
        "notes": None,
    }
    calls, events = [], []

    def render(name, values, *, prompts_dir=None):
        return (prompts_dir / f"{name}.md").read_text().format(**values)

    def complete(ctx, stage, messages, *, json_schema):
        calls.append((stage, messages, json_schema))
        return copy.deepcopy(response)

    monkeypatch.setattr(plan.llm, "render_prompt", render)
    monkeypatch.setattr(plan.llm, "complete_json", complete)
    ctx = JobContext(tmp_path, Config(), None, events.append, request=BuildRequest("a pink castle"))
    return ctx, response, calls, events


def read_brief(ctx):
    return json.loads((ctx.job_dir / "brief.json").read_text())


def test_schema_is_strict_and_agrees_with_records(plan_job):
    ctx, _, calls, _ = plan_job
    assert plan.run(ctx) is None
    schema = calls[0][2]
    assert set(schema["properties"]) == {f.name for f in fields(Brief)} - {
        "seed",
        "budget",
    }

    def walk(node):
        assert set(node) <= {
            "type",
            "properties",
            "required",
            "additionalProperties",
            "items",
            "enum",
        }
        if node["type"] == "object":
            assert node["additionalProperties"] is False
            assert set(node["required"]) == set(node["properties"])
            for child in node["properties"].values():
                walk(child)
        if node["type"] == "array":
            walk(node["items"])

    walk(schema)
    for name, record in [("footprint", Footprint), ("spawn", Spawn)]:
        assert set(schema["properties"][name]["properties"]) == {f.name for f in fields(record)}
    assert set(schema["properties"]["components"]["items"]["properties"]) == {
        f.name for f in fields(Component)
    }
    assert schema["properties"]["notes"]["type"] == ["string", "null"]
    assert read_brief(ctx)["notes"] == ""


def test_prompt_contains_request_budgets_palette_and_parts_catalogue(plan_job):
    ctx, _, calls, _ = plan_job
    plan.run(ctx)
    stage, messages, _ = calls[0]
    assert stage == "plan" and len(calls) == 1
    prompt = messages[0]["content"]
    for text in [
        json.dumps(ctx.request.to_dict()),
        '"huge": {"w": 384, "d": 384, "h": 192}',
        "seven",
        "generous and literal",
        "gravity: ",
        "needs_support: ",
        "fluid: ",
        "oak_log[axis=y|x|z]",
        "Behaviour:",
        "6 water blocks",
        "notes may be null",
    ]:
        assert text in prompt
    assert palette_summary() in prompt
    assert ", ".join(KINDS) in prompt
    assert "Catalogue empty" not in prompt
    entries = catalogue()
    assert entries
    for part in entries:
        assert f"- parts.{part.name}{part.signature}: {part.summary}" in prompt
    assert len(prompt) < 80_000  # ~4 characters per token


@pytest.mark.parametrize("chosen, expected", [("huge", "medium"), ("small", "small")])
def test_choice_ceiling_and_custom_budget(plan_job, chosen, expected):
    ctx, response, _, _ = plan_job
    limits = LimitsConfig(max_side=SizeBudget(10, 20, 30, 40), max_height=SizeBudget(5, 6, 7, 8))
    ctx = replace(ctx, config=Config(limits=limits))
    response.update(size_class=chosen, footprint={"w": 999, "d": 0, "h": 999})
    plan.run(ctx)
    brief = read_brief(ctx)
    side, height = (20, 6) if expected == "medium" else (10, 5)
    assert brief["size_class"] == expected
    assert brief["footprint"] == {"w": side, "d": 1, "h": height}
    assert brief["budget"] == {"w": side, "d": side, "h": height}


@pytest.mark.parametrize("basemap", ["grass", "sand", "snow", "stone", "water"])
def test_new_basemap_fidelity(plan_job, basemap):
    ctx, response, _, _ = plan_job
    ctx = replace(ctx, request=BuildRequest("a castle", basemap=basemap))
    response["basemap"] = "sand"
    plan.run(ctx)
    assert read_brief(ctx)["basemap"] == basemap


def test_add_ignores_selected_basemap_and_seed_is_repeatable(plan_job):
    ctx, response, _, _ = plan_job
    ctx = replace(ctx, request=BuildRequest("a boat", mode="add", basemap="ignored"))
    response["basemap"] = "water"
    plan.run(ctx)
    first = read_brief(ctx)
    plan.run(replace(ctx, job_dir=ctx.job_dir / "other"))
    assert first["seed"] == read_brief(replace(ctx, job_dir=ctx.job_dir / "other"))["seed"]
    assert isinstance(first["seed"], int)
    assert first["basemap"] == "water"


def test_palette_variants_and_component_materials_are_filtered_with_warning(plan_job):
    ctx, response, _, events = plan_job
    valid = "oak_log[axis=x]"
    invalid = ["unicorn", "stone[axis=x]", "oak_log[axis=sideways]", "../stone"]
    response["palette"] = [valid, *invalid]
    response["components"][0]["materials"] = ["stone", *invalid]
    plan.run(ctx)
    brief = read_brief(ctx)
    assert brief["palette"] == [valid]
    assert brief["components"][0]["materials"] == ["stone"]
    warnings = [event for event in events if "Warning" in event.message]
    assert len(warnings) == 1 and warnings[0].data == {"palette_ids": sorted(invalid)}


@pytest.mark.parametrize("title", ["../Pink:/\\Castle\n" + "x" * 50, "./\\:*?", "   "])
def test_title_is_safe_and_bounded(plan_job, title):
    ctx, response, _, _ = plan_job
    response["title"] = title
    plan.run(ctx)
    result = read_brief(ctx)["title"]
    assert 1 <= len(result) <= 40 and re.fullmatch(r"[A-Za-z0-9 _-]+", result)
