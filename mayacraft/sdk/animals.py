"""Animals: the living mobs a build may ask the server to summon, and their checks."""

from __future__ import annotations

import re

# Bedrock entity ids that stay put and are safe in a peaceful creative world.
KINDS = (
    "allay", "armadillo", "axolotl", "bee", "camel", "cat", "chicken", "cod", "cow",
    "dolphin", "donkey", "fox", "frog", "glow_squid", "goat", "horse", "iron_golem", "llama",
    "mooshroom", "mule", "ocelot", "panda", "parrot", "pig", "polar_bear", "rabbit", "salmon",
    "sheep", "sniffer", "snow_golem", "squid", "tropicalfish", "turtle", "villager", "wolf",
)  # fmt: skip
MAX_ANIMALS = 30
_NAME = re.compile(r"^[A-Za-z0-9 ]{0,20}$")


def check(kind: str, name: str) -> None:
    """Raise ValueError for an unknown kind or unsafe name. Example: `check("cat", "Mittens")`."""
    if kind not in KINDS:
        raise ValueError(f"unknown animal {kind!r}; use one of: {', '.join(KINDS)}")
    if not isinstance(name, str) or not _NAME.match(name):
        raise ValueError("animal names are up to 20 letters, digits and spaces")


def add(animals: list[list], kind: str, x: int, y: int, z: int, name: str = "") -> None:
    """Append [kind, x, y, z, name]; reject invalid animals and counts above MAX_ANIMALS."""
    check(kind, name)
    if len(animals) >= MAX_ANIMALS:
        raise ValueError(f"at most {MAX_ANIMALS} animals per build")
    animals.append([kind, int(x), int(y), int(z), name])
