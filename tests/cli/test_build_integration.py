"""CLI build integration: recorded-response reruns and publication to a fake server."""

import json
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest

from mayacraft import paths
from mayacraft.cli import build
from mayacraft.cli.main import main
from mayacraft.jobs.events import EventBus
from mayacraft.jobs.store import Store
from mayacraft.models import JobRecord
from mayacraft.providers import make_provider
from tests.cli.test_build import read_job, snapshot

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/jobs/castle"


@pytest.fixture
def source(tmp_path, monkeypatch, cli_config):
    prefix, data = cli_config
    directory = paths.job_dir(data, "source-castle")
    shutil.copytree(FIXTURE, directory, ignore=shutil.ignore_patterns(paths.LLM_DIR))
    recorded = directory / paths.LLM_DIR
    recorded.mkdir()
    script = (directory / paths.BUILD_SCRIPT).read_text()
    responses = [
        ("plan", (directory / paths.BRIEF).read_text()),
        ("design", f"```python\n{script}```\n"),
    ]
    for n, (stage, response) in enumerate(responses, 1):
        (recorded / f"{n}-{stage}.json").write_text(json.dumps({"response": response}))
    config = Path(prefix[-1])
    config.write_text(f'[app]\ndata_dir = "{data}"\n[llm]\nprovider = "codex_cli"\n')
    store = Store(paths.db_path(data))
    store.add_job(
        JobRecord(
            "source-castle",
            "2026-10-01T00:00:00+00:00",
            "a castle",
            "medium",
            "grass",
            "new",
            "original-provider",
            status="done",
        )
    )
    store.close()
    temporary, providers = [], []

    def replay_directory(**kwargs):
        temporary_dir = TemporaryDirectory(**kwargs)
        temporary.append(Path(temporary_dir.name))
        assert kwargs == {"prefix": "mayacraft-replay-"}
        assert not Path(temporary_dir.name).is_relative_to(data)
        return temporary_dir

    def offline_provider(llm):
        assert llm.provider == "fake"
        providers.append(llm)
        return make_provider(llm)

    monkeypatch.setattr(build, "TemporaryDirectory", replay_directory)
    monkeypatch.setattr(build.queue, "make_provider", offline_provider)
    monkeypatch.setattr(build.queue, "new_job_id", lambda: "fresh-attempt")
    return SimpleNamespace(
        data=data,
        directory=directory,
        recorded=recorded,
        config=config,
        responses=responses,
        temporary=temporary,
        providers=providers,
        destination=paths.job_dir(data, "fresh-attempt"),
    )


def _invoke(source, start, stop=None, *, reuse=True, job="source-castle"):
    before = snapshot(source.directory)
    args = ["--config", str(source.config), "rerun", job, "--from", start]
    args += ["--to", stop or start]
    if reuse:
        args.append("--reuse-llm")
    result = main(args)
    assert snapshot(source.directory) == before
    assert all(not directory.exists() for directory in source.temporary)
    return result


def _output(source, capsys, start, stop, count):
    output = capsys.readouterr()
    history = EventBus(source.data).history("fresh-attempt")
    assert output.err == ""
    assert history[0].data == {
        "source_job": "source-castle",
        "from": start,
        "to": stop,
        "reuse_llm": True,
        "responses": count,
    }
    assert history[0].message == (
        f"rerun of source-castle from {start}, reusing {count} recorded LLM responses"
    )
    assert output.out == "\n".join(
        [
            "rerun of source-castle as fresh-attempt",
            f"reusing {count} recorded LLM responses from source-castle",
            "fresh-attempt",
            *[f"{event.stage} {event.status} {event.message}" for event in history],
            "",
        ]
    )
    assert read_job(source.data, "fresh-attempt").provider == "fake"
    assert len(source.temporary) == 1


