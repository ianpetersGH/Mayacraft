# Tiny bundle

A hand-made export bundle per `exporter/FORMAT.md` (format 1), for exporter and bundle tests.

- Canvas 4 × 4 × 4 (`width`, `height`, `depth`), `y_offset` 16, so `voxels.bin` holds a
  (4, 20, 4) uint16 array: 320 cells, 640 bytes.
- `origin` [-2, -40, -2] (local y = 0 is world y = -40); basemap `grass`, biome plains (id 1).
  The cells fit in the four chunks around (0, 0).
- Palette: 0 untouched (null), 1 stone, 2 oak_log `pillar_axis=x`, 3 oak_stairs facing north,
  bottom half (`minecraft:corner=none`, `upside_down_bit=false`, `weirdo_direction=3`),
  4 explicit air.

Non-zero cells (local x, y, z → value), 16 in all; every other cell is 0 (untouched):

| Local cells | Value | World cells |
|---|---|---|
| (0, -2, 0) | 1 stone, below ground | (-2, -42, -2) |
| (1, -1, 1), (2, -1, 2) | 4 air, carves the grass | (-1, -41, -1), (0, -41, 0) |
| (0..3, 0, 0) | 1 stone | (-2..1, -40, -2) |
| (0..3, 1, 0) | 2 oak_log along x | (-2..1, -39, -2) |
| (0..3, 0, 1) | 3 oak_stairs | (-2..1, -40, -1) |
| (3, 3, 3) | 1 stone, the top row | (1, -37, 1) |

Byte offset of local (x, y, z): `2 * ((x * 20 + (y + 16)) * 4 + z)`; e.g. (3, 3, 3) → 638.
