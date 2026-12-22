"""Site: reads natural terrain from heights and chooses smooth, dry ground for a build."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import numpy as np

# Block names the ground search passes through: trees, plants, snow layers and fluids. A Go
# (RE2) regexp for `heights --through`; anything it misses only makes a column look higher.
NOT_GROUND = (
    r"_(leaves|log|wood|stem|hyphae|sapling|propagule|roots|petals|carpet|tulip|flower)$"
    r"|vine|lichen|mushroom|azalea|dripleaf|bush|fern$|_grass$|seagrass|kelp|coral|bamboo"
    r"|cactus|sugar_cane|pumpkin|melon|bee_nest|cocoa|sea_pickle|lily|dandelion|poppy"
    r"|orchid|allium|bluet|daisy|cornflower|rose|lilac|peony|sunflower|torchflower|pitcher"
    r"|hanging_moss|leaf_litter|wildflowers|snow_layer|water|lava"
)
_WET = re.compile(r"water|lava|seagrass|kelp|lily_pad|coral|sea_pickle")

ROUGHNESS = 1.0  # score per block of ground standard deviation under the footprint
WATER = 25.0  # score for a site that is all water (scaled by its wet fraction)
DISTANCE = 0.02  # score per block between the footprint centre and `near`


@dataclass(frozen=True)
class Terrain:
    """Terrain arrays indexed [x - x0, z - z0]; unknown columns have known=False.

    Top includes trees; ground skips NOT_GROUND blocks when read with that filter. Wet marks
    water/plant-topped columns; ground_names holds the ground block names.
    """

    x0: int
    z0: int
    top: np.ndarray
    ground: np.ndarray
    ground_names: np.ndarray
    wet: np.ndarray
    known: np.ndarray

    @classmethod
    def read(cls, report: dict[str, Any], area: tuple[int, int, int, int]) -> Terrain:
        """Arrays from a `heights` report of `area`. Example: `Terrain.read(report, area)`."""
        x0, z0, x1, z1 = area
        shape = (x1 - x0 + 1, z1 - z0 + 1)
        top, ground = np.full(shape, -64, np.int32), np.full(shape, -64, np.int32)
        names, wet = np.full(shape, "", object), np.zeros(shape, bool)
        known = np.zeros(shape, bool)
        for x, z, top_y, top_name, ground_y, ground_name in report["columns"]:
            i, j = x - x0, z - z0
            top[i, j], ground[i, j], names[i, j] = top_y, ground_y, ground_name
            wet[i, j], known[i, j] = bool(_WET.search(top_name)), True
        return cls(x0, z0, top, ground, names, wet, known)


def choose_site(
    terrain: Terrain, width: int, depth: int, *, margin: int, near: tuple[int, int]
) -> tuple[int, int]:
    """Return the best (x, z) near point for footprint plus margin; ValueError if none fits."""
    span_x, span_z = width + 2 * margin, depth + 2 * margin
    if span_x > terrain.known.shape[0] or span_z > terrain.known.shape[1]:
        raise ValueError(f"no site: a {span_x} x {span_z} area does not fit the terrain read")
    ground = terrain.ground.astype(np.float64)
    fits = _window(terrain.known, span_x, span_z) == span_x * span_z
    wet = _window(terrain.wet, span_x, span_z) / (span_x * span_z)
    inner = (slice(margin, None), slice(margin, None))
    count = width * depth
    total = _window(ground, width, depth)[inner][: fits.shape[0], : fits.shape[1]]
    squares = _window(ground**2, width, depth)[inner][: fits.shape[0], : fits.shape[1]]
    roughness = np.sqrt(np.maximum(squares / count - (total / count) ** 2, 0))
    xs = terrain.x0 + margin + np.arange(fits.shape[0])[:, None] + width / 2 - near[0]
    zs = terrain.z0 + margin + np.arange(fits.shape[1])[None, :] + depth / 2 - near[1]
    score = ROUGHNESS * roughness + WATER * wet + DISTANCE * np.hypot(xs, zs)
    score[~fits] = np.inf
    i, j = np.unravel_index(np.argmin(score), score.shape)
    if not np.isfinite(score[i, j]):
        raise ValueError("no site: the footprint does not fit in generated chunks")
    return int(terrain.x0 + margin + i), int(terrain.z0 + margin + j)


def pad_level(terrain: Terrain, x: int, z: int, width: int, depth: int) -> int:
    """Return one above median dry ground, raised above any water under the footprint."""
    i, j = x - terrain.x0, z - terrain.z0
    ground = terrain.ground[i : i + width, j : j + depth]
    dry = ~terrain.wet[i : i + width, j : j + depth]
    level = int(np.median(ground[dry] if dry.any() else ground)) + 1
    if not dry.all():
        top = terrain.top[i : i + width, j : j + depth]
        level = max(level, int(top[~dry].max()) + 1)
    return level


def _window(values: np.ndarray, width: int, depth: int) -> np.ndarray:
    """Sums of every width x depth window, indexed by its corner (summed-area table)."""
    table = np.zeros((values.shape[0] + 1, values.shape[1] + 1))
    table[1:, 1:] = np.cumsum(np.cumsum(values, axis=0), axis=1)
    return (
        table[width:, depth:]
        - table[:-width, depth:]
        - table[width:, :-depth]
        + table[:-width, :-depth]
    )