@pytest.mark.parametrize("start,count", [("design", 1), ("plan", 2)])
def test_replay_design_and_plan(source, capsys, start, count):
    assert _invoke(source, start, "design") == 0
    _output(source, capsys, start, "design", count)
    assert (source.destination / paths.BUILD_SCRIPT).read_bytes() == (
        source.directory / paths.BUILD_SCRIPT
    ).read_bytes()
    exchanges = sorted((source.destination / paths.LLM_DIR).glob("*.json"))
    assert [json.loads(path.read_text())["response"] for path in exchanges] == [
        response for _, response in source.responses[-count:]
    ]


def test_run_replays_repair(source, capsys):
    (source.directory / paths.BUILD_SCRIPT).write_text(
        "def build(c, brief):\n    raise ValueError('broken')\n"
    )
    (source.recorded / "3-repair.json").write_text(json.dumps({"response": source.responses[1][1]}))
    assert _invoke(source, "run") == 0
    _output(source, capsys, "run", "run", 1)
    assert read_job(source.data, "fresh-attempt").status == "done"
    assert (source.destination / paths.BUILD_SCRIPT).read_bytes() == (
        FIXTURE / "build.py"
    ).read_bytes()
    exchange = json.loads((source.destination / paths.LLM_DIR / "1-repair.json").read_text())
    assert exchange["response"] == source.responses[1][1]


def test_run_without_repairs_succeeds(source, capsys):
    assert _invoke(source, "run") == 0
    _output(source, capsys, "run", "run", 0)
    assert read_job(source.data, "fresh-attempt").status == "done"
    assert not (source.destination / paths.LLM_DIR).exists()


def test_replay_exhaustion_fails_normally(source, capsys):
    (source.directory / paths.BUILD_SCRIPT).write_text(
        "def build(c, brief):\n    raise ValueError('broken')\n"
    )
    assert _invoke(source, "run") == 1
    assert read_job(source.data, "fresh-attempt").status == "failed"
    assert "fake provider exhausted after 0 responses" in capsys.readouterr().err
    assert len(source.providers) == len(source.temporary) == 1


@pytest.mark.parametrize("start", ["check", "export"])
def test_unsupported_replay_stage(source, capsys, start):
    assert _invoke(source, start) == 2
    assert capsys.readouterr().err == f"nothing to replay from {start}\n"
    assert not source.destination.exists() and read_job(source.data, "fresh-attempt") is None
    assert not source.temporary


def test_no_design_responses(source, capsys):
    (source.recorded / "2-design.json").unlink()
    assert _invoke(source, "design") == 2
    assert capsys.readouterr().err == "nothing to replay from design: no recorded responses\n"
    assert not source.destination.exists() and read_job(source.data, "fresh-attempt") is None


@pytest.mark.parametrize("kind", ["json", "utf8"])
def test_invalid_replay_source(source, capsys, kind):
    (source.recorded / "2-design.json").write_bytes(b"{" if kind == "json" else bytes([255]))
    assert _invoke(source, "design") == 2
    assert capsys.readouterr().err
    assert not source.destination.exists() and read_job(source.data, "fresh-attempt") is None
    assert not source.temporary


def test_unknown_job_keeps_message(source, capsys):
    assert _invoke(source, "design", job="unknown") == 2
    assert capsys.readouterr().err == "unknown job: unknown\n"
    assert not source.destination.exists() and read_job(source.data, "fresh-attempt") is None


def test_no_flag_preserves_expectation_bytes(source, capsys, tmp_path):
    responses = tmp_path / "responses"
    responses.mkdir()
    (responses / "1-design.txt").write_text(source.responses[1][1])
    source.config.write_text(
        f'[app]\ndata_dir = "{source.data}"\n[llm]\nprovider = "fake"\n'
        f'[llm.fake]\nresponses_dir = "{responses}"\n'
    )
    assert _invoke(source, "design", reuse=False) == 0
    output = capsys.readouterr()
    history = EventBus(source.data).history("fresh-attempt")
    assert history[0].data == {"source_job": "source-castle", "from": "design", "to": "design"}
    assert history[0].message == "rerun of source-castle from design"
    expected = "\n".join(
        [
            "rerun of source-castle as fresh-attempt",
            "fresh-attempt",
            *[f"{event.stage} {event.status} {event.message}" for event in history],
            "",
        ]
    )
    assert output.out.encode() == expected.encode() and output.err.encode() == b""
    assert not source.temporary
    assert source.providers[0].fake.responses_dir == str(responses)
    assert (source.destination / paths.BUILD_SCRIPT).read_bytes() == (
        source.directory / paths.BUILD_SCRIPT
    ).read_bytes()


