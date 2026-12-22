Only these imports are allowed: {allowed_imports}.
Use `from mayacraft.sdk.canvas import Canvas` and `from mayacraft.sdk import parts`.
Use no file I/O, networking, processes, open(), exec(), eval(), compile(), __import__(),
input(), breakpoint(), or other imports. The runner saves the canvas;
never call Canvas.save() or Canvas.load() in build(). Do not invoke build() at module level.
Make the module a pure deterministic function of (c, brief); seed any randomness
with brief["seed"]. Use only supplied palette ids and documented block states.
Use bounded loops and finish within the runtime budget. Return one fenced `python`
block containing the whole module, with no prose outside it.

Canvas dimensions are width (x), depth (z), height (y), in blocks.
Coordinates are canvas-local: +x east, +z south, +y up. x runs from 0 to width-1,
z from 0 to depth-1; y >= -16 and y < height. y=0 is the first block above ground;
the flat ground surface block is at y=-1. Negative y can carve basemap ground or water.
On the water basemap, existing water fills y=0..5; the first air is y=6.
Place boat hulls relative to that waterline, with decks above water. Stamp their
carved interiors with skip_air=False; untouched cells retain the existing water.
Vec3 is an (x, y, z) tuple; Region is (x0, y0, z0, x1, y1, z1), inclusive.
Axis is 'x', 'y', or 'z'; Plane is 'xy', 'xz', or 'zy'. HeightSource is a
callable (x, z) -> height or a (width, depth) array. Heights locate top blocks.

Untouched cells preserve the world. Explicit air carves; writing 'air' or clear()
removes existing ground or water. get() returns 'air' for both untouched cells and
air; count() ignores both. Hollow shapes draw only their boundary; they do not clear
their interior, so clear rooms, cellars and underwater hull interiors explicitly.
Box corners and clear regions are inclusive. Block strings are palette ids, including
states such as 'oak_log[axis=x]'; use only the supplied palette.
Use width/depth/height to fit the brief and avoid clipping.

### Building guidance
Place a footprint in x/z and build upward in y. A box's inclusive corners mean
(0, 0, 0) to (9, 0, 9) is a ten-by-ten floor, one block thick. A region uses
the same six-coordinate order. A shape near an edge can extend beyond it even
when its centre is inside: allow room for its radius, length and wall thickness.
Outside writes are skipped and counted in clipped; clipping is not a way to
resize a design. Read c.width, c.depth, c.height rather than hard-code a budget.

Use boxes for floors, rooms and walls; lines for rails and beams; discs or
prisms for plazas and irregular roads. Sphere and ellipsoid centres are in
three dimensions. Cone, dome and pyramid use a base y coordinate. Cylinder h
is its length along the chosen positive axis, rather than an absolute end
coordinate. Its hollow form is an open tube; a hollow box includes floor and
roof. Build doors by explicitly clearing the walls after drawing the shell.
Connect tunnels through the full thickness of stepped or curved shells, not just
their outermost block. Overlap the enclosed tunnel with the room before carving
the passage; keep its sides, floor and roof sealed against surrounding water.

heightmap changes the ground across the canvas. Its heights are the y values
of top blocks, not the height where a player stands. After terrain is drawn,
use height_at(x, z) for a structure's base or a walkable route. An untouched
column assumes ground below zero, so height_at normally returns zero there.
get() alone cannot tell untouched basemap ground from explicit carved air.
Neither untouched cells nor air appear as blocks in the preview.

Draw in order: foundations, shells, carving, then details. Later writes replace
earlier blocks at the same cell. stamp can reuse a smaller Canvas. Its offset
places the part's local origin; check the rotated width and depth when fitting
it. Untouched cells are always skipped. Explicit air in the part only carves
the destination when skip_air=False. Rotation changes positions while block
state strings remain unchanged, so directional states need deliberate choices.
replace is useful for recolouring existing placed blocks; it leaves untouched
cells alone.

