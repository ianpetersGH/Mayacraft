"""World map: block colours, missing columns, north-up orientation and relief shading."""

from PIL import Image

from mayacraft.render.worldmap import MISSING, SIZE, render_map


def test_map_colours_columns_north_up(tmp_path):
    area = (10, 20, 13, 23)  # 4 x 4 columns: each is 128 pixels square
    report = {
        "columns": [[x, z, 64, "minecraft:grass_block", 64, "minecraft:grass_block"]
                    for x in range(10, 14) for z in range(20, 23)]
        + [[10, 23, 62, "minecraft:water", 58, "minecraft:sand"]],
        "missing_chunks": [],
    }  # fmt: skip
    del report["columns"][3]  # (11, 20) is missing
    path = render_map(report, area, tmp_path / "map.png")
    image = Image.open(path).convert("RGB")
    assert image.size == (SIZE, SIZE)
    at = lambda x, z: image.getpixel(((x - 10) * 128 + 64, (z - 20) * 128 + 64))  # noqa: E731
    assert at(12, 21) == (95, 159, 53)  # grass, the palette's colour, on flat ground
    assert at(11, 20) == MISSING
    red, green, blue = at(10, 23)  # water in the south-west corner: bottom left
    assert blue > red and blue > green


def test_relief_shades_slopes(tmp_path):
    area = (0, 0, 2, 0)
    report = {
        "columns": [[0, 0, 60, "minecraft:stone", 60, "minecraft:stone"],
                    [1, 0, 64, "minecraft:stone", 64, "minecraft:stone"],
                    [2, 0, 60, "minecraft:stone", 60, "minecraft:stone"]],
        "missing_chunks": [],
    }  # fmt: skip
    image = Image.open(render_map(report, area, tmp_path / "map.png")).convert("RGB")
    flat, rise, fall = (image.getpixel((x * SIZE // 3 + 10, SIZE // 2)) for x in range(3))
    assert sum(rise) > sum(flat) > sum(fall)
