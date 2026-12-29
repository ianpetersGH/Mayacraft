"""Demo controller: a pretend Minecraft server, for trying the app with no Docker or BDS."""

from __future__ import annotations

import shutil
from datetime import UTC, datetime
from pathlib import Path

from mayacraft.config import Config
from mayacraft.paths import LEVEL_DAT, LEVEL_NAME, WORLD_DB_DIR, active_link
from mayacraft.server.base import ServerStatus


class DemoController:
    """Answer like a running server and keep commands as log lines; nothing leaves the process.

    Example: `DemoController(Config()).status()` -> `"running"`.
    """

    def __init__(self, config: Config) -> None:
        self.config = config
        self._status: ServerStatus = "running"
        self._lines: list[tuple[str, str]] = []  # (ISO time, line), oldest first

    def _note(self, line: str) -> None:
        self._lines.append((datetime.now(UTC).isoformat(), line))

    def status(self) -> ServerStatus:
        """Report the pretend state. Example: `controller.status()` -> `"running"`."""
        return self._status

    def stop(self, timeout_s: float = 60) -> None:
        """Pretend to stop. Example: `controller.stop()`."""
        self._status = "stopped"
        self._note("Demo server stopped.")

    def start(self) -> None:
        """Pretend to start, ready at once. Example: `controller.start()`."""
        self._status = "running"
        self._note("Server started.")

    def wait_ready(self, timeout_s: float = 120) -> None:
        """Return at once: a started demo server is ready. Example: `controller.wait_ready()`."""

    def send_command(self, cmd: str) -> None:
        """Log the command instead of sending it. Example: `c.send_command("time set day")`."""
        self._note(f"demo> {cmd}")

    def tail(self, n: int = 50) -> list[str]:
        """Read the last n log lines. Example: `controller.tail(10)`."""
        return [line for _, line in self._lines[-n:]] if n > 0 else []

    def logs_since(self, since: str) -> list[str]:
        """Log lines since an ISO time. Example: `controller.logs_since(started)`."""
        return [line for at, line in self._lines if at >= since]

    def hot_copy(self, dest: Path) -> None:
        """Copy the active world's Bedrock files, as a real hot copy does; no server holds them.

        Example: `controller.hot_copy(Path("copy"))`.
        """
        source = active_link(self.config.app.data_dir).resolve(strict=True)
        dest.mkdir(parents=True, exist_ok=True)
        for name in (LEVEL_DAT, LEVEL_NAME):
            shutil.copy2(source / name, dest / name)
        shutil.copytree(source / WORLD_DB_DIR, dest / WORLD_DB_DIR, dirs_exist_ok=True)