def test_publish_success(publish_cli, capsys):
    assert main(publish_cli.prefix + ["publish", "castle"]) == 0
    assert publish_cli.controller.calls == ["stop", "start", "wait_ready"]
    assert publish_cli.controller.running and publish_cli.controller.loaded == "castle"
    assert paths.active_link(publish_cli.data).resolve() == paths.world_dir(
        publish_cli.data, "castle"
    )
    assert publish_cli.library.active().id == "castle"
    assert [world.id for world in publish_cli.library.list() if world.is_active] == ["castle"]
    output = capsys.readouterr()
    assert output.err == ""
    assert output.out.splitlines() == [
        "publish started Opening your world",
        "publish done Your world is ready on the server!",
        "active world: castle",
    ]


def test_missing_world_has_no_controller_calls(publish_cli, capsys):
    assert main(publish_cli.prefix + ["publish", "missing"]) == 1
    assert publish_cli.controller.calls == []
    assert publish_cli.controller.running and publish_cli.controller.loaded == "starter"
    assert paths.active_link(publish_cli.data).readlink() == paths.active_target("starter")
    assert publish_cli.library.active().id == "starter"
    output = capsys.readouterr()
    assert (
        output.err
        == "publish failed: FileNotFoundError: world 'missing' not found in the library\n"
    )
    assert output.out.splitlines() == [
        "publish started Opening your world",
        "publish failed Couldn't open your world",
    ]


def test_forward_failure_restores_previous_world(publish_cli, capsys):
    publish_cli.controller.failures["wait_ready"] = [TimeoutError("new world not ready")]
    assert main(publish_cli.prefix + ["publish", "castle"]) == 1
    assert publish_cli.controller.calls == ["stop", "start", "wait_ready", "stop", "start"]
    assert publish_cli.controller.running and publish_cli.controller.loaded == "starter"
    assert paths.active_link(publish_cli.data).readlink() == paths.active_target("starter")
    assert publish_cli.library.active().id == "starter"
    output = capsys.readouterr()
    assert output.err.splitlines() == ["publish failed: TimeoutError: new world not ready"]
    assert output.out.splitlines() == [
        "publish started Opening your world",
        "publish failed Couldn't open your world",
    ]


def test_setup_exception_is_reported(publish_cli, monkeypatch, capsys):
    def fail(config_or_path):
        raise OSError("setup unavailable")

    monkeypatch.setattr(build, "DockerController", fail)
    assert main(publish_cli.prefix + ["publish", "castle"]) == 1
    assert publish_cli.controller.calls == []
    output = capsys.readouterr()
    assert output.err == "publish failed: OSError: setup unavailable\n"
    assert output.out == ""


@pytest.mark.parametrize(
    "args", [[], ["castle", "extra"], ["--unknown"], ["castle", "--no-publish"]]
)
def test_publish_usage(publish_cli, args):
    assert main(publish_cli.prefix + ["publish", *args]) == 2
    assert publish_cli.controller.calls == []


@pytest.fixture
def publish_cli(rig, monkeypatch):
    for name in list(os.environ):
        if name.startswith("MAYACRAFT_"):
            monkeypatch.delenv(name)
    config_path = rig.data / "config.toml"
    config_path.write_text(
        f"[app]\ndata_dir = {json.dumps(str(rig.data))}\n"
        "[limits]\nserver_stop_timeout_s = 17\nserver_start_timeout_s = 23\n"
    )
    rig.prefix = ["--config", str(config_path)]
    monkeypatch.setattr(build, "DockerController", lambda config: rig.controller)
    return rig
