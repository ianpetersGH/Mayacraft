"""Player position: where the first player online stands, from BDS's `querytarget @a`."""

from __future__ import annotations

import json
import math
import time
from collections.abc import Callable
from datetime import UTC, datetime


def player_position(
    send: Callable[[str], None],
    read_since: Callable[[str], list[str]],
    *,
    sleep: Callable[[float], None] = time.sleep,
    timeout_s: float = 3.0,
) -> tuple[int, int, int] | None:
    """Return the first online player's block coordinates, or None if no position is received."""
    since = datetime.now(UTC).isoformat()
    send("querytarget @a")
    deadline = time.monotonic() + timeout_s
    while True:
        sleep(0.5)
        for line in read_since(since):
            found = _position(line)
            if found is not None:
                return found
        if time.monotonic() >= deadline:
            return None


def _position(line: str) -> tuple[int, int, int] | None:
    start = line.find("[{")  # the target list, not a log line's "[timestamp]"
    if start < 0 or "position" not in line:
        return None
    try:
        targets = json.loads(line[start:])
        where = targets[0]["position"]
        return math.floor(where["x"]), math.floor(where["y"]), math.floor(where["z"])
    except (ValueError, LookupError, TypeError):
        return None
