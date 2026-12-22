"""World CLI: initialize, list, download and toggle cheats in the library."""

import json
import os
import zipfile

import pytest

from mayacraft import paths
from mayacraft.cli import worlds
from mayacraft.cli.main import main
from mayacraft.config import load_config
from mayacraft.jobs import startup
from mayacraft.models import BBox, WorldMeta
from mayacraft.world.exporter import Exporter
from mayacraft.world.library import WorldLibrary
from tests.fakes import FakeExporter
from tests.pipeline.test_cheats import flags
from tests.pipeline.test_download import add_world
from tests.world.test_mcworld import BEDROCK


@pytest.mark.exporter
def test_init_with_configured_exporter_double(tmp_path, exporter_bin, monkeypatch, capsys):
    data = tmp_path / "data"
    config = tmp_path / "config.toml"
    config.write_text(
        f"[app]\ndata_dir = {json.dumps(str(data))}\n"
        f"[world]\nexporter = {json.dumps(str(exporter_bin))}\n"
    )
    calls = []

    def init_data(config, *, exporter=None):
        calls.append(config)
        assert exporter is None
        return WorldLibrary(config.app.data_dir).ensure_starter(
            exporter=Exporter(config.world.exporter)
        )

    monkeypatch.setattr(worlds.startup, "init_data", init_data)
    prefix = ["--config", str(config), "init"]
    assert main(prefix) == main(prefix) == 0
    assert capsys.readouterr().out == "starter\nstarter\n"
    assert len(calls) == 2
    assert paths.active_link(data).resolve() == paths.world_dir(data, paths.STARTER_WORLD_ID)
    assert (paths.world_dir(data, paths.STARTER_WORLD_ID) / paths.LEVEL_DAT).is_file()


