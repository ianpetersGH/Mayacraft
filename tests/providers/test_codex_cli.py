"""Tests for the Codex CLI provider, against a fake `codex` executable (never the real one)."""

import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

import pytest

from mayacraft.config import CodexCliConfig, Config, LlmConfig
from mayacraft.models import BuildRequest
from mayacraft.pipeline import llm
from mayacraft.pipeline.context import JobContext
from mayacraft.providers.base import Message, ProviderError
from mayacraft.providers.codex_cli import CodexCliProvider

MESSAGES: list[Message] = [
    {"role": "system", "content": "You plan builds."},
    {"role": "user", "content": "a pink castle"},
]
SCHEMA = {"type": "object", "properties": {"t": {"type": "string"}}, "required": ["t"]}


def _provider(log: Path, config: CodexCliConfig | None = None, **kw: Any) -> CodexCliProvider:
    codex = log.parent / "bin" / "codex"
    return CodexCliProvider(config or CodexCliConfig(), codex_bin=str(codex), **kw)


def _argv(log: Path) -> list[str]:
    return json.loads((log / "argv.json").read_text())


def test_default_bin_resolves_to_fake_on_path(fake_codex: Path) -> None:
    assert shutil.which("codex") == str(fake_codex.parent / "bin" / "codex")
    assert CodexCliProvider(CodexCliConfig()).complete(MESSAGES) == "hello"
    assert (fake_codex / "argv.json").exists()


def test_exact_flags_and_prompt_on_stdin(fake_codex: Path) -> None:
    assert _provider(fake_codex).complete(MESSAGES) == "hello"
    argv = _argv(fake_codex)
    scratch, out = argv[argv.index("-C") + 1], argv[argv.index("-o") + 1]
    assert argv == [
        "exec", "-", "--sandbox", "read-only", "--ephemeral", "--skip-git-repo-check",
        "--ignore-user-config", "-C", scratch, "-o", out, "-c", "service_tier=fast",
    ]  # fmt: skip
    assert Path(scratch).name == "scratch" and Path(out).parent == Path(scratch).parent
    stdin = (fake_codex / "stdin.txt").read_text()
    assert stdin == "[system]\nYou plan builds.\n\n[user]\na pink castle\n"
    assert not Path(scratch).exists()  # the scratch dir is removed after the call


def test_model_and_effort_only_when_set(fake_codex: Path) -> None:
    config = CodexCliConfig(model="gpt-5-codex", reasoning_effort="medium")
    provider = _provider(fake_codex, config)
    provider.complete(MESSAGES)
    tail = _argv(fake_codex)[11:]
    assert tail == [
        "-m", "gpt-5-codex", "-c", "service_tier=fast", "-c", "model_reasoning_effort=medium",
    ]  # fmt: skip
    provider.complete(MESSAGES, reasoning_effort="high")
    assert _argv(fake_codex)[-2:] == ["-c", "model_reasoning_effort=high"]
    _provider(fake_codex).complete(MESSAGES, reasoning_effort="low")
    assert _argv(fake_codex)[11:] == ["-c", "service_tier=fast", "-c", "model_reasoning_effort=low"]


@pytest.mark.parametrize(("tier", "flags"), [("", []), ("flex", ["-c", "service_tier=flex"])])
def test_service_tier_set_or_omitted(fake_codex: Path, tier: str, flags: list[str]) -> None:
    _provider(fake_codex, CodexCliConfig(service_tier=tier)).complete(MESSAGES)
    assert _argv(fake_codex)[11:] == flags


@pytest.mark.parametrize(
    ("stage", "effort"), [("plan", "low"), ("design", "high"), ("repair", "xhigh")]
)
def test_pipeline_stage_efforts_reach_codex_on_path(
    fake_codex: Path, stage: str, effort: str
) -> None:
    config = CodexCliConfig(
        reasoning_effort="medium", plan_effort="low", design_effort="high", repair_effort="xhigh"
    )
    ctx = JobContext(
        fake_codex / "job",
        Config(llm=LlmConfig(provider="fake", codex_cli=config)),
        CodexCliProvider(config),
        request=BuildRequest("test"),
    )
    assert llm.complete(ctx, stage, MESSAGES) == "hello"
    assert _argv(fake_codex)[-2:] == ["-c", f"model_reasoning_effort={effort}"]
    record = json.loads((ctx.job_dir / "llm" / f"1-{stage}.json").read_text())
    assert record["reasoning_effort"] == effort


