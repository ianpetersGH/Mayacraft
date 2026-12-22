# Exporter formats (format 1)

The contract between Python (`mayacraft/world/`) and `mayacraft-export`. Python owns all
palette and basemap knowledge; the exporter places exactly what these files say. Every JSON file
carries `"format": 1`; any other value is invalid input (exit 3).

## Coordinates

- World axes: x east, y up, z south. The overworld spans y ∈ [-64, 320); the floor is y = -64.
- A canvas is `width` (x) × `height` (y) × `depth` (z) and covers local y ∈ [-16, height): the 16
  rows below local y = 0 dig into the ground. `y_offset` is always 16.
- `origin` is the **world position of canvas cell (x=0, y=0, z=0)**, i.e. of local y = 0, not of
  the bottom row. Python computes it (`world/placement.py`, spec §9.2; new world: about
  `[-width/2, -40, -depth/2]`); the exporter only adds it.
- Local `(x, y, z)` → world `(origin.x + x, origin.y + y, origin.z + z)`.

## Block states

`states` is a JSON object of Bedrock state name → value: the block's **complete** state set
(Dragonfly matches name + all states exactly, so a missing or extra key is an unknown state; e.g.
stairs need `"minecraft:corner": "none"`). Types: JSON integer → `int32`, `true`/`false` → byte
1/0, string → string; other numbers are invalid (exit 3). `{}` means a block with no states.
Look blocks up with the exact `world.BlockByName`, not `StateToRuntimeID`, which silently falls
back to the default state.

## Ground (shared by the level spec and the manifest)

```json
"ground": {
  "layers": [
    {"name": "minecraft:bedrock",     "states": {"infiniburn_bit": false}, "count": 1},
    {"name": "minecraft:stone",       "states": {}, "count": 20},
    {"name": "minecraft:dirt",        "states": {}, "count": 2},
    {"name": "minecraft:grass_block", "states": {}, "count": 1}
  ],
  "biome": {"id": 1, "name": "plains"}
}
```

- `layers` are bottom → top, stacked from the floor (y = -64) upward; `count` ≥ 1. The first air
  is at y = -64 + Σcount. Flat basemaps have 24 solid layers ending at y = −41; the water
  basemap adds water above them. Above the last layer is air.
- `biome.id` is the numeric Bedrock biome id and is authoritative; `name` is for humans only.

## Bundle (`export/manifest.json` + `export/voxels.bin`)

```json
{
  "format": 1,
  "width": 4, "height": 4, "depth": 4, "y_offset": 16,
  "origin": [-2, -40, -2],
  "basemap": "grass",
  "ground": { "layers": [...], "biome": {...} },
  "palette": [
    null,
    {"id": "stone", "name": "minecraft:stone", "states": {}},
    {"id": "air",   "name": "minecraft:air",   "states": {}}
  ]
}
```

- `palette[i]` is the block for voxel value `i`. **Index 0 is untouched**: its entry is `null`
  and such cells are never written (the world keeps what it has). Every other entry is an object.
  `id` is the palette id the script used (for messages only); `name` + `states` are what is
  written. The uint16 voxels can address at most 65 535 non-null palette entries.
- **There is no implicit air.** Carving is an explicit entry such as `minecraft:air` above.
- An entry may carry `"nbt"`: block-entity tags laid over the block's defaults, e.g. a pink bed is
  `{"id": "bed[color=pink,facing=north,part=head]", "name": "minecraft:bed", "states": {...},
  "nbt": {"color": 6}}`. See "Block entities".

### Block entities

Blocks named in `blockEntityDefaults` (`blockentity.go`) are written with a block entity at every cell:
`minecraft:bed` (`{"id": "Bed", "color": 14, "isMovable": 1}`, all bytes) and `minecraft:chest`
(`{"id": "Chest", "Findable": 0, "isMovable": 1}`). An entry's `nbt` replaces default tags; each
value takes the default's type (byte, int32 or string). An `nbt` key the block lacks, a value that
does not fit, or `nbt` on any other block is invalid input (exit 3). Writing any block over a
cell drops the block entity the world had there.
- `basemap` is informational; `ground` is what the exporter uses for columns it creates.

`voxels.bin` is raw **little-endian uint16**, no header, exactly
`width × (height + y_offset) × depth × 2` bytes. It is a C-order array of shape
`(width, height + y_offset, depth)` indexed `[i][j][k]` (x slowest, z fastest):

```
flat = (i * (height + y_offset) + j) * depth + k
local (x, y, z) = (i, j - y_offset, k)        # j = 0 is local y = -16
world (x, y, z) = (origin.x + i, origin.y + j - y_offset, origin.z + k)
```

This is exactly the Canvas storage: `canvas.voxels.astype("<u2").tobytes(order="C")`.
Invalid input (exit 3): wrong byte count, a value ≥ `len(palette)`, a null entry above index 0,
or a non-zero cell whose world y is outside [-64, 320).

### `write <world-dir> <bundle-dir>`

1. Load and validate the bundle; resolve every palette entry and ground layer. Any miss → exit 4,
   nothing written.
2. For each 16 × 16 column (chunk) holding at least one non-zero cell: load it from `<world-dir>/db`
   (created if absent) or, if the world has none, create it filled with `ground` (all sub-chunks
   get `biome.id`). With no ground layers, missing columns start as air.
