Hand-written offline replay using only SDK primitives.

```python
from mayacraft.sdk.canvas import Canvas
import random


def build(c: Canvas, brief: dict) -> None:
    """Build a creeper; example: build(canvas, {"seed": 7})."""
    c.box(8, 4, 9, 15, 15, 14, "green_concrete")
    c.box(8, 16, 8, 15, 23, 15, "green_concrete")
    for x in (7, 13):
        for z in (7, 13):
            c.box(x, 0, z, x + 3, 3, z + 3, "green_concrete")
    rng = random.Random(brief["seed"])
    for x in range(7, 17):
        for y in range(24):
            for z in range(7, 17):
                if c.get(x, y, z) == "green_concrete" and rng.random() < 0.22:
                    c.set(x, y, z, "oak_leaves")
    c.pixels(
        ["........", ".KK..KK.", ".KK..KK.", "...KK...", "..KKKK..", "..KKKK..", "..K..K..", "........"],
        8, 16, 15, "xy", {"K": "black_concrete"}
    )
```
