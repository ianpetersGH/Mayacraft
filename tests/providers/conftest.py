"""Fixtures for provider tests: a fake `codex` executable that records how it was called."""

import os
import sys
from pathlib import Path

import pytest

FAKE_CODEX = """\
import json, os, pathlib, sys, time

args = sys.argv[1:]
log = pathlib.Path(os.environ["FAKE_CODEX_LOG"])
log.mkdir(parents=True, exist_ok=True)
(log / "argv.json").write_text(json.dumps(args))
(log / "stdin.txt").write_text(sys.stdin.read())
if "--output-schema" in args:
    schema = pathlib.Path(args[args.index("--output-schema") + 1])
    (log / "schema.json").write_text(schema.read_text())
mode = os.environ.get("FAKE_CODEX_MODE", "ok")
if "--json" in args:
    print(json.dumps({"type": "thread.started"}), flush=True)
    print("not json at all", flush=True)
    print(json.dumps({"type": "item.completed", "item": {"text": "thinking"}}), flush=True)
if mode == "sleep":
    time.sleep(30)
if mode == "fail":
    sys.stderr.write("x" * 5000 + "auth expired: run codex login")
    sys.exit(3)
if mode != "noout":
    out = pathlib.Path(args[args.index("-o") + 1])
    out.write_text(os.environ.get("FAKE_CODEX_REPLY", "hello"))
"""


@pytest.fixture
def fake_codex(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Write a fake `codex` into tmp_path/bin, put it first on PATH; returns its log dir."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "codex"
    script.write_text(f"#!{sys.executable}\n{FAKE_CODEX}")
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    log = tmp_path / "log"
    monkeypatch.setenv("FAKE_CODEX_LOG", str(log))
    return log
