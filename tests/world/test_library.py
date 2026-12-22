"""World library tests: metadata, safe atomic activation and starter initialization."""

import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

from mayacraft import paths
from mayacraft.models import BBox, WorldMeta, WorldSettings
from mayacraft.world.basemaps import NATURAL
from mayacraft.world.exporter import Exporter
from mayacraft.world.library import WorldLibrary
from tests.fakes import FakeExporter as SettingsExporter


@pytest.fixture
def meta():
    return WorldMeta(
        job_id="job-1",
        title="Pink castle",
        origin=(-2, -40, -2),
        bbox=BBox((-2, -40, -2), (2, -36, 2)),
        basemap="grass",
        created_at="2026-10-04T12:00:00+00:00",
        spawn=(0, -40, -4),
        face=(0, -38, 0),
    )


class FakeExporter:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def new_world(self, directory, *, basemap="grass", level_name="Mayacraft", spawn=None):
        self.calls.append((directory, basemap, level_name, spawn))
        directory.mkdir()
        (directory / paths.LEVEL_DAT).write_bytes(b"fake level")
        (directory / paths.LEVEL_NAME).write_text(level_name)
        if self.fail:
            raise RuntimeError("export failed")
        return directory


def test_create_metadata_and_rebuild_list(tmp_path, meta):
    library = WorldLibrary(tmp_path)
    assert library.list() == []
    world = paths.world_dir(tmp_path, "castle")
    world.mkdir(parents=True)
    (world / paths.LEVEL_DAT).write_bytes(b"existing export")
    record = library.create("castle", meta)
    assert record.path == "worlds/library/castle"
    assert record.bbox == meta.bbox and record.job_id == "job-1"
    assert WorldMeta.from_dict(json.loads((world / paths.WORLD_META).read_text())) == meta
    assert (world / paths.LEVEL_DAT).read_bytes() == b"existing export"
    library.create(
        "newer", replace(meta, created_at="2026-10-04T13:00:00+00:00", parent_world_id="castle")
    )
    records = WorldLibrary(tmp_path).list()
    assert [record.id for record in records] == ["newer", "castle"]
    assert records[0].parent_world_id == "castle"
    with pytest.raises(FileExistsError):
        library.create("castle", replace(meta, title="Replacement"))
    assert library.list()[1] == record


@pytest.mark.parametrize("world_id", ["", "../escape", "/absolute", ".", "a/b", "a\\b"])
def test_reject_invalid_id_without_creating_data(tmp_path, meta, world_id):
    with pytest.raises(ValueError):
        WorldLibrary(tmp_path).create(world_id, meta)
    assert not paths.worlds_dir(tmp_path).exists()


def test_swap_is_atomic_and_restore_rebuilds_active_flag(tmp_path, meta, monkeypatch):
    library = WorldLibrary(tmp_path)
    library.create("one", meta)
    library.create("two", meta)
    assert library.swap_active("one") is None
    active = paths.active_link(tmp_path)
    original_replace = os.replace
    observations = []

    def observe(source, destination):
        observations.append((active.readlink(), Path(source).readlink(), destination))
        original_replace(source, destination)

    monkeypatch.setattr(os, "replace", observe)
    previous = library.swap_active("two")
    assert previous == Path("library/one")
    assert observations == [(Path("library/one"), Path("library/two"), active)]
    assert [record.id for record in library.list() if record.is_active] == ["two"]
    library.restore_active(previous)
    assert active.readlink() == Path("library/one")
    library.restore_active(None)
    assert not active.is_symlink()
    assert len(library.list()) == 2


def test_activation_failure_preserves_previous_world(tmp_path, meta, monkeypatch):
    library = WorldLibrary(tmp_path)
    library.create("one", meta)
    library.create("two", meta)
    library.swap_active("one")
    with pytest.raises(FileNotFoundError):
        library.swap_active("missing")

    def fail_replace(*args):
        raise OSError("rename failed")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="rename failed"):
        library.swap_active("two")
    assert paths.active_link(tmp_path).readlink() == Path("library/one")
    assert len(library.list()) == 2
    assert len(list(paths.worlds_dir(tmp_path).glob(".active-*"))) == 1


