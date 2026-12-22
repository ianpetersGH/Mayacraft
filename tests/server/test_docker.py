"""Docker controller tests: a fake CLI exercises lifecycle, logs and exact hot copies."""

import json
import os
import subprocess
import time
from dataclasses import replace
from functools import partial
from types import SimpleNamespace

import fake_docker as fake
import pytest
from fake_docker import READY, console_calls, docker_calls, stat_args

from mayacraft.config import Config
from mayacraft.server import hotcopy
from mayacraft.server.docker import CONSOLE_ARG0, CONSOLE_SCRIPT, DockerController
from mayacraft.server.hotcopy import hot_copy

CONSOLE = ["/bin/sh", "-c", CONSOLE_SCRIPT, CONSOLE_ARG0]


@pytest.fixture
def docker(tmp_path, monkeypatch):
    """Fake CLI fixture. Example: `docker.hot_copy(tmp_path / 'copy')`."""
    fake.install(tmp_path, monkeypatch, CONSOLE_SCRIPT)
    config = Config()
    config = replace(config, app=replace(config.app, data_dir=tmp_path / "data"))
    config.app.data_dir.mkdir()
    owner = os.stat(config.app.data_dir)
    monkeypatch.setenv("FAKE_DATA_OWNER", f"{owner.st_uid + 10000}:{owner.st_gid + 10000}")
    return DockerController(config, poll_interval_s=0.01)


def _exec_args(docker, command):
    return ["exec", "--user", os.environ["FAKE_DATA_OWNER"], docker.container, *CONSOLE, command]


@pytest.mark.parametrize("operation", ["send_command", "save_query"])
@pytest.mark.parametrize("identity", ["container", "0:0"])
@pytest.mark.parametrize("newline", ["", "\n"])
@pytest.mark.parametrize("host_data", ["present", "missing"])
def test_console_exec_uses_container_data_owner(
    docker, tmp_path, monkeypatch, operation, identity, newline, host_data
):
    """Use container ownership independently of host data. Example: `docker._save_query(1)`."""
    owner = os.stat(docker.config.app.data_dir)
    assert os.environ["FAKE_DATA_OWNER"] != f"{owner.st_uid}:{owner.st_gid}"
    if host_data == "missing":
        docker.config = replace(
            docker.config, app=replace(docker.config.app, data_dir=tmp_path / "missing-data")
        )
    if identity == "0:0":
        monkeypatch.setenv("FAKE_DATA_OWNER", identity)
    monkeypatch.setenv("FAKE_STAT_OUTPUT", os.environ["FAKE_DATA_OWNER"] + newline)
    command = "say synthetic-owner" if operation == "send_command" else "save query"
    if operation == "send_command":
        docker.send_command(command)
    else:
        docker._save_query(1)
    assert docker_calls(tmp_path) == [stat_args(docker), _exec_args(docker, command)]


@pytest.mark.parametrize("identity", ["missing", "uid", "gid", "matching"])
def test_fake_exec_requires_matching_data_owner(docker, tmp_path, identity):
    """Deny absent/mismatched UID/GID. Example: `docker._run(*_exec_args(docker, 'say x'))`."""
    owner_uid, owner_gid = map(int, os.environ["FAKE_DATA_OWNER"].split(":"))
    uid = owner_uid + (identity == "uid")
    gid = owner_gid + (identity == "gid")
    options = [] if identity == "missing" else ["--user", f"{uid}:{gid}"]
    args = ["exec", *options, docker.container, *CONSOLE, "say synthetic-owner"]
    if identity == "matching":
        assert docker._run(*args) == ""
    else:
        with pytest.raises(subprocess.CalledProcessError) as caught:
            docker._run(*args)
        assert caught.value.returncode == 2
        assert caught.value.output == "find: synthetic-file: Permission denied\n"
    assert docker_calls(tmp_path) == [args]


