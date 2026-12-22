"""Done and gallery screens: completed builds, world listing and navigation."""

import json
import re
from pathlib import Path

import pytest

from tests.web.node_harness import run_ok

WEB = Path(__file__).resolve().parents[2] / "web"


SCREEN_PRELUDE = r"""
import assert from 'node:assert/strict';
import {FakeEventSource, byTag, dispatch, fakeFetch, find, flush, response} from './harness.js';
const app = document.querySelector('#app');
const created_at = '2026-10-05T12:00:00Z';
const shown = [];
let active = true;
const leaves = [];
const nav = {show: (name, params) => { shown.push([name, params]); },
  active: () => active, onLeave: fn => leaves.push(fn)};
const leave = () => { active = false; leaves.splice(0).forEach(fn => fn());
  app.replaceChildren('New screen'); };
const deferred = () => { let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return {promise, resolve, reject}; };
const button = caption =>
  find(app, node => node.tagName === 'BUTTON' && node.textContent === caption);
const status = () => find(app, node => node.getAttribute('role') === 'status');
"""


def test_done_placeholder_renders_text_and_navigates(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const done = await import('./done.js');
done.render(app, {jobId: 'j'}, nav);
assert.equal(byTag(app, 'h1')[0].textContent, 'Your world is ready!');
dispatch(button('See all your worlds'), 'click');
assert.deepEqual(shown.at(-1), ['gallery', undefined]);
dispatch(button('Build something new'), 'click');
assert.deepEqual(shown.at(-1), ['form', undefined]);
""",
    )


def test_gallery_placeholder_renders_text_and_navigates(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const gallery = await import('./gallery.js');
const worlds = [
  {created_at, id: 'w1', title: '<b>Pink castle</b>', is_active: true},
  {created_at, id: 'w2', title: 'Boat', is_active: false},
];
const calls = fakeFetch(() => response(200, {worlds}));
app.replaceChildren();
await gallery.render(app, {}, nav);
assert.equal(calls[0].url, '/api/worlds');
const items = byTag(app.querySelector('#worlds'), 'li');
assert.deepEqual(items.map(item => item.children[0].textContent), ['<b>Pink castle</b>', 'Boat']);
assert.deepEqual(items.map(item => item.querySelectorAll('.badge').length), [1, 0]);
assert.equal(items[0].querySelector('.badge').textContent, 'Playing now');
assert.equal(items[0].querySelector('.play').href, '/api/server/join');
assert.equal(items[1].querySelector('.play'), null);
dispatch(button('Build something new'), 'click');
assert.deepEqual(shown.at(-1), ['form', undefined]);

fakeFetch(() => response(200, {worlds: []}));
app.replaceChildren();
await gallery.render(app, {}, nav);
assert.equal(status().textContent, 'No worlds yet.');
fakeFetch(() => response(503, '<i>down</i>'));
app.replaceChildren();
await gallery.render(app, {}, nav);
assert.match(status().textContent, /<i>down<\/i>/);
await flush();
""",
    )


@pytest.mark.parametrize(
    ("details", "http_status", "expected"),
    [
        ({"job": {"title": "Pink castle"}}, 200, "Pink castle is ready!"),
        (
            {"job": {"title": "<img src=x onerror=alert(1)>"}},
            200,
            "<img src=x onerror=alert(1)> is ready!",
        ),
        ({"job": {}}, 200, "Your world is ready!"),
        ({"job": {"title": ""}}, 200, "Your world is ready!"),
        ({}, 200, "Your world is ready!"),
        ({"error": "down"}, 503, "Your world is ready!"),
    ],
)
def test_done_details_preview_and_join(node, details, http_status, expected):
    run_ok(
        node,
        SCREEN_PRELUDE
        + f"const details = {json.dumps(details)}; const httpStatus = {http_status};"
        + f"const expected = {json.dumps(expected)};"
        + r"""
const {render} = await import('./done.js');
const calls = fakeFetch(() => response(httpStatus, details));
const rendering = render(app, {jobId: 'job /?#☃'}, nav);
assert.equal(typeof rendering.then, 'function');
await rendering;
assert.deepEqual(calls.map(call => call.url), ['/api/builds/job%20%2F%3F%23%E2%98%83']);
assert.equal(byTag(app, 'h1')[0].textContent, expected);
const images = byTag(app, 'img');
assert.equal(images.length, 1);
assert.equal(images[0].src, '/api/builds/job%20%2F%3F%23%E2%98%83/preview.png');
assert.equal(images[0].alt, 'Your new world');
assert.equal(byTag(app, 'p')[0].textContent,
  'Or open Minecraft → Play → Servers → Home.');
assert.equal(byTag(app, 'h1')[0].children.length, 0);
assert.equal(FakeEventSource.instances.length, 0);
""",
    )


