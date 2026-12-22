"""CLI build commands: `build`, `rerun --from` and `publish`."""

import os
import shutil
import sys
from argparse import Namespace
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from itertools import islice
from tempfile import TemporaryDirectory
from threading import Event, Thread
from typing import get_args

from mayacraft import paths
from mayacraft.config import FakeConfig
from mayacraft.jobs import queue
from mayacraft.jobs.events import EventBus, is_terminal
from mayacraft.jobs.store import Store
from mayacraft.models import Event as JobEvent
from mayacraft.models import JobRecord, SizeClass
from mayacraft.pipeline import llm, publish
from mayacraft.pipeline.job import STAGES
from mayacraft.server.docker import DockerController
from mayacraft.world.basemaps import BASEMAPS

FOLLOW_IDLE_S = 0.1
RERUN_INPUTS = {
    "plan": (),
    "design": (paths.BRIEF,),
    "run": (paths.BRIEF, paths.BUILD_SCRIPT),
    "check": (paths.BRIEF, paths.CANVAS),
    "export": (paths.BRIEF, paths.CANVAS),
}


REPLAY_STAGES = {
    "plan": ("plan", "design", "repair"),
    "design": ("design", "repair"),
    "run": ("repair",),
}


def _replay_responses(args, source_dir):
    if not args.reuse_llm:
        return None
    if args.start not in REPLAY_STAGES:
        raise ValueError(f"nothing to replay from {args.start}")
    pairs = llm.recorded_responses(source_dir / paths.LLM_DIR, REPLAY_STAGES[args.start])
    if not pairs and args.start != "run":
        raise ValueError(f"nothing to replay from {args.start}: no recorded responses")
    return pairs


def _rerun_event(source_id, start, stop, replay):
    message = f"rerun of {source_id} from {start}"
    data = {"source_job": source_id, "from": start, "to": stop}
    if replay is not None:
        message += f", reusing {len(replay)} recorded LLM responses"
        data.update(reuse_llm=True, responses=len(replay))
    return message, data


@contextmanager
def _replay_config(config, replay):
    if replay is None:
        yield config
        return
    with TemporaryDirectory(prefix="mayacraft-replay-") as directory:
        for k, (stage, response) in enumerate(replay, 1):
            with open(os.path.join(directory, f"{k}-{stage}.txt"), "w", encoding="utf-8") as target:
                target.write(response)
        yield replace(
            config,
            llm=replace(config.llm, provider="fake", fake=FakeConfig(responses_dir=directory)),
        )


def register(subparsers) -> None:
    build = subparsers.add_parser("build", help="build a world from a description")
    build.add_argument("text", metavar="TEXT")
    build.add_argument("--size", choices=get_args(SizeClass), default="medium")
    build.add_argument("--ground", choices=BASEMAPS, default="grass", metavar="BASEMAP")
    build.add_argument("--mode", choices=("new", "add"), default="new")
    build.add_argument("--no-publish", action="store_true")
    build.set_defaults(func=_build)
    rerun = subparsers.add_parser("rerun", help="resume a saved job from a stage")
    rerun.add_argument("job", metavar="JOB")
    rerun.add_argument("--from", dest="start", choices=STAGES, required=True, metavar="STAGE")
    rerun.add_argument("--to", dest="stop", choices=STAGES, metavar="STAGE")
    rerun.add_argument("--no-publish", action="store_true")
    rerun.add_argument(
        "--reuse-llm",
        action="store_true",
        help="replay the job's recorded LLM responses instead of calling the provider",
    )
    rerun.set_defaults(func=_rerun)
    activate = subparsers.add_parser("publish", help="activate a library world on the server")
    activate.add_argument("world_id", metavar="WORLD_ID")
    activate.set_defaults(func=_publish)


def _print_publish_event(stage, status, message, data) -> None:
    print(f"publish {status} {message}", flush=True)


