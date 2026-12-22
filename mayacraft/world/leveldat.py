"""Level.dat reader: the world spawn from a world's level.dat, without an NBT library."""

from __future__ import annotations

import struct
from pathlib import Path

from mayacraft import paths

UNSET_SPAWN = (-(2**31),) * 3  # BDS's unset position before native spawn selection


def level_spawn(world: Path) -> tuple[int, int, int] | None:
    """Read SpawnX/Y/Z, or None if absent/all-min; chosen X/Z may still have pending Y=32767."""
    try:
        payload = (world / paths.LEVEL_DAT).read_bytes()[8:]
    except FileNotFoundError:
        return None
    values = []
    for key in ("SpawnX", "SpawnY", "SpawnZ"):
        header = b"\x03" + struct.pack("<H", len(key)) + key.encode()
        offset = payload.find(header)
        if offset < 0 or offset + len(header) + 4 > len(payload):
            return None
        values.append(struct.unpack_from("<i", payload, offset + len(header))[0])
    x, y, z = values
    return None if (x, y, z) == UNSET_SPAWN else (x, y, z)