def test_gallery_cards_and_inclusive_sizes(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const {render} = await import('./gallery.js');
const bounds = [
  {min: [0, -40, 0], max: [31, -23, 23]}, {min: [5, 0, 5], max: [5, 0, 5]},
  null,
];
const worlds = bounds.map((bbox, i) => ({id: `w${i}`, title: '<b>World</b>',
  created_at: '2026-10-05T13:14:15Z', bbox, is_active: i === 0,
  job_id: i === 1 ? 'job /?#' : null}));
const calls = fakeFetch(() => response(200, {worlds}));
await render(app, {}, nav);
const cards = byTag(app.querySelector('#worlds'), 'li');
assert.equal(cards.length, worlds.length);
assert.deepEqual(calls.map(call => call.url), ['/api/worlds']);
assert.deepEqual(cards.map(card => card.querySelector('.size').textContent),
  ['32 × 24 blocks, 18 high', '1 × 1 blocks, 1 high', 'Size unknown']);
assert.equal(cards[0].querySelector('.badge').textContent, 'Playing now');
assert.equal(byTag(cards[0], 'button').length, 1); // cheats toggle, no load button
assert.equal(byTag(app, 'img').length, 1);
assert.equal(byTag(app, 'img')[0].src, '/api/builds/job%20%2F%3F%23/preview.png');
for (const card of cards) {
  assert.equal(card.children[0].textContent, '<b>World</b>');
  assert.equal(card.children[0].children.length, 0);
  assert.equal(card.querySelector('.date').textContent, '2026-10-05');
  assert.equal(card.querySelector('.date').children.length, 0);
}
""",
    )


def test_gallery_load_success_busy_buttons_and_disposal(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const {render} = await import('./gallery.js');
const activation = deferred(), reload = deferred();
const worlds = [{created_at, id: 'w /?#', title: '<b>Castle</b>', is_active: false},
  {created_at, id: 'w2', title: 'Boat', is_active: false}];
let reads = 0;
const calls = fakeFetch((url, options) => options.method === 'POST' ? activation.promise :
  (++reads === 1 ? response(200, {worlds}) : reload.promise));
await render(app, {}, nav);
const oldList = app.querySelector('#worlds');
const loads = byTag(oldList, 'button');
const loading = dispatch(loads[0], 'click')[0];
assert.ok(loads.every(button => button.disabled));
assert.equal(button('Build something new').disabled, false);
dispatch(loads[1], 'click');
assert.equal(calls.length, 2);
assert.equal(calls[1].url, '/api/worlds/w%20%2F%3F%23/activate');
assert.equal(calls[1].options.method, 'POST');
activation.resolve(response(200, {active_world: 'w /?#'}));
await flush();
assert.ok(loads.every(button => button.disabled));
assert.equal(calls.length, 3);
reload.resolve(response(200, {worlds: worlds.map((world, i) => ({...world, is_active: i === 0}))}));
await loading;
assert.equal(status().textContent, 'Now playing: <b>Castle</b>');
assert.equal(status().children.length, 0);
assert.equal(oldList.children[0].querySelector('.badge').textContent, 'Playing now');
assert.equal(oldList.children[0].querySelector('.play').href, '/api/server/join');
assert.equal(oldList.children[0].querySelector('.play').hidden, false);
assert.equal(oldList.children[1].querySelector('.play'), null);
const newLoads = byTag(oldList, 'button')
  .filter(button => button.textContent === 'Load this world');
assert.equal(newLoads.length, 1);
assert.equal(newLoads[0].disabled, false);
assert.equal(calls.length, 3);
""",
    )