@pytest.mark.parametrize("kind", ["directory", "file", "escape", "absolute"])
def test_refuse_unexpected_active_before_starter_export(tmp_path, kind):
    active = paths.active_link(tmp_path)
    active.parent.mkdir()
    if kind == "directory":
        active.mkdir()
    elif kind == "file":
        active.write_text("keep")
    else:
        active.symlink_to("../escape" if kind == "escape" else tmp_path)
    exporter = FakeExporter()
    with pytest.raises(ValueError):
        WorldLibrary(tmp_path).ensure_starter(exporter=exporter)
    assert exporter.calls == [] and os.path.lexists(active)


def test_restore_refuses_targets_outside_the_library(tmp_path):
    library = WorldLibrary(tmp_path)
    for target in (Path("../outside"), tmp_path / "outside", Path("library/a/b")):
        with pytest.raises(ValueError):
            library.restore_active(target)


def test_starter_initializes_grass_once_and_keeps_existing_active(tmp_path, meta):
    library = WorldLibrary(tmp_path)
    exporter = FakeExporter()
    starter = library.ensure_starter(exporter=exporter)
    assert starter.id == "starter" and starter.is_active
    assert exporter.calls == [
        (paths.world_dir(tmp_path, "starter"), "grass", "Starter world", (0, -40, 0))
    ]
    assert paths.active_link(tmp_path).readlink() == Path("library/starter")
    library.create("castle", meta)
    library.swap_active("castle")
    assert not library.ensure_starter(exporter=exporter).is_active
    assert len(exporter.calls) == 1
    assert paths.active_link(tmp_path).readlink() == Path("library/castle")


def test_failed_starter_retains_export_and_existing_records(tmp_path, meta):
    library = WorldLibrary(tmp_path)
    library.create("castle", meta)
    library.swap_active("castle")
    with pytest.raises(RuntimeError, match="export failed"):
        library.ensure_starter(exporter=FakeExporter(fail=True))
    assert [record.id for record in library.list()] == ["castle"]
    assert paths.active_link(tmp_path).readlink() == Path("library/castle")
    assert (paths.world_dir(tmp_path, "starter") / paths.LEVEL_DAT).exists()
    retry = FakeExporter()
    with pytest.raises(FileNotFoundError):
        library.ensure_starter(exporter=retry)
    assert retry.calls == []


@pytest.mark.exporter
def test_starter_with_real_exporter(tmp_path, exporter_bin):
    record = WorldLibrary(tmp_path).ensure_starter(exporter=Exporter(str(exporter_bin)))
    starter = paths.world_dir(tmp_path, "starter")
    level = (starter / paths.LEVEL_DAT).read_bytes()
    assert len(level) > 8 and int.from_bytes(level[4:8], "little") == len(level) - 8
    assert (starter / paths.LEVEL_NAME).read_text().strip() == "Starter world"
    metadata = WorldMeta.from_dict(json.loads((starter / paths.WORLD_META).read_text()))
    assert metadata.basemap == "grass" and metadata.spawn == (0, -40, 0)
    assert record.is_active and paths.active_link(tmp_path).resolve() == starter


def _disk_snapshot(directory):
    snapshot = {}
    for path in directory.rglob("*"):
        stat = path.lstat()
        content = None
        if path.is_symlink():
            content = path.readlink()
        elif path.is_file():
            content = path.read_bytes()
        snapshot[str(path.relative_to(directory))] = (stat.st_mode, stat.st_mtime_ns, content)
    return snapshot


def test_metadata_preserves_spawn_face_and_returns_fresh_values(tmp_path, meta):
    library = WorldLibrary(tmp_path)
    expected = replace(meta, spawn=(-137, 52, 81), face=(29, -37, -63), parent_world_id="old")
    library.create("castle", expected)
    library.swap_active("castle")
    before = _disk_snapshot(tmp_path)

    first = library.metadata("castle")
    second = library.metadata("castle")
    assert isinstance(first, WorldMeta) and first == expected
    assert first.spawn == (-137, 52, 81) and first.face == (29, -37, -63)
    assert second == expected and second is not first and second.bbox is not first.bbox
    first.title = "Changed in memory"
    first.spawn = (0, 0, 0)
    first.face = (1, 1, 1)
    first.bbox.min = (2, 2, 2)
    assert second == expected and library.metadata("castle") == expected
    assert _disk_snapshot(tmp_path) == before