@pytest.fixture
def listing_config(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith("MAYACRAFT_"):
            monkeypatch.delenv(name)
    config_path = tmp_path / "config.toml"
    data = tmp_path / "data"
    config_path.write_text(f"[app]\ndata_dir = {json.dumps(str(data))}\n")
    return ["--config", str(config_path)], load_config(config_path)


def test_list_order_and_active_marker(listing_config, capsys):
    prefix, config = listing_config
    startup.init_data(config, exporter=FakeExporter())
    starter_path = paths.world_dir(config.app.data_dir, paths.STARTER_WORLD_ID) / paths.WORLD_META
    starter = json.loads(starter_path.read_text())
    starter["created_at"] = "2026-10-01T00:00:00+00:00"
    starter_path.write_text(json.dumps(starter))
    library = WorldLibrary(config.app.data_dir)
    for world_id, title, timestamp in [
        ("older", "Old castle", "2026-10-02T00:00:00+00:00"),
        ("newer", "New castle", "2026-10-03T00:00:00+00:00"),
    ]:
        library.create(
            world_id,
            WorldMeta(
                job_id=world_id,
                title=title,
                origin=(0, -40, 0),
                bbox=BBox((0, -40, 0), (1, -39, 1)),
                basemap="grass",
                created_at=timestamp,
                spawn=(0, -40, 0),
                face=(0, -40, 1),
            ),
        )
    library.swap_active("older")
    assert main(prefix + ["worlds", "list"]) == 0
    output = capsys.readouterr()
    assert output.err == ""
    assert output.out.splitlines() == [
        "newer\tNew castle\t2026-10-03T00:00:00+00:00",
        "older\tOld castle\t2026-10-02T00:00:00+00:00\t(active)",
        "starter\tStarter world\t2026-10-01T00:00:00+00:00",
    ]


def test_empty_library(listing_config, capsys):
    prefix, config = listing_config
    assert main(prefix + ["worlds", "list"]) == 0
    output = capsys.readouterr()
    assert (output.out, output.err) == ("", "")
    assert not config.app.data_dir.exists()


@pytest.mark.parametrize("error", [OSError("cannot read library"), ValueError("invalid metadata")])
def test_library_error(listing_config, monkeypatch, capsys, error):
    def fail(self):
        raise error

    monkeypatch.setattr(worlds.WorldLibrary, "list", fail)
    assert main(listing_config[0] + ["worlds", "list"]) == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert output.err == f"worlds list error: {type(error).__name__}: {error}\n"


@pytest.mark.parametrize("command", [["worlds"], ["worlds", "prune"], ["worlds", "list", "extra"]])
def test_list_usage(listing_config, command):
    prefix, config = listing_config
    assert main(prefix + command) == 2
    assert not config.app.data_dir.exists()


@pytest.fixture
def export(tmp_path, monkeypatch):
    """Run `worlds export` against a two-world library; returns the runner."""
    for name in list(os.environ):
        if name.startswith("MAYACRAFT_"):
            monkeypatch.delenv(name)
    config_path = tmp_path / "config.toml"
    data = tmp_path / "data"
    config_path.write_text(f"[app]\ndata_dir = {json.dumps(str(data))}\n")
    add_world(data, "castle", title="Pink castle")
    add_world(data, "boat", title="Boat")
    monkeypatch.chdir(tmp_path)
    return lambda *args: main(["--config", str(config_path), "worlds", "export", *args])


def archive_names(path):
    with zipfile.ZipFile(path) as archive:
        return sorted(archive.namelist())


def test_default_is_the_title_in_the_working_dir(export, tmp_path, capsys):
    assert export("castle") == 0
    assert capsys.readouterr().out == "Pink castle.mcworld\n"
    assert archive_names(tmp_path / "Pink castle.mcworld") == sorted([*BEDROCK, paths.MCWORLD_ICON])


def test_output_file_or_directory(export, tmp_path, capsys):
    assert export("boat", "-o", "boat-copy.mcworld") == 0
    (tmp_path / "out").mkdir()
    assert export("boat", "--output", "out") == 0
    assert capsys.readouterr().out.splitlines() == ["boat-copy.mcworld", "out/Boat.mcworld"]
    assert archive_names(tmp_path / "boat-copy.mcworld") == archive_names(
        tmp_path / "out" / "Boat.mcworld"
    )


@pytest.mark.parametrize(
    ("args", "error"),
    [
        (["ghost"], "FileNotFoundError"),
        (["ghost", "-o", "ghost.mcworld"], "FileNotFoundError"),
        (["../castle"], "ValueError"),
    ],
)
def test_unknown_or_unsafe_world(export, tmp_path, capsys, args, error):
    assert export(*args) == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert output.err.startswith(f"worlds export error: {error}: ")
    assert not list(tmp_path.glob("*.mcworld"))


def test_busy_server_lock(export, monkeypatch, capsys):
    def busy(*args, **kwargs):
        raise TimeoutError("server lock busy")

    monkeypatch.setattr(worlds.download, "write_world", busy)
    assert export("castle") == 1
    assert capsys.readouterr().err == "worlds export error: TimeoutError: server lock busy\n"


@pytest.mark.parametrize("args", [[], ["castle", "extra"], ["castle", "-o"]])
def test_usage(export, args):
    assert export(*args) == 2


@pytest.mark.exporter
def test_cli_persists_each_value_for_an_inactive_world(cheats_world, tmp_path, monkeypatch, capsys):
    paths.active_link(cheats_world.config.app.data_dir).unlink()
    config_file = tmp_path / "config.toml"
    config_file.write_text(
        f'[app]\ndata_dir = "{cheats_world.config.app.data_dir}"\n'
        f'[world]\nexporter = "{cheats_world.config.world.exporter}"\n'
    )
    for word, value in (("off", 0), ("on", 1)):
        assert main(["--config", str(config_file), "worlds", "cheats", "w", word]) == 0
        assert flags(cheats_world.world) == (value, value)
        assert capsys.readouterr().out == f"w\tcheats {word}\n"
    assert main(["--config", str(config_file), "worlds", "cheats", "missing", "off"]) == 1
    assert "worlds cheats error:" in capsys.readouterr().err


@pytest.mark.exporter
def test_cli_invalid_choice_is_usage_error():
    assert main(["worlds", "cheats", "w", "maybe"]) == 2
