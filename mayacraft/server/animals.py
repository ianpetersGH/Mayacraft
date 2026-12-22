"""Animal summoning: load each animal's chunk with a ticking area, then summon it."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

BATCH = 8  # ticking areas at a time; BDS allows ten
SUMMONED = "Object successfully summoned"


def summon(
    send: Callable[[str], None],
    read_since: Callable[[str], list[str]],
    animals: Sequence[Sequence],
    *,
    sleep: Callable[[float], None] = time.sleep,
    timeout_s: float = 15.0,
) -> int:
    """Summon world-coordinate [kind, x, y, z, name] animals in loaded chunks; return the count."""
    arrived = 0
    chunks = sorted({(int(a[1]) >> 4, int(a[3]) >> 4) for a in animals})
    for start in range(0, len(chunks), BATCH):
        batch = chunks[start : start + BATCH]
        names = [f"mayacraft_animals_{i}" for i in range(len(batch))]
        for name, (cx, cz) in zip(names, batch, strict=True):
            x0, z0 = cx * 16, cz * 16
            send(f"tickingarea add {x0} -64 {z0} {x0 + 15} 319 {z0 + 15} {name} true")
        try:
            _wait_loaded(send, read_since, batch, sleep, timeout_s)
            since = _now()
            for kind, x, y, z, name in (a for a in animals if (a[1] >> 4, a[3] >> 4) in batch):
                label = f' "{name}"' if name else ""
                send(f"summon {kind}{label} {x} {y} {z}")
            sleep(0.5)
            arrived += sum(SUMMONED in line for line in read_since(since))
        finally:
            for name in names:
                send(f"tickingarea remove {name}")
    return arrived


def _wait_loaded(send, read_since, batch, sleep, timeout_s: float) -> None:
    deadline = time.monotonic() + timeout_s
    while True:
        since = _now()
        for cx, cz in batch:
            send(f"testforblock {cx * 16} -64 {cz * 16} bedrock")
        sleep(0.5)
        lines = read_since(since)
        unloaded = sum("outside of the world" in line for line in lines)
        answered = sum("block at" in line for line in lines)
        if not unloaded and answered >= len(batch):
            return
        if time.monotonic() >= deadline:
            raise TimeoutError("the animals' chunks did not load")


def _now() -> str:
    return datetime.now(UTC).isoformat()
