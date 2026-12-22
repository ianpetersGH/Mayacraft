"""Preview renderer: isometric PNG of a canvas's visible surface voxels."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from mayacraft.palette import Palette, load_palette
from mayacraft.sdk.canvas import Y_OFFSET, Canvas

WIDTH = 1024
BACKGROUND = (242, 246, 250)
PADDING = 32
_X = np.sqrt(3) / 2
# Faces towards a camera above +x, +z: right, left, top. Shade preserves block colour.
_FACES = (
    (0, 0.72, ((_X, 0.5), (0, 1), (0, 0), (_X, -0.5))),
    (2, 0.86, ((-_X, 0.5), (0, 1), (0, 0), (-_X, -0.5))),
    (1, 1.00, ((0, -1), (_X, -0.5), (0, 0), (-_X, -0.5))),
)


def render_preview(canvas: Canvas, path: Path | str, palette: Palette | None = None) -> Path:
    """Write a 1024 x 1024 isometric PNG fitted to occupied bounds; return its path.

    Draw placed non-air cells as full cubes using palette colours (grey if missing).
    """
    output = Path(path)
    palette = palette if palette is not None else load_palette()
    solid, colours = _palette_tables(canvas, palette)
    occupied = solid[canvas.voxels]
    image = Image.new("RGB", (WIDTH, WIDTH), BACKGROUND)
    positions, faces = _surface(occupied)
    if positions.size:
        _paint(image, canvas, positions, faces, colours)
    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output, format="PNG")
    return output


def _palette_tables(canvas: Canvas, palette: Palette) -> tuple[np.ndarray, np.ndarray]:
    """Resolve used voxel values once, keeping untouched and all air-tagged blocks invisible."""
    solid = np.zeros(len(canvas.blocks), dtype=bool)
    colours = np.zeros((len(canvas.blocks), 3), dtype=np.uint8)
    used = np.flatnonzero(np.bincount(canvas.voxels.ravel(), minlength=len(canvas.blocks)))
    for value in used[used != 0]:
        block = canvas.blocks[value]
        if block == "air":
            continue
        entry = palette.get(block)
        solid[value] = entry.id != "air" and "air" not in entry.tags
        colours[value] = entry.color if entry.color is not None else (160, 160, 160)
    return solid, colours


def _surface(occupied: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    bits = np.zeros(occupied.shape, dtype=np.uint8)
    for bit, (axis, _, _) in enumerate(_FACES):
        face = occupied.copy()
        current = [slice(None)] * 3
        neighbour = [slice(None)] * 3
        current[axis], neighbour[axis] = slice(None, -1), slice(1, None)
        face[tuple(current)] &= ~occupied[tuple(neighbour)]
        bits |= face.astype(np.uint8) << bit
    positions = np.column_stack(np.nonzero(bits))
    return positions, bits[tuple(positions.T)]


def _paint(
    image: Image.Image,
    canvas: Canvas,
    positions: np.ndarray,
    faces: np.ndarray,
    colours: np.ndarray,
) -> None:
    positions, faces = _nearest(positions, faces)
    x, row, z = positions.T
    y = row - Y_OFFSET
    u, v = _X * (x - z), (x + z) / 2 - y
    left, right = float(u.min() - _X), float(u.max() + _X)
    top, bottom = float(v.min() - 1), float(v.max() + 1)
    scale = (WIDTH - 2 * PADDING) / max(right - left, bottom - top)
    sx = (u - (left + right) / 2) * scale + WIDTH / 2
    sy = (v - (top + bottom) / 2) * scale + WIDTH / 2
    # Looking along -(1, 1, 1): any overlapping nearer cell has a larger x+y+z.
    order = np.argsort(x + y + z, kind="stable")
    values = canvas.voxels[tuple(positions.T)]
    shades = [(colours * shade).astype(np.uint8) for _, shade, _ in _FACES]
    offsets = [tuple((dx * scale, dy * scale) for dx, dy in shape) for _, _, shape in _FACES]
    draw = ImageDraw.Draw(image)
    for index in order:
        cx, cy, mask, value = sx[index], sy[index], faces[index], values[index]
        for bit, shape in enumerate(offsets):
            if mask & (1 << bit):
                # Round shared vertices consistently: float truncation leaves one-pixel seams.
                points = [(round(cx + dx), round(cy + dy)) for dx, dy in shape]
                draw.polygon(points, fill=tuple(shades[bit][value]))


def _nearest(positions: np.ndarray, faces: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Drop cubes with identical camera projections to bound rendering work by visible area."""
    x, row, z = positions.T
    rx, ry = x - z, x + z - 2 * row
    order = np.lexsort((x + row + z, ry, rx))
    rx, ry = rx[order], ry[order]
    last = np.ones(order.size, dtype=bool)
    last[:-1] = (rx[:-1] != rx[1:]) | (ry[:-1] != ry[1:])
    keep = order[last]
    return positions[keep], faces[keep]
