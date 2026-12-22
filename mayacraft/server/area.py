"""Area loading: has BDS generate and save a block area with ticking areas, before a copy."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import UTC, datetime

BOX = 10  # chunks per side of one ticking area: BDS allows 100 chunks per area
BATCH = 8  # ticking areas at a time; BDS allows ten
NAME = "mayacraft_area"


def load_area(
    send: Callable[[str], None],
    read_since: Callable[[str], list[str]],
    area: tuple[int, int, int, int],
    *,
    sleep: Callable[[float], None] = time.sleep,
    timeout_s: float = 60.0,
    settle_s: float = 5.0,
) -> int:
    """Load/touch inclusive (x0, z0, x1, z1) for saving; return box count or raise TimeoutError."""
    x0, z0, x1, z1 = area
    boxes = [
        (cx, cz, min(cx + BOX - 1, x1 >> 4), min(cz + BOX - 1, z1 >> 4))
        for cx in range(x0 >> 4, (x1 >> 4) + 1, BOX)
        for cz in range(z0 >> 4, (z1 >> 4) + 1, BOX)
    ]
    for start in range(0, len(boxes), BATCH):
        batch = boxes[start : start + BATCH]
        names = [f"{NAME}_{i}" for i in range(len(batch))]
        for name, box in zip(names, batch, strict=True):
            send(f"tickingarea remove {name}")  # a world copied mid-load may still hold it
            send(f"tickingarea add {_corners(box, -64)} {name} true")
        try:
            for box in batch:
                _touch(send, read_since, box, sleep, timeout_s)
            sleep(settle_s)
        finally:
            for name in names:
                send(f"tickingarea remove {name}")
    return len(boxes)


def clear_areas(send: Callable[[str], None]) -> None:
    """Remove every ticking area `load_area` names, e.g. ones a copied world brought along."""
    for i in range(BATCH):
        send(f"tickingarea remove {NAME}_{i}")


def _corners(box: tuple[int, int, int, int], low: int) -> str:
    a, b, c, d = box
    top = 319 if low < 319 else low
    return f"{a * 16} {low} {b * 16} {c * 16 + 15} {top} {d * 16 + 15}"


def _touch(send, read_since, box, sleep, timeout_s: float) -> None:
    """Fill the box's air at y 319 with barrier once it is loaded, then clear the barrier."""
    # BDS saves generated chunks after an edit; touching air at world top marks them dirty.
    deadline = time.monotonic() + timeout_s
    while True:
        since = datetime.now(UTC).isoformat()
        send(f"fill {_corners(box, 319)} barrier replace air")
        sleep(0.5)
        lines = read_since(since)
        if any("filled" in line and "outside" not in line for line in lines):
            send(f"fill {_corners(box, 319)} air replace barrier")
            return
        if time.monotonic() >= deadline:
            raise TimeoutError("the area's chunks did not load")
