"""Standalone parent panel: offline DOM, API requests, refresh and confirmed restart."""

from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi import APIRouter

from mayacraft.api import builds, health, llm, server, worlds
from mayacraft.api.app import create_app
from mayacraft.config import Config
from tests import asgi
from tests.web.node_harness import run_ok

WEB = Path(__file__).resolve().parents[2] / "web"


class TagParser(HTMLParser):
    """Record start tags with attributes and any content inside <main>."""

    def __init__(self):
        super().__init__()
        self.tags = []
        self.in_main = False
        self.main_content = []

    def handle_starttag(self, tag, attrs):
        if self.in_main:
            self.main_content.append(tag)
        self.tags.append((tag, dict(attrs)))
        self.in_main = self.in_main or tag == "main"

    def handle_endtag(self, tag):
        if tag == "main":
            self.in_main = False

    def handle_data(self, data):
        if self.in_main and data.strip():
            self.main_content.append(data)


def test_admin_page_has_both_stylesheets_one_live_main_and_the_module():
    source = (WEB / "admin.html").read_text()
    parser = TagParser()
    parser.feed(source)
    links = [attrs for tag, attrs in parser.tags if tag == "link"]
    assert links == [
        {"rel": "stylesheet", "href": "style.css"},
        {"rel": "stylesheet", "href": "css/admin.css"},
    ]
    assert [attrs for tag, attrs in parser.tags if tag == "main"] == [
        {"id": "admin", "aria-live": "polite"}
    ]
    assert parser.main_content == []
    scripts = [attrs for tag, attrs in parser.tags if tag == "script"]
    assert scripts == [{"type": "module", "src": "js/admin.js"}]
    assert "<style" not in source and "http" not in source


def test_admin_page_is_static(monkeypatch):
    for module in (builds, health, llm, worlds, server):
        monkeypatch.setattr(module, "router", APIRouter())
    app = create_app(Config(), store=object(), bus=object(), queue=object(), web_dir=WEB)
    status, headers, body = asgi.request(app, "GET", "/admin.html")
    assert status == 200
    assert headers["content-type"].startswith("text/html")
    assert body == (WEB / "admin.html").read_bytes()


def test_load_panel_renders_sections_and_module_does_not_auto_run_without_admin(node):
    run_ok(
        node,
        r"""
import assert from 'node:assert/strict';
import {byTag, fakeFetch, response} from './harness.js';
const calls = fakeFetch(url => {
  if (url === '/api/server') return response(200, {status: 'running', active_world: null, log: []});
  if (url === '/api/health') return response(503,
    {status: 'starting', server: 'running', disk_free_bytes: 0});
  if (url === '/api/builds') return response(200, {jobs: []});
  throw new Error(`Unexpected URL: ${url}`);
});
const app = document.querySelector('#app');
const {loadPanel} = await import('./admin.js');
assert.equal(document.body.children.length, 1);
assert.equal(app.childNodes.length, 0);
assert.equal(calls.length, 0);
const root = document.createElement('main');
const old = document.createElement('p');
root.append(old);
await loadPanel(root);
assert.equal(old.parentNode, null);
assert.equal(byTag(root, 'h1')[0].textContent, 'Parent panel');
assert.deepEqual(byTag(root, 'h2').map(node => node.textContent),
  ['Server', 'Health', 'Queue']);
assert.equal(byTag(root, 'pre')[0].children.length, 0);
assert.equal(app.childNodes.length, 0);
""",
    )


def test_module_loads_the_panel_into_admin_when_present(node):
    run_ok(
        node,
        r"""
import assert from 'node:assert/strict';
import {fakeFetch, flush, response} from './harness.js';
const calls = fakeFetch(url => {
  if (url === '/api/server') return response(200,
    {status: 'running', active_world: 'castle', log: []});
  if (url === '/api/health') return response(200,
    {status: 'ok', server: 'running', disk_free_bytes: 1e9});
  if (url === '/api/builds') return response(200, {jobs: []});
  throw new Error(`Unexpected URL: ${url}`);
});
const admin = document.createElement('main');
admin.id = 'admin';
document.body.append(admin);
await import('./admin.js');
await flush();
assert.match(admin.textContent, /Parent panel/);
assert.match(admin.textContent, /Active world: castle/);
assert.deepEqual(calls.map(call => call.url).sort(), ['/api/builds', '/api/health', '/api/server']);
assert.equal(document.querySelector('#app').childNodes.length, 0);
""",
    )