def _publish(args, config) -> int:
    try:
        publish.activate(
            config,
            args.world_id,
            controller=DockerController(config),
            emit=_print_publish_event,
        )
    except Exception as error:
        print(f"publish failed: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    print(f"active world: {args.world_id}")
    return 0


def _open_store(config):
    config.app.data_dir.mkdir(parents=True, exist_ok=True)
    return Store(paths.db_path(config.app.data_dir))


def _build(args, config) -> int:
    with_store = _open_store(config)
    try:
        record = JobRecord(
            id=queue.new_job_id(),
            created_at=datetime.now(UTC).isoformat(),
            text=args.text,
            size_class=args.size,
            basemap=args.ground,
            mode=args.mode,
            provider=config.llm.provider,
            status="queued",
        )
        with_store.add_job(record)
        return _run(record, args, config, with_store, stop="export" if args.no_publish else None)
    finally:
        with_store.close()


def _rerun(args, config) -> int:
    try:
        source_dir = paths.job_dir(config.app.data_dir, args.job)
        stop = _rerun_stop(args)
        if not paths.db_path(config.app.data_dir).is_file():
            raise ValueError(f"unknown job: {args.job}")
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    store = Store(paths.db_path(config.app.data_dir))
    try:
        try:
            source = store.get_job(args.job)
            if source is None:
                raise ValueError(f"unknown job: {args.job}")
            if source.status not in ("done", "failed"):
                raise ValueError("source job is still in progress")
            replay = _replay_responses(args, source_dir)
            record = JobRecord(
                id=queue.new_job_id(),
                created_at=datetime.now(UTC).isoformat(),
                text=source.text,
                size_class=source.size_class,
                basemap=source.basemap,
                mode=source.mode,
                provider="fake" if replay is not None else config.llm.provider,
                status="queued",
                parent_world_id=source.parent_world_id,
            )
            destination = paths.job_dir(config.app.data_dir, record.id)
            with _copied_inputs(source_dir, destination, args.start):
                store.add_job(record)
        except (OSError, ValueError) as error:
            print(error, file=sys.stderr)
            return 2
        message, data = _rerun_event(source.id, args.start, stop, replay)
        EventBus(config.app.data_dir).publish(
            record.id,
            JobEvent(
                record.created_at,
                "queue",
                "progress",
                message,
                data,
            ),
        )
        print(f"rerun of {source.id} as {record.id}", flush=True)
        if replay is not None:
            print(f"reusing {len(replay)} recorded LLM responses from {source.id}", flush=True)
        run_args = Namespace(no_publish=stop != "publish")
        with _replay_config(config, replay) as run_config:
            return _run(record, run_args, run_config, store, start=args.start, stop=stop)
    finally:
        store.close()


def _rerun_stop(args):
    if args.start == "publish":
        raise ValueError("use `mayacraft publish <world-id>`")
    if args.no_publish and args.stop == "publish":
        raise ValueError("--to publish conflicts with --no-publish")
    stop = args.stop or ("export" if args.no_publish else "publish")
    if STAGES.index(args.start) > STAGES.index(stop):
        raise ValueError("stage range is reversed")
    return stop


@contextmanager
def _copied_inputs(source, destination, start):
    """Copy the stage's inputs into a new job dir; remove it again if the caller fails."""
    names = (*RERUN_INPUTS[start], *((paths.PREVIEW,) if start == "export" else ()))
    missing = [name for name in RERUN_INPUTS[start] if not (source / name).is_file()]
    if missing:
        raise ValueError(f"missing or invalid source artefacts: {', '.join(missing)}")
    destination.mkdir()
    try:
        for name in names:
            if (source / name).is_file():
                shutil.copy2(source / name, destination / name)
        yield
    except BaseException:
        shutil.rmtree(destination)
        raise


def _print_events(bus, job_id, finished, errors) -> None:
    sent = 0
    try:
        while True:
            final_pass = finished.is_set()
            following = bus.follow(job_id, timeout_s=FOLLOW_IDLE_S)
            try:
                for event in islice(following, sent, None):
                    print(f"{event.stage} {event.status} {event.message}", flush=True)
                    sent += 1
                    if is_terminal(event):
                        return
            finally:
                following.close()
            if final_pass:
                return
    except Exception as error:
        errors.append(error)


def _run(record, args, config, store, *, start="plan", stop=None) -> int:
    bus = EventBus(config.app.data_dir)
    finished, errors = Event(), []
    subscriber = Thread(target=_print_events, args=(bus, record.id, finished, errors), daemon=True)
    print(record.id, flush=True)
    subscriber.start()
    try:
        queue.run_record(
            record,
            config=config,
            bus=bus,
            store=store,
            controller=None if args.no_publish else DockerController(config),
            start=start,
            stop=stop,
        )
    except Exception as error:
        failed = store.get_job(record.id)
        print(failed.error if failed and failed.error else str(error), file=sys.stderr)
        return 1
    finally:
        finished.set()
        subscriber.join(timeout=2.0)
    if errors:
        print(f"could not read job events: {errors[0]}", file=sys.stderr)
        return 1
    return 0
