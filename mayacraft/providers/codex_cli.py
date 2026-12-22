"""Codex CLI provider: completes by shelling out to `codex exec`."""

import json
import os
import signal
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

from mayacraft.config import CodexCliConfig
from mayacraft.providers.base import Message, ProviderError

_FLAGS = ["--sandbox", "read-only", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config"]


@dataclass
class CodexCliProvider:
    """Complete each call with a fresh codex exec process."""

    config: CodexCliConfig
    codex_bin: str = "codex"
    name: ClassVar[str] = "codex_cli"

    def command(self, root: Path, schema: bool, effort: str | None = None) -> list[str]:
        """The argv for a call in `root`, e.g. `[codex, exec, -, --sandbox, read-only, ...]`."""
        argv = [self.codex_bin, "exec", "-", *_FLAGS]
        argv += ["-C", str(root / "scratch"), "-o", str(root / "last_message.txt")]
        effort = effort or self.config.reasoning_effort
        argv += ["-m", self.config.model] if self.config.model else []
        tier = self.config.service_tier
        argv += ["-c", f"service_tier={tier}"] if tier else []
        argv += ["-c", f"model_reasoning_effort={effort}"] if effort else []
        argv += ["--output-schema", str(root / "schema.json")] if schema else []
        return argv

    def complete(
        self,
        messages: list[Message],
        *,
        json_schema: dict[str, Any] | None = None,
        timeout_s: float = 900,
        reasoning_effort: str | None = None,
    ) -> str:
        """Codex's final message; e.g. `p.complete(msgs, json_schema=s, reasoning_effort="low")`."""
        with tempfile.TemporaryDirectory(prefix="mayacraft-codex-") as tmp:
            root = Path(tmp)
            (root / "scratch").mkdir()
            if json_schema is not None:
                (root / "schema.json").write_text(json.dumps(json_schema), encoding="utf-8")
            prompt = "\n\n".join(f"[{m['role']}]\n{m['content']}" for m in messages)
            (root / "prompt.txt").write_text(prompt + "\n", encoding="utf-8")
            argv = self.command(root, json_schema is not None, reasoning_effort)
            self._run(argv, root, timeout_s)
            out = root / "last_message.txt"
            if not out.exists():
                raise ProviderError("codex exec wrote no final message")
            text = out.read_text(encoding="utf-8")
        if json_schema is not None:
            try:
                json.loads(text)
            except json.JSONDecodeError as exc:
                raise ProviderError(f"codex output is not JSON: {exc}") from exc
        return text

    def _run(self, argv: list[str], root: Path, timeout_s: float) -> None:
        with (root / "prompt.txt").open() as stdin, (root / "stderr.txt").open("w+") as err:
            try:
                proc = subprocess.Popen(
                    argv, stdin=stdin, stdout=err, stderr=err, start_new_session=True
                )
            except OSError as exc:
                raise ProviderError(f"cannot run {argv[0]!r}: {exc}") from exc
            try:
                code = proc.wait(timeout=timeout_s)
            except subprocess.TimeoutExpired:
                raise ProviderError(f"codex exec timed out after {timeout_s}s") from None
            finally:
                try:  # timeout, error, or descendants left behind
                    os.killpg(proc.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
                proc.wait()
            if code:
                err.seek(0)
                raise ProviderError(f"codex exec exited {code}: {err.read()[-2000:]}")
