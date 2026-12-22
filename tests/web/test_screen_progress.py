"""Progress screen: queue positions, build stages and stream lifecycle."""

from pathlib import Path

from tests.web import node_harness as harness
from tests.web.node_harness import run_ok

WEB = Path(__file__).resolve().parents[2] / "web"


SCREEN_PRELUDE = r"""
import assert from 'node:assert/strict';
import {FakeEventSource, byTag, dispatch, fakeFetch, find, flush, response} from './harness.js';
const app = document.querySelector('#app');
const shown = [];
let active = true;
let leaveCallbacks = [];
const leave = () => {
  active = false;
  const callbacks = leaveCallbacks;
  leaveCallbacks = [];
  callbacks.forEach(fn => fn());
};
const nav = {show: (name, params) => { shown.push([name, params]); },
  active: () => active, onLeave: fn => { if (active) leaveCallbacks.push(fn); else fn(); }};
const button = caption =>
  find(app, node => node.tagName === 'BUTTON' && node.textContent === caption);
const status = () => find(app, node => node.getAttribute('role') === 'status');
const step = stage => app.querySelector(`[data-stage="${stage}"]`);
"""


def test_progress_lists_events_and_navigates_only_on_terminal_done(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const {render} = await import('./progress.js');
for (const terminal of ['done', 'failed']) {
  active = true;
  leaveCallbacks = [];
  app.replaceChildren();
  shown.length = 0;
  render(app, {jobId: 'a b', position: 2}, nav);
  const stream = FakeEventSource.instances.at(-1);
  assert.equal(stream.url, '/api/builds/a%20b/events');
  assert.equal(status().textContent, 'Waiting for your turn… (2nd in line)');
  stream.emit({stage: 'run', status: 'progress', message: '<script>x</script>'});
  stream.emit({stage: 'job', status: 'progress'});
  const lines = byTag(app.querySelector('#events'), 'li');
  assert.deepEqual(lines.map(line => line.textContent),
    [' run progress <script>x</script>', ' job progress ']);
  assert.ok(lines.every(line => line.children.length === 0));
  assert.equal(byTag(app, 'button').length, 0);
  assert.deepEqual(shown, []);
  stream.emit({stage: 'job', status: terminal, message: 'finished'});
  assert.equal(stream.closed, 1);
  if (terminal === 'done') {
    assert.equal(button('Try again'), null);
    assert.equal(button('See your world!'), null);
    assert.deepEqual(shown, [['done', {jobId: 'a b'}]]);
  } else {
    assert.equal(button('See your world!'), null);
    dispatch(button('Try again'), 'click');
    assert.deepEqual(shown, [['form', undefined]]);
  }
}
""",
    )


def test_server_data_is_rendered_as_text():
    assert "line.textContent" in (WEB / "js" / "progress.js").read_text()


def test_javascript_with_offline_fetch_eventsource_and_dom_fakes(node):
    """Offline progress interactions: queue, events, close."""
    script = r"""
import assert from 'node:assert/strict';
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
  active: () => true, onLeave: () => {}};
const {render: renderProgress} = await import('./progress.js');
// test_screen_form.py checks that the form's submit navigates here with these params.
shown.push(['progress', {jobId: queued.job_id, position: 2}]);

app.replaceChildren();
renderProgress(app, shown[0][1], nav);
assert.equal(app.querySelector('#queue-position').textContent,
  'Waiting for your turn… (2nd in line)');
