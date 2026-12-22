"""Shared isolated CLI configuration for build commands and recorded-response replay."""

import json
import os
from pathlib import Path

import pytest

from mayacraft.cli import build


@pytest.fixture
def cli_config(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith("MAYACRAFT_"):
            monkeypatch.delenv(name)
    data = tmp_path / "nested/data"
    config = tmp_path / "config.toml"
    responses = Path(__file__).parents[1] / "fixtures/jobs/castle/llm"
    config.write_text(
        f"[app]\ndata_dir = {json.dumps(str(data))}\n"
        f'[llm]\nprovider = "fake"\n[llm.fake]\nresponses_dir = {json.dumps(str(responses))}\n'
    )
    monkeypatch.setattr(build.queue, "new_job_id", lambda: "cli-castle")
    return ["--config", str(config)], data
