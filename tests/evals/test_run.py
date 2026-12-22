"""Eval runner tests: offline stages, selections, retained runs and the batch budget."""

import json
from dataclasses import FrozenInstanceError
from unittest.mock import Mock

import pytest
import yaml

from mayacraft.cli.main import main
from mayacraft.config import Config, LimitsConfig, LlmConfig
from mayacraft.evals import budget as budgets
from mayacraft.evals import run
from mayacraft.providers.base import ProviderError
from mayacraft.providers.fake import FakeProvider, load_responses

PROMPTS = run.ROOT / "evals/prompts.yaml"
FIXTURE = run.ROOT / "tests/fixtures/llm/generic"
CONFIG = Config(llm=LlmConfig(provider="fake"), limits=LimitsConfig(preview_px=32))


def read(path):
    return json.loads(path.read_text())


def test_selection_and_validation(tmp_path):
    prompts = run.load_eval_prompts(PROMPTS)
    assert len(run.select(prompts, ["smoke"])) == 10
    assert run.select(prompts, ["all", "smoke"]) == prompts
    assert run.select(prompts, ["tier1", "creeper"]) == [p for p in prompts if p.tier == 1]
    assert run.select(prompts, ["tier4", "tier2"]) == [p for p in prompts if p.tier in (2, 4)]
    with pytest.raises(FrozenInstanceError):
        prompts[0].id = "changed"
    with pytest.raises(ValueError):
        run.select(prompts, ["missing"])
    for row in (
        {},
        {"id": "../bad", "text": "x", "tier": 1},
        {"id": "ok", "text": "", "tier": 1},
        {"id": "ok", "text": "x", "tier": True},
        {"id": "ok", "text": "x", "tier": 1, "ground": "lava"},
    ):
        path = tmp_path / "bad.yaml"
        path.write_text(yaml.safe_dump({"prompts": [row]}))
        with pytest.raises(ValueError):
            run.load_eval_prompts(path)
    path.write_text(yaml.safe_dump({"prompts": [{"id": "ok", "text": "x", "tier": 1}] * 2}))
    with pytest.raises(ValueError, match="duplicate"):
        run.load_eval_prompts(path)


def test_smoke_real_stages_distinct_runs(tmp_path, capsys):
    prompts = run.select(run.load_eval_prompts(PROMPTS), ["smoke"])
    output = run.run_evals(prompts, tmp_path, CONFIG, jobs=4)
    assert capsys.readouterr().out.splitlines()[0] == f"run dir: {output}"
    manifest = read(output / "run.json")
    assert manifest["status"] == "complete" and manifest["prompts"] == [p.id for p in prompts]
    for prompt in prompts:
        job = output / prompt.id
        assert all(
            (job / p).exists()
            for p in (
                "brief.json",
                "build.py",
                "build.1.py",
                "canvas.npz",
                "run.log",
                "report.json",
                "preview.png",
                "result.json",
            )
        )
        result = read(job / "result.json")
        assert result["status"] == "ok" and result["attempts"] == 1
        assert result["llm_seconds"] == sum(
            read(p)["elapsed_seconds"] for p in job.glob("llm/*.json")
        )
        assert result["report_status"] in ("pass", "warn")
        assert not (job / "export").exists()
    before = {p.relative_to(output): p.read_bytes() for p in output.rglob("*") if p.is_file()}
    second = run.run_evals(prompts[:1], tmp_path, CONFIG)
    assert output != second
    assert before == {
        p.relative_to(output): p.read_bytes() for p in output.rglob("*") if p.is_file()
    }


def test_repair_retains_attempts(tmp_path, monkeypatch):
    responses = load_responses(FIXTURE)
    provider = FakeProvider(
        [
            responses[0],
            "```python\ndef build(c, brief):\n    raise ValueError('bad')\n```",
            responses[1],
        ]
    )
    monkeypatch.setattr(run, "make_provider", lambda _: provider)
    output = run.run_evals([run.EvalPrompt("repair", 1, "a house")], tmp_path, CONFIG)
    result = read(output / "repair/result.json")
    assert result["status"] == "ok" and result["attempts"] == 2
    assert len(list((output / "repair/llm").glob("*.json"))) == 3


