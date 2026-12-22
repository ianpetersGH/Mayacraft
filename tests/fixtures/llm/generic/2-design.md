Generic plumbing replay, not a subject-quality fixture.

```python
from mayacraft.sdk.canvas import Canvas


def build(c: Canvas, brief: dict) -> None:
    """Build the replay pavilion; example: build(canvas, brief)."""
    c.box(6, 0, 6, 17, 0, 17, "cobblestone")
    for x in (7, 16):
        for z in (7, 16):
            c.box(x, 1, z, x, 5, z, "oak_planks")
    c.box(6, 6, 6, 17, 6, 17, "pink_concrete")
    c.cylinder(12, 7, 12, 2, 3, "cobblestone")
    c.cone(12, 10, 12, 3, 4, "pink_concrete")
```
