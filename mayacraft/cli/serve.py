"""CLI serve command: runs the web app under uvicorn."""

from contextlib import closing

import uvicorn

from mayacraft import paths
from mayacraft.api import app
from mayacraft.jobs import queue, startup
from mayacraft.jobs.events import EventBus
from mayacraft.jobs.store import Store
from mayacraft.server.docker import DockerController


def register(subparsers) -> None:
    parser = subparsers.add_parser("serve", help="run the web app")
    parser.add_argument("--port", type=int, metavar="N")
    parser.set_defaults(func=_serve)


def _serve(args, config) -> int:
    data_dir = config.app.data_dir
    paths.jobs_dir(data_dir).mkdir(parents=True, exist_ok=True)
    with closing(Store(paths.db_path(data_dir))) as store:
        bus = EventBus(config.app.data_dir)
        controller = DockerController(config)
        worker = queue.BuildQueue(store, bus, config=config, controller=controller)
        try:
            for action in startup.reconcile(config, store, bus, controller=controller):
                print(f"startup: {action}", flush=True)
            startup.init_data(config)
            controller.welcome.watch()
            worker.start()
            application = app.create_app(
                config, store=store, bus=bus, queue=worker, controller=controller
            )
            uvicorn.run(application, host="0.0.0.0", port=args.port or config.app.port)
        finally:
            worker.stop()
            controller.welcome.close()
    return 0
