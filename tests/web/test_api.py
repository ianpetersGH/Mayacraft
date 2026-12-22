"""API client: offline fetch, event stream encoding and terminal closure."""

from tests.web import node_harness as harness
from tests.web.node_harness import run_ok


def test_javascript_with_offline_fetch_eventsource_and_dom_fakes(node):
    script = r"""
import assert from 'node:assert/strict';
import {dispatch} from './harness.js';
const {postBuild, followEvents} = await import('./api.js');
const payload = {text: '<img src=x onerror=alert(1)>', size_class: 'medium',
                 basemap: 'grass', mode: 'new'};
let fetchCalls = [];
const queued = {job_id: '20261005200000-a1b2c3d4', position: 2};
globalThis.fetch = async (url, options) => {
  fetchCalls.push({url, options});
  return {ok: true, json: async () => queued};
};
assert.deepEqual(await postBuild(payload), queued);
assert.equal(fetchCalls[0].url, '/api/builds');
assert.equal(fetchCalls[0].options.method, 'POST');
assert.equal(fetchCalls[0].options.headers['Content-Type'], 'application/json');
assert.deepEqual(JSON.parse(fetchCalls[0].options.body), payload);
globalThis.fetch = async () => ({ok: false, status: 422, text: async () => '<b>invalid</b>'});
await assert.rejects(postBuild(payload), error =>
  error instanceof Error && error.status === 422 && error.body === '<b>invalid</b>');

let streams = [];
globalThis.EventSource = class {
  constructor(url) { this.url = url; this.closed = 0; streams.push(this); }
  close() { this.closed += 1; }
  emit(event) { this.onmessage({data: JSON.stringify(event)}); }
};
for (const terminal of ['done', 'failed']) {
  let received = [];
  followEvents(queued.job_id, event => received.push(event));
  const stream = streams.at(-1);
  assert.equal(stream.url, `/api/builds/${queued.job_id}/events`);
  stream.emit({stage: 'plan', status: 'done', message: 'planned'});
  stream.emit({stage: 'run', status: 'failed', message: 'retrying'});
  stream.emit({stage: 'job', status: 'progress', message: 'working'});
  assert.equal(stream.closed, 0);
  stream.emit({stage: 'job', status: terminal, message: 'finished'});
  assert.equal(stream.closed, 1);
  assert.equal(received.length, 4);
}
const closer = followEvents('an id/with slash', () => {});
assert.equal(streams.at(-1).url, '/api/builds/an%20id%2Fwith%20slash/events');
closer();
assert.equal(streams.at(-1).closed, 1);
"""
    code, output = harness.run(node, script)
    assert code == 0, output


def test_follow_events_closes_once_in_every_order_and_delivers_after_close(node):
    script = r"""
import assert from 'node:assert/strict';
const {followEvents} = await import('./api.js');
const streams = [];
globalThis.EventSource = class {
  constructor(url) { this.url = url; this.closed = 0; streams.push(this); }
  close() { this.closed += 1; }
  emit(event) { this.onmessage({data: JSON.stringify(event)}); }
};
for (const terminal of ['done', 'failed']) {
  for (const order of [['dispose', 'terminal'], ['terminal', 'dispose'],
                       ['terminal', 'terminal'], ['dispose', 'dispose']]) {
    const received = [];
    const emitted = [];
    let stream;
    const dispose = followEvents('close once', event => {
      if (event.stage === 'job' && ['done', 'failed'].includes(event.status)) {
        assert.equal(stream.closed, 1, 'terminal close precedes the callback');
      }
      received.push(event);
    });
    stream = streams.at(-1);
    const emit = event => { emitted.push(event); stream.emit(event); };
    emit({stage: 'plan', status: 'started'});
    assert.equal(stream.closed, 0);
    for (const action of order) {
      if (action === 'dispose') dispose();
      else emit({stage: 'job', status: terminal});
      assert.equal(stream.closed, 1);
    }
    emit({stage: 'queue', status: 'progress', data: {position: 9}});
    emit({stage: 'job', status: 'done'});
    emit({stage: 'job', status: 'failed'});
    dispose();
    assert.equal(stream.closed, 1);
    assert.deepEqual(received, emitted);
  }
}
"""
    code, output = harness.run(node, script)
    assert code == 0, output


def test_api_functions_paths_methods_encoding_and_errors(node):
    run_ok(
        node,
        r"""
import assert from 'node:assert/strict';
import {fakeFetch, response} from './harness.js';
import * as api from './api.js';
const id = 'a b/c?d#e';
const enc = encodeURIComponent(id);
const cases = [
  ['getBuild', [id], 'GET', `/api/builds/${enc}`],
  ['listBuilds', [], 'GET', '/api/builds'],
  ['listWorlds', [], 'GET', '/api/worlds'],
  ['activateWorld', [id], 'POST', `/api/worlds/${enc}/activate`],
  ['getServer', [], 'GET', '/api/server'],
  ['restartServer', [], 'POST', '/api/server/restart'],
];
assert.equal(enc, 'a%20b%2Fc%3Fd%23e');
for (const [name, args, method, url] of cases) {
  const body = {name, value: '<b>x</b>'};
  let calls = fakeFetch(() => response(200, body));
  assert.deepEqual(await api[name](...args), body, name);
  assert.equal(calls.length, 1, name);
  assert.equal(calls[0].url, url, name);
  assert.equal(calls[0].options?.method ?? 'GET', method, name);
  assert.equal(calls[0].options?.body, undefined, name);
  for (const status of [404, 500, 503]) {
    const text = JSON.stringify({error: `<i>${status}</i>`});
    fakeFetch(() => response(status, text));
    await assert.rejects(api[name](...args), error =>
      error instanceof Error && error.status === status && error.body === text &&
      error.message.includes(String(status)), `${name} ${status}`);
  }
  fakeFetch(() => { throw new TypeError('offline'); });
  await assert.rejects(api[name](...args), /offline/);
}

const health = {status: 'ok', active_world: 'castle', server: 'running', disk_free_bytes: 7};
for (const status of [200, 503]) {
  const state = status === 200 ? 'ok' : 'degraded';
  const calls = fakeFetch(() => response(status, {...health, status: state}));
  const result = await api.getHealth();
  assert.equal(calls[0].url, '/api/health');
  assert.equal(calls[0].options?.method ?? 'GET', 'GET');
  assert.deepEqual(result, {ok: status === 200, httpStatus: status, ...health, status: state});
}
fakeFetch(() => { throw new TypeError('offline'); });
await assert.rejects(api.getHealth(), /offline/);
fakeFetch(() => response(503, '<html>bad gateway</html>'));
await assert.rejects(api.getHealth(), SyntaxError);
""",
    )
