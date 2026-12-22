"""Part contract tests: every discovered generator is documented, valid and repeatable."""

import inspect
from dataclasses import FrozenInstanceError

import numpy as np
import pytest

from mayacraft.palette import load_palette
from mayacraft.sdk import parts
from mayacraft.sdk.canvas import Y_OFFSET, Canvas


@pytest.mark.parametrize("info", parts.catalogue(), ids=lambda info: info.name)
def test_every_part_contract(info):
    function = getattr(parts, info.name)
    doc = inspect.getdoc(function)
    assert doc and doc.splitlines()[0] == info.summary
    assert "Footprint:" in doc and parts._section(doc, "Footprint")
    assert "Example:" in doc and 1 <= len(info.examples) <= 2
    assert info.signature == str(inspect.signature(function))
    palette = load_palette()
    for example in info.examples:
        first = eval(example, {"parts": parts})
        second = eval(example, {"parts": parts})
        assert isinstance(first, Canvas) and first.count() > 0
        assert first is not second
        np.testing.assert_array_equal(first.voxels, second.voxels)
        assert first.blocks == second.blocks
        assert first.clipped == second.clipped == 0
        occupied = np.argwhere(first.voxels != 0)
        assert tuple(occupied.min(axis=0)) == (0, Y_OFFSET, 0)
        for block in first.blocks[1:]:
            palette.resolve(block)


def test_catalogue_sorted_and_frozen():
    entries = parts.catalogue()
    assert [entry.name for entry in entries] == sorted(entry.name for entry in entries)
    with pytest.raises(FrozenInstanceError):
        entries[0].name = "changed"