@pytest.mark.parametrize("stage", ["plan", "design", "repair"])
@pytest.mark.parametrize("global_effort", ["", "medium"])
def test_pipeline_empty_stage_effort_keeps_provider_fallback(
    fake_codex: Path, stage: str, global_effort: str
) -> None:
    config = CodexCliConfig(reasoning_effort=global_effort)
    ctx = JobContext(
        fake_codex / "job",
        Config(llm=LlmConfig(codex_cli=config)),
        CodexCliProvider(config),
        request=BuildRequest("test"),
    )
    assert llm.complete(ctx, stage, MESSAGES) == "hello"
    argv = _argv(fake_codex)
    if global_effort:
        assert argv[-2:] == ["-c", f"model_reasoning_effort={global_effort}"]
    else:
        assert argv[11:] == ["-c", "service_tier=fast"]
        assert not any("model_reasoning_effort" in arg for arg in argv)
    record = json.loads((ctx.job_dir / "llm" / f"1-{stage}.json").read_text())
    assert record["reasoning_effort"] is None


def test_schema_file_written_and_json_returned(fake_codex: Path, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_CODEX_REPLY", '{"t": "castle"}')
    reply = _provider(fake_codex).complete(MESSAGES, json_schema=SCHEMA)
    assert json.loads(reply) == {"t": "castle"}
    argv = _argv(fake_codex)
    assert argv[-2] == "--output-schema" and argv[-1].endswith("schema.json")
    assert json.loads((fake_codex / "schema.json").read_text()) == SCHEMA


def test_schema_output_not_json_raises(fake_codex: Path, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_CODEX_REPLY", "Sure! Here is your castle.")
    with pytest.raises(ProviderError, match="not JSON"):
        _provider(fake_codex).complete(MESSAGES, json_schema=SCHEMA)


def test_timeout_raises(fake_codex: Path, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_CODEX_MODE", "sleep")
    with pytest.raises(ProviderError, match="timed out"):
        _provider(fake_codex).complete(MESSAGES, timeout_s=0.5)


def test_nonzero_exit_raises_with_stderr_tail(fake_codex: Path, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_CODEX_MODE", "fail")
    with pytest.raises(ProviderError, match="exited 3") as info:
        _provider(fake_codex).complete(MESSAGES)
    assert str(info.value).endswith("auth expired: run codex login")
    assert len(str(info.value)) < 2100


def test_missing_output_and_missing_binary_raise(fake_codex: Path, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_CODEX_MODE", "noout")
    with pytest.raises(ProviderError, match="no final message"):
        _provider(fake_codex).complete(MESSAGES)
    missing = CodexCliProvider(CodexCliConfig(), codex_bin=str(fake_codex / "nope"))
    with pytest.raises(ProviderError, match="cannot run"):
        missing.complete(MESSAGES)


def test_provider_metadata() -> None:
    provider = CodexCliProvider(CodexCliConfig(), codex_bin="/nonexistent/codex")
    assert provider.name == "codex_cli"


@pytest.mark.parametrize("parent_exits", [False, True])
def test_grandchild_is_killed_whether_or_not_codex_exits(fake_codex, monkeypatch, parent_exits):
    script = fake_codex.parent / "bin/codex"
    source = script.read_text()
    injected = """
if mode == "tree":
    import subprocess
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    (log / "grandchild.pid").write_text(str(child.pid))
    pathlib.Path(args[args.index("-o") + 1]).write_text("hello")
    if os.environ.get("FAKE_PARENT_EXITS") == "1":
        sys.exit(0)
    time.sleep(30)
"""
    script.write_text(source.replace('if mode == "sleep":', injected + '\nif mode == "sleep":'))
    monkeypatch.setenv("FAKE_CODEX_MODE", "tree")
    monkeypatch.setenv("FAKE_PARENT_EXITS", "1" if parent_exits else "0")
    started = time.monotonic()
    if parent_exits:  # codex finished: its answer counts, the straggler holding stdout dies
        assert _provider(fake_codex).complete(MESSAGES, timeout_s=5) == "hello"
    else:
        with pytest.raises(ProviderError, match="timed out"):
            _provider(fake_codex).complete(MESSAGES, timeout_s=0.4)
    assert time.monotonic() - started < 3
    pid = int((fake_codex / "grandchild.pid").read_text())
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.02)
    pytest.fail("codex grandchild survived")