@pytest.mark.parametrize(
    ("http_status", "message"),
    [
        (503, "The server is busy. Try again in a moment."),
        (404, "That world is missing."),
        (500, "Could not load that world."),
        (0, "Could not load that world."),
    ],
)
def test_gallery_load_errors_reenable_buttons(node, http_status, message):
    run_ok(
        node,
        SCREEN_PRELUDE
        + f"const httpStatus = {http_status}, message = {json.dumps(message)};"
        + r"""
const {render} = await import('./gallery.js');
const pending = deferred();
const calls = fakeFetch((url, options) => options.method === 'POST' ? pending.promise :
  response(200, {worlds: [{created_at, id: 'a'}, {created_at, id: 'b'}]}));
await render(app, {}, nav);
const loads = byTag(app.querySelector('#worlds'), 'button');
const loading = dispatch(loads[0], 'click')[0];
assert.ok(loads.every(button => button.disabled));
if (httpStatus) pending.resolve(response(httpStatus, '<img src=x>'));
else pending.reject(new Error('network unavailable'));
await loading;
assert.equal(status().textContent, message);
assert.ok(loads.every(button => !button.disabled));
assert.equal(calls.length, 2);
""",
    )


@pytest.mark.parametrize("phase", ["done", "gallery", "activate", "reload"])
@pytest.mark.parametrize("fails", [False, True])
def test_stale_completions_touch_neither_root_nor_detached_dom(node, phase, fails):
    run_ok(
        node,
        SCREEN_PRELUDE
        + f"const phase = {json.dumps(phase)}, fails = {json.dumps(fails)};"
        + r"""
const pending = deferred();
const world = {created_at, id: 'w', title: 'Castle', is_active: false};
let reads = 0;
const calls = fakeFetch((url, options) => {
  if (phase === 'done' || phase === 'gallery') return pending.promise;
  if (options.method === 'POST') return phase === 'activate' ? pending.promise :
    response(200, {active_world: 'w'});
  return ++reads === 1 ? response(200, {worlds: [world]}) : pending.promise;
});
const {render} = await import(phase === 'done' ? './done.js' : './gallery.js');
let completion = render(app, {jobId: 'j'}, nav);
if (phase === 'activate' || phase === 'reload') {
  await completion;
  completion = dispatch(button('Load this world'), 'click')[0];
  await flush();
}
const heading = byTag(app, 'h1')[0], oldStatus = status();
const headingText = heading.textContent, statusText = oldStatus?.textContent;
const oldList = app.querySelector('#worlds'), oldCards = oldList?.children.slice();
const oldLoads = oldList ? byTag(oldList, 'button') : [];
const fetchCount = calls.length;
leave();
if (fails) pending.reject(new Error('late failure'));
else pending.resolve(response(200, {job: {title: 'Late title'}, worlds: [world]}));
await completion;
assert.equal(app.textContent, 'New screen');
assert.equal(app.childNodes.length, 1);
assert.deepEqual(shown, []);
assert.equal(heading.textContent, headingText);
if (oldStatus) assert.equal(oldStatus.textContent, statusText);
if (oldList) assert.deepEqual(oldList.children, oldCards);
assert.ok(oldLoads.every(button => button.disabled));
assert.equal(calls.length, fetchCount);
""",
    )


@pytest.mark.parametrize("screen", ["done", "gallery"])
def test_screen_css_uses_tokens_and_scoped_selectors(screen):
    css = (WEB / "css" / f"{screen}.css").read_text()
    assert "var(--" in css
    selectors = re.findall(r"(?:^|})\s*([^{}]+)\{", re.sub(r"/\*.*?\*/", "", css, flags=re.S))
    assert selectors
    assert all(
        selector.strip().startswith(f".screen-{screen} ")
        for block in selectors
        for selector in block.split(",")
    )


