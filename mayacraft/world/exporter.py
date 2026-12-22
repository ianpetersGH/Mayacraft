"""Exporter wrapper: new-world, set-cheats, write, verify and heights via Go."""

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from mayacraft.models import Vec3, WorldSettings
from mayacraft.world.basemaps import NATURAL, get_basemap

GAME_TYPES = {"survival": 0, "creative": 1, "adventure": 2}
DIFFICULTIES = {"peaceful": 0, "easy": 1, "normal": 2, "hard": 3}


class ExporterError(RuntimeError):
    """An exporter failure with its exit code and stderr. Example: `except ExporterError`."""

    def __init__(self, returncode: int, stderr: str):
        self.returncode = returncode
        self.stderr = stderr
        super().__init__(f"exporter exited {returncode}: {stderr.rstrip()}")


class Exporter:
    """Run the configured Go binary. Example: `Exporter("mayacraft-export")`."""

    def __init__(self, binary: Path | str = "mayacraft-export", *, timeout_s: float = 120):
        self.binary = str(binary)
        self.timeout_s = timeout_s

    def new_world(
        self,
        directory: Path | str,
        *,
        basemap: str = "grass",
        level_name: str = "Mayacraft",
        spawn: Vec3 | None = None,
        settings: WorldSettings | None = None,
    ) -> Path:
        """Create a chunkless world; natural uses settings.seed, flat uses basemap."""
        spec = level_spec(basemap, level_name, spawn, settings or WorldSettings())
        output = Path(directory)
        with TemporaryDirectory(prefix="mayacraft-level-") as temporary:
            spec_path = Path(temporary) / "level.json"
            spec_path.write_text(json.dumps(spec, allow_nan=False), encoding="utf-8")
            self._run("new-world", "--spec", str(spec_path), str(output))
        return output

    def set_cheats(self, directory: Path | str, cheats: bool) -> None:
        """Set both level.dat cheats flags offline, preserving other NBT; BDS must be stopped."""
        self._run("set-cheats", str(directory), str(cheats).lower())

    def write(self, directory: Path | str, bundle: Path | str) -> None:
        """Place an existing bundle. Example: `Exporter().write("world", "job/export")`."""
        self._run("write", str(directory), str(bundle))

    def verify(self, directory: Path | str, bundle: Path | str) -> None:
        """Check placed cells. Example: `Exporter().verify("world", "job/export")`."""
        self._run("verify", str(directory), str(bundle))

    def heights(
        self, directory: Path | str, area: tuple[int, int, int, int], through: str = ""
    ) -> dict[str, Any]:
        """Read inclusive (x0, z0, x1, z1); through is a regexp of blocks to skip for ground height.

        Returns {"columns": [[x, z, top_y, top_name, ground_y, ground_name], ...],
        "missing_chunks": [[cx, cz], ...]}.
        """
        options = ("--through", through) if through else ()
        return json.loads(self._run("heights", *options, str(directory), *map(str, area)))

    def _run(self, *arguments: str) -> str:
        command = (self.binary, *arguments)
        result = subprocess.run(
            command, capture_output=True, text=True, check=False, timeout=self.timeout_s
        )
        if result.returncode:
            raise ExporterError(result.returncode, result.stderr)
        return result.stdout


def level_spec(
    basemap: str, level_name: str, spawn: Vec3 | None, settings: WorldSettings
) -> dict[str, Any]:
    """The exporter's level spec JSON. Example: `level_spec("grass", "Castle", None, s)`."""
    spec: dict[str, Any] = {
        "format": 1,
        "level_name": level_name,
        "spawn": list(spawn) if spawn is not None else None,
        "game_type": GAME_TYPES[settings.game_mode],
        "difficulty": DIFFICULTIES[settings.difficulty],
        "cheats": settings.cheats,
        "bonus_chest": settings.bonus_chest,
        "starting_map": settings.starting_map,
        "game_rules": dict(settings.game_rules),
        "generator": 1,
        "seed": settings.seed,
        "ground": None,
    }
    if basemap == NATURAL:
        if settings.seed is None or not -(2**63) <= settings.seed < 2**63:
            raise ValueError(f"natural terrain needs a 64-bit seed, got {settings.seed!r}")
        return spec
    terrain = get_basemap(basemap)
    if spec["spawn"] is None:
        spec["spawn"] = [0, terrain.first_air_y, 0]
    return {**spec, "generator": 2, "seed": None, "ground": terrain.ground()}