@pytest.mark.parametrize("operation", ["send_command", "save_query", "hot_copy"])
def test_console_stat_failure_retries_before_send(docker, tmp_path, monkeypatch, operation):
    """Failed stat cannot send or populate the cache. Example: `docker.hot_copy(dest)`."""
    env_key = "FAKE_FAILURES"
    monkeypatch.setenv(env_key, json.dumps({"stat": "synthetic stat failure"}))
    invoke = {
        "send_command": partial(docker.send_command, "say synthetic-owner"),
        "save_query": partial(docker._save_query, 1),
        "hot_copy": partial(docker.hot_copy, tmp_path / "copy"),
    }[operation]
    with pytest.raises(subprocess.CalledProcessError) as caught:
        invoke()
    assert caught.value.returncode == 2
    assert caught.value.cmd == ["docker", *stat_args(docker)]
    assert docker_calls(tmp_path) == [stat_args(docker)]
    monkeypatch.delenv(env_key)
    if operation == "hot_copy":
        fake.make_world(docker)
        (tmp_path / "query").write_text(READY + "active/level.dat:5\n")
    invoke()
    assert docker_calls(tmp_path)[:2] == [stat_args(docker)] * 2
    assert console_calls(tmp_path)[0] == _exec_args(
        docker,
        "save hold"
        if operation == "hot_copy"
        else "save query"
        if operation == "save_query"
        else "say synthetic-owner",
    )


@pytest.mark.parametrize("lifecycle", ["start", "stop"])
def test_console_owner_cache_invalidated_by_lifecycle(docker, tmp_path, monkeypatch, lifecycle):
    """Reuse identity until either lifecycle call. Example: `docker.start()`."""
    docker.send_command("say first")
    docker._save_query(1)
    assert docker_calls(tmp_path).count(stat_args(docker)) == 1
    monkeypatch.setenv("FAKE_DATA_OWNER", "20001:20002")
    if lifecycle == "start":
        docker.start()
        assert docker_calls(tmp_path)[-1] == ["start", docker.container]
    else:
        docker.stop(2)
        assert docker_calls(tmp_path)[-1] == ["stop", "--time", "2", docker.container]
    docker.send_command("say second")
    docker._save_query(1)
    assert docker_calls(tmp_path).count(stat_args(docker)) == 2
    assert console_calls(tmp_path)[-2:] == [
        _exec_args(docker, "say second"),
        _exec_args(docker, "save query"),
    ]


@pytest.mark.parametrize("remaining", [0.25, 20])
def test_save_query_forwards_timeout_to_stat_and_console(docker, monkeypatch, remaining):
    """Forward the bounded query timeout to both calls. Example: `docker._save_query(1)`."""
    calls = []

    def record(*args, timeout=None):
        calls.append((list(args), timeout))
        return os.environ["FAKE_DATA_OWNER"] if list(args) == stat_args(docker) else ""

    monkeypatch.setattr(docker, "_run", record)
    docker._save_query(remaining)
    timeout = min(remaining, docker.command_timeout_s)
    assert calls == [(stat_args(docker), timeout), (_exec_args(docker, "save query"), timeout)]


def test_lifecycle_logs_and_stale_readiness(docker, tmp_path):
    """Exercise each protocol operation. Example: `docker.stop(2)`."""
    assert docker.status() == "starting"
    with pytest.raises(TimeoutError):
        docker.wait_ready(0.12)
    (tmp_path / "fresh").write_text("Server started.\nhello\n")
    docker.wait_ready(1)
    assert docker.status() == "running"
    assert docker.tail(1) == ["hello"]
    assert docker.tail(0) == []
    docker.send_command('tp "Alex Smith" 1 2 3')
    assert docker_calls(tmp_path)[-1][-1] == 'tp "Alex Smith" 1 2 3'
    docker.stop(2)
    assert docker_calls(tmp_path)[-1] == ["stop", "--time", "2", docker.container]
    assert docker.status() == "stopped"
    with pytest.raises(RuntimeError, match="stopped"):
        docker.wait_ready(1)
    docker.welcome._sent.add("Alex")
    docker.start()
    assert docker.welcome._sent == set()
    assert docker.status() == "running"
    with pytest.raises(ValueError):
        docker.send_command("say hello\nstop")


def test_hot_copy_exact_list_and_lengths(docker, tmp_path):
    """Hot copies only current reported files. Example: `docker.hot_copy(dest)`."""
    fake.make_world(docker)
    (tmp_path / "query").write_text(READY + "active/db/one.ldb:6, worlds/active/level.dat:5\n")
    dest = tmp_path / "copy"
    docker.hot_copy(dest)
    assert (dest / "db/one.ldb").read_bytes() == b"abcdef"
    assert (dest / "level.dat").read_bytes() == b"level"
    assert sorted(str(p.relative_to(dest)) for p in dest.rglob("*") if p.is_file()) == [
        "db/one.ldb",
        "level.dat",
    ]
    assert docker_calls(tmp_path)[0] == stat_args(docker)
    assert docker_calls(tmp_path).count(stat_args(docker)) == 1
    assert console_calls(tmp_path) == [
        _exec_args(docker, command) for command in ["save hold", "save query", "save resume"]
    ]


