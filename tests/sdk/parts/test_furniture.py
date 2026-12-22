"""Furniture tests: bed head/foot placement per facing, door halves, colours and bad options."""

import pytest

from mayacraft.palette import load_palette
from mayacraft.sdk import parts

HEADS = {"north": (0, 0), "south": (0, 1), "east": (1, 0), "west": (0, 0)}


@pytest.mark.parametrize("facing", sorted(HEADS))
def test_bed_head_points_facing(facing):
    canvas = parts.bed("pink", facing)
    cells = {(x, z): canvas.get(x, 0, z) for x in range(canvas.width) for z in range(canvas.depth)}
    head = HEADS[facing]
    assert cells.pop(head) == f"bed[color=pink,facing={facing},part=head]"
    assert list(cells.values()) == [f"bed[color=pink,facing={facing},part=foot]"]


def test_every_bed_colour_sets_its_nbt():
    palette = load_palette()
    colors = palette.get("bed").props["color"].values
    assert len(colors) == 16
    for color, value in colors.items():
        block = parts.bed(color).get(0, 0, 0)
        assert palette.nbt(block) == {"color": value}


@pytest.mark.parametrize("wood", ["oak", "spruce", "birch", "dark_oak"])
def test_door_halves_match(wood):
    canvas = parts.door(wood, "east", "right")
    assert canvas.get(0, 0, 0) == f"{wood}_door[facing=east,half=lower,hinge=right]"
    assert canvas.get(0, 1, 0) == f"{wood}_door[facing=east,half=upper,hinge=right]"
    assert canvas.count() == 2


def test_bed_requires_a_horizontal_facing():
    with pytest.raises(ValueError, match="unknown facing 'up'"):
        parts.bed("red", "up")
