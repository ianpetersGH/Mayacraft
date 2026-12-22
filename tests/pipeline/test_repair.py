"""Repair tests: offline execution, exact prompts, retained attempts and closed failures."""

import json
from unittest.mock import Mock

import pytest

from mayacraft.config import AppConfig, Config, LimitsConfig
from mayacraft.paths import BRIEF, BUILD_SCRIPT, REPORT, RUN_LOG, build_attempt
from mayacraft.pipeline import repair
from mayacraft.pipeline.script_check import check_script
from mayacraft.providers.base import ProviderError
from mayacraft.providers.fake import FakeProvider

GOOD = 'def build(c, brief):\n    c.box(0, 0, 0, 19, 0, 9, "stone")\n'
BROKEN = 'def build(c, brief):\n    raise ValueError("broken {tower}")\n'
STATIC = "import os\nopen('forbidden')\ndef build(c, brief): pass\n"


@pytest.fixture(autouse=True)
def repair_inputs(ctx):
    tmp_path = ctx.job_dir
    (tmp_path / BRIEF).write_text(
        json.dumps(
            {
                "title": "test {tower}",
                "summary": "test",
                "size_class": "small",
                "footprint": {"w": 20, "d": 10, "h": 4},
                "basemap": "grass",
                "scale": "test",
                "orientation": "north",
                "components": [],
                "palette": ["stone"],
                "spawn": {"x": 0, "z": 0, "facing": "north"},
            }
        )
    )
    (tmp_path / BUILD_SCRIPT).write_text(GOOD)
    ctx.config = Config(app=AppConfig(script_timeout_s=5), limits=LimitsConfig(preview_px=64))
    ctx.provider = FakeProvider([f"```python\n{GOOD}```"])


def prompt_failure(ctx):
    prompt = ctx.provider.calls[-1][0][0]["content"]
    return prompt.split("Exact failure:\n", 1)[1].split("\n\nSDK reference:", 1)[0]


def test_broken_script_repaired_and_attempts_retained(ctx):
    events = []
    ctx.event_sink = events.append
    (ctx.job_dir / BUILD_SCRIPT).write_text(BROKEN)
    repair.build_with_repair(ctx)
    assert build_attempt(ctx.job_dir, 1).read_text() == BROKEN
    assert build_attempt(ctx.job_dir, 2).read_text() == GOOD
    assert len(list(ctx.job_dir.glob("build.*.py"))) == 2
    assert len(ctx.provider.calls) == 1
    assert "ValueError: broken {tower}" in prompt_failure(ctx)
    assert json.loads((ctx.job_dir / REPORT).read_text())["status"] == "pass"
    progress = [e for e in events if e.status == "progress"]
    assert [(e.stage, e.message, e.data) for e in progress] == [
        ("run", "attempt 2/4", {"attempt": 2, "total": 4})
    ]
    assert events[-1].status == "done"


def test_static_failure_skips_execution_and_keeps_attempt(ctx, monkeypatch):
    (ctx.job_dir / BUILD_SCRIPT).write_text(STATIC)
    original_run = repair.run.run
    executed = []

    def run_good(context):
        executed.append((context.job_dir / BUILD_SCRIPT).read_text())
        original_run(context)

    monkeypatch.setattr(repair.run, "run", run_good)
    repair.build_with_repair(ctx)
    assert executed == [GOOD]
    assert prompt_failure(ctx) == "\n".join(issue.message for issue in check_script(STATIC))
    assert build_attempt(ctx.job_dir, 1).read_text() == STATIC
    assert build_attempt(ctx.job_dir, 2).read_text() == GOOD


def test_check_failed_sends_only_fail_messages(ctx, monkeypatch):
    findings = [
        {"level": "warn", "message": "harmless warning"},
        {"level": "fail", "message": "empty {canvas}"},
        {"level": "fail", "message": "unknown block\nextra detail"},
    ]
    validate = Mock(side_effect=[repair.check.CheckFailed({"findings": findings}), None])
    monkeypatch.setattr(repair.check, "run", validate)
    repair.build_with_repair(ctx)
    assert validate.call_count == 2
    assert prompt_failure(ctx) == "empty {canvas}\nunknown block\nextra detail"
    assert build_attempt(ctx.job_dir, 2).exists()