PANEL_PRELUDE = r"""
import assert from 'node:assert/strict';
import {FakeEventSource, byTag, dispatch, fakeFetch, flush, installFakeTimers,
  response} from './harness.js';
const root = document.createElement('main');
let confirmed = true;
globalThis.confirm = () => confirmed;
const values = {
  '/api/server': [200, {status: 'running', active_world: 'castle', log: ['line 1', 'line 2']}],
  '/api/health': [200, {status: 'ok', server: 'running', disk_free_bytes: 12345678900}],
  '/api/builds': [200, {jobs: []}],
  '/api/server/restart': [200, {status: 'running'}],
};
const calls = fakeFetch((url, options) => {
  assert.ok(Object.hasOwn(values, url), `Unknown endpoint: ${url}`);
  assert.equal(options.method, url.endsWith('/restart') ? 'POST' : 'GET');
  const value = values[url];
  if (value instanceof Error) throw value;
  return response(...value);
});
const {loadPanel} = await import('./admin.js');
const button = caption => byTag(root, 'button').find(node => node.textContent === caption);
const click = async caption => Promise.all(dispatch(button(caption), 'click'));
const result = () => root.querySelector('.restart-result');
const posts = () => calls.filter(call => call.options.method === 'POST');
"""


def test_panel_renders_server_health_and_sorted_active_queue_as_text(node):
    run_ok(
        node,
        PANEL_PRELUDE
        + r"""
const hostile = '<img src=x onerror=alert(1)>';
values['/api/server'][1].log = [...Array.from({length: 51}, (_, i) => `line ${i}`), hostile];
values['/api/builds'][1].jobs = [
  {id: 'third', text: 'boat', status: 'queued', position: 3},
  {id: 'done', text: 'finished', status: 'done', position: null},
  {id: hostile, text: hostile, status: 'running', position: 0},
  {id: 'second', text: 'tower', status: 'queued', position: 2},
  {id: 'failed', text: 'old', status: 'failed', position: null},
];
const clock = installFakeTimers();
await loadPanel(root);
assert.match(root.querySelector('.panel-server').textContent,
  /Status: runningActive world: castle/);
assert.equal(root.querySelector('.panel-health').textContent,
  'Status: ok (HTTP 200)Server: runningFree disk: 12.3 GB');
const log = byTag(root, 'pre')[0];
assert.equal(log.textContent, values['/api/server'][1].log.slice(-50).join('\n'));
assert.equal(log.textContent.split('\n').length, 50);
assert.equal(log.children.length, 0);
const rows = byTag(root.querySelector('.panel-queue'), 'li');
assert.deepEqual(rows.map(row => byTag(row, 'p').map(p => p.textContent)), [
  [`ID: ${hostile}`, `Text: ${hostile}`, 'Status: running', 'Position: 0'],
  ['ID: second', 'Text: tower', 'Status: queued', 'Position: 2'],
  ['ID: third', 'Text: boat', 'Status: queued', 'Position: 3'],
]);
assert.equal(byTag(root, 'img').length, 0);
assert.equal(clock.created.length, 0);
assert.equal(FakeEventSource.instances.length, 0);
clock.restore();
assert.equal(calls.length, 3);
""",
    )


def test_health_503_and_empty_queue_render_without_throwing(node):
    run_ok(
        node,
        PANEL_PRELUDE
        + r"""
values['/api/health'] = [503, {status: 'starting', server: 'stopped', disk_free_bytes: 450000000}];
values['/api/server'][1].active_world = null;
await loadPanel(root);
assert.equal(root.querySelector('.panel-health').textContent,
  'Status: starting (HTTP 503)Server: stoppedFree disk: 0.5 GB');
assert.match(root.querySelector('.panel-server').textContent, /Active world: None/);
assert.equal(root.querySelector('.panel-queue').textContent, 'No queued or running builds.');
assert.equal(posts().length, 0);
""",
    )


