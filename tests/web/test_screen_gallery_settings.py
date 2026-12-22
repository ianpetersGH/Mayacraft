"""Gallery and form for worlds made on the New world screen: settings line, map, entry, add."""

import json
import re

from tests.web.test_screen_done_gallery import SCREEN_PRELUDE, WEB, run_ok
from tests.web.test_screen_form import SCREEN_PRELUDE as FORM_PRELUDE

WORLDS = [
    {"created_at": "2026-10-05T12:00:00Z",
     "id": "wild", "title": "Wild", "job_id": None, "is_active": True, "bbox": None,
     "basemap": "natural", "bedrock_version": "1.26.52.3", "preview": True,
     "settings": {"seed": "-1718501946501227358", "game_mode": "survival", "difficulty": "easy"}},
    {"created_at": "2026-10-05T12:00:00Z",
     "id": "flat", "title": "Flat", "job_id": None, "is_active": False, "bbox": None,
     "basemap": "sand", "settings": {"seed": None, "game_mode": "creative",
     "difficulty": "peaceful"}},
    {"created_at": "2026-10-05T12:00:00Z",
     "id": "cat", "title": "Cat", "job_id": "cat", "is_active": False,
     "bbox": {"min": [0, 0, 0], "max": [1, 1, 1]}, "basemap": "grass", "settings": None},
]  # fmt: skip


def test_gallery_shows_settings_and_makes_a_new_world(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + f"const WORLDS = {json.dumps(WORLDS)};\n"
        + r"""
fakeFetch(() => response(200, {worlds: WORLDS}));
const {render} = await import('./gallery.js');
await render(app, {}, nav);
const items = byTag(app.querySelector('#worlds'), 'li');
const line = (item, kind) => item.querySelectorAll(`.${kind}`).map(node => node.textContent);
assert.deepEqual(items.map(item => line(item, 'settings')), [
  ['Natural, seed -1718501946501227358 · Survival · Easy · Bedrock 1.26.52.3'],
  ['Flat sand · Creative · Peaceful'], [],
]);
assert.deepEqual(items.map(item => line(item, 'size')), [[], [], ['2 × 2 blocks, 2 high']]);
assert.deepEqual(items.map(item => byTag(item, 'img').map(img => img.src)),
  [['/api/worlds/wild/preview.png'], [], ['/api/builds/cat/preview.png']]);
dispatch(button('Make a new world'), 'click');
assert.deepEqual(shown.at(-1), ['newworld', undefined]);
""",
    )


def test_form_opens_new_world_and_adds_into_any_world(node):
    run_ok(
        node,
        FORM_PRELUDE
        + f"const WORLDS = {json.dumps(WORLDS)};\n"
        + r"""
fakeFetch(url => url === '/api/worlds' ? response(200, {worlds: WORLDS})
  : response(200, {active_world: 'wild'}));
const {render} = await import('./form.js');
render(app, {}, nav);
await flush();
choose('mode', 'add');
await flush();
const picker = app.querySelector('#world');
const offered = byTag(picker, 'label').filter(node => !node.hidden).map(node => node.textContent);
assert.deepEqual(offered, ['Wild (playing now)', 'Flat', 'Cat']);
assert.equal(selected(app).parent_world_id, 'wild');
dispatch(app.querySelector('#new-world-button'), 'click');
assert.deepEqual(shown.at(-1), ['newworld', undefined]);
""",
    )


def test_new_world_css_uses_tokens_and_scoped_selectors():
    css = (WEB / "css" / "newworld.css").read_text()
    assert "var(--" in css
    selectors = re.findall(r"(?:^|})\s*([^{}]+)\{", re.sub(r"/\*.*?\*/", "", css, flags=re.S))
    assert selectors
    assert all(
        selector.strip().startswith(".screen-newworld ")
        for block in selectors
        for selector in block.split(",")
    )
