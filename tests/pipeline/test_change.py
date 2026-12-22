"""Change mode: the old build feeds plan and design, and export redoes it the way it was made."""

import copy
import json
from pathlib import Path

import pytest

from mayacraft import paths
from mayacraft.config import AppConfig, Config
from mayacraft.models import BBox, BuildRequest, WorldMeta
from mayacraft.pipeline import change, design, job, plan
from mayacraft.pipeline.context import JobContext
from mayacraft.world.library import WorldLibrary

OLD_BRIEF = {
    "title": "Big Head Cat",
    "summary": "An orange cat house",
    "size_class": "medium",
    "footprint": {"w": 40, "d": 40, "h": 30},
    "basemap": "sand",
    "scale": "Door at the paws",
    "orientation": "Face looks south",
    "components": [{"name": "cat", "how": "boxes", "materials": ["orange_wool"]}],
    "palette": ["orange_wool"],
    "spawn": {"x": 20, "z": 38, "facing": "north"},
    "seed": 7,
}
OLD_SCRIPT = "def build(c, brief):\n    c.box(0, 0, 0, 3, 3, 3, 'orange_wool')\n"


def _world(data_dir: Path, world_id: str, parent: str | None = None, *, job: bool = True):
    meta = WorldMeta(
        job_id=world_id,
        title=world_id,
        origin=(0, -40, 0),
        bbox=BBox((0, -40, 0), (9, -30, 9)),
        basemap="sand",
        created_at="2026-10-10T00:00:00+00:00",
        spawn=(0, -39, 12),
        face=(0, -39, 0),
        parent_world_id=parent,
    )
    WorldLibrary(data_dir).create(world_id, meta)
    if job:
        job_dir = paths.job_dir(data_dir, world_id)
        job_dir.mkdir(parents=True)
        (job_dir / paths.BRIEF).write_text(json.dumps(OLD_BRIEF))
        (job_dir / paths.BUILD_SCRIPT).write_text(OLD_SCRIPT)


def _ctx(tmp_path: Path, world_id: str, text="make the head bigger") -> JobContext:
    request = BuildRequest(text, mode="change", parent_world_id=world_id)
    job_dir = paths.job_dir(tmp_path, "changed")
    job_dir.mkdir(parents=True, exist_ok=True)
    return JobContext(
        job_dir, Config(app=AppConfig(data_dir=tmp_path)), None, None, request=request
    )


def test_source_reads_the_build_behind_a_world_and_its_export_mode(tmp_path):
    _world(tmp_path, "pumpkin")
    _world(tmp_path, "cat", parent="pumpkin")
    _world(tmp_path, "starter-like", job=False)
    source = change.source(_ctx(tmp_path, "cat"))
    assert (source.brief, source.script, source.world.parent_world_id) == (
        OLD_BRIEF,
        OLD_SCRIPT,
        "pumpkin",
    )
    with pytest.raises(ValueError, match="has no build to change"):
        change.source(_ctx(tmp_path, "starter-like"))
    with pytest.raises(ValueError, match="has no build to change"):
        change.source(_ctx(tmp_path, "nowhere"))


def test_plan_sees_the_old_plan_keeps_its_basemap_and_may_grow(tmp_path, monkeypatch):
    _world(tmp_path, "cat")
    response = {**copy.deepcopy(OLD_BRIEF), "size_class": "huge", "basemap": "grass"}
    response.pop("seed")
    response["notes"] = None
    prompts = []

    def render(name, values, *, prompts_dir=None):
        prompts.append(values["request"])
        return (prompts_dir / f"{name}.md").read_text().format(**values)

    monkeypatch.setattr(plan.llm, "render_prompt", render)
    monkeypatch.setattr(plan.llm, "complete_json", lambda *a, **k: copy.deepcopy(response))
    ctx = _ctx(tmp_path, "cat")
    ctx.emit = lambda *args: None
    job.run_job(ctx, stop="plan")
    request = json.loads(prompts[0])
    assert request["mode"] == "change" and request["text"] == "make the head bigger"
    assert request["changing"] == OLD_BRIEF
    brief = json.loads((ctx.job_dir / paths.BRIEF).read_text())
    assert (brief["basemap"], brief["size_class"]) == ("sand", "huge")


def test_design_prompt_carries_the_old_script_and_the_change(tmp_path, monkeypatch):
    _world(tmp_path, "cat")
    ctx = _ctx(tmp_path, "cat", "add a pink bow")
    (ctx.job_dir / paths.BRIEF).write_text(json.dumps(OLD_BRIEF))
    sent = []
    monkeypatch.setattr(
        design.llm,
        "complete",
        lambda ctx, stage, messages, **k: (
            sent.append(messages[0]["content"]) or "```python\ndef build(c, brief):\n    pass\n```"
        ),
    )
    ctx.emit = lambda *args: None
    job.run_job(ctx, "design", "design")
    prompt = sent[0]
    assert "add a pink bow" in prompt
    assert OLD_SCRIPT in prompt


@pytest.mark.parametrize("parent,mode", [(None, "new"), ("pumpkin", "add")])
@pytest.mark.parametrize("start", ["plan", "design", "export"])
def test_job_reads_change_source_once_before_stages(tmp_path, monkeypatch, parent, mode, start):
    _world(tmp_path, "cat", parent=parent)
    ctx = _ctx(tmp_path, "cat")
    calls, observed = [], []
    read_source = change.source

    def read(context):
        calls.append(context)
        return read_source(context)

    def stage(context, **kwargs):
        observed.append(context.source)
        assert context.export_mode == mode
        assert context.source.script == OLD_SCRIPT

    monkeypatch.setattr(change, "source", read)
    for module in (job.plan, job.design, job.check, job.export, job.publish):
        monkeypatch.setattr(module, "run", stage)
    monkeypatch.setattr(job.repair, "build_with_repair", stage)
    job.run_job(ctx, start=start)
    assert calls == [ctx]
    assert observed and all(source is observed[0] for source in observed)