def test_hot_copy_resolves_owner_before_active_link(docker, tmp_path, monkeypatch):
    """Resolve the console user before paths. Example: `docker.hot_copy(dest)`."""
    fake.make_world(docker)
    (tmp_path / "query").write_text(READY + "active/level.dat:5\n")
    events = []
    run = docker._run

    def record(*args, **kwargs):
        if list(args) == stat_args(docker):
            events.append("stat")
        return run(*args, **kwargs)

    active = docker.config.app.data_dir / "worlds/active"
    monkeypatch.setattr(docker, "_run", record)
    monkeypatch.setattr(
        "mayacraft.server.docker.active_link", lambda data: (events.append("active"), active)[1]
    )
    docker.hot_copy(tmp_path / "copy")
    assert events == ["stat", "active"]


def test_stale_query_is_ignored(docker, tmp_path, monkeypatch):
    """Old backup logs cannot authorize copying. Example: `docker.hot_copy(dest)`."""
    fake.make_world(docker)
    monkeypatch.setattr("mayacraft.server.docker.hot_copy", partial(hot_copy, timeout_s=0.12))
    with pytest.raises(TimeoutError):
        docker.hot_copy(tmp_path / "copy")
    assert not (tmp_path / "copy").exists()
    assert docker_calls(tmp_path)[-1][-1] == "save resume"


@pytest.mark.parametrize("destination", ["same", "inside", "ancestor", "alias"])
def test_overlapping_copy_rejected_before_hold(docker, tmp_path, destination):
    """Canonical overlap cannot mutate the active world. Example: `docker.hot_copy(dest)`."""
    source = fake.make_world(docker)
    nested = source / "backup"
    nested.mkdir()
    dest = {"same": source, "inside": nested, "ancestor": source.parent}.get(destination)
    if destination == "alias":
        dest = tmp_path / "alias"
        dest.symlink_to(nested)
    before = {str(p): p.read_bytes() if p.is_file() else None for p in source.rglob("*")}
    with pytest.raises(ValueError, match="overlap"):
        docker.hot_copy(dest)
    after = {str(p): p.read_bytes() if p.is_file() else None for p in source.rglob("*")}
    assert after == before
    assert docker_calls(tmp_path) == [stat_args(docker)]


@pytest.mark.parametrize("late_operation", ["query", "logs"])
@pytest.mark.parametrize("startup_delay", [0, 0.5])
def test_query_cli_timeout_is_capped(docker, tmp_path, monkeypatch, late_operation, startup_delay):
    """Blocking fake CLI commands consume only remaining budget. Example: `c.hot_copy(dest)`."""
    source = fake.make_world(docker)
    before = {p.relative_to(source): p.read_bytes() for p in source.rglob("*") if p.is_file()}
    (tmp_path / "query").write_text(READY + "active/db/one.ldb:6\n")
    monkeypatch.setenv("FAKE_STARTUP_DELAY", str(startup_delay))
    monkeypatch.setenv("FAKE_QUERY_DELAY" if late_operation == "query" else "FAKE_LOG_DELAY", "0.5")
    monkeypatch.setattr("mayacraft.server.docker.hot_copy", partial(hot_copy, timeout_s=0.2))
    run = docker._run
    budgets = []
    operations = []
    elapsed = 0.0
    # Replace only hotcopy's clock reference; subprocess and Docker keep real time.
    monkeypatch.setattr(
        hotcopy, "time", SimpleNamespace(monotonic=lambda: elapsed, sleep=time.sleep)
    )

    def record_run(*args, **kwargs):
        nonlocal elapsed
        operation = (
            "stat" if list(args) == stat_args(docker) else "logs" if args[0] == "logs" else args[-1]
        )
        operations.append(operation)
        if operation == "stat":
            elapsed += 1
        if operation in {"logs", "save query"}:
            budgets.append((operation, kwargs["timeout"]))
        # Successful setup must not spend the selected CLI's deadline on interpreter startup.
        if operation == "save hold" or (operation == "save query" and late_operation == "logs"):
            elapsed += 0.05
            with (tmp_path / "calls").open("a") as output:
                output.write(json.dumps(args) + "\n")
            if operation == "save query":
                with (tmp_path / "fresh").open("a") as output:
                    output.write((tmp_path / "query").read_text())
            return ""
        return run(*args, **kwargs)

    monkeypatch.setattr(docker, "_run", record_run)
    started = time.monotonic()
    with pytest.raises(TimeoutError) as error:
        docker.hot_copy(tmp_path / "copy")
    assert 2 * startup_delay <= time.monotonic() - started < 2 * startup_delay + 1.5
    expected = ["save query"] if late_operation == "query" else ["save query", "logs"]
    assert [operation for operation, _ in budgets] == expected
    assert all(0 < timeout <= 0.2 for _, timeout in budgets)
    assert [timeout for _, timeout in budgets] == pytest.approx(
        [0.15] if late_operation == "query" else [0.15, 0.1]
    )
    assert operations == ["stat", "save hold", *expected, "save resume"]
    cause = error.value.__cause__
    assert isinstance(cause, subprocess.TimeoutExpired)
    assert cause.cmd == (
        ["docker", *_exec_args(docker, "save query")]
        if late_operation == "query"
        else ["docker", "logs", "--tail", "10000", "--since", cause.cmd[-2], docker.container]
    )
    after = {p.relative_to(source): p.read_bytes() for p in source.rglob("*") if p.is_file()}
    assert after == before
    assert not (tmp_path / "copy").exists()
    assert docker_calls(tmp_path)[-1] == _exec_args(docker, "save resume")


