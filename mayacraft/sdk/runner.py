"""Script runner: `python -m mayacraft.sdk.runner <job-dir>` runs build.py and saves canvas.npz."""

from __future__ import annotations

import json
import os
import resource
import runpy
import sys
from pathlib import Path

from mayacraft.paths import BRIEF, BUILD_SCRIPT, CANVAS
from mayacraft.sdk.canvas import Canvas


def run(job_dir: Path, memory_bytes: int) -> None:
    """Run build.py under an address-space limit and save canvas.npz."""
    if sys.platform == "darwin":
        print("Memory limit skipped: Darwin does not reliably support RLIMIT_AS", file=sys.stderr)
    else:
        _, hard = resource.getrlimit(resource.RLIMIT_AS)
        limit = memory_bytes if hard == resource.RLIM_INFINITY else min(memory_bytes, hard)
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    brief = json.loads((job_dir / BRIEF).read_text())
    footprint = brief["footprint"]
    canvas = Canvas(footprint["w"], footprint["d"], footprint["h"])
    module = runpy.run_path(str(job_dir / BUILD_SCRIPT))
    module["build"](canvas, brief)
    canvas.save(job_dir / CANVAS)


def main() -> None:
    """Run the job directory from argv using the MAYACRAFT_RUNNER_MEMORY_BYTES limit."""
    if len(sys.argv) != 2:
        raise SystemExit("usage: python -m mayacraft.sdk.runner <job-dir>")
    run(Path(sys.argv[1]).resolve(), int(os.environ["MAYACRAFT_RUNNER_MEMORY_BYTES"]))


if __name__ == "__main__":
    main()
