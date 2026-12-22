"""Canvas: the numpy voxel grid that a build script fills with palette blocks.

Frame: x east, y up, z south; x in [0, width), z in [0, depth), y in [-16, height).
y = 0 is the first block above ground; negative y digs into the basemap. Outside writes
are skipped and counted in clipped. voxels[x, y + 16, z] holds an index into blocks;
0 means untouched, while explicit air carves. Palette membership is checked after building.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from mayacraft.models import Vec3
from mayacraft.sdk import animals as _animals
from mayacraft.sdk import grid as _grid
from mayacraft.sdk import pixels as _pixels
from mayacraft.sdk import shapes as _shapes
from mayacraft.sdk import terrain as _terrain
from mayacraft.sdk.shapes import Axis, Mask

Y_MIN = _terrain.MIN_Y  # lowest canvas y
Y_OFFSET = -Y_MIN  # voxels[x, y + Y_OFFSET, z]
UNTOUCHED = 0  # voxel value of a cell nothing has written
Region = tuple[int, int, int, int, int, int]  # x0, y0, z0, x1, y1, z1; inclusive, any order


class Canvas:
    """A width × depth × height block grid, plus 16 rows below ground (y from -16).

    Attributes: `width`, `depth`, `height` (ints); `voxels` (uint16, shape
    (width, height + 16, depth)); `blocks` (list of palette ids, `blocks[0] == ""`);
    `clipped` (number of cell writes skipped because they fell outside the canvas);
    `animals` (list of `[kind, x, y, z, name]` the server summons when the world opens).

    Example: `c = Canvas(32, 32, 24); c.box(0, 0, 0, 31, 0, 31, "stone")`
    """

    width: int
    depth: int
    height: int
    voxels: np.ndarray
    blocks: list[str]
    clipped: int
    animals: list[list]

    def __init__(self, width: int, depth: int, height: int) -> None:
        """An empty (all untouched) canvas. Raises ValueError unless all sizes are ≥ 1.

        Example: `Canvas(width=40, depth=30, height=25)`
        """
        if min(width, depth, height) < 1:
            raise ValueError(f"canvas sizes must be >= 1, got {width}x{depth}x{height}")
        self.width, self.depth, self.height = width, depth, height
        self.voxels = np.zeros((width, height + Y_OFFSET, depth), dtype=np.uint16)
        self.blocks = [""]
        self.clipped = 0
        self.animals = []
        self._ids: dict[str, int] = {}

    def set(self, x: int, y: int, z: int, block: str) -> None:
        """Put one block at (x, y, z); "air" carves. Outside the canvas: skipped, clipped += 1.

        Example: `c.set(5, 0, 5, "oak_log[axis=y]")`
        """
        self._apply(((x, y, z), np.ones((1, 1, 1), dtype=bool)), block)

    def get(self, x: int, y: int, z: int) -> str:
        """The palette id at (x, y, z); "air" for untouched cells and outside the canvas.

        Example: `c.get(5, 0, 5)` -> "oak_log[axis=y]"
        """
        if not self._inside(x, y, z):
            return "air"
        return self.blocks[self.voxels[x, y + Y_OFFSET, z]] or "air"

    def box(
        self,
        x0: int,
        y0: int,
        z0: int,
        x1: int,
        y1: int,
        z1: int,
        block: str,
        hollow: bool = False,
        thickness: int = 1,
    ) -> None:
        """Fill the box between two corners (inclusive, any order). `hollow` keeps only walls,
        floor and roof, `thickness` cells thick.

        Example: `c.box(0, 0, 0, 9, 5, 9, "stone_bricks", hollow=True)`  # a closed room
        """
        if thickness < 1:
            raise ValueError(f"thickness must be >= 1, got {thickness}")
        lo, hi = self._span((x0, y0, z0, x1, y1, z1))
        value = self._id(block)
        self.clipped += _grid.write_box(self.voxels, lo, hi, value, thickness if hollow else None)

    def line(self, p0: Vec3, p1: Vec3, block: str, thickness: int = 1) -> None:
        """Straight line from p0 to p1, both ends included (see `shapes.line`).

        Example: `c.line((0, 0, 0), (0, 10, 10), "oak_fence")`
        """
        self._apply(_shapes.line(p0, p1, thickness), block)

    def sphere(self, cx: int, cy: int, cz: int, r: int, block: str, hollow: bool = False) -> None:
        """Ball of radius r (2r + 1 wide) centred on (cx, cy, cz).

        Example: `c.sphere(10, 10, 10, 5, "glass", hollow=True)`
        """
        self._apply(_shapes.sphere(cx, cy, cz, r, hollow), block)

    def ellipsoid(
        self,
        cx: int,
        cy: int,
        cz: int,
        rx: int,
        ry: int,
        rz: int,
        block: str,
        hollow: bool = False,
    ) -> None:
        """Ellipsoid with radii rx, ry, rz centred on (cx, cy, cz).

        Example: `c.ellipsoid(16, 8, 16, 10, 4, 6, "white_wool")`  # a cloud
        """
        self._apply(_shapes.ellipsoid(cx, cy, cz, rx, ry, rz, hollow), block)

    def cylinder(
        self,
        cx: int,
        y0: int,
        cz: int,
        r: int,
        h: int,
        block: str,
        hollow: bool = False,
        axis: Axis = "y",
    ) -> None:
        """Cylinder of radius r, h long along +axis from the start face centred on (cx, y0, cz).
        `hollow` makes an open tube.

        Example: `c.cylinder(8, 0, 8, 3, 12, "cobblestone", hollow=True)`  # a tower
        """
        self._apply(_shapes.cylinder(cx, y0, cz, r, h, hollow, axis), block)

    def cone(
        self, cx: int, y0: int, cz: int, r: int, h: int, block: str, hollow: bool = False
    ) -> None:
        """Upright cone: base radius r at y0 centred on (cx, cz), point at y0 + h - 1.

        Example: `c.cone(8, 12, 8, 4, 6, "red_terracotta")`  # a turret roof
        """
        self._apply(_shapes.cone(cx, y0, cz, r, h, hollow), block)

    def pyramid(
        self, x0: int, y0: int, z0: int, base: int, h: int, block: str, hollow: bool = False
    ) -> None:
        """Stepped pyramid on the base square with corner (x0, y0, z0) and side `base`.

        Example: `c.pyramid(0, 0, 0, 21, 11, "sandstone")`
        """
        self._apply(_shapes.pyramid(x0, y0, z0, base, h, hollow), block)

    def dome(self, cx: int, y0: int, cz: int, r: int, block: str, hollow: bool = True) -> None:
        """Half sphere of radius r sitting on y0, centred on (cx, cz); hollow by default.

        Example: `c.dome(16, 10, 16, 8, "glass")`
        """
        self._apply(_shapes.dome(cx, y0, cz, r, hollow), block)

    def disc(self, cx: int, y: int, cz: int, r: int, block: str, axis: Axis = "y") -> None:
        """Flat filled circle of radius r, one block thick, perpendicular to `axis`.

        Example: `c.disc(16, 0, 16, 10, "stone_bricks")`  # a round plaza
        """
        self._apply(_shapes.disc(cx, y, cz, r, axis), block)

    def ellipse(
        self, cx: int, y: int, cz: int, ra: int, rb: int, block: str, axis: Axis = "y"
    ) -> None:
        """Flat filled ellipse; ra, rb are radii along the other two axes in x, y, z order.

        Example: `c.ellipse(16, -1, 16, 9, 5, "water")`  # an oval pond
        """
        self._apply(_shapes.ellipse(cx, y, cz, ra, rb, axis), block)

    def prism(self, polygon_xz: Sequence[tuple[int, int]], y0: int, h: int, block: str) -> None:
        """The (x, z) polygon extruded from y0 up h blocks: roads, plazas, odd footprints.

        Example: `c.prism([(0, 0), (20, 0), (20, 4), (0, 4)], 0, 1, "gravel")`  # a road
        """
        self._apply(_shapes.prism(polygon_xz, y0, h), block)

    def heightmap(
        self,
        fn_or_array: _terrain.HeightSource,
        top: str = "grass_block",
        fill: str = "dirt",
        base: str = "stone",
    ) -> None:
        """Shape the ground: each column's top block at its height (see `terrain`), `fill` for 3
        blocks below, `base` down to y=-16, and air carved above negative heights.

        Example: `c.heightmap(lambda x, z: 6 - abs(x - 16) // 3)`  # a hill
        """
        h = _terrain.heights(fn_or_array, self.width, self.depth, self.height)
        self._fill_heights(h, top, fill, base)

    def height_at(self, x: int, z: int) -> int:
        """Where to stand in column (x, z): one above its top solid block.

        Scanning down from the top, a cell is solid if it holds a non-air block (water counts)
        or is untouched below y=0 (basemap ground); returns -16 if nothing is solid.

        Example: `c.height_at(16, 16)` -> 0 on untouched flat ground
        """
        if not (0 <= x < self.width and 0 <= z < self.depth):
            return 0  # outside the canvas: untouched basemap ground
        column = self.voxels[x, :, z]
        solid = _grid.placed(self.blocks)[column] | (
            (column == UNTOUCHED) & (np.arange(column.size) < Y_OFFSET)
        )
        found = np.flatnonzero(solid)
        return int(found[-1]) + 1 - Y_OFFSET if found.size else Y_MIN

    def stamp(
        self,
        other: Canvas,
        x: int,
        y: int,
        z: int,
        rotate: int = 0,
        mirror: bool = False,
        skip_air: bool = True,
    ) -> None:
        """Copy `other` so its (0, 0, 0) lands at (x, y, z). `mirror` flips other's x first,
        then `rotate` (0, 90, 180, 270) turns it clockwise seen from above, about its origin
        corner, keeping the footprint's minimum corner at (x, z). Untouched cells are never
        copied; air is skipped when `skip_air`. Block states are copied unchanged.

        Example: `c.stamp(tower, 20, 0, 4, rotate=90)`
        """
        src = _grid.turn(other.voxels, rotate, mirror)
        mask = src != UNTOUCHED
        if skip_air:
            mask &= ~np.isin(src, [i for i, b in enumerate(other.blocks) if b == "air"])
        lookup = np.zeros(len(other.blocks), dtype=np.uint16)
        for value in np.unique(src[mask]):
            lookup[value] = self._id(other.blocks[value])
        self.clipped += _grid.write_mask(self.voxels, (x, y, z), mask, lookup[src])

    def replace(self, old: str, new: str, region: Region | None = None) -> None:
        """Turn every `old` block into `new`, in `region` (inclusive corners) or everywhere.

        `old` without properties matches all its variants ("oak_stairs" matches every
        oak_stairs[...]); with properties it matches exactly. Untouched cells never match.

        Example: `c.replace("oak_planks", "spruce_planks", (0, 0, 0, 9, 9, 9))`
        """
        new_value = self._id(new)
        table = _grid.matches(self.blocks, old)
        lo, hi = (
            self._span(region)
            if region is not None
            else ((0, 0, 0), tuple(n - 1 for n in self.voxels.shape))
        )
        parts = _grid.clip(
            self.voxels.shape, lo, tuple(b - a + 1 for a, b in zip(lo, hi, strict=True))
        )
        if parts is not None:
            view = self.voxels[parts[0]]
            view[table[view]] = new_value

    def clear(self, region: Region) -> None:
        """Carve: set every cell of `region` (inclusive corners) to explicit air.

        Example: `c.clear((4, -3, 4, 12, -1, 12))`  # a cellar under the house
        """
        lo, hi = self._span(region)
        self.clipped += _grid.write_box(self.voxels, lo, hi, self._id("air"), None)

    def pixels(
        self,
        grid: list[str],
        x: int,
        y: int,
        z: int,
        plane: _pixels.Plane = "xy",
        legend: dict[str, str] | None = None,
    ) -> None:
        """2-D art from text rows; row 0 is the top. Each character is a `legend` key (required);
        " " and "." draw nothing. (x, y, z) is the bottom-left cell; see `pixels` for planes.

        Example: `c.pixels(["R.R", "RRR"], 2, 5, 0, "xy", {"R": "red_wool"})`
        """
        for block, mask in _pixels.pixel_masks(grid, x, y, z, plane, legend or {}):
            self._apply(mask, block)

    def animal(self, kind: str, x: int, y: int, z: int, name: str = "") -> None:
        """A real, living animal (at most 30), summoned standing at (x, y, z) when the world
        opens: give it solid ground and room. Kinds: see the prompt. Outside: clipped += 1.

        Example: `c.animal("cat", 5, 1, 5, name="Mittens")`
        """
        inside = self._inside(x, y, z)
        _animals.add(self.animals if inside else [], kind, x, y, z, name)
        self.clipped += not inside

    def count(self) -> int:
        """The number of placed blocks: cells that are neither untouched nor air.

        Example: `Canvas(4, 4, 4).count()` -> 0
        """
        counts = np.bincount(self.voxels.ravel(), minlength=len(self.blocks))
        return int(counts[_grid.placed(self.blocks)].sum())

    def save(self, path: Path | str) -> None:
        """Write canvas.npz: `voxels` (uint16), `blocks` (str), `clipped` (int), `animals` (JSON).

        Example: `c.save(job_dir / "canvas.npz")`
        """
        blocks = np.array(self.blocks, dtype=str)
        arrays = {"blocks": blocks, "animals": np.array(json.dumps(self.animals))}
        with Path(path).open("wb") as fh:  # a file object stops numpy appending ".npz"
            np.savez(fh, voxels=self.voxels, clipped=np.int64(self.clipped), **arrays)

    @classmethod
    def load(cls, path: Path | str) -> Canvas:
        """Read a canvas saved by `save`; sizes come from the voxels shape.

        Example: `Canvas.load(job_dir / "canvas.npz").count()`
        """
        with np.load(Path(path), allow_pickle=False) as data:
            voxels, blocks, clipped = data["voxels"], data["blocks"], data["clipped"]
            animals = json.loads(str(data["animals"]))
        width, rows, depth = voxels.shape
        canvas = cls(width, depth, rows - Y_OFFSET)
        canvas.voxels = voxels.astype(np.uint16)
        canvas.blocks = [str(b) for b in blocks]
        canvas.clipped = int(clipped)
        canvas.animals = animals
        canvas._ids = {b: i for i, b in enumerate(canvas.blocks) if i}
        return canvas

    def _apply(self, mask: Mask, block: str) -> None:
        """Write `block` into every set cell of `mask`, clipping (and counting) outside cells."""
        (ox, oy, oz), cells = mask
        value = self._id(block)
        self.clipped += _grid.write_mask(self.voxels, (ox, oy + Y_OFFSET, oz), cells, value)

    def _fill_heights(self, heights: np.ndarray, top: str, fill: str, base: str) -> None:
        top_id, fill_id, base_id, air_id = (self._id(b) for b in (top, fill, base, "air"))
        h = np.asarray(heights, dtype=int)[:, None, :]
        y = np.arange(Y_MIN, self.height)[None, :, None]
        layers = (
            (y == h, top_id),
            ((y < h) & (y >= h - _terrain.FILL_DEPTH), fill_id),
            (y < h - _terrain.FILL_DEPTH, base_id),
            ((y > h) & (y < 0), air_id),
        )
        for where, value in layers:
            self.voxels[np.broadcast_to(where, self.voxels.shape)] = value

    def _id(self, block: str) -> int:
        return _grid.intern(self.blocks, self._ids, block)

    def _inside(self, x: int, y: int, z: int) -> bool:
        return 0 <= x < self.width and Y_MIN <= y < self.height and 0 <= z < self.depth

    def _span(self, region: Region) -> tuple[Vec3, Vec3]:
        """A region's sorted inclusive corners as voxel indices (lo, hi)."""
        x0, y0, z0, x1, y1, z1 = region
        lo = (min(x0, x1), min(y0, y1) + Y_OFFSET, min(z0, z1))
        hi = (max(x0, x1), max(y0, y1) + Y_OFFSET, max(z0, z1))
        return lo, hi
