"""Server lock tests: host process exclusion, thread exclusion, nesting and release."""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from mayacraft.server.base import server_lock


def _take(path):
    with server_lock(0.02, path):
        return True


def test_lock_serializes_threads_and_releases(tmp_path):
    """One shared thread guard across callers. Example: `with server_lock(path=path): ...`."""
    path = tmp_path / "server.lock"
    with ThreadPoolExecutor(max_workers=1) as pool:
        with server_lock(path=path), server_lock(path=path):
            with pytest.raises(TimeoutError):
                pool.submit(_take, path).result(timeout=1)
        assert pool.submit(_take, path).result(timeout=1)
    with pytest.raises(RuntimeError), server_lock(path=path):
        raise RuntimeError("fixture")
    assert _take(path)


def test_lock_serializes_processes(tmp_path):
    """Independent interpreters respect flock. Example: `with server_lock(path=path): ...`."""
    path = tmp_path / "server.lock"
    script = (
        "import sys\nfrom pathlib import Path\nfrom mayacraft.server.base import server_lock\n"
        "try:\n with server_lock(.02, Path(sys.argv[1])): pass\n"
        "except TimeoutError:\n sys.exit(7)\n"
    )
    with server_lock(path=path):
        result = subprocess.run([sys.executable, "-c", script, str(path)], check=False)
        assert result.returncode == 7
    result = subprocess.run([sys.executable, "-c", script, str(path)], check=False)
    assert result.returncode == 0
