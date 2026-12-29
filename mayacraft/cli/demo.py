"""CLI demo command: the web app on this computer with recorded builds, no LLM or Minecraft."""

import json
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from mayacraft import paths
from mayacraft.api import app
from mayacraft.config import Config, FakeConfig
from mayacraft.jobs import queue, startup
from mayacraft.jobs.events import EventBus
from mayacraft.jobs.store import Store
from mayacraft.models import JobRecord
from mayacraft.server.demo import DemoController

ROOT = Path(__file__).resolve().parents[2]
CASTLE = ROOT / "examples" / "pink-castle"  # what every build in the demo makes
PROMPT_EXAMPLES = ROOT / "prompts" / "examples"  # the other worlds in the demo's gallery
REPLY_DELAY_S = 2  # long enough to watch the progress screen tick


def register(subparsers) -> None:
    parser = subparsers.add_parser("demo", help="try the web app with recorded builds")
    parser.add_argument("--port", type=int, metavar="N")
    parser.set_defaults(func=_demo)


def record_replies(example: Path, into: Path) -> dict:
    """Write an example's brief.json and build.py as the fake provider's two replies.

    Returns the brief, titled after the folder: `pink-castle` -> "Pink Castle".
    """
    brief = json.loads((example / "brief.json").read_text(encoding="utf-8"))
    request = brief["title"]
    brief["title"] = example.name.replace("-", " ").title()
    script = (example / "build.py").read_text(encoding="utf-8")
    into.mkdir(parents=True, exist_ok=True)
    (into / "1-plan.json").write_text(json.dumps(brief), encoding="utf-8")
    (into / "2-design.md").write_text(f"```python\n{script}```\n", encoding="utf-8")
    return {**brief, "request": request}


def _replaying(config: Config, replies: Path, delay_s: int = 0) -> Config:
    fake = FakeConfig(responses_dir=str(replies), delay_s=delay_s)
    return replace(config, llm=replace(config.llm, provider="fake", fake=fake))


def fill_gallery(config: Config, store: Store, bus: EventBus, replies: Path) -> list[str]:
    """Build each prompt example into the library once, unopened; returns the new titles."""
    if store.list_jobs():
        return []
    titles = []
    for example in sorted(PROMPT_EXAMPLES.iterdir()):
        if not (example / "build.py").is_file():
            continue
        brief = record_replies(example, replies / example.name)
        record = JobRecord(
            id=queue.new_job_id(),
            created_at=datetime.now(UTC).isoformat(timespec="microseconds"),
            text=brief["request"],
            size_class=brief["size_class"],
            basemap=brief["basemap"],
            mode="new",
            provider="fake",
            status="queued",
        )
        store.add_job(record)
        run_config = _replaying(config, replies / example.name)
        queue.run_record(record, config=run_config, bus=bus, store=store, stop="export")
        titles.append(brief["title"])
    return titles


def _demo(args, config) -> int:
    port = args.port or config.app.port
    data_dir = config.app.data_dir / "demo"  # never the data of a real install
    config = replace(config, app=replace(config.app, data_dir=data_dir))
    paths.jobs_dir(data_dir).mkdir(parents=True, exist_ok=True)
    with (
        TemporaryDirectory(prefix="mayacraft-demo-") as scratch,
        closing(Store(paths.db_path(data_dir))) as store,
    ):
        replies = Path(scratch)
        bus = EventBus(data_dir)
        controller = DemoController(config)
        startup.reconcile(config, store, bus)
        startup.init_data(config)
        for title in fill_gallery(config, store, bus, replies):
            print(f"demo: added {title} to My worlds", flush=True)
        record_replies(CASTLE, replies / "build")
        building = _replaying(config, replies / "build", REPLY_DELAY_S)
        worker = queue.BuildQueue(store, bus, config=building, controller=controller)
        worker.start()
        try:
            application = app.create_app(
                building, store=store, bus=bus, queue=worker, controller=controller
            )
            print(
                f"\nMayacraft demo: open http://127.0.0.1:{port}\n"
                "Whatever you type, the demo replays one recorded build: a pink castle.\n"
                "No LLM is called and there is no Minecraft server to join. Ctrl+C stops it.\n",
                flush=True,
            )
            uvicorn.run(application, host="127.0.0.1", port=port, log_level="warning")
        finally:
            worker.stop()
    return 0
