"""CLI worlds commands: `init`, `worlds list`, `worlds cheats` and `worlds export`."""

import sys
from pathlib import Path

from mayacraft.jobs import startup
from mayacraft.pipeline import cheats, download
from mayacraft.world.library import WorldLibrary
from mayacraft.world.mcworld import download_name


def register(subparsers) -> None:
    parser = subparsers.add_parser("init", help="create the starter world and data directories")
    parser.set_defaults(func=_init)
    worlds = subparsers.add_parser("worlds", help="inspect the world library")
    commands = worlds.add_subparsers(dest="worlds_command", required=True)
    listing = commands.add_parser("list", help="list worlds newest first")
    listing.set_defaults(func=_list)
    export = commands.add_parser("export", help="write a world as a .mcworld for Minecraft")
    export.add_argument("world_id", metavar="ID")
    export.add_argument(
        "-o",
        "--output",
        type=Path,
        metavar="PATH",
        help="file or directory (default: ./<title>.mcworld)",
    )
    export.set_defaults(func=_export)
    toggle = commands.add_parser("cheats", help="set a world's allow-cheats toggle")
    toggle.add_argument("world_id", metavar="ID")
    toggle.add_argument("value", choices=("on", "off"))
    toggle.set_defaults(func=_cheats)


def _cheats(args, config) -> int:
    try:
        record = cheats.set_cheats(config, args.world_id, args.value == "on")
    except Exception as error:
        print(f"worlds cheats error: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    print(f"{record.id}\tcheats {'on' if record.cheats else 'off'}")
    return 0


def _init(args, config) -> int:
    print(startup.init_data(config).id)
    return 0


def _list(args, config) -> int:
    try:
        for world in WorldLibrary(config.app.data_dir).list():
            active = "\t(active)" if world.is_active else ""
            print(f"{world.id}\t{world.title}\t{world.created_at}{active}")
    except (OSError, ValueError) as error:
        print(f"worlds list error: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


def _export(args, config) -> int:
    """Write `-o` (a file, or a directory for `<title>.mcworld`), else ./<title>.mcworld."""
    try:
        output = args.output or Path()
        if output.is_dir():
            title = WorldLibrary(config.app.data_dir).metadata(args.world_id).title
            output = output / download_name(title)
        download.write_world(config, args.world_id, output)
    except (OSError, TimeoutError, ValueError) as error:
        print(f"worlds export error: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    print(output)
    return 0