assert.equal(streams.at(-1).url, `/api/builds/${queued.job_id}/events`);
assert.equal(streams.at(-1).closed, 0);
streams.at(-1).emit({stage: 'run', status: 'progress', message: payload.text});
const lines = app.querySelector('#events').children;
assert.equal(lines.at(-1).textContent, ' run progress ' + payload.text);
assert.equal(lines.at(-1).children.length, 0);
streams.at(-1).emit({stage: 'job', status: 'done', message: 'finished'});
assert.equal(streams.at(-1).closed, 1);
"""
    code, output = harness.run(node, script)
    assert code == 0, output


def test_full_happy_path_steps_attempt_preview_and_details(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const {render} = await import('./progress.js');
render(app, {jobId: 'a /?b', position: 2}, nav);
const stream = FakeEventSource.instances.at(-1);
const stages = ['plan', 'design', 'run', 'check', 'export', 'publish'];
assert.deepEqual(app.querySelector('.progress-steps').children.map(node =>
  [node.getAttribute('data-stage'), node.getAttribute('data-state'),
   node.querySelector('.progress-label').textContent,
   node.querySelector('.progress-marker').textContent]),
  stages.map((stage, i) => [stage, 'waiting', ['Thinking about your idea…',
    'Drawing the plans…', 'Building with blocks…', 'Checking it over…',
    'Making your world…', 'Sending it to Minecraft…'][i], 'Waiting']));
assert.equal(byTag(app, 'summary')[0].textContent, 'Details');
assert.equal(byTag(app, 'details')[0].open, false);
assert.equal(byTag(app, 'details')[0].querySelector('#events'), app.querySelector('#events'));
const preview = byTag(app, 'img')[0];
assert.equal(preview.hidden, true);
assert.equal(preview.src, '');
let count = 0;
const emit = (stage, status, message = '', data) => {
  const event = {ts: `t${++count}`, stage, status, message, data};
  stream.emit(event);
  assert.equal(app.querySelector('#events').children.at(-1).textContent,
    `${event.ts} ${stage} ${status} ${message}`);
};
emit('queue', 'progress', 'next', {position: 1});
assert.equal(status().textContent, 'Waiting for your turn… (1st in line)');
for (const stage of stages) {
  emit(stage, 'started');
  assert.equal(status().hidden, true);
  assert.equal(step(stage).getAttribute('data-state'), 'active');
  assert.equal(step(stage).querySelector('.progress-marker').textContent, 'In progress');
  if (stage === 'run') {
    emit('run', 'progress', 'attempt 2/3', {attempt: 2, total: 3});
    assert.equal(step('run').querySelector('.progress-attempt').textContent, ' (attempt 2 of 3)');
  }
  emit(stage, 'done');
  assert.equal(step(stage).getAttribute('data-state'), 'done');
  assert.equal(step(stage).querySelector('.progress-marker').textContent, 'Done');
  assert.equal(preview.hidden, ['plan', 'design', 'run'].includes(stage));
}
assert.equal(preview.alt, 'Preview of your build');
assert.equal(preview.src, '/api/builds/a%20%2F%3Fb/preview.png');
emit('queue', 'progress', 'late queue', {position: 2});
assert.equal(status().hidden, true);
assert.deepEqual(shown, []);
emit('job', 'done', 'Ready!');
assert.deepEqual(shown, [['done', {jobId: 'a /?b'}]]);
const snapshot = app.textContent;
stream.emit({stage: 'job', status: 'done', message: 'duplicate'});
assert.deepEqual(shown, [['done', {jobId: 'a /?b'}]]);
assert.equal(app.textContent, snapshot);
""",
    )


def test_failure_uses_kid_message_as_text_and_retry_form(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const {render} = await import('./progress.js');
render(app, {jobId: 'failed', position: 0}, nav);
const stream = FakeEventSource.instances.at(-1);
stream.emit({ts: 't1', stage: 'run', status: 'started'});
stream.emit({ts: 't2', stage: 'run', status: 'failed', message: '<script>technical</script>'});
assert.equal(step('run').getAttribute('data-state'), 'failed');
assert.equal(step('run').querySelector('.progress-marker').textContent, 'Failed');
assert.equal(find(app, node => node.getAttribute('role') === 'alert'), null);
const message = 'That one was tricky. <img src=x onerror=alert(1)> Try a different idea?';
stream.emit({ts: 't3', stage: 'job', status: 'failed', message});
const alert = find(app, node => node.getAttribute('role') === 'alert');
assert.equal(alert.textContent, message);
assert.equal(alert.children.length, 0);
assert.equal(byTag(app, 'img').length, 1);
assert.ok(app.querySelector('#events').children.every(line => line.children.length === 0));
assert.equal(app.querySelector('#events').children.at(-1).textContent, 't3 job failed ' + message);
assert.deepEqual(shown, []);
dispatch(button('Try again'), 'click');
assert.deepEqual(shown, [['form', undefined]]);
assert.equal(stream.closed, 1);
""",
    )


def test_queue_ordinals_initial_and_events(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const {render} = await import('./progress.js');
const cases = [[0, 'Starting now'], [1, '1st'], [2, '2nd'], [3, '3rd'], [4, '4th'],
  [10, '10th'], [11, '11th'], [12, '12th'], [13, '13th'], [20, '20th'], [21, '21st'],
  [22, '22nd'], [23, '23rd'], [24, '24th'], [101, '101st'], [111, '111th'], [112, '112th'],
  [113, '113th'], [121, '121st']];
for (const [position, ordinal] of cases) {
  app.replaceChildren();
  render(app, {jobId: 'queued', position}, nav);
  const expected = position === 0 ? ordinal : `Waiting for your turn… (${ordinal} in line)`;
  assert.equal(status().textContent, expected);
  assert.equal(status().hidden, false);
  const stream = FakeEventSource.instances.at(-1);
  stream.emit({stage: 'queue', status: 'progress', data: {position: 2}});
  stream.emit({stage: 'queue', status: 'progress', data: {position}});
  assert.equal(status().textContent, expected);
}
""",
    )


