```python
"""Castle fixture: a courtyard, four towers, a central keep and a red flag."""


def build(c, brief):
    """Draw the medium castle; e.g. ``build(canvas, brief)``."""
    c.box(4, 0, 4, 35, 0, 35, "stone_bricks")
    c.box(4, 1, 4, 35, 8, 35, "stone_bricks", hollow=True)
    c.box(5, 2, 5, 34, 8, 34, "air")
    c.box(18, 1, 4, 21, 5, 4, "air")
    for x, z in ((7, 7), (7, 32), (32, 7), (32, 32)):
        c.cylinder(x, 1, z, 3, 15, "stone_bricks", hollow=True)
        c.cone(x, 16, z, 3, 5, "red_wool")
    c.box(14, 1, 14, 25, 13, 25, "stone_bricks", hollow=True)
    c.box(13, 14, 13, 26, 14, 26, "red_wool")
    c.box(20, 15, 20, 20, 22, 20, "oak_fence")
    c.box(21, 20, 20, 24, 22, 20, "red_wool")
```
