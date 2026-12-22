"""World preview: a natural world's map drawn on its first load, once."""

import shutil
from pathlib import Path

import pytest

from mayacraft import paths
from mayacraft.config import AppConfig, Config, WorldConfig
from mayacraft.models import WorldSettings
from mayacraft.pipeline.world_preview import draw_map
from mayacraft.sdk.canvas import Canvas
from mayacraft.world.basemaps import NATURAL, get_basemap
from mayacraft.world.bundle import write_bundle
from mayacraft.world.exporter import Exporter
from mayacraft.world.library import WorldLibrary

pytestmark = pytest.mark.exporter


class Server:
    """Answers fills as done and hot-copies the active world's files."""

    def __init__(self, data_dir: Path):
        self.data_dir, self.commands, self.pending = data_dir, [], []

    def send_command(self, command):
        self.commands.append(command)
        if command.startswith("fill"):
            self.pending.append("[INFO] 16384 blocks filled")

    def logs_since(self, since):
        lines, self.pending = self.pending, []
        return lines

    def hot_copy(self, dest):
        shutil.copytree(paths.active_link(self.data_dir).resolve(), dest)


@pytest.fixture
def wild(tmp_path, exporter_bin, no_generation_waits):
    config = Config(app=AppConfig(data_dir=tmp_path), world=WorldConfig(exporter=str(exporter_bin)))
    exporter = Exporter(str(exporter_bin))
    library = WorldLibrary(tmp_path)
    library.ensure_starter(exporter=exporter)
    library.make_world("wild", "Wild", NATURAL, WorldSettings(seed=3), exporter=exporter)
    library.swap_active("wild")
    return config, exporter, library


def generate(config, exporter, world_id="wild"):
    """Stand in for BDS: write 128 x 128 columns of land around 0, 0."""
    land = Canvas(128, 128, 4)
    land.box(0, 0, 0, 127, 0, 127, "grass_block")
    land.box(60, 1, 60, 67, 3, 67, "oak_leaves")
    bundle = write_bundle(land, config.app.data_dir / "land", origin=(-64, -40, -64),
                          basemap="grass", ground=get_basemap().ground())  # fmt: skip
    exporter.write(paths.world_dir(config.app.data_dir, world_id), bundle)


def test_first_load_draws_the_map_once(wild):
    config, exporter, library = wild
    generate(config, exporter)
    server = Server(config.app.data_dir)
    assert draw_map(config, "wild", server) is True
    assert any(c.startswith("tickingarea add -64 -64 -64") for c in server.commands)
    assert library.list()[0].preview is True
    assert draw_map(config, "wild", server) is False  # already drawn


def test_no_map_without_land_or_for_flat_worlds(wild):
    config, exporter, library = wild
    server = Server(config.app.data_dir)
    with pytest.raises(RuntimeError, match="did not reach"):
        draw_map(config, "wild", server)  # the land never reaches the copies
    assert not (paths.world_dir(config.app.data_dir, "wild") / paths.PREVIEW).exists()
    generate(config, exporter)
    library.make_world("flat", "Flat", "grass", WorldSettings(), exporter=exporter)
    assert draw_map(config, "flat", server) is False