def test_cli_input_and_prompt_failure(tmp_path, monkeypatch):
    for args in (
        ["--jobs", "0"],
        ["--jobs", "5"],
        ["--max-seconds", "59"],
        ["--max-seconds", "7201"],
        ["--subset", "missing"],
    ):
        assert main(["eval", "run", "--out", str(tmp_path), *args]) == 2
    absent = str(tmp_path / "absent")
    assert main(["--config", absent, "eval", "run", "--live", "--out", str(tmp_path)]) == 2
    monkeypatch.setattr(run.plan, "run", Mock(side_effect=ValueError("bad input")))
    assert main(["eval", "run", "--out", str(tmp_path), "--subset", "creeper"]) == 1
    assert len(list(tmp_path.iterdir())) == 1
    for kwargs in ({"jobs": True}, {"max_seconds": 60.5}):
        with pytest.raises(ValueError):
            run.run_evals([run.EvalPrompt("x", 1, "x")], tmp_path, CONFIG, **kwargs)


@pytest.mark.parametrize("failure", [ValueError("bad"), run.repair.RepairExhausted(1, "empty")])
def test_prompt_failure_does_not_abort_later_prompts(tmp_path, monkeypatch, failure):
    monkeypatch.setattr(run.plan, "run", lambda ctx: None)
    monkeypatch.setattr(run.design, "run", lambda ctx: None)
    build = Mock(side_effect=[failure, None])
    monkeypatch.setattr(run.repair, "build_with_repair", build)
    output = run.run_evals(
        [run.EvalPrompt("one", 1, "x"), run.EvalPrompt("two", 2, "y")], tmp_path, CONFIG
    )
    assert read(output / "run.json")["status"] == "complete"
    assert read(output / "one/result.json")["status"] == "failed"
    assert read(output / "two/result.json")["status"] == "ok"


@pytest.mark.parametrize("wrapped", ["direct", "cause", "context"])
def test_provider_failure_stops_the_batch(tmp_path, monkeypatch, wrapped):
    calls = []

    def plan(ctx):
        calls.append(ctx.job_dir.name)
        try:
            raise ProviderError("quota 429")
        except ProviderError as error:
            if wrapped == "cause":
                raise RuntimeError("wrapped") from error
            if wrapped == "context":
                raise RuntimeError("wrapped") from None
            raise

    monkeypatch.setattr(run.plan, "run", plan)
    inputs = [run.EvalPrompt(f"p-{i}", 1, "x") for i in range(3)]
    output = run.run_evals(inputs, tmp_path, CONFIG)
    assert read(output / "run.json")["abort"]["class"] == "quota"
    assert calls == ["p-0"]
    assert read(output / "p-0/result.json")["status"] == "aborted"
    assert read(output / "p-1/result.json")["status"] == "not-run"
    monkeypatch.setattr(run, "run_evals", lambda *a, **k: output)
    assert main(["eval", "run", "--out", str(tmp_path)]) == 3


def test_spent_budget_skips_the_remaining_prompts(tmp_path, monkeypatch):
    now = [0]
    monkeypatch.setattr(budgets, "monotonic", lambda: now[0])
    monkeypatch.setattr(run.plan, "run", lambda ctx: now.__setitem__(0, 61))
    monkeypatch.setattr(run.design, "run", lambda ctx: None)
    monkeypatch.setattr(run.repair, "build_with_repair", lambda ctx: None)
    inputs = [run.EvalPrompt("first", 1, "x"), run.EvalPrompt("second", 1, "y")]
    output = run.run_evals(inputs, tmp_path, CONFIG, max_seconds=60)
    assert read(output / "run.json")["status"] == "budget"
    assert read(output / "first/result.json")["status"] == "ok"
    second = read(output / "second/result.json")
    assert second["status"] == "not-run" and "budget exhausted" in second["error"]
