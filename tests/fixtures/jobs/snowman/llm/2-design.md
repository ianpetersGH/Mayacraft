```python
"""Snowman fixture: three snowballs, a carrot nose and a top hat."""


def build(c, brief):
    """Draw the small snowman; e.g. ``build(canvas, brief)``."""
    c.box(0, 0, 0, 19, 0, 19, "snow_block")
    c.sphere(10, 5, 10, 4, "snow_block")
    c.sphere(10, 11, 10, 3, "snow_block")
    c.sphere(10, 16, 10, 2, "snow_block")
    c.set(9, 16, 8, "black_concrete")
    c.set(11, 16, 8, "black_concrete")
    c.box(10, 15, 6, 10, 15, 8, "orange_concrete")
    c.set(10, 10, 7, "black_concrete")
    c.box(7, 19, 7, 13, 19, 13, "black_concrete")
    c.box(8, 20, 8, 12, 21, 12, "black_concrete")
```