3. For each non-zero cell set layer 0 to its block and layer 1 to air (no waterlogging in v1),
   and replace the cell's block entity with the new block's, if it has one.
4. Store the column. Columns are processed one at a time (batched writes).

### `verify <world-dir> <bundle-dir>`

Reads layer 0 at every non-zero cell and compares name + states (as Bedrock types) with the
palette entry. Exit 0 if all match, else exit 5. Untouched cells are not checked.

## Existing world cheats (`set-cheats <world-dir> true|false`)

BDS must be stopped (or the directory must be a private snapshot). Atomically replaces
`level.dat`, setting only byte tags `commandsEnabled` and `cheatsEnabled`. Preserves all
other decoded NBT, including unknown BDS fields, seed/spawn/game rules, achievement history,
file permissions and the original storage version. Does not open LevelDB or touch world
blocks. Refuses missing, malformed or symlinked `level.dat`. Usage errors are exit 2;
read/decode/write failures are exit 1. Metadata and lifecycle locking belong to Python.

## Level spec (`new-world --spec level.json <dir>`)

```json
{
  "format": 1,
  "level_name": "Pink castle",
  "spawn": [0, -40, 0],
  "game_type": 1, "difficulty": 0, "cheats": true,
  "bonus_chest": false, "starting_map": false,
  "game_rules": {"dofiretick": false, "spawnradius": 0},
  "generator": 2,
  "seed": null,
  "ground": { "layers": [...], "biome": {...} }
}
```

- Python writes every key shown. The exporter requires `format: 1`, a nonempty `level_name`
  and `generator` 1 or 2; unknown keys are rejected. Omitted numeric/boolean options take
  their Go zero values (survival, peaceful, cheats/bonus chest/starting map off); omitted
  `game_rules` applies no overrides.
- `generator` 2 is flat: `spawn` and `ground` are required (not null), and `seed` is unused.
  `generator` 1 is infinite terrain: a signed 64-bit `seed` is required, `ground` must be null
  or absent, and null/absent `spawn` writes (-2147483648, -2147483648, -2147483648),
  BDS's unset position. On first load BDS chooses native spawn X/Z; Y may remain 32767.
  (0, 32767, 0) fixes the horizontal spawn at the origin and does not request that search.
- `spawn` is world coordinates (the block the player stands in). `game_type`: 0 survival,
  1 creative, 2 adventure. `difficulty`: 0 peaceful to 3 hard.
- `game_rules` holds any of the level.dat game rules in `rules.go` (`gameRules`), as true or
  false, or as an integer 0 to 2147483647 (`spawnradius`, `randomtickspeed`,
  `playerssleepingpercentage`, `functioncommandlimit`, `maxcommandchainlength`). Rules left
  out keep Dragonfly's defaults; an unknown rule or a wrong type is exit 3.
- `<dir>` is created if missing and must not already contain `level.dat` (exit 3). The exporter
  writes `level.dat` (LevelName, SpawnX/Y/Z, GameType, Difficulty, `cheatsEnabled` and
  `commandsEnabled` = `cheats`, `bonusChestEnabled`, `startWithMapEnabled`, Generator,
  RandomSeed, FlatWorldLayers (flat only), the game rules, `playerPermissionsLevel` = 1
  (member); Dragonfly defaults elsewhere) and
  `levelname.txt` (the level name, no newline). No `db/`.
- `FlatWorldLayers` is this compact JSON string (keys in this order, no spaces), from `ground`:

```
{"biome_id":1,"block_layers":[{"block_name":"minecraft:bedrock","count":1},...],"encoding_version":6,"structure_options":null,"world_version":"version.post_1_18"}
```

  It carries no states, so ground layers must use default-state blocks (all v1 basemaps do).
  `new-world` still resolves every layer's name + states and exits 4 on a miss.

## Heights (`heights [--through <regexp>] <world-dir> <x0> <z0> <x1> <z1>`)

Prints one JSON object on stdout for the inclusive overworld area x0..x1, z0..z1 (each side up
to 1024 blocks; otherwise exit 3):

```json
{"columns": [[0, 2, -35, "minecraft:oak_leaves", -41, "minecraft:grass_block"], ...],
 "missing_chunks": [[1, 0]]}
```

- `columns`: one `[x, z, top y, top name, ground y, ground name]` per column of every chunk the
  world has, chunk by chunk. The top is the highest block that is not air on layer 0. The ground
  is the first block at or below it, going down, that is neither air nor matched by `--through`
  (a Go regexp on the Bedrock name, e.g. leaves, plants and water); without `--through` it is
  the top. An empty column is `y` -64, `minecraft:air`. A bad regexp is exit 2.
- `missing_chunks`: `[cx, cz]` of every chunk in the area that the world does not have (BDS has
  not generated it yet).

## Failures

A non-zero exit means the operation failed. Stderr ends with
`mayacraft-export: <message>`; unknown blocks and verification mismatches include
per-block diagnostics before that summary. The Python caller reports the failure
with its exit code and stderr. The Create New World API maps invalid-input exit 3 to HTTP 422;
other exporter failures retain their diagnostics.