@pytest.mark.parametrize("section", ["server", "health", "queue"])
def test_one_fetch_failure_leaves_the_other_sections_working(node, section):
    endpoint = "builds" if section == "queue" else section
    run_ok(
        node,
        PANEL_PRELUDE
        + f"values['/api/{endpoint}'] = new Error('<b>offline</b>');\n"
        + f"const failed = '{section}';\n"
        + r"""
await loadPanel(root);
for (const name of ['server', 'health', 'queue']) {
  const content = root.querySelector(`.panel-${name}`);
  if (name === failed) {
    assert.equal(content.textContent, 'Could not load: <b>offline</b>');
    assert.equal(content.getAttribute('role'), 'alert');
    assert.equal(content.children.length, 0);
  } else {
    assert.doesNotMatch(content.textContent, /Loading|Could not load/);
    assert.ok(content.children.length > 0);
  }
}
assert.equal(calls.length, 3);
""",
    )


def test_refresh_refetches_all_sections(node):
    run_ok(
        node,
        PANEL_PRELUDE
        + r"""
await loadPanel(root);
values['/api/server'][1].active_world = 'new-world';
values['/api/health'][1].disk_free_bytes = 2e9;
await click('Refresh');
assert.match(root.textContent, /Active world: new-world/);
assert.match(root.textContent, /Free disk: 2.0 GB/);
assert.ok(button('Restart server'));
assert.equal(calls.length, 6);
""",
    )


@pytest.mark.parametrize("status", [200, 503, 500])
def test_restart_requires_confirmation_and_renders_success_or_error(node, status):
    run_ok(
        node,
        PANEL_PRELUDE
        + f"const httpStatus = {status};\n"
        + r"""
const hostile = '<script>bad()</script>';
values['/api/server/restart'] = httpStatus === 200 ? [200, {status: 'running'}] :
  [httpStatus, {error: hostile}];
await loadPanel(root);
confirmed = false;
await click('Restart server');
assert.equal(posts().length, 0);
confirmed = true;
await click('Restart server');
assert.equal(posts().length, 1);
assert.equal(posts()[0].url, '/api/server/restart');
assert.equal(button('Restart server').disabled, false);
if (httpStatus === 200) {
  assert.equal(result().textContent, 'Server restarted: running');
  assert.equal(result().getAttribute('role'), 'status');
} else {
  assert.equal(result().textContent,
    `Restart failed: HTTP ${httpStatus}: ${hostile}`);
  assert.equal(result().getAttribute('role'), 'alert');
}
assert.equal(byTag(root, 'script').length, 0);
""",
    )


def test_restart_pending_blocks_duplicate_calls_and_recovers_from_network_failure(node):
    run_ok(
        node,
        PANEL_PRELUDE
        + r"""
await loadPanel(root);
let reject;
const requests = fakeFetch((url, options) => {
  assert.equal(url, '/api/server/restart');
  assert.equal(options.method, 'POST');
  return new Promise((resolve, fail) => { reject = fail; });
});
const pending = click('Restart server');
const restart = button('Restarting…');
assert.equal(restart.disabled, true);
await Promise.all(dispatch(restart, 'click'));
assert.equal(requests.length, 1);
reject(new Error('<b>network lost</b>'));
await pending;
assert.equal(restart.disabled, false);
assert.equal(result().textContent, 'Restart failed: <b>network lost</b>');
assert.equal(byTag(result(), 'b').length, 0);
assert.ok(button('Restart server'));
""",
    )


@pytest.mark.parametrize("failure", [False, True])
def test_stale_refresh_results_cannot_overwrite_a_new_refresh(node, failure):
    run_ok(
        node,
        PANEL_PRELUDE
        + f"const fail = {str(failure).lower()};\n"
        + r"""
const waiting = [];
fakeFetch(url => new Promise((resolve, reject) => waiting.push({url, resolve, reject})));
const first = loadPanel(root);
const second = click('Refresh');
for (const request of waiting.slice(3)) request.resolve(response(...values[request.url]));
await second;
const text = root.textContent;
for (const request of waiting.slice(0, 3)) {
  if (fail) request.reject(new Error('stale failure'));
  else request.resolve(response(200, {status: 'STALE', active_world: 'STALE', log: [],
    disk_free_bytes: 0, jobs: [{id: 'STALE', status: 'queued', position: 99}]}));
}
await first;
assert.equal(root.textContent, text);
""",
    )


def test_admin_css_is_scoped_under_the_panel_root():
    source = (WEB / "css" / "admin.css").read_text()
    selectors = [chunk.rsplit("}", 1)[-1].strip() for chunk in source.split("{")[:-1]]
    selectors[0] = selectors[0].split("*/", 1)[-1].strip()
    assert selectors
    assert all(selector.startswith("#admin") for selector in selectors)
    assert "@import" not in source and "url(" not in source
