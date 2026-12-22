"""Job runner tests: stage ranges, terminal events and recorded offline builds."""

import json
from pathlib import Path

import pytest

from mayacraft.config import AppConfig, Config, LimitsConfig
from mayacraft.models import Brief, BuildRequest
from mayacraft.palette import load_palette
from mayacraft.paths import BRIEF, BUILD_SCRIPT, CANVAS, PREVIEW, REPORT, build_attempt
from mayacraft.pipeline import check, design, export, job, plan, publish, repair
from mayacraft.pipeline.context import JobContext
from mayacraft.pipeline.script_check import check_script
from mayacraft.pipeline.validators import validate
from mayacraft.providers.base import ProviderError
from mayacraft.providers.fake import FakeProvider, load_responses
from mayacraft.sdk.canvas import Canvas

ROOT = Path(__file__).parents[2]
FIXTURES = ROOT / "tests/fixtures/jobs"
TARGETS = {
    "plan": (plan, "run"),
    "design": (design, "run"),
    "run": (repair, "build_with_repair"),
    "check": (check, "run"),
    "export": (export, "run"),
    "publish": (publish, "run"),
}
BRAIN = "The builder's brain isn't answering right now. Please try again later."
BUILD = "I couldn't build that one. Try describing it a little differently."
WORLD = "I built it, but couldn't open the world. A grown-up can check the server."
TIMEOUT = "That took too long. Let's try something a bit smaller."
OTHER = "Something went wrong. A grown-up can look at the details."


@pytest.fixture
def stages(monkeypatch):
    calls = []

    def record(name):
        def run(context, **kwargs):
            calls.append((name, context, kwargs))
            context.emit(name, "done", "Stage ready")

        return run

    for name, (module, attribute) in TARGETS.items():
        monkeypatch.setattr(module, attribute, record(name), raising=False)
    return calls


def terminal(events):
    result = [e for e in events if e.stage == "job" and e.status in ("done", "failed")]
    assert len(result) == 1
    return result[0]


@pytest.mark.parametrize(
    "start,stop,expected",
    [
        ("plan", None, list(job.STAGES)),
        ("design", None, list(job.STAGES[1:])),
        ("export", None, ["export", "publish"]),
        ("plan", "check", ["plan", "design", "run", "check"]),
        ("check", "check", ["check"]),
    ],
)
def test_inclusive_stage_order_and_publish_arguments(ctx, events, stages, start, stop, expected):
    controller = object()
    assert job.run_job(ctx, start, stop, controller=controller) is None
    assert [name for name, _, _ in stages] == expected
    for name, context, kwargs in stages:
        assert context.job_dir == ctx.job_dir
        assert context.provider is ctx.provider
        assert context.request is ctx.request
        assert kwargs == ({"controller": controller} if name in ("export", "publish") else {})
    event = terminal(events)
    assert event.status == "done"
    assert event.message == "Your build is ready!"
    assert event.data == {"stages": expected}


def test_default_arguments_run_all_stages(ctx, events, stages):
    job.run_job(ctx)
    assert [name for name, _, _ in stages] == list(job.STAGES)
    assert stages[-1][2] == {"controller": None}
    assert terminal(events).status == "done"


@pytest.mark.parametrize(
    "start,stop", [("missing", None), ("plan", "missing"), ("publish", "plan")]
)
def test_invalid_ranges_fail_before_any_stage(ctx, events, stages, start, stop):
    with pytest.raises(ValueError) as caught:
        job.run_job(ctx, start, stop)
    assert stages == []
    event = terminal(events)
    assert event.status == "failed"
    assert event.message == OTHER
    assert event.data == {"stage": "job", "error": f"ValueError: {caught.value}"}


@pytest.mark.parametrize(
    "stage,error,message",
    [
        ("plan", ProviderError("offline"), BRAIN),
        ("publish", ProviderError("offline"), BRAIN),
        ("run", repair.RepairExhausted(1, "empty"), BUILD),
        ("export", repair.RepairExhausted(1, "empty"), BUILD),
        ("check", check.CheckFailed({"findings": []}), BUILD),
        ("publish", check.CheckFailed({"findings": []}), BUILD),
        ("design", TimeoutError("slow"), TIMEOUT),
        ("export", TimeoutError("slow"), TIMEOUT),
        ("export", OSError("export failed"), WORLD),
        ("publish", RuntimeError("publish failed"), WORLD),
        ("design", RuntimeError("detail" * 600), OTHER),
    ],
)
def test_failure_mapping_identity_and_bounded_details(
    ctx, events, stages, monkeypatch, stage, error, message
):
    def fail(context, **kwargs):
        stages.append((stage, context, kwargs))
        context.emit(stage, "failed", "Stage failed")
        raise error

    module, attribute = TARGETS[stage]
    monkeypatch.setattr(module, attribute, fail, raising=False)
    with pytest.raises(type(error)) as caught:
        job.run_job(ctx)
    assert caught.value is error
    assert [name for name, _, _ in stages] == list(job.STAGES[: job.STAGES.index(stage) + 1])
    event = terminal(events)
    assert event.status == "failed"
    assert event.message == message
    assert event.data == {"stage": stage, "error": f"{type(error).__name__}: {error}"[:2000]}
    assert len(event.data["error"]) <= 2000


@pytest.mark.parametrize("name,size", [("snowman", "small"), ("castle", "medium")])
def test_recorded_fixtures_plan_through_check(tmp_path, events, monkeypatch, name, size):
    fixture = FIXTURES / name
    raw = json.loads((fixture / BRIEF).read_text())
    assert raw["size_class"] == size
    assert check_script((fixture / BUILD_SCRIPT).read_text()) == []
    responses = load_responses(fixture / "llm")
    assert json.loads(responses[0]) == raw
    provider = FakeProvider(fixture / "llm")
    config = Config(
        app=AppConfig(max_attempts=0, script_timeout_s=5),
        limits=LimitsConfig(preview_px=64),
    )
    context = JobContext(
        tmp_path,
        config,
        provider,
        events.append,
        request=BuildRequest(raw["summary"], size_class=size, basemap=raw["basemap"]),
    )

    def forbidden(*args, **kwargs):
        pytest.fail("plan through check must not export or publish")

    monkeypatch.setattr(export, "run", forbidden, raising=False)
    monkeypatch.setattr(publish, "run", forbidden, raising=False)
    job.run_job(context, stop="check")
    saved = Brief.from_dict(json.loads((tmp_path / BRIEF).read_text()))
    canvas = Canvas.load(tmp_path / CANVAS)
    assert validate(canvas, saved, load_palette(), config.limits) == []
    assert json.loads((tmp_path / REPORT).read_text())["status"] == "pass"
    assert (tmp_path / PREVIEW).is_file()
    assert (tmp_path / BUILD_SCRIPT).read_text() == (fixture / BUILD_SCRIPT).read_text()
    assert build_attempt(tmp_path, 1).is_file()
    assert not build_attempt(tmp_path, 2).exists()
    assert len(provider.calls) == 2
    assert terminal(events).data == {"stages": ["plan", "design", "run", "check"]}


def test_export_controller_defaults_to_none(tmp_path, monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(export, "run", lambda context, **kwargs: calls.append(kwargs))
    ctx = JobContext(tmp_path, Config(), FakeProvider([]), None, request=BuildRequest("A tower"))

    job.run_job(ctx, "export", "export")

    assert calls == [{"controller": None}]
