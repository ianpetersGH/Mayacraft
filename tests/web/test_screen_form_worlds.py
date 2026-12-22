"""Form screen worlds: the My worlds button and the add/change world picker."""

import json

from tests.web.test_screen_form import SCREEN_PRELUDE, run_ok

WORLDS = [
    {"id": "cat", "title": "Big Cat", "job_id": "cat", "is_active": True},
    {"id": "starter", "title": "Starter world", "job_id": "starter", "is_active": False},
    {"id": "pumpkin", "title": "Pumpkin", "job_id": "pumpkin", "is_active": False},
]


def test_add_mode_picks_a_world_and_sends_its_id(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + f"const WORLDS = {json.dumps(WORLDS)};\n"
        + r"""
const calls = fakeFetch(url => url === '/api/worlds' ? response(200, {worlds: WORLDS})
  : url === '/api/health' ? response(200, {active_world: 'cat'})
  : response(201, {job_id: 'added', position: 0}));
const {render} = await import('./form.js');
render(app, {}, nav);
await flush();
assert.equal(calls.filter(call => call.url === '/api/worlds').length, 0);
choose('mode', 'add');
await flush();
const picker = app.querySelector('#world');
assert.equal(picker.hidden, false);
const options = byTag(picker, 'label').map(node => node.textContent);
assert.deepEqual(options, ['Big Cat (playing now)', 'Starter world', 'Pumpkin']);
assert.equal(byTag(picker, 'img').length, 2);
assert.equal(selected(app).parent_world_id, 'cat');
app.querySelector('#text').value = 'a slide';
await Promise.all(dispatch(app.querySelector('#build-form'), 'submit'));
let body = JSON.parse(calls.at(-1).options.body);
assert.deepEqual(body, {text: 'a slide', size_class: 'medium', mode: 'add',
  parent_world_id: 'cat'});
choose('parent_world_id', 'pumpkin');
await Promise.all(dispatch(app.querySelector('#build-form'), 'submit'));
assert.equal(JSON.parse(calls.at(-1).options.body).parent_world_id, 'pumpkin');
choose('mode', 'new');
assert.equal(picker.hidden, true);
choose('mode', 'add');
await flush();
assert.equal(calls.filter(call => call.url === '/api/worlds').length, 1);
assert.equal(picker.hidden, false);
""",
    )


def test_world_list_failure_still_adds_to_the_playing_world(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const calls = fakeFetch(url => url === '/api/worlds' ? response(500, 'down')
  : url === '/api/health' ? response(200, {active_world: 'cat'})
  : response(201, {job_id: 'added', position: 0}));
const {render} = await import('./form.js');
render(app, {}, nav);
await flush();
choose('mode', 'add');
await flush();
assert.equal(app.querySelector('#world').hidden, true);
app.querySelector('#text').value = 'a slide';
await Promise.all(dispatch(app.querySelector('#build-form'), 'submit'));
assert.deepEqual(JSON.parse(calls.at(-1).options.body),
  {text: 'a slide', size_class: 'medium', mode: 'add'});
""",
    )


def test_my_worlds_button_shows_the_gallery(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const {render} = await import('./form.js');
render(app, {}, nav);
const worlds = app.querySelector('#worlds-button');
assert.equal(worlds.textContent, 'My worlds');
assert.equal(worlds.type, 'button');
dispatch(worlds, 'click');
assert.deepEqual(shown, [['gallery', undefined]]);
leave();
""",
    )


def test_change_mode_offers_only_built_worlds_and_sends_the_change(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + f"const WORLDS = {json.dumps(WORLDS)};\n"
        + r"""
const calls = fakeFetch(url => url === '/api/worlds' ? response(200, {worlds: WORLDS})
  : url === '/api/health' ? response(200, {active_world: 'cat'})
  : response(201, {job_id: 'changed', position: 0}));
const {render} = await import('./form.js');
render(app, {}, nav);
await flush();
assert.equal(app.querySelector('#mode-change').disabled, false);
choose('mode', 'change');
await flush();
assert.equal(app.querySelector('#size-class').hidden, true);
assert.equal(app.querySelector('#basemap').hidden, true);
assert.equal(byTag(app, 'label')[0].textContent, 'What should change?');
const picker = app.querySelector('#world');
const visible = byTag(picker, 'label').filter(node => !node.hidden).map(node => node.textContent);
assert.deepEqual(visible, ['Big Cat (playing now)', 'Pumpkin']);
app.querySelector('#text').value = 'make the head bigger';
await Promise.all(dispatch(app.querySelector('#build-form'), 'submit'));
assert.deepEqual(JSON.parse(calls.at(-1).options.body), {text: 'make the head bigger',
  size_class: 'medium', mode: 'change', parent_world_id: 'cat'});
choose('mode', 'add');
assert.equal(byTag(picker, 'label').filter(node => !node.hidden).length, 3);
assert.equal(byTag(app, 'label')[0].textContent, 'Tell me what to build.');
assert.equal(app.querySelector('#size-class').hidden, false);
""",
    )
