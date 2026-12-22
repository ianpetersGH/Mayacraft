"""CLI eval commands: `eval run` and `eval gallery`."""

import argparse
import sys
from pathlib import Path

from mayacraft.config import Config, load_config
from mayacraft.evals import gallery, run


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("eval", help="run evaluations and review their results")
    commands = parser.add_subparsers(dest="eval_command", required=True)

    runner = commands.add_parser("run", help="run evaluation prompts")
    runner.add_argument("--prompts", type=Path, default=Path("evals/prompts.yaml"), metavar="PATH")
    runner.add_argument("--out", type=Path, default=Path("evals/out"), metavar="PATH")
    runner.add_argument("--subset", nargs="+", action="extend", default=[], metavar="S")
    runner.add_argument("--jobs", type=int, default=1, metavar="N")
    runner.add_argument("--max-seconds", type=int, default=7200, metavar="N")
    runner.add_argument("--live", action="store_true", help="allow a configured live provider")
    runner.set_defaults(func=_run)

    review = commands.add_parser("gallery", help="render an evaluation gallery")
    review.add_argument("run_dir", type=Path, metavar="RUN_DIR")
    review.set_defaults(func=_render)


def _run(args: argparse.Namespace, config: Config) -> int:
    if args.config is not None and not args.live:
        if config.llm.provider != "fake" or load_config(args.config, env={}).llm.provider != "fake":
            print("live evals need --live and separate approval", file=sys.stderr)
            return 2
    return run.run_cli(
        args.config, args.prompts, args.out, args.subset, args.jobs, args.max_seconds
    )


def _render(args: argparse.Namespace, config: Config) -> int:
    try:
        output = gallery.write_gallery(args.run_dir)
    except (OSError, ValueError) as error:
        print(f"eval gallery error: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    print(output)
    return 0
