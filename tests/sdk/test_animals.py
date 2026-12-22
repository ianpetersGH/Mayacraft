"""Animals tests: allowed kinds, safe names, the per-build limit and canvas recording."""

import pytest

from mayacraft.sdk import animals
from mayacraft.sdk.canvas import Canvas


def test_canvas_records_animals_inside_and_clips_outside():
    c = Canvas(4, 4, 4)
    c.animal("cat", 1, 0, 2, name="Pip Pop")
    c.animal("cow", 3, 0, 3)
    c.animal("pig", 9, 0, 0)
    assert c.animals == [["cat", 1, 0, 2, "Pip Pop"], ["cow", 3, 0, 3, ""]]
    assert c.clipped == 1


@pytest.mark.parametrize(
    ("kind", "name", "message"),
    [
        ("creeper", "", "unknown animal 'creeper'"),
        ("cat", 'Mi"ttens', "animal names"),
        ("cat", "x" * 21, "animal names"),
    ],
)
def test_unknown_kinds_and_unsafe_names_are_refused(kind, name, message):
    with pytest.raises(ValueError, match=message):
        Canvas(4, 4, 4).animal(kind, 1, 0, 1, name=name)


def test_at_most_thirty_animals():
    c = Canvas(40, 1, 1)
    for x in range(animals.MAX_ANIMALS):
        c.animal("chicken", x, 0, 0)
    with pytest.raises(ValueError, match="at most 30 animals"):
        c.animal("chicken", 31, 0, 0)
