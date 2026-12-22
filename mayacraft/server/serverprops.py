"""BDS cheats: apply the active world's toggle after boot and persist /data/server.properties."""

from __future__ import annotations

import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path

from mayacraft import paths
from mayacraft.models import WorldMeta

# /data is BDS's working directory in itzg, NOT /data/worlds/active. It may be a named
# volume inaccessible to the app, so update it through Docker as the container data owner.
# $2 is only for isolated shell tests. The value is data, never interpolated shell code.
PROPERTIES_SCRIPT = r"""set -eu
case "$1" in true|false) ;; *) exit 2;; esac
path=${2:-/data/server.properties}
[ ! -L "$path" ] || { echo 'server.properties must not be a symlink' >&2; exit 3; }
tmp=$(mktemp "${path}.XXXXXX")
trap 'rm -f "$tmp"' EXIT
if [ -f "$path" ]; then
  while IFS= read -r line || [ -n "$line" ]; do
    key=${line%%=*}
    key="${key#"${key%%[![:space:]]*}"}"
    key="${key%"${key##*[![:space:]]}"}"
    [ "$key" = allow-cheats ] || printf '%s\n' "$line" >> "$tmp"
  done < "$path"
fi
printf 'allow-cheats=%s\n' "$1" >> "$tmp"
mv "$tmp" "$path"
n=0
while IFS= read -r line; do
  case "$line" in allow-cheats=*)
    [ "$line" = "allow-cheats=$1" ] || exit 4
    n=$((n+1));;
  esac
done < "$path"
[ "$n" = 1 ]
"""


def active_cheats(data_dir: Path) -> bool | None:
    """Read active cheats; return None before init and reject invalid library links."""
    active = paths.active_link(data_dir)
    if not active.exists() and not active.is_symlink():
        return None
    target = active.readlink()
    if len(target.parts) != 2 or target.parts[0] != paths.LIBRARY_DIR:
        raise ValueError("active must point directly into the world library")
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", target.name) is None:
        raise ValueError("invalid active world id")
    world = paths.world_dir(data_dir, target.name)
    if any(p.is_symlink() for p in (world, world.parent, world.parent.parent)):
        raise ValueError("expected real world directories")
    metadata = world / paths.WORLD_META
    if metadata.is_symlink():
        raise ValueError("world metadata must be a real file")
    meta = WorldMeta.from_dict(json.loads(metadata.read_text()))
    value = meta.allow_cheats
    if type(value) is not bool:
        raise ValueError("world cheats must be a boolean")
    return value


def apply_cheats(controller, cheats: bool, deadline: float) -> None:
    """After startup, apply/persist cheats by the monotonic deadline or raise TimeoutError."""
    value = str(cheats).lower()
    started = datetime.now(UTC).isoformat()
    remaining = max(0.001, deadline - time.monotonic())
    controller._exec_console(f"changesetting allow-cheats {value}", timeout=remaining)
    while time.monotonic() < deadline:
        remaining = min(controller.command_timeout_s, deadline - time.monotonic())
        if any(
            "allow-cheats has been changed" in line
            for line in controller._logs(1000, started, remaining)
        ):
            remaining = max(0.001, deadline - time.monotonic())
            controller._run(
                "exec",
                "--user",
                controller._console_user(remaining),
                controller.container,
                "/bin/sh",
                "-c",
                PROPERTIES_SCRIPT,
                "mayacraft-properties",
                value,
                timeout=min(controller.command_timeout_s, remaining),
            )
            return
        time.sleep(min(controller.poll_interval_s, max(0, deadline - time.monotonic())))
    raise TimeoutError("BDS did not confirm changesetting allow-cheats")
