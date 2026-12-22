"""CLI eval delegation, live-provider guard and offline gallery rendering."""

import json
import os
from pathlib import Path

import pytest

from mayacraft.cli.main import main
from mayacraft.evals import gallery, run


@pytest.fixture(autouse=True)
def clean_config_environment(monkeypatch):
    for name in list(os.environ):
        if name.startswith("MAYACRAFT_"):
            monkeypatch.delenv(name)


@pytest.fixture
def runner_spy(monkeypatch):
    calls = []

    def delegate(*args):
        calls.append(args)
        print("run dir: fake-run")
        return 3

    monkeypatch.setattr(run, "run_cli", delegate)
    return calls


DEFAULTS = (None, Path("evals/prompts.yaml"), Path("evals/out"), [], 1, 7200)


@pytest.fixture
def eval_run_dir(tmp_path):
    directory = tmp_path / "run"
    job = directory / "cli-eval-job"
    job.mkdir(parents=True)
    (directory / "run.json").write_text(
        json.dumps(
            {
                "status": "complete",
                "provider": "fake",
                "started_at": "2026-10-05T00:00:00+00:00",
                "ended_at": "2026-10-05T00:00:01+00:00",
            }
        )
    )
    (job / "result.json").write_text(
        json.dumps(
            {
                "id": job.name,
                "tier": 1,
                "status": "ok",
                "attempts": 1,
                "wall_seconds": 1,
                "llm_seconds": 0,
            }
        )
    )
    return directory


def test_run_without_config_delegates_and_preserves_output(runner_spy, capsys):
    assert main(["eval", "run", "--subset", "smoke", "--jobs", "1"]) == 3
    assert runner_spy == [(*DEFAULTS[:3], ["smoke"], 1, 7200)]
    output = capsys.readouterr()
    assert output.out == "run dir: fake-run\n"
    assert output.err == ""


@pytest.mark.parametrize("code", [0, 1, 2, 3, 7])
def test_run_default_arguments_and_exit_code(monkeypatch, code):
    calls = []

    def delegate(*args):
        calls.append(args)
        return code

    monkeypatch.setattr(run, "run_cli", delegate)
    assert main(["eval", "run"]) == code
    assert calls == [DEFAULTS]


def test_run_forwards_explicit_fake_config_and_all_options(tmp_path, runner_spy):
    config = tmp_path / "fake config.toml"
    config.write_text('[llm]\nprovider = "fake"\n')
    prompts, out = tmp_path / "prompts file.yaml", tmp_path / "out dir"
    assert (
        main(
            [
                "--config",
                str(config),
                "eval",
                "run",
                "--prompts",
                str(prompts),
                "--out",
                str(out),
                "--subset",
                "smoke",
                "tier1",
                "--subset",
                "tier4",
                "--jobs",
                "2",
                "--max-seconds",
                "60",
            ]
        )
        == 3
    )
    assert runner_spy == [(config, prompts, out, ["smoke", "tier1", "tier4"], 2, 60)]


@pytest.mark.parametrize("live", [False, True])
def test_nonfake_config_requires_live_with_spy_only(tmp_path, runner_spy, capsys, live):
    config = tmp_path / "config.toml"
    config.write_text('[llm]\nprovider = "codex_cli"\n')
    argv = ["--config", str(config), "eval", "run"] + (["--live"] if live else [])
    assert main(argv) == (3 if live else 2)
    assert runner_spy == ([(config, *DEFAULTS[1:])] if live else [])
    output = capsys.readouterr()
    assert output.err == ("" if live else "live evals need --live and separate approval\n")
    assert output.out == ("run dir: fake-run\n" if live else "")


def test_live_without_config_keeps_offline_delegate_default(runner_spy):
    assert main(["eval", "run", "--live"]) == 3
    assert runner_spy == [DEFAULTS]


def test_live_guard_uses_loaded_config(tmp_path, runner_spy, monkeypatch, capsys):
    config = tmp_path / "config.toml"
    config.write_text('[llm]\nprovider = "fake"\n')
    monkeypatch.setenv("MAYACRAFT_LLM__PROVIDER", "codex_cli")
    assert main(["--config", str(config), "eval", "run"]) == 2
    assert runner_spy == []
    assert capsys.readouterr().err == "live evals need --live and separate approval\n"


def test_live_guard_uses_runner_config_despite_fake_environment(
    tmp_path, runner_spy, monkeypatch, capsys
):
    config = tmp_path / "config.toml"
    config.write_text('[llm]\nprovider = "codex_cli"\n')
    monkeypatch.setenv("MAYACRAFT_LLM__PROVIDER", "fake")
    assert main(["--config", str(config), "eval", "run"]) == 2
    assert runner_spy == []
    output = capsys.readouterr()
    assert output.out == ""
    assert output.err == "live evals need --live and separate approval\n"


def test_gallery_delegates_paths_with_default_prompts(tmp_path, monkeypatch, capsys):
    calls = []
    directory, output = tmp_path / "run", tmp_path / "gallery.html"

    def write_gallery(run_dir, prompts_path=Path("evals/prompts.yaml")):
        calls.append((run_dir, prompts_path))
        return output

    monkeypatch.setattr(gallery, "write_gallery", write_gallery)
    assert main(["eval", "gallery", str(directory)]) == 0
    assert calls == [(directory, Path("evals/prompts.yaml"))]
    captured = capsys.readouterr()
    assert captured.out == f"{output}\n"
    assert captured.err == ""


def test_real_gallery_renders_without_preview(eval_run_dir, capsys):
    assert main(["eval", "gallery", str(eval_run_dir)]) == 0
    index = eval_run_dir / "index.html"
    assert capsys.readouterr().out == f"{index}\n"
    assert "cli-eval-job" in index.read_text()
    assert "Preview unavailable" in index.read_text()


def test_missing_gallery_reports_error_without_traceback(tmp_path, capsys):
    assert main(["eval", "gallery", str(tmp_path / "missing")]) == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert output.err.startswith("eval gallery error: FileNotFoundError: ")
    assert "Traceback" not in output.err


@pytest.mark.parametrize(
    "error",
    [OSError("cannot write"), ValueError("invalid data"), json.JSONDecodeError("bad JSON", "?", 0)],
)
def test_render_input_errors_return_one(error, monkeypatch, capsys):
    def fail(*args):
        raise error

    monkeypatch.setattr(gallery, "write_gallery", fail)
    assert main(["eval", "gallery", "run"]) == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert output.err == f"eval gallery error: {type(error).__name__}: {error}\n"


def test_render_unexpected_errors_propagate(monkeypatch):
    error = RuntimeError("unexpected")

    def fail(*args):
        raise error

    monkeypatch.setattr(gallery, "write_gallery", fail)
    with pytest.raises(RuntimeError) as caught:
        main(["eval", "gallery", "run"])
    assert caught.value is error


@pytest.mark.parametrize(
    "argv",
    [
        ["eval"],
        ["eval", "unknown"],
        ["eval", "run", "--subset"],
        ["eval", "run", "--jobs", "many"],
        ["eval", "run", "--max-seconds", "long"],
        ["eval", "run", "--unknown"],
        ["eval", "gallery"],
        ["eval", "gallery", "run", "--unknown"],
        ["eval", "compare", "a", "b", "--out", "out.html"],
    ],
)
def test_eval_usage_returns_two_without_delegation(argv, runner_spy, monkeypatch):
    def unexpected(*args):
        pytest.fail("render delegate called on a usage error")

    monkeypatch.setattr(gallery, "write_gallery", unexpected)
    assert main(argv) == 2
    assert runner_spy == []