def test_gallery_thumbnails_from_real_starter_metadata(node, tmp_path):
    from mayacraft import paths
    from mayacraft.models import WorldRecord
    from mayacraft.world.library import WorldLibrary

    class FakeExporter:
        def new_world(self, directory, *, basemap, level_name, spawn):
            directory.mkdir()
            (directory / paths.LEVEL_DAT).write_bytes(b"fake level")
            (directory / paths.LEVEL_NAME).write_text(level_name)

    library = WorldLibrary(tmp_path)
    library.ensure_starter(exporter=FakeExporter())
    starter = next(record.to_dict() for record in library.list() if record.id == "starter")
    assert starter["job_id"] == "starter"
    worlds = [starter] + [
        WorldRecord(
            id=world_id,
            created_at=starter["created_at"],
            title=title,
            path=f"worlds/library/{world_id}",
            job_id=job_id,
        ).to_dict()
        for world_id, title, job_id in [
            ("built", "Castle", "20261005120000-a1b2c3d4"),
            ("encoded", "Boat", "job /?#"),
        ]
    ]
    run_ok(
        node,
        SCREEN_PRELUDE
        + f"const worlds = {json.dumps(worlds)};"
        + r"""
const {render} = await import('./gallery.js');
const calls = fakeFetch(() => response(200, {worlds}));
await render(app, {}, nav);
const cards = byTag(app.querySelector('#worlds'), 'li');
assert.equal(cards.length, 3);
assert.equal(worlds[0].job_id, 'starter');
assert.equal(byTag(cards[0], 'img').length, 0);
assert.equal(cards[0].querySelector('.size').textContent, '1 × 1 blocks, 1 high');
assert.equal(cards[0].querySelector('.badge').textContent, 'Playing now');
assert.equal(byTag(cards[1], 'img').length, 1);
assert.equal(byTag(cards[1], 'img')[0].src,
  '/api/builds/20261005120000-a1b2c3d4/preview.png');
assert.equal(byTag(cards[1], 'img')[0].alt, worlds[1].title);
assert.equal(byTag(cards[2], 'img').length, 1);
assert.equal(byTag(cards[2], 'img')[0].src, '/api/builds/job%20%2F%3F%23/preview.png');
assert.equal(byTag(cards[2], 'img')[0].alt, worlds[2].title);
assert.equal(byTag(app, 'img').length, 2);
assert.deepEqual(calls.map(call => call.url), ['/api/worlds']);
""",
    )


@pytest.mark.parametrize(
    ("job_id", "world_id", "has_image"),
    [
        (None, "null", False),
        ("", "empty", False),
        ("starter", "other", False),
        ("actual-job", "starter", True),
    ],
)
def test_gallery_thumbnail_rule_depends_only_on_job_id(node, job_id, world_id, has_image):
    world = {
        "created_at": "2026-10-05T12:00:00Z",
        "id": world_id,
        "job_id": job_id,
        "title": "World",
    }
    run_ok(
        node,
        SCREEN_PRELUDE
        + f"const worlds = [{json.dumps(world)}], hasImage = {json.dumps(has_image)};"
        + r"""
const {render} = await import('./gallery.js');
const calls = fakeFetch(() => response(200, {worlds}));
await render(app, {}, nav);
const cards = byTag(app.querySelector('#worlds'), 'li');
assert.equal(cards.length, 1);
const images = byTag(cards[0], 'img');
assert.equal(images.length, hasImage ? 1 : 0);
if (hasImage) assert.equal(images[0].src, '/api/builds/actual-job/preview.png');
assert.deepEqual(calls.map(call => call.url), ['/api/worlds']);
""",
    )


def test_done_kicked_out_line_follows_join_line(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const {render} = await import('./done.js');
fakeFetch(() => response(200, {job: {title: 'Pink castle'}}));
await render(app, {jobId: 'j'}, nav);
assert.deepEqual(app.children.map(child => child.tagName), ['H1', 'IMG', 'A', 'P', 'P', 'DIV']);
const [join, kicked] = byTag(app, 'p');
assert.equal(join.textContent, 'Or open Minecraft → Play → Servers → Home.');
assert.equal(kicked.textContent, 'If you got kicked out, wait a few seconds and join again.');
assert.equal(kicked.className, '');
assert.equal(kicked.children.length, 0);
assert.equal(join.children.length, 0);
""",
    )


def test_gallery_dates_keep_the_server_calendar_date(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const {render} = await import('./gallery.js');
const worlds = [
  {id: 'one', title: 'One', created_at: '2026-10-05T00:15:00+14:00'},
  {id: 'two', title: 'Two', created_at: '2026-12-31T23:15:00-12:00'},
];
fakeFetch(() => response(200, {worlds}));
await render(app, {}, nav);
const dates = byTag(app.querySelector('#worlds'), 'li').map(card => card.querySelector('.date'));
assert.deepEqual(dates.map(date => date.textContent), ['2026-10-05', '2026-12-31']);
""",
    )
