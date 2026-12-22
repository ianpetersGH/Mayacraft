"""Tests for terrain heights: function and array sources, rounding, clamping, negative heights."""

import ast
from pathlib import Path

import numpy as np
import pytest

from mayacraft.sdk import terrain
from mayacraft.sdk.terrain import FILL_DEPTH, MIN_Y, heights


def test_from_function_is_indexed_x_then_z() -> None:
    h = heights(lambda x, z: x + 10 * z, 3, 2, 64)
    assert h.shape == (3, 2)
    assert h[2, 1] == 12
    assert h[1, 0] == 1


def test_function_called_once_per_column() -> None:
    calls: list[tuple[int, int]] = []

    def f(x: int, z: int) -> int:
        calls.append((x, z))
        return 0

    heights(f, 4, 3, 16)
    assert sorted(calls) == [(x, z) for x in range(4) for z in range(3)]


def test_docstring_ridge_example() -> None:
    h = heights(lambda x, z: 4 - abs(x - 8) // 2, 16, 16, 32)
    assert h[8, 0] == 4
    assert h[0, 5] == 0
    assert (h == h[:, :1]).all()  # constant along z


def test_from_array_and_list() -> None:
    arr = np.arange(6).reshape(2, 3)
    assert (heights(arr, 2, 3, 16) == arr).all()
    assert (heights([[0, 1, 2], [3, 4, 5]], 2, 3, 16) == arr).all()


@pytest.mark.parametrize("shape", [(3, 2), (2, 4), (6,), (2, 3, 1)])
def test_array_shape_mismatch_raises(shape: tuple[int, ...]) -> None:
    with pytest.raises(ValueError, match="shape"):
        heights(np.zeros(shape), 2, 3, 16)


def test_rounds_to_nearest_with_halves_up() -> None:
    arr = np.array([[0.4, 0.5, 1.5, 2.6, -0.5, -1.6]])
    assert heights(arr, 1, 6, 16).tolist() == [[0, 1, 2, 3, 0, -2]]


def test_returns_int_array_even_for_float_input() -> None:
    h = heights(lambda x, z: 2.7, 2, 2, 16)
    assert np.issubdtype(h.dtype, np.integer)
    assert (h == 3).all()


def test_clamps_to_canvas_range() -> None:
    arr = np.array([[-100, -16, -17, 31, 32, 1000]])
    assert heights(arr, 1, 6, 32).tolist() == [[MIN_Y, -16, -16, 31, 31, 31]]


def test_negative_heights_dig_below_ground() -> None:
    h = heights(lambda x, z: -3 if x < 2 else 0, 4, 1, 16)
    assert h[:, 0].tolist() == [-3, -3, 0, 0]


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_non_finite_values_raise(bad: float) -> None:
    with pytest.raises(ValueError, match="finite"):
        heights(lambda x, z: bad, 2, 2, 16)


def test_constants() -> None:
    assert FILL_DEPTH == 3
    assert MIN_Y == -16


def test_module_never_imports_canvas() -> None:
    tree = ast.parse(Path(terrain.__file__).read_text())
    names = [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)] + [
        a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names
    ]
    assert not any("canvas" in name for name in names)
