"""Mcworld archive: root layout, what stays out, the preview icon, and download names."""

import io
import zipfile

import pytest
from PIL import Image

from mayacraft import paths
from mayacraft.models import WorldSettings
from mayacraft.world.basemaps import NATURAL
from mayacraft.world.exporter import Exporter
from mayacraft.world.mcworld import download_name, write_mcworld

BEDROCK = {
    paths.LEVEL_DAT: b"level",
    paths.LEVEL_NAME: b"Pink castle",
    "db/CURRENT": b"MANIFEST-000001\n",
    "db/000003.ldb": bytes(range(256)) * 64,
}


def make_world(directory, *, preview=True):
    for name, data in BEDROCK.items():
        (directory / name).parent.mkdir(parents=True, exist_ok=True)
        (directory / name).write_bytes(data)
    (directory / paths.WORLD_META).write_text("{}")
    if preview:
        Image.new("RGB", (64, 64), (200, 30, 120)).save(directory / paths.PREVIEW)
    return directory


def read(archive):
    with zipfile.ZipFile(archive) as opened:
        return {info.filename: opened.read(info) for info in opened.infolist()}


def test_bedrock_files_at_the_root_and_mayacraft_files_left_out(tmp_path):
    world = make_world(tmp_path / "castle")
    outside = tmp_path / "secret.txt"
    outside.write_text("not for the archive")
    (world / ".mayacraft.json.1f2e").write_text("temporary")
    (world / ".hidden").mkdir()
    (world / ".hidden" / "file").write_text("hidden")
    (world / "db" / "link").symlink_to(outside)
    (world / "linked").symlink_to(tmp_path, target_is_directory=True)
    dest = tmp_path / "out.mcworld"

    write_mcworld(world, dest)

    files = read(dest)
    assert sorted(files) == sorted([*BEDROCK, paths.MCWORLD_ICON])
    assert {name: files[name] for name in BEDROCK} == BEDROCK
    with zipfile.ZipFile(dest) as opened:
        assert {info.compress_type for info in opened.infolist()} == {zipfile.ZIP_DEFLATED}
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "castle",
        "out.mcworld",
        "secret.txt",
    ]


def test_preview_becomes_a_16_by_9_jpeg_icon(tmp_path):
    write_mcworld(make_world(tmp_path / "castle"), tmp_path / "out.mcworld")
    icon = Image.open(io.BytesIO(read(tmp_path / "out.mcworld")[paths.MCWORLD_ICON]))
    assert (icon.format, icon.size) == ("JPEG", (640, 360))
    red, green, blue = icon.getpixel((320, 180))
    assert red > 150 and green < 80 and blue > 80  # the preview's colour, centred


@pytest.mark.parametrize("preview", ["missing", "garbage", "symlink"])
def test_no_icon_without_a_readable_regular_preview(tmp_path, preview):
    world = make_world(tmp_path / "castle", preview=preview == "symlink")
    if preview == "garbage":
        (world / paths.PREVIEW).write_bytes(b"not a png")
    if preview == "symlink":
        (world / paths.PREVIEW).rename(tmp_path / "elsewhere.png")
        (world / paths.PREVIEW).symlink_to(tmp_path / "elsewhere.png")
    write_mcworld(world, tmp_path / "out.mcworld")
    assert sorted(read(tmp_path / "out.mcworld")) == sorted(BEDROCK)


def test_a_world_icon_of_its_own_is_kept(tmp_path):
    world = make_world(tmp_path / "castle")
    (world / paths.MCWORLD_ICON).write_bytes(b"own icon")
    write_mcworld(world, tmp_path / "out.mcworld")
    assert read(tmp_path / "out.mcworld")[paths.MCWORLD_ICON] == b"own icon"


def test_not_a_bedrock_world(tmp_path):
    world = make_world(tmp_path / "castle")
    (world / paths.LEVEL_DAT).unlink()
    with pytest.raises(ValueError, match="not a Bedrock world"):
        write_mcworld(world, tmp_path / "out.mcworld")
    assert sorted(path.name for path in tmp_path.iterdir()) == ["castle"]


@pytest.mark.exporter
def test_a_world_bds_has_not_loaded_yet(tmp_path, exporter_bin):
    """New world screen output: level.dat and levelname.txt, no db/ until BDS loads it."""
    settings = WorldSettings(seed=7)
    world = Exporter(exporter_bin).new_world(
        tmp_path / "wild", basemap=NATURAL, level_name="Wild", settings=settings
    )
    (world / paths.WORLD_META).write_text("{}")
    write_mcworld(world, tmp_path / "wild.mcworld")
    files = read(tmp_path / "wild.mcworld")
    assert sorted(files) == [paths.LEVEL_DAT, paths.LEVEL_NAME]
    assert files[paths.LEVEL_DAT] == (world / paths.LEVEL_DAT).read_bytes()
    assert files[paths.LEVEL_NAME] == b"Wild"


def test_replaces_dest_only_when_complete(tmp_path, monkeypatch):
    world = make_world(tmp_path / "castle")
    dest = tmp_path / "out.mcworld"
    dest.write_bytes(b"previous download")

    def broken(self, *args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(zipfile.ZipFile, "writestr", broken)
    with pytest.raises(OSError, match="disk full"):
        write_mcworld(world, dest)
    assert dest.read_bytes() == b"previous download"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["castle", "out.mcworld"]
    monkeypatch.undo()
    write_mcworld(world, dest)
    assert paths.LEVEL_DAT in read(dest)


@pytest.mark.parametrize(
    ("title", "name"),
    [
        ("Pink castle", "Pink castle.mcworld"),
        ('a/b\\c:d*e?f"g<h>i|j', "a b c d e f g h i j.mcworld"),
        ("tab\there\nnew  line", "tab here new line.mcworld"),
        ("Château ☃.", "Château ☃.mcworld"),
        ("  ...  ", "Mayacraft world.mcworld"),
        ("", "Mayacraft world.mcworld"),
        ("x" * 80, "x" * 60 + ".mcworld"),
    ],
)
def test_download_name(title, name):
    assert download_name(title) == name
