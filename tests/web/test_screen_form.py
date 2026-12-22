"""Form screen: radio choices, submissions and lifecycle-safe completions."""

import json
from pathlib import Path

import pytest

from tests.web import node_harness as harness
from tests.web.node_harness import run_ok

WEB = Path(__file__).resolve().parents[2] / "web"


SCREEN_PRELUDE = r"""
import assert from 'node:assert/strict';
import {FakeEventSource, byTag, dispatch, fakeFetch, find, flush, response,
  installFakeTimers} from './harness.js';
const clock = installFakeTimers();
const app = document.querySelector('#app');
const shown = [];
let active = true;
const leaves = [];
const nav = {show: (name, params) => { shown.push([name, params]); },
  active: () => active, onLeave: fn => leaves.push(fn)};
const leave = () => { active = false; leaves.splice(0).forEach(fn => fn()); };
fakeFetch(() => response(200, {active_world: 'world-1'}));
const selected = root => Object.fromEntries(byTag(root, 'input')
  .filter(input => input.checked).map(input => [input.name, input.value]));
const choose = (name, value) => {
  const inputs = byTag(app, 'input').filter(input => input.name === name);
  inputs.forEach(input => { input.checked = input.value === value; });
  dispatch(inputs.find(input => input.checked), 'change');
};
const button = caption =>
  find(app, node => node.tagName === 'BUTTON' && node.textContent === caption);
const status = () => find(app, node => node.getAttribute('role') === 'status');
"""


