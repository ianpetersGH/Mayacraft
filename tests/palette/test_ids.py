"""Tests for palette id parsing and formatting."""

import pytest

from mayacraft.palette.ids import BlockId, parse_id


@pytest.mark.parametrize(
    "text",
    ["stone", "oak_log[axis=x]", "oak_stairs[facing=north,half=bottom]", "oak_slab[type=top]"],
)
def test_canonical_ids_round_trip(text: str) -> None:
    assert str(parse_id(text)) == text


def test_props_are_sorted_and_whitespace_ignored() -> None:
    bid = parse_id(" oak_stairs[ half = top , facing=east ] ")
    assert bid == BlockId("oak_stairs", (("facing", "east"), ("half", "top")))
    assert str(bid) == "oak_stairs[facing=east,half=top]"


def test_block_id_sorts_props_on_construction() -> None:
    assert BlockId("x", (("b", "1"), ("a", "2"))).props == (("a", "2"), ("b", "1"))


def test_empty_brackets_mean_no_props() -> None:
    assert parse_id("stone[]") == BlockId("stone")


@pytest.mark.parametrize(
    "text",
    ["", "Stone", "oak_log[axis]", "oak_log[axis=]", "oak_log[=x]", "oak_log[axis=x", "a b"],
)
def test_malformed_ids_raise(text: str) -> None:
    with pytest.raises(ValueError, match="malformed"):
        parse_id(text)


def test_repeated_key_raises() -> None:
    with pytest.raises(ValueError, match="repeats property 'axis'"):
        parse_id("oak_log[axis=x,axis=y]")
