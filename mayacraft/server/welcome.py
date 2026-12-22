"""Welcome teleport: polls spawn logs and faces players toward the active world's build."""

import json
import logging
import re
from datetime import UTC, datetime
from pathlib import Path
from threading import Event, Thread

from mayacraft import paths
from mayacraft.server.base import ServerController, server_lock

_SPAWN = re.compile(r"(?:\[.*? INFO\] )?Player Spawned: (.+) xuid: .+")
_log = logging.getLogger(__name__)


class Welcome:
    """One daemon poller for the server used by serve; targets always come from disk."""

    def __init__(self, controller: ServerController, data_dir: Path):
        self.controller, self.data_dir = controller, data_dir
        self._stop = Event()
        self._thread = Thread(target=self._watch, name="mayacraft-welcome", daemon=True)
        self.reset()

    def reset(self) -> None:
        """Forget players when BDS starts; caller holds the shared server lock."""
        self._last = datetime.now(UTC).isoformat()
        self._sent: set[str] = set()
        self._started: str | None = None

    def watch(self) -> None:
        """Begin polling once serve has initialized the library."""
        self._thread.start()

    def close(self) -> None:
        """Stop polling without stopping the Minecraft server."""
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join()

    def _watch(self) -> None:
        while not self._stop.wait(1):
            try:
                with server_lock(timeout_s=0):
                    self._poll()
            except TimeoutError:
                pass  # publish, restart or hot copy owns the server
            except Exception:
                _log.exception("welcome poll failed")

    def _poll(self) -> None:
        until = datetime.now(UTC).isoformat()
        for line in self.controller.logs_since(self._last):
            if "Server started." in line and line != self._started:
                self._started = line
                self._sent.clear()  # also notice starts from a separate CLI process
            match = _SPAWN.fullmatch(line)
            if match is None or match[1] in self._sent:
                continue
            meta = json.loads((paths.active_link(self.data_dir) / paths.WORLD_META).read_text())
            if meta["spawn"] is None or meta["face"] is None:
                continue
            name = match[1].replace("\\", "\\\\").replace('"', '\\"')
            spawn, face = (" ".join(map(str, meta[key])) for key in ("spawn", "face"))
            self.controller.send_command(f'tp "{name}" {spawn} facing {face}')
            self._sent.add(match[1])
        self._last = until