@pytest.mark.parametrize("failure", ["missing", "hold"])
def test_hot_copy_failure_resumes(docker, tmp_path, monkeypatch, failure):
    """A missing source or a command failure still resumes. Example: `docker.hot_copy(dest)`."""
    fake.make_world(docker)
    entry = "active/db/missing:1"
    if failure == "hold":
        monkeypatch.setenv("FAIL_HOLD", "1")
    (tmp_path / "query").write_text(READY + entry + "\n")
    with pytest.raises((OSError, ValueError, subprocess.CalledProcessError)):
        docker.hot_copy(tmp_path / "copy")
    assert docker_calls(tmp_path)[-1][-1] == "save resume"


def test_failed_save_hold_still_resumes(docker, tmp_path, monkeypatch):
    """A failed hold raises its own error after the resume is sent."""
    fake.make_world(docker)
    monkeypatch.setenv("FAKE_FAILURES", json.dumps({"save hold": "hold output line"}))
    with pytest.raises(subprocess.CalledProcessError) as caught:
        docker.hot_copy(tmp_path / "copy")
    error = caught.value
    assert error.returncode == 2 and error.cmd[-1] == "save hold"
    assert "hold output line" in str(error)
    assert [args[-1] for args in console_calls(tmp_path)] == ["save hold", "save resume"]


def test_resume_only_failure_surfaces(docker, tmp_path, monkeypatch):
    fake.make_world(docker)
    (tmp_path / "query").write_text(READY + "active/level.dat:5\n")
    monkeypatch.setenv("FAKE_FAILURES", json.dumps({"save resume": "resume output line"}))
    with pytest.raises(subprocess.CalledProcessError) as caught:
        docker.hot_copy(tmp_path / "copy")
    assert caught.value.cmd[-1] == "save resume"
    assert "resume output line" in str(caught.value)
    assert (tmp_path / "copy/level.dat").read_bytes() == b"level"
    assert [args[-1] for args in console_calls(tmp_path)] == [
        "save hold",
        "save query",
        "save resume",
    ]


def test_command_error_contains_only_combined_output_tail(docker, tmp_path, monkeypatch):
    stdout = "discard-this-prefix" + "x" * 2100 + "stdout-tail"
    stderr = "stderr-tail\n"
    monkeypatch.setenv("FAKE_FAILURES", json.dumps({"save hold": stdout}))
    monkeypatch.setenv("FAKE_FAILURE_STDERR", stderr)
    with pytest.raises(subprocess.CalledProcessError) as caught:
        docker.send_command("save hold")
    error = caught.value
    combined = stdout + "\n" + stderr
    assert error.cmd == ["docker", *_exec_args(docker, "save hold")]
    assert error.output == combined
    assert str(error).endswith(combined[-2000:])
    assert "discard-this-prefix" not in str(error)
    assert str(tmp_path) not in str(error) and "FAKE_FAILURES" not in str(error)