def test_form_placeholder_defaults_submit_and_navigation(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const {render} = await import('./form.js');
render(app, {}, nav);
const [form] = byTag(app, 'form');
const text = app.querySelector('#text');
assert.equal(text.tagName, 'TEXTAREA');
assert.equal(text.rows, 6);
assert.equal(text.maxLength, 2000);
assert.equal(text.required, true);
const values = selected(form);
assert.deepEqual(values, {size_class: 'medium', basemap: 'grass', mode: 'new'});
text.value = '<img src=x onerror=alert(1)>';
choose('basemap', 'snow');
let calls = fakeFetch(() => response(201, {job_id: 'job/1', position: 4}));
await Promise.all(dispatch(form, 'submit'));
assert.equal(calls[0].url, '/api/builds');
assert.deepEqual(JSON.parse(calls[0].options.body), {text: text.value, size_class: 'medium',
  basemap: 'snow', mode: 'new'});
assert.deepEqual(shown, [['progress', {jobId: 'job/1', position: 4}]]);
assert.equal(FakeEventSource.instances.length, 0);
fakeFetch(() => response(422, '<b>too long</b>'));
await Promise.all(dispatch(form, 'submit'));
assert.equal(shown.length, 1);
const error = app.querySelector('#error');
assert.equal(error.textContent, 'POST /api/builds failed (422): <b>too long</b>');
assert.equal(error.children.length, 0);
assert.equal(app.querySelector('#build-button').disabled, false);
""",
    )


FORM_SUMMARY = r"""
import {byTag, fakeFetch, response, installFakeTimers} from './harness.js';
installFakeTimers();
fakeFetch(() => response(200, {active_world: 'world-1'}));
const {render} = await import('./form.js');
const app = document.querySelector('#app');
render(app, {}, {show() {}, active: () => true, onLeave() {}});
const [textarea] = byTag(app, 'textarea');
console.log(JSON.stringify({
  forms: byTag(app, 'form').length,
  textarea: {name: textarea.name, rows: textarea.rows},
  defaults: Object.fromEntries(byTag(app, 'input').filter(input => input.checked)
    .map(input => [input.name, input.value])),
}));
"""


def test_single_form_has_large_text_box_and_defaults(node):
    code, output = harness.run(node, FORM_SUMMARY)
    assert code == 0, output
    form = json.loads(output)
    assert form["forms"] == 1
    assert form["textarea"]["name"] == "text"
    assert int(form["textarea"]["rows"]) >= 6
    assert form["defaults"] == {"size_class": "medium", "basemap": "grass", "mode": "new"}


def test_server_data_is_rendered_as_text():
    assert "errorMessage.textContent" in (WEB / "js" / "form.js").read_text()


def test_javascript_with_offline_fetch_eventsource_and_dom_fakes(node):
    """Offline form interactions: post, navigate, errors."""
    script = r"""
import assert from 'node:assert/strict';
import {dispatch, fakeFetch, response, installFakeTimers} from './harness.js';
installFakeTimers();
fakeFetch(() => response(200, {active_world: 'world-1'}));
const payload = {text: '<img src=x onerror=alert(1)>', size_class: 'medium',
                 basemap: 'grass', mode: 'new'};
let fetchCalls = [];
const queued = {job_id: '20261005200000-a1b2c3d4', position: 2};

let streams = [];
globalThis.EventSource = class {
  constructor(url) { this.url = url; this.closed = 0; streams.push(this); }
  close() { this.closed += 1; }
  emit(event) { this.onmessage({data: JSON.stringify(event)}); }
};

const app = document.querySelector('#app');
const shown = [];
const nav = {show: (name, params) => { shown.push([name, params]); },
  active: () => true, onLeave() {}};
const {render: renderForm} = await import('./form.js');
renderForm(app, {}, nav);
const elements = Object.fromEntries(['build-form', 'build-button', 'text', 'error']
  .map(id => [id, app.querySelector('#' + id)]));
elements.text.value = payload.text;
const submit = event => Promise.all(dispatch(elements['build-form'], 'submit', event));
let resolvePost;
fetchCalls = [];
globalThis.fetch = (url, options) => {
  fetchCalls.push({url, options});
  return new Promise(resolve => { resolvePost = resolve; });
};
let prevented = 0;
const streamsBeforeSubmit = streams.length;
const posting = submit({preventDefault: () => prevented++});
assert.equal(elements['build-button'].disabled, true);
resolvePost({ok: true, json: async () => queued});
await posting;
assert.equal(prevented, 1);
assert.equal(elements['build-button'].disabled, false);
assert.deepEqual(JSON.parse(fetchCalls[0].options.body), payload);
assert.deepEqual(shown, [['progress', {jobId: queued.job_id, position: 2}]]);
assert.equal(streams.length, streamsBeforeSubmit);

app.replaceChildren();
shown.length = 0;
renderForm(app, {}, nav);
for (const id of Object.keys(elements)) elements[id] = app.querySelector('#' + id);
for (const failure of ['http', 'network']) {
  globalThis.fetch = async () => {
    if (failure === 'network') throw new Error('offline');
    return {ok: false, status: 422, text: async () => '<b>invalid</b>'};
  };
  const previousStreams = streams.length;
  await submit({preventDefault() {}});
  assert.equal(elements['build-button'].disabled, false);
  assert.equal(streams.length, previousStreams);
  assert.equal(shown.length, 0);
  assert.equal(elements.error.textContent, failure === 'network' ? 'offline' :
    'POST /api/builds failed (422): <b>invalid</b>');
}
globalThis.fetch = async () => ({ok: true, json: async () => queued});
await submit({preventDefault() {}});
assert.equal(elements.error.textContent, '');
assert.deepEqual(shown, [['progress', {jobId: queued.job_id, position: 2}]]);
"""
    code, output = harness.run(node, script)
    assert code == 0, output


def test_form_radio_labels_mode_payload_and_ground_visibility(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const {render} = await import('./form.js');
render(app, {}, nav);
await flush();
assert.equal(byTag(app, 'h1')[0].textContent, 'What should we build?');
assert.equal(byTag(app, 'label')[0].textContent, 'Tell me what to build.');
assert.equal(byTag(app, 'label')[0].htmlFor, 'text');
assert.deepEqual(byTag(app, 'legend').map(node => node.textContent),
  ['Size', 'Ground', 'Where', 'Which world?']);
assert.equal(app.querySelector('#world').hidden, true);
const inputs = byTag(app, 'input');
assert.equal(inputs.length, 12);
assert.ok(inputs.every(input => input.type === 'radio' && input.parentNode.htmlFor === input.id));
assert.deepEqual(inputs.map(input => input.parentNode.textContent), ['Small', 'Medium', 'Big',
  'Huge', 'Grass', 'Sand', 'Snow', 'Water', 'Stone', 'New world', 'Add to my world',
  'Change a build']);
assert.equal(byTag(app, 'img').length, 0);
const ground = app.querySelector('#basemap');
assert.equal(ground.tagName, 'FIELDSET');
assert.equal(ground.hidden, false);
choose('size_class', 'huge');
choose('basemap', 'stone');
choose('mode', 'add');
assert.equal(ground.hidden, true);
app.querySelector('#text').value = 'a castle';
const calls = fakeFetch(() => response(201, {job_id: 'added', position: 1}));
await Promise.all(dispatch(app.querySelector('#build-form'), 'submit'));
assert.deepEqual(JSON.parse(calls[0].options.body),
  {text: 'a castle', size_class: 'huge', mode: 'add'});
assert.deepEqual(shown, [['progress', {jobId: 'added', position: 1}]]);
choose('mode', 'new');
assert.equal(ground.hidden, false);
await Promise.all(dispatch(app.querySelector('#build-form'), 'submit'));
assert.deepEqual(JSON.parse(calls[1].options.body),
  {text: 'a castle', size_class: 'huge', basemap: 'stone', mode: 'new'});
""",
    )


@pytest.mark.parametrize(
    ("health", "disabled"),
    [
        ("response(200, {active_world: 'world-1'})", False),
        ("response(503, {active_world: 'world-1'})", False),
        ("response(200, {active_world: null})", True),
        ("response(503, {active_world: null})", True),
        ("Promise.reject(new Error('offline'))", True),
        ("response(200, 'invalid JSON')", True),
    ],
)
def test_add_mode_requires_an_active_world(node, health, disabled):
    run_ok(
        node,
        SCREEN_PRELUDE
        + f"const calls = fakeFetch(() => {health});\n"
        + r"""
const {render} = await import('./form.js');
render(app, {}, nav);
assert.equal(app.querySelector('#mode-add').disabled, true);
await flush();
assert.equal(calls.length, 1);
assert.equal(calls[0].url, '/api/health');
assert.equal(calls[0].options.method, 'GET');
const hint = app.querySelector('#add-hint');
assert.equal(hint.textContent, 'Build a world first, then you can add to it.');
assert.equal(app.querySelector('#mode-add').getAttribute('aria-describedby'), hint.id);
"""
        + f"assert.equal(app.querySelector('#mode-add').disabled, {json.dumps(disabled)});\n"
        + f"assert.equal(hint.hidden, {json.dumps(not disabled)});\n",
    )


