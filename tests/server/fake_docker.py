"""Fake Docker CLI: deterministic, never a daemon."""

import json
import os
import shutil
import sys
import time
from pathlib import Path

READY = "[2026-10-04 INFO] Data saved. Files are now ready to be copied.\n"
_shared_bin = None


def write_executable(directory):
    """Write the fake executable. Example: `write_executable(directory)`."""
    executable = directory / "docker"
    executable.write_text(f"#!{sys.executable}\n" + Path(__file__).read_text())
    executable.chmod(0o755)
    return executable


def _session_bin():
    global _shared_bin
    if _shared_bin is None:
        import atexit
        import tempfile

        directory = Path(tempfile.mkdtemp(prefix="fake-docker-bin-"))
        atexit.register(shutil.rmtree, directory, True)
        write_executable(directory)
        _shared_bin = directory
    return _shared_bin


def install(tmp_path, monkeypatch, script):
    """Put this fake first on PATH with fresh lifecycle logs. Example: `install(p, mp, s)`."""
    bin_dir = _session_bin()
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_DOCKER", str(tmp_path))
    monkeypatch.setenv("FAKE_STARTUP_DELAY", "0")
    monkeypatch.setenv("FAKE_CONSOLE_SCRIPT", script)
    (tmp_path / "state").write_text(json.dumps({"Status": "running", "StartedAt": "current"}))
    (tmp_path / "fresh").write_text("")
    (tmp_path / "old").write_text("Server started.\n" + READY + "active/db/stale:2\n")


def console_argv():
    """The only accepted console argv after the container. Example: `console_argv()[0]`."""
    return ["/bin/sh", "-c", os.environ["FAKE_CONSOLE_SCRIPT"], "mayacraft-console"]


def docker_calls(tmp_path):
    """Every recorded docker argv, in order. Example: `docker_calls(tmp_path)[-1]`."""
    return [json.loads(line) for line in (tmp_path / "calls").read_text().splitlines()]


def console_calls(tmp_path):
    """Recorded console deliveries only. Example: `console_calls(tmp_path)[0][-1]`."""
    return [args for args in docker_calls(tmp_path) if os.environ["FAKE_CONSOLE_SCRIPT"] in args]


def stat_args(docker):
    """The identity probe argv. Example: `stat_args(controller)`."""
    return ["exec", docker.container, "stat", "-c", "%u:%g", "/data"]


def make_world(docker):
    """Fixture library world with an active link. Example: `make_world(controller)`."""
    source = docker.config.app.data_dir / "worlds/library/fixture"
    (source / "db").mkdir(parents=True)
    source.parent.parent.joinpath("active").symlink_to("library/fixture")
    (source / "db/one.ldb").write_bytes(b"abcdefTRAILER")
    (source / "level.dat").write_bytes(b"levelTRAILER")
    (source / "unlisted").write_text("excluded")
    return source


if __name__ == "__main__":
    root = Path(os.environ["FAKE_DOCKER"])
    args = sys.argv[1:]
    with (root / "calls").open("a") as output:
        output.write(json.dumps(args) + "\n")
    time.sleep(float(os.environ.get("FAKE_STARTUP_DELAY", "0")))
    is_stat = args[0] == "exec" and args[2:] == ["stat", "-c", "%u:%g", "/data"]
    is_console = args[0] == "exec" and "/bin/sh" in args
    if is_console and args[1:3] != ["--user", os.environ["FAKE_DATA_OWNER"]]:
        print("find: synthetic-file: Permission denied", file=sys.stderr)
        sys.exit(2)
    if args[0] == "exec" and not is_stat and (len(args) != 9 or args[4:8] != console_argv()):
        print("fake docker: unexpected exec argv", file=sys.stderr)
        sys.exit(97)
    failures = json.loads(os.environ.get("FAKE_FAILURES", "{}"))
    command = "stat" if is_stat else args[-1] if args[0] == "exec" else args[0]
    if command in failures:
        print(failures[command], flush=True)
        print(os.environ.get("FAKE_FAILURE_STDERR", ""), file=sys.stderr, end="")
        sys.exit(2)
    state = json.loads((root / "state").read_text())
    if args[0] == "inspect":
        print(json.dumps(state))
    elif args[0] in {"start", "stop"}:
        state["Status"] = "running" if args[0] == "start" else "exited"
        (root / "state").write_text(json.dumps(state))
    elif args[0] == "exec":
        if is_stat:
            print(os.environ.get("FAKE_STAT_OUTPUT", os.environ["FAKE_DATA_OWNER"] + "\n"), end="")
        if args[-1] == "save query":
            time.sleep(float(os.environ.get("FAKE_QUERY_DELAY", "0")))
        if args[-1] == "save query" and (root / "query").exists():
            with (root / "fresh").open("a") as output:
                output.write((root / "query").read_text())
        if args[-1] == "save hold" and os.environ.get("FAIL_HOLD"):
            sys.exit(2)
    elif args[0] == "logs":
        time.sleep(float(os.environ.get("FAKE_LOG_DELAY", "0")))
        lines = (root / "fresh").read_text().splitlines()
        if "--since" not in args:
            lines = (root / "old").read_text().splitlines() + lines
        n = int(args[args.index("--tail") + 1])
        output = lines[-n:] if n else []
        if output:
            print("\n".join(output))
    else:
        sys.exit(3)
