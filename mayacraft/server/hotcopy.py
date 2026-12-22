"""Hot copy: copies the running world with `save hold/query/resume`."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mayacraft.server.base import ServerController

_READY = "Data saved. Files are now ready to be copied."
_PREFIX = re.compile(r"^\[[^\]]*\]\s*")


def parse_save_query(lines: list[str]) -> list[tuple[Path, int]] | None:
    """Parse ready file lengths; return None while pending, ValueError for malformed entries."""
    text = "\n".join(lines)
    if _READY not in text:
        return None
    response = text.rsplit(_READY, 1)[1]
    candidates = [_PREFIX.sub("", line).strip() for line in response.splitlines()]
    listing = next((line for line in candidates if line), "")
    if not listing:
        return None
    return [_parse_entry(entry.strip()) for entry in listing.split(",")]


def _parse_entry(entry: str) -> tuple[Path, int]:
    match = re.fullmatch(r"([^:\\]+):\s*(\d+)", entry)
    if match is None:
        raise ValueError(f"malformed save-query entry: {entry!r}")
    name, length = match.groups()
    parts = name.split("/")
    if parts[:2] == ["worlds", "active"]:
        parts = parts[2:]
    elif parts[0] == "active":
        parts = parts[1:]
    return Path(*parts), int(length)


def hot_copy(
    controller: ServerController,
    source: Path,
    dest: Path,
    *,
    read_logs: Callable[[float], list[str]],
    send_query: Callable[[float], None] | None = None,
    timeout_s: float = 30,
    poll_interval_s: float = 0.1,
) -> None:
    """Copy held files to an empty destination and resume saves; partial output remains on failure.

    Callbacks receive the remaining query budget; read_logs must exclude earlier operations.
    """
    source = source.resolve(strict=True)
    target = dest.resolve()
    if source.is_relative_to(target) or target.is_relative_to(source):
        raise ValueError("hot-copy source and destination must not overlap")
    deadline = time.monotonic() + timeout_s
    query = send_query or (lambda remaining: controller.send_command("save query"))
    try:
        controller.send_command("save hold")
        try:
            entries = _query(query, read_logs, deadline, poll_interval_s)
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError("BDS save-query command timed out") from exc
        if dest.is_symlink() or (dest.exists() and any(dest.iterdir())):
            raise ValueError("hot-copy destination must be an empty directory")
        dest.mkdir(parents=True, exist_ok=True)
        for path, length in entries:
            _copy_file(source, dest, path, length)
    finally:
        controller.send_command("save resume")


def _query(send_query, read_logs, deadline, interval):
    while True:
        send_query(_remaining(deadline))
        entries = parse_save_query(read_logs(_remaining(deadline)))
        remaining = _remaining(deadline)
        if entries is not None:
            return entries
        time.sleep(min(interval, remaining))


def _remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("BDS did not return a save-query file list before the deadline")
    return remaining


def _copy_file(source: Path, dest: Path, path: Path, length: int) -> None:
    """Copy one listed file, cut to the length BDS listed (it may grow while held)."""
    target = dest / path
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source / path, target)
    os.truncate(target, length)