def test_metadata_reads_current_file_without_creating_active_link(tmp_path, meta):
    library = WorldLibrary(tmp_path)
    library.create("castle", meta)
    first = library.metadata("castle")
    updated = replace(meta, spawn=(101, -41, -22), face=(-61, 14, 99))
    metadata = paths.world_dir(tmp_path, "castle") / paths.WORLD_META
    metadata.write_text(json.dumps(updated.to_dict()))
    before = _disk_snapshot(tmp_path)
    assert library.metadata("castle") == updated and first == meta
    assert _disk_snapshot(tmp_path) == before
    assert not os.path.lexists(paths.active_link(tmp_path))


@pytest.mark.parametrize("world_id", ["", "../escape", "/absolute", ".", "a/b", "a\\b", "x" * 129])
def test_metadata_rejects_invalid_ids_without_writing(tmp_path, world_id):
    before = _disk_snapshot(tmp_path)
    with pytest.raises(ValueError, match="invalid world id"):
        WorldLibrary(tmp_path).metadata(world_id)
    assert _disk_snapshot(tmp_path) == before
    assert not paths.worlds_dir(tmp_path).exists()


@pytest.mark.parametrize("world_exists", [False, True])
def test_metadata_missing_file_does_not_create_data(tmp_path, world_exists):
    if world_exists:
        paths.world_dir(tmp_path, "castle").mkdir(parents=True)
    before = _disk_snapshot(tmp_path)
    with pytest.raises(FileNotFoundError):
        WorldLibrary(tmp_path).metadata("castle")
    assert _disk_snapshot(tmp_path) == before


def test_get_and_active_read_only_the_selected_world(tmp_path, meta):
    library = WorldLibrary(tmp_path)
    assert library.active() is None
    record = library.create("castle", meta)
    assert library.get("castle") == record
    library.swap_active("castle")
    other = library.world_path("broken")
    other.mkdir()
    (other / paths.WORLD_META).write_text("not JSON")
    assert library.get("castle") == replace(record, is_active=True)
    assert library.active() == library.get("castle")
    with pytest.raises(FileNotFoundError):
        library.get("missing")


def test_make_world_writes_settings_and_lists_them(tmp_path):
    library = WorldLibrary(tmp_path)
    settings = WorldSettings(seed=9, game_mode="survival", bonus_chest=True)
    record = library.make_world("wild", "Wild", NATURAL, settings, exporter=SettingsExporter())
    assert (record.basemap, record.settings, record.job_id, record.bbox) == (
        NATURAL,
        settings,
        None,
        None,
    )
    assert library.list() == [record]
    assert library.list()[0].settings == settings
    meta = json.loads((paths.world_dir(tmp_path, "wild") / paths.WORLD_META).read_text())
    assert meta["settings"]["seed"] == 9
    assert (meta["origin"], meta["bbox"], meta["spawn"], meta["face"]) == (None,) * 4


def test_make_world_never_replaces_a_world(tmp_path):
    library = WorldLibrary(tmp_path)
    library.make_world("wild", "Wild", NATURAL, WorldSettings(seed=1), exporter=SettingsExporter())
    with pytest.raises(FileExistsError):
        library.make_world("wild", "Again", "grass", WorldSettings(), exporter=SettingsExporter())
    assert library.metadata("wild").title == "Wild"


@pytest.mark.exporter
def test_make_world_with_the_real_exporter(exporter_bin, tmp_path):
    library = WorldLibrary(tmp_path)
    exporter = Exporter(exporter_bin)
    record = library.make_world("wild", "Wild", NATURAL, WorldSettings(seed=3), exporter=exporter)
    world = paths.world_dir(tmp_path, record.id)
    assert {path.name for path in world.iterdir()} == {
        "level.dat",
        "levelname.txt",
        "mayacraft.json",
    }


def test_bedrock_version_is_recorded_once(tmp_path):
    library = WorldLibrary(tmp_path)
    library.make_world("wild", "Wild", NATURAL, WorldSettings(seed=1), exporter=SettingsExporter())
    assert library.list()[0].bedrock_version is None
    assert library.set_bedrock_version("wild", "1.26.52.3") is True
    assert library.set_bedrock_version("wild", "1.27.0.1") is False
    assert library.metadata("wild").bedrock_version == "1.26.52.3"
    assert library.list()[0].bedrock_version == "1.26.52.3"