def test_placeholder_rotates_every_four_seconds_and_is_disposed_on_leave(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const {render} = await import('./form.js');
render(app, {}, nav);
const text = app.querySelector('#text');
assert.equal(text.placeholder, 'a city with roads and cars');
assert.equal(clock.created.length, 1);
assert.equal(clock.created[0].delay, 4000);
assert.equal(leaves.length, 1);
clock.advance(3999);
assert.equal(text.placeholder, 'a city with roads and cars');
clock.advance(1);
assert.equal(text.placeholder, 'a castle on a hill');
clock.advance(4000);
assert.equal(text.placeholder, 'a giant clown face');
clock.advance(4000);
assert.equal(text.placeholder, 'a city with roads and cars');
active = false;
clock.created[0].fn();
assert.equal(text.placeholder, 'a city with roads and cars');
leave();
assert.deepEqual(clock.cleared, [clock.created[0].id]);
assert.deepEqual(clock.active(), []);
clock.advance(12000);
assert.equal(text.placeholder, 'a city with roads and cars');
""",
    )


@pytest.mark.parametrize("outcome", ["active", "null", "throw"])
def test_health_completion_after_leave_cannot_write(node, outcome):
    run_ok(
        node,
        SCREEN_PRELUDE
        + f"const outcome = {json.dumps(outcome)};\n"
        + r"""
let resolve, reject;
fakeFetch(() => new Promise((yes, no) => { resolve = yes; reject = no; }));
const {render} = await import('./form.js');
render(app, {}, nav);
const add = app.querySelector('#mode-add');
const hint = app.querySelector('#add-hint');
leave();
const replacement = document.createElement('p');
replacement.textContent = 'Next screen';
app.replaceChildren(replacement);
if (outcome === 'throw') reject(new Error('late failure'));
else resolve(response(200, {active_world: outcome === 'active' ? 'world-1' : null}));
await flush();
assert.deepEqual(app.children, [replacement]);
assert.equal(replacement.textContent, 'Next screen');
assert.equal(add.disabled, true);
assert.equal(hint.hidden, true);
assert.equal(shown.length, 0);
assert.deepEqual(clock.active(), []);
""",
    )


@pytest.mark.parametrize("outcome", ["success", "http", "network"])
def test_submit_completion_after_leave_cannot_write_or_navigate(node, outcome):
    run_ok(
        node,
        SCREEN_PRELUDE
        + f"const outcome = {json.dumps(outcome)};\n"
        + r"""
const {render} = await import('./form.js');
render(app, {}, nav);
await flush();
let resolve, reject;
fakeFetch(() => new Promise((yes, no) => { resolve = yes; reject = no; }));
const build = app.querySelector('#build-button');
const error = app.querySelector('#error');
error.textContent = 'Previous failure';
const posting = Promise.all(dispatch(app.querySelector('#build-form'), 'submit'));
assert.equal(build.disabled, true);
assert.equal(error.textContent, '');
leave();
const replacement = document.createElement('p');
replacement.textContent = 'Next screen';
app.replaceChildren(replacement);
if (outcome === 'network') reject(new Error('<img src=x onerror=alert(1)>'));
else resolve(outcome === 'http' ? response(422, '<script>bad()</script>') :
  response(201, {job_id: 'late', position: 2}));
await posting;
assert.deepEqual(app.children, [replacement]);
assert.equal(replacement.textContent, 'Next screen');
assert.equal(build.disabled, true);
assert.equal(error.textContent, '');
assert.equal(shown.length, 0);
assert.deepEqual(clock.active(), []);
""",
    )


def test_hostile_error_body_is_text_in_an_alert_and_retry_clears_it(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const {render} = await import('./form.js');
render(app, {}, nav);
await flush();
const hostile = '<img src=x onerror=alert(1)><script>bad()</script>';
fakeFetch(() => response(422, hostile));
const form = app.querySelector('#build-form');
await Promise.all(dispatch(form, 'submit'));
const error = app.querySelector('#error');
assert.equal(error.getAttribute('role'), 'alert');
assert.equal(error.textContent, `POST /api/builds failed (422): ${hostile}`);
assert.equal(error.children.length, 0);
assert.equal(byTag(app, 'script').length, 0);
assert.equal(byTag(app, 'img').length, 0);
assert.equal(app.querySelector('#build-button').disabled, false);
assert.equal(shown.length, 0);
fakeFetch(() => response(201, {job_id: 'retry', position: 0}));
await Promise.all(dispatch(form, 'submit'));
assert.equal(error.textContent, '');
assert.deepEqual(shown, [['progress', {jobId: 'retry', position: 0}]]);
""",
    )
