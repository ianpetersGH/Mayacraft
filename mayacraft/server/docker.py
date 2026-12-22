"""Docker server controller: drives the BDS container through the docker CLI."""

from __future__ import annotations

import json
import math
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

from mayacraft.config import Config
from mayacraft.paths import active_link
from mayacraft.server import serverprops
from mayacraft.server.base import ServerStatus, server_lock
from mayacraft.server.hotcopy import hot_copy
from mayacraft.server.welcome import Welcome

# One console line to BDS's stdin. The itzg image runs ./bedrock_server-<version> from /data;
# pidof matches that name. The line is only $1, never interpolated.
CONSOLE_SCRIPT = 'cd /data && printf "%s\\n" "$1" > "/proc/$(pidof -s bedrock_server-*)/fd/0"'
CONSOLE_ARG0 = "mayacraft-console"


class _DockerCommandError(subprocess.CalledProcessError):
    """Keep standard command attributes while exposing the captured diagnostic tail."""

    def __str__(self) -> str:
        return f"{super().__str__()}\n{(self.output or '')[-2000:]}"


class DockerController:
    """Control configured itzg BDS; example: `DockerController(Config()).status()`."""

    def __init__(
        self, config: Config, *, command_timeout_s: float = 10, poll_interval_s: float = 0.1
    ) -> None:
        self.config = config
        self.container = config.server.container
        self.command_timeout_s = command_timeout_s
        self.poll_interval_s = poll_interval_s
        self._ready_started_at: str | None = None
        self.welcome = Welcome(self, config.app.data_dir)
        self._console_identity: str | None = None
        self._start_cheats: bool | None = None

    def _run(self, *args: str, timeout: float | None = None) -> str:
        result = subprocess.run(
            ["docker", *args],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=self.command_timeout_s if timeout is None else timeout,
        )
        if result.returncode:
            raise _DockerCommandError(result.returncode, result.args, output=result.stdout)
        return result.stdout

    def _state(self, timeout: float | None = None) -> dict:
        return json.loads(
            self._run("inspect", "--format", "{{json .State}}", self.container, timeout=timeout)
        )

    def _logs(self, n: int, since: str = "", timeout: float | None = None) -> list[str]:
        options = ["--since", since] if since else []
        return self._run(
            "logs", "--tail", str(n), *options, self.container, timeout=timeout
        ).splitlines()

    def logs_since(self, since: str) -> list[str]:
        """Log lines since an ISO time. Example: `controller.logs_since("2026-10-11T20:00:00Z")`."""
        return self._logs(10000, since)

    def status(self) -> ServerStatus:
        """Read state and current-start readiness. Example: `controller.status()`."""
        state = self._state()
        if state["Status"] == "running":
            if self._start_cheats is not None:
                return "starting"  # readiness includes confirming the requested cheat setting
            return "running" if self._ready(state) else "starting"
        return "starting" if state["Status"] == "restarting" else "stopped"

    def _ready(self, state: dict, timeout: float | None = None) -> bool:
        started = state["StartedAt"]
        if started == self._ready_started_at:
            return True
        if any("Server started." in line for line in self._logs(1000, started, timeout)):
            self._ready_started_at = started
            return True
        return False

    def stop(self, timeout_s: float = 60) -> None:
        """Gracefully stop with a bounded Docker grace period. Example: `controller.stop()`."""
        with server_lock():
            self._console_identity = None
            self._run(
                "stop",
                "--time",
                str(math.ceil(timeout_s)),
                self.container,
                timeout=timeout_s + self.command_timeout_s,
            )

    def start(self) -> None:
        """Start under the shared lifecycle lock. Example: `controller.start()`."""
        with server_lock():
            self.welcome.reset()
            self._ready_started_at = None
            self._console_identity = None
            cheats = serverprops.active_cheats(self.config.app.data_dir)
            self._run("start", self.container)
            self._start_cheats = cheats  # pending only once Docker accepted the start

    def wait_ready(self, timeout_s: float = 120) -> None:
        """Wait for fresh startup logs; timeout raises TimeoutError. Example: `c.wait_ready(5)`."""
        deadline = time.monotonic() + timeout_s
        try:
            with server_lock():
                self._wait(deadline)
                if self._start_cheats is not None:
                    serverprops.apply_cheats(self, self._start_cheats, deadline)
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError("BDS readiness check timed out") from exc
        finally:
            self._start_cheats = None  # a failed check must not leave status() at "starting"

    def _wait(self, deadline: float) -> None:
        while time.monotonic() < deadline:
            remaining = max(0.001, deadline - time.monotonic())
            state = self._state(min(self.command_timeout_s, remaining))
            if state["Status"] not in {"running", "restarting"}:
                raise RuntimeError("BDS stopped before becoming ready")
            remaining = deadline - time.monotonic()
            if (
                state["Status"] == "running"
                and remaining > 0
                and self._ready(state, min(self.command_timeout_s, remaining))
            ):
                return
            time.sleep(min(self.poll_interval_s, max(0, deadline - time.monotonic())))
        raise TimeoutError("BDS did not report 'Server started.' before the deadline")

    def send_command(self, cmd: str) -> None:
        """Send one literal console line as script argv. Example: `c.send_command('say Hello')`."""
        if not cmd.strip() or any(char in cmd for char in "\r\n\0"):
            raise ValueError("command must be one nonempty console line")
        self._exec_console(cmd)

    def _console_user(self, timeout: float | None = None) -> str:
        if self._console_identity is None:
            owner = self._run(
                "exec", self.container, "stat", "-c", "%u:%g", "/data", timeout=timeout
            )
            self._console_identity = owner.strip()
        return self._console_identity

    def _exec_console(self, cmd: str, timeout: float | None = None) -> None:
        self._run(
            "exec",
            "--user",
            self._console_user(timeout),
            self.container,
            "/bin/sh",
            "-c",
            CONSOLE_SCRIPT,
            CONSOLE_ARG0,
            cmd,
            timeout=timeout,
        )

    def tail(self, n: int = 50) -> list[str]:
        """Read the last n stdout/stderr log lines. Example: `controller.tail(10)`."""
        if n < 0:
            raise ValueError("tail count must be nonnegative")
        return self._logs(n)

    def hot_copy(self, dest: Path) -> None:
        """Copy the active world while BDS runs; caller holds the server lock."""
        self._console_user()
        source = active_link(self.config.app.data_dir).resolve(strict=True)
        since = datetime.now(UTC).isoformat()
        hot_copy(
            self,
            source,
            dest,
            read_logs=lambda remaining: self._logs(
                10000, since, min(self.command_timeout_s, remaining)
            ),
            send_query=self._save_query,
            poll_interval_s=self.poll_interval_s,
        )

    def _save_query(self, remaining: float) -> None:
        self._exec_console(
            "save query",
            timeout=min(self.command_timeout_s, remaining),
        )