def test_leave_closes_once_and_ignores_events_with_and_without_active_guard(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const {render} = await import('./progress.js');
render(app, {jobId: 'leaving', position: 2}, nav);
const stream = FakeEventSource.instances.at(-1);
const panel = app.children[0];
const snapshot = panel.textContent;
const preview = byTag(panel, 'img')[0];
assert.equal(leaveCallbacks.length, 1);
const closeOnce = leaveCallbacks[0];
leave();
closeOnce();
assert.equal(stream.closed, 1);
app.replaceChildren(document.createElement('p'));
app.children[0].textContent = 'New screen';
for (const activeValue of [false, true]) {
  active = activeValue;
  stream.emit({stage: 'queue', status: 'progress', data: {position: 1}});
  stream.emit({stage: 'run', status: 'started'});
  stream.emit({stage: 'check', status: 'done'});
  stream.emit({stage: 'job', status: 'progress', message: 'late'});
  assert.equal(panel.textContent, snapshot);
  assert.equal(preview.hidden, true);
  assert.equal(preview.src, '');
  assert.equal(app.textContent, 'New screen');
  assert.deepEqual(shown, []);
}
stream.emit({stage: 'job', status: 'done', message: 'late terminal'});
stream.emit({stage: 'job', status: 'failed', message: 'late failure'});
assert.equal(panel.textContent, snapshot);
assert.equal(app.textContent, 'New screen');
assert.deepEqual(shown, []);
""",
    )


def test_inactive_callback_and_terminal_disposal(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const {render} = await import('./progress.js');
for (const terminal of ['done', 'failed']) {
  active = true;
  leaveCallbacks = [];
  app.replaceChildren();
  shown.length = 0;
  nav.show = (name, params) => { shown.push([name, params]); leave(); };
  render(app, {jobId: 'terminal', position: 0}, nav);
  const stream = FakeEventSource.instances.at(-1);
  const panel = app.children[0];
  const snapshot = panel.textContent;
  active = false;
  stream.emit({stage: 'check', status: 'done', message: 'inactive'});
  assert.equal(panel.textContent, snapshot);
  assert.equal(byTag(panel, 'img')[0].hidden, true);
  assert.deepEqual(shown, []);
  active = true;
  stream.close = () => { assert.equal(stream.closed, 0, 'double close'); stream.closed += 1; };
  stream.emit({stage: 'job', status: terminal, message: 'Finished'});
  if (terminal === 'failed') dispatch(button('Try again'), 'click');
  leave();
  assert.equal(stream.closed, 1);
  assert.deepEqual(shown, terminal === 'done' ? [['done', {jobId: 'terminal'}]] :
    [['form', undefined]]);
}
""",
    )


def test_router_early_leave_closes_once_and_late_events_leave_gallery_unchanged(node):
    run_ok(
        node,
        r"""
import assert from 'node:assert/strict';
import {FakeEventSource, consoleErrors, fakeFetch, flush, installFakeTimers,
        response} from './harness.js';
installFakeTimers();
const calls = fakeFetch((url, options) => {
  if (url === '/api/health' && options.method === 'GET') {
    return response(200, {active_world: 'starter'});
  }
  if (url === '/api/worlds' && options.method === 'GET') {
    return response(200, {worlds: []});
  }
  throw new Error(`Unexpected endpoint: ${options.method} ${url}`);
});
const {showScreen} = await import('./main.js');
await flush();
await showScreen('progress', {jobId: 'early-leave', position: 1});
const app = document.querySelector('#app');
const stream = FakeEventSource.instances.at(-1);
await showScreen('gallery');
assert.equal(stream.closed, 1);
const before = {text: app.textContent, children: [...app.children], fetches: calls.length,
                styles: document.head.children.length};
stream.emit({stage: 'queue', status: 'progress', data: {position: 9}});
stream.emit({stage: 'plan', status: 'started', message: 'late'});
stream.emit({stage: 'job', status: 'done'});
stream.emit({stage: 'job', status: 'failed'});
await flush();
assert.equal(stream.closed, 1);
assert.equal(app.className, 'screen screen-gallery');
assert.equal(app.textContent, before.text);
assert.deepEqual(app.children, before.children);
assert.equal(calls.length, before.fetches);
assert.equal(document.head.children.length, before.styles);
assert.deepEqual(consoleErrors, []);
""",
    )