@pytest.mark.parametrize("max_attempts", [0, 1, 3])
def test_exhaustion_counts_repairs_and_preserves_all_static_attempts(ctx, max_attempts):
    ctx.config = Config(app=AppConfig(max_attempts=max_attempts))
    ctx.provider = FakeProvider([f"```python\n{STATIC}```"] * max_attempts)
    (ctx.job_dir / BUILD_SCRIPT).write_text(STATIC)
    events = []
    ctx.event_sink = events.append
    with pytest.raises(repair.RepairExhausted) as caught:
        repair.build_with_repair(ctx)
    assert caught.value.attempts == 1 + max_attempts
    assert caught.value.last_failure == "\n".join(i.message for i in check_script(STATIC))
    assert len(ctx.provider.calls) == max_attempts
    assert len(events) == max_attempts
    assert len(list(ctx.job_dir.glob("build.*.py"))) == 1 + max_attempts
    for attempt in range(1, 2 + max_attempts):
        assert build_attempt(ctx.job_dir, attempt).read_text() == STATIC


def test_provider_error_propagates_once_and_keeps_script(ctx):
    ctx.provider = FakeProvider([])
    (ctx.job_dir / BUILD_SCRIPT).write_text(STATIC)
    with pytest.raises(ProviderError, match="exhausted"):
        repair.build_with_repair(ctx)
    assert len(ctx.provider.calls) == 1
    assert (ctx.job_dir / BUILD_SCRIPT).read_text() == STATIC
    assert build_attempt(ctx.job_dir, 1).read_text() == STATIC
    assert not build_attempt(ctx.job_dir, 2).exists()
    exchange = json.loads((ctx.job_dir / "llm/1-repair.json").read_text())
    assert exchange["error"] == "fake provider exhausted after 0 responses"


@pytest.mark.parametrize("has_log", [False, True])
def test_run_failure_passes_exception_and_exact_last_60_lines(ctx, monkeypatch, has_log):
    log = "".join(f"line {n}: {{detail}}\n" for n in range(70))
    execute = Mock(side_effect=[RuntimeError("exact {error}"), None])
    monkeypatch.setattr(repair.run, "run", execute)
    monkeypatch.setattr(repair.check, "run", Mock())
    if has_log:
        (ctx.job_dir / RUN_LOG).write_text(log)
    repair.build_with_repair(ctx)
    expected = "exact {error}"
    if has_log:
        expected += "\n" + "".join(log.splitlines(keepends=True)[-60:])
    assert prompt_failure(ctx) == expected
    assert execute.call_count == 2


def test_prompt_contract_and_complete_module_extraction(ctx, monkeypatch):
    render = Mock(wraps=repair.llm.render_prompt)
    monkeypatch.setattr(repair.llm, "render_prompt", render)
    ctx.provider = FakeProvider([f"Here is the fix.\n```python\n{GOOD}```\n```py\npass\n```"])
    failure = "literal {braces}\n  exact detail\n"
    repair.repair(ctx, 2, 4, failure)
    name, values = render.call_args.args
    assert name == "repair"
    assert set(values) == {
        "brief",
        "script",
        "failure",
        "attempt",
        "total",
        "sdk_reference",
        "rules",
    }
    assert values["brief"] == (ctx.job_dir / BRIEF).read_text()
    assert values["script"] == GOOD
    assert values["failure"] == failure
    assert (values["attempt"], values["total"]) == (2, 4)
    assert "Canvas.box" in values["sdk_reference"]
    assert prompt_failure(ctx) == failure
    assert (ctx.job_dir / BUILD_SCRIPT).read_text() == GOOD
    assert len(ctx.provider.calls) == 1
    assert ctx.provider.calls[0][1] is None


def test_unexpected_check_error_propagates_without_repair(ctx, monkeypatch):
    monkeypatch.setattr(repair.check, "run", Mock(side_effect=OSError("report disk error")))
    with pytest.raises(OSError, match="report disk error"):
        repair.build_with_repair(ctx)
    assert ctx.provider.calls == []


def test_missing_python_fence_preserves_original_and_stops(ctx):
    ctx.provider = FakeProvider(["no code"])
    (ctx.job_dir / BUILD_SCRIPT).write_text(STATIC)
    with pytest.raises(ValueError, match="no fenced Python"):
        repair.build_with_repair(ctx)
    assert len(ctx.provider.calls) == 1
    assert (ctx.job_dir / BUILD_SCRIPT).read_text() == STATIC


def test_log_tail_keeps_the_last_60_lines(tmp_path):
    from mayacraft.paths import RUN_LOG
    from mayacraft.pipeline.repair import log_tail

    assert log_tail(tmp_path) == ""
    lines = [f"line {n}\n" for n in range(100)] + ["\xff-tail"]
    (tmp_path / RUN_LOG).write_bytes("".join(lines).encode("latin-1"))
    tail = log_tail(tmp_path).splitlines()
    assert len(tail) == 60 and tail[0] == "line 41"
    assert tail[-1] == "\ufffd-tail"
