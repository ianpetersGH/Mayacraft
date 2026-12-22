"""Shared DOM helpers: the starter-world identity agrees with the backend."""

from pathlib import Path

from mayacraft import paths


def test_starter_id_matches_backend():
    source = (Path(__file__).resolve().parents[2] / "web/js/dom.js").read_text()
    assert f'const STARTER_WORLD_ID = "{paths.STARTER_WORLD_ID}";' in source
