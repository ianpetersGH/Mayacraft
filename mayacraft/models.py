"""Records shared across layers: build requests, briefs, events, jobs and worlds."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

SizeClass = Literal["small", "medium", "big", "huge"]
Mode = Literal["new", "add", "change"]
JobStatus = Literal["queued", "running", "done", "failed"]
EventStatus = Literal["started", "progress", "done", "failed"]
Facing = Literal["north", "south", "east", "west"]
GameMode = Literal["survival", "creative", "adventure"]
Difficulty = Literal["peaceful", "easy", "normal", "hard"]
Vec3 = tuple[int, int, int]


def _vec3(value: Any) -> Vec3 | None:
    return None if value is None else (int(value[0]), int(value[1]), int(value[2]))


@dataclass
class BuildRequest:
    """Build instruction; add/change use parent_world_id, and only new mode uses basemap.

    Add defaults to the active world; change requires a parent and treats text as the edit.
    """

    text: str
    size_class: SizeClass = "medium"
    basemap: str = "grass"
    mode: Mode = "new"
    parent_world_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class WorldSettings:
    """World options; natural terrain needs a signed 64-bit seed, flat terrain ignores it.

    Game-rule names and allowed values are in exporter/FORMAT.md.
    """

    seed: int | None = None
    game_mode: GameMode = "creative"
    difficulty: Difficulty = "peaceful"
    cheats: bool = True
    bonus_chest: bool = False
    starting_map: bool = False
    game_rules: dict[str, bool | int] = field(
        default_factory=lambda: {"dofiretick": False, "spawnradius": 0}
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> WorldSettings:
        return cls(**{**d, "game_rules": dict(d.get("game_rules", {}))})


@dataclass
class Footprint:
    """Width (x), depth (z) and height (y) in blocks. Also used for the size budget."""

    w: int
    d: int
    h: int

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Footprint:
        return cls(w=int(d["w"]), d=int(d["d"]), h=int(d["h"]))


@dataclass
class Component:
    """One named piece of a brief: how to build it and which palette ids it uses."""

    name: str
    how: str
    materials: list[str] = field(default_factory=list)


@dataclass
class Spawn:
    """Player spawn in canvas-local coordinates, plus the direction to face."""

    x: int
    z: int
    facing: Facing = "north"


@dataclass
class Brief:
    """Plan saved as brief.json, with app-assigned seed and {w, d, h} size budget."""

    title: str
    summary: str
    size_class: SizeClass
    footprint: Footprint
    basemap: str
    scale: str
    orientation: str
    components: list[Component]
    palette: list[str]
    spawn: Spawn
    notes: str = ""
    seed: int = 0
    budget: Footprint | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Brief:
        budget = d.get("budget")
        return cls(
            title=d["title"],
            summary=d["summary"],
            size_class=d["size_class"],
            footprint=Footprint.from_dict(d["footprint"]),
            basemap=d["basemap"],
            scale=d["scale"],
            orientation=d["orientation"],
            components=[Component(**c) for c in d["components"]],
            palette=list(d["palette"]),
            spawn=Spawn(**d["spawn"]),
            notes=d.get("notes") or "",
            seed=int(d.get("seed", 0)),
            budget=Footprint.from_dict(budget) if budget else None,
        )


@dataclass
class Event:
    """A log.jsonl/SSE event with an ISO 8601 UTC timestamp and stage name (including job/queue)."""

    ts: str
    stage: str
    status: EventStatus
    message: str = ""
    data: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Event:
        return cls(**d)


@dataclass
class JobRecord:
    """A SQLite jobs row; timestamps are ISO 8601 UTC."""

    id: str
    created_at: str
    text: str
    size_class: SizeClass
    basemap: str
    mode: Mode
    provider: str
    status: JobStatus = "queued"
    stage: str | None = None
    world_id: str | None = None
    error: str | None = None
    title: str | None = None
    parent_world_id: str | None = None  # add/change source world; None = playing now

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> JobRecord:
        return cls(**d)


@dataclass
class BBox:
    """Inclusive bounding box of a build in world coordinates."""

    min: Vec3
    max: Vec3

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> BBox:
        return cls(min=_vec3(d["min"]), max=_vec3(d["max"]))  # type: ignore[arg-type]


@dataclass
class WorldRecord:
    """A library world read from mayacraft.json, with its active and preview state."""

    id: str
    created_at: str
    title: str
    path: str
    parent_world_id: str | None = None
    job_id: str | None = None
    is_active: bool = False
    bbox: BBox | None = None
    basemap: str | None = None
    settings: WorldSettings | None = None
    bedrock_version: str | None = None
    preview: bool = False
    cheats: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> WorldRecord:
        bbox, settings = d.get("bbox"), d.get("settings")
        fields = {**d, "is_active": bool(d.get("is_active", False))}
        fields["bbox"] = BBox.from_dict(bbox) if bbox else None
        fields["settings"] = WorldSettings.from_dict(settings) if settings else None
        return cls(**fields)


@dataclass
class WorldMeta:
    """World metadata in mayacraft.json; positions and animals use world coordinates.

    Origin locates canvas (0, 0, 0); spawn/face guide welcome teleports. Settings-only worlds
    have no job_id, origin, bbox, spawn or face. bedrock_version records first terrain generation;
    allow_cheats resolves an absent override from settings, defaulting to True for legacy builds.
    """

    job_id: str | None
    title: str
    origin: Vec3 | None
    bbox: BBox | None
    basemap: str
    created_at: str
    spawn: Vec3 | None
    face: Vec3 | None
    parent_world_id: str | None = None
    animals: list[list] = field(default_factory=list)
    settings: WorldSettings | None = None
    bedrock_version: str | None = None
    cheats: bool | None = None  # explicit override; old build worlds default to on

    @property
    def allow_cheats(self) -> bool:
        """Effective toggle for every world, including legacy builds without settings."""
        if self.cheats is not None:
            return self.cheats
        return True if self.settings is None else self.settings.cheats

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> WorldMeta:
        bbox, settings = d.get("bbox"), d.get("settings")
        return cls(
            job_id=d.get("job_id"),
            title=d["title"],
            origin=_vec3(d.get("origin")),
            bbox=BBox.from_dict(bbox) if bbox else None,
            basemap=d["basemap"],
            created_at=d["created_at"],
            spawn=_vec3(d.get("spawn")),
            face=_vec3(d.get("face")),
            parent_world_id=d.get("parent_world_id"),
            animals=list(d.get("animals", [])),
            settings=WorldSettings.from_dict(settings) if settings else None,
            bedrock_version=d.get("bedrock_version"),
            cheats=d.get("cheats"),
        )
