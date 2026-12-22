"""Area loading: ticking-area boxes, batches, the touching fill and cleanup."""

import pytest

from mayacraft.server.area import clear_areas, load_area


class Console:
    """Answers each fill as done (or as outside the world) and logs every command."""

    def __init__(self, loaded=True):
        self.commands, self.loaded, self.pending = [], loaded, []

    def send(self, command):
        self.commands.append(command)
        if command.startswith("fill"):
            self.pending.append(
                "[INFO] 25600 blocks filled"
                if self.loaded
                else "[ERROR] Cannot place blocks outside of the world"
            )

    def read_since(self, since):
        lines, self.pending = self.pending, []
        return lines


def test_area_is_split_into_ten_chunk_boxes_in_batches_of_eight():
    console = Console()
    boxes = load_area(console.send, console.read_since, (-200, -10, 200, 400), sleep=lambda s: None)
    adds = [c for c in console.commands if c.startswith("tickingarea add")]
    removes = [c for c in console.commands if c.startswith("tickingarea remove")]
    assert boxes == len(adds) == len(removes) / 2 == 9  # chunks -13..12 by -1..25: 3 x 3
    for add in adds:  # each name is cleared first: a copied world may still hold it
        name = add.split()[-2]
        assert console.commands[console.commands.index(add) - 1] == f"tickingarea remove {name}"
    assert adds[0] == "tickingarea add -208 -64 -16 -49 319 143 mayacraft_area_0 true"
    batch_end = console.commands.index("tickingarea remove mayacraft_area_7")
    assert console.commands.index(adds[8]) > batch_end  # the ninth box waits for the first eight
    first = next(i for i, c in enumerate(console.commands) if c.startswith("fill"))
    assert console.commands[first : first + 2] == [
        "fill -208 319 -16 -49 319 143 barrier replace air",
        "fill -208 319 -16 -49 319 143 air replace barrier",
    ]


def test_unloaded_area_times_out_and_still_removes_its_ticking_areas():
    console = Console(loaded=False)
    with pytest.raises(TimeoutError):
        load_area(console.send, console.read_since, (0, 0, 15, 15), sleep=lambda s: None,
                  timeout_s=0)  # fmt: skip
    assert console.commands[-1] == "tickingarea remove mayacraft_area_0"


def test_clear_areas_removes_every_name():
    sent = []
    clear_areas(sent.append)
    assert sent == [f"tickingarea remove mayacraft_area_{i}" for i in range(8)]
