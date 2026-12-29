"""Demo controller: a pretend server that answers at once and never leaves the process."""

from mayacraft import paths
from mayacraft.config import AppConfig, Config
from mayacraft.server.demo import DemoController


def _controller(tmp_path):
    return DemoController(Config(app=AppConfig(data_dir=tmp_path)))


def test_lifecycle_is_instant_and_logged(tmp_path):
    controller = _controller(tmp_path)
    assert controller.status() == "running"
    controller.stop(timeout_s=60)
    assert controller.status() == "stopped"
    controller.start()
    controller.wait_ready(timeout_s=120)
    assert controller.status() == "running"
    assert controller.tail(1) == ["Server started."]


def test_commands_become_log_lines(tmp_path):
    controller = _controller(tmp_path)
    controller.send_command("time set day")
    since = controller._lines[-1][0]
    controller.send_command("time set night")
    assert controller.tail() == ["demo> time set day", "demo> time set night"]
    assert controller.tail(0) == []
    assert controller.logs_since(since) == ["demo> time set day", "demo> time set night"]
    assert controller.logs_since("9999") == []


def test_hot_copy_copies_only_the_bedrock_files(tmp_path):
    world = paths.world_dir(tmp_path, "castle")
    (world / paths.WORLD_DB_DIR).mkdir(parents=True)
    (world / paths.WORLD_DB_DIR / "000001.ldb").write_bytes(b"blocks")
    (world / paths.LEVEL_DAT).write_bytes(b"level")
    (world / paths.LEVEL_NAME).write_text("Castle")
    (world / paths.WORLD_META).write_text("{}")  # Mayacraft's own file stays behind
    paths.active_link(tmp_path).symlink_to(paths.active_target("castle"))
    dest = tmp_path / "copy"
    _controller(tmp_path).hot_copy(dest)
    assert sorted(path.name for path in dest.iterdir()) == ["db", "level.dat", "levelname.txt"]
    assert (dest / "db" / "000001.ldb").read_bytes() == b"blocks"
