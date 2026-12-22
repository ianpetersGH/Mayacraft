"""Kid UI shell: served assets, style tokens, router lifecycle, api.js and the node harness."""

import re
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi import APIRouter

from mayacraft.api import builds, health, server, worlds
from mayacraft.api.app import create_app
from mayacraft.config import Config
from tests import asgi
from tests.web import node_harness as harness
from tests.web.node_harness import run_ok

WEB = Path(__file__).resolve().parents[2] / "web"
JS_FILES = sorted(path.name for path in (WEB / "js").glob("*.js"))
CSS_FILES = sorted(path.name for path in (WEB / "css").glob("*.css"))


@pytest.fixture
def app(monkeypatch):
    """Serve the real web dir with empty API routers and no state."""
    for module in (builds, health, worlds, server):
        monkeypatch.setattr(module, "router", APIRouter())
    return create_app(Config(), store=object(), bus=object(), queue=object(), web_dir=WEB)


@pytest.mark.parametrize(
    ("path", "kind"),
    [("/", "text/html"), ("/style.css", "text/css"), ("/admin.html", "text/html")]
    + [(f"/js/{file}", "javascript") for file in JS_FILES]
    + [(f"/css/{file}", "text/css") for file in CSS_FILES],
)
def test_shell_and_assets_are_served(app, path, kind):
    status, headers, body = asgi.request(app, "GET", path)
    assert status == 200
    assert body == (WEB / ("index.html" if path == "/" else path.lstrip("/"))).read_bytes()
    assert kind in headers["content-type"]


class ShellParser(HTMLParser):
    """Record start tags with attributes and any text inside <main>."""

    def __init__(self):
        super().__init__()
        self.tags, self.in_main, self.main_content = [], False, []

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


def test_shell_is_one_empty_live_main_with_stylesheet_and_module():
    source = (WEB / "index.html").read_text()
    parser = ShellParser()
    parser.feed(source)
    mains = [attrs for tag, attrs in parser.tags if tag == "main"]
    assert mains == [{"id": "app", "aria-live": "polite"}]
    assert parser.main_content == []
    links = [attrs for tag, attrs in parser.tags if tag == "link"]
    assert links == [{"rel": "stylesheet", "href": "style.css"}] + [
        {"rel": "stylesheet", "href": f"css/{name}.css"}
        for name in ("form", "progress", "done", "gallery", "newworld")
    ]
    scripts = [attrs for tag, attrs in parser.tags if tag == "script"]
    assert scripts == [{"type": "module", "src": "js/main.js"}]
    assert "<style" not in source and "http" not in source


@pytest.mark.parametrize("file", JS_FILES)
def test_every_module_parses(node, file):
    result = subprocess.run(
        [node, "--check", str(WEB / "js" / file)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr


def _px(css, token):
    match = re.search(rf"{re.escape(token)}:\s*(\d+)px;", css)
    assert match, f"{token} missing or not in px"
    return int(match.group(1))


def test_style_tokens_touch_targets_portrait_and_reduced_motion():
    css = (WEB / "style.css").read_text()
    root = re.search(r":root\s*\{(.*?)\}", css, re.S).group(1)
    for prefix in ("--color-", "--space-", "--radius-", "--font-size-"):
        assert re.search(rf"{prefix}[\w-]+:", root), prefix
    assert _px(root, "--font-size-base") >= 20
    assert all(int(size) >= 20 for size in re.findall(r"--font-size-[\w-]+:\s*(\d+)px", root))
    assert _px(root, "--touch-target") >= 44
    controls = re.search(r"button,\s*select,\s*input,\s*textarea\s*\{(.*?)\}", css, re.S)
    assert "min-height: var(--touch-target);" in controls.group(1)
    assert "min-width: var(--touch-target);" in controls.group(1)
    assert "font-size: var(--font-size-base);" in re.search(r"html\s*\{(.*?)\}", css, re.S)[1]
    assert "@media (orientation: portrait) and (min-width: 1024px)" in css
    reduced = css.split("@media (prefers-reduced-motion: reduce)")[1]
    assert "transition-duration: 0.01ms !important" in reduced
    assert "animation-duration: 0.01ms !important" in reduced
    assert all(banned not in css for banned in ("@import", "url(", "@font-face", "http"))


def test_no_html_injection_sinks_in_the_ui():
    sources = [(WEB / "index.html").read_text(), (WEB / "admin.html").read_text()]
    sources += [(WEB / "js" / file).read_text() for file in JS_FILES]
    for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
        assert all(sink not in source for source in sources), sink


SPY = r"""
export function render(root, params, nav) {
  (globalThis.renders ??= []).push({screen: %s, root, params, nav, children: root.children.length});
}
"""


def test_main_shows_form_on_load_and_routes_only_known_screens(node):
    spies = {
        f"{name}.js": SPY % f'"{name}"'
        for name in ("form", "progress", "done", "gallery", "newworld")
    }
    run_ok(
        node,
        r"""
import assert from 'node:assert/strict';
import {flush} from './harness.js';
const app = document.querySelector('#app');
app.append(document.createElement('p'));
const {showScreen} = await import('./main.js');
await flush();
assert.equal(renders.length, 1);
assert.equal(renders[0].screen, 'form');
assert.equal(renders[0].root, app);
assert.deepEqual(renders[0].params, {});
assert.equal(renders[0].children, 0);
assert.equal(renders[0].nav.show, showScreen);
for (const bad of ['admin', '', 'Form', '../api', 'api', 'constructor', undefined, null, 1]) {
  assert.throws(() => showScreen(bad), /Unknown screen/);
}
assert.equal(renders.length, 1);
for (const name of ['progress', 'done', 'gallery', 'form']) {
  const params = {jobId: 'a b/c', position: 3};
  app.append(document.createElement('p'));
  await showScreen(name, params);
  const last = renders.at(-1);
  assert.equal(last.screen, name);
  assert.equal(last.params, params);
  assert.equal(last.root, app);
  assert.equal(last.children, 0);
  assert.equal(last.nav.show, showScreen);
}
await showScreen('done');
assert.deepEqual(renders.at(-1).params, {});
const count = renders.length;
await Promise.all([showScreen('done'), showScreen('gallery')]);
assert.deepEqual(renders.slice(count).map(render => render.screen), ['gallery']);
""",
        {**harness.web_modules(), **spies},
    )


LIFE_SPY = r"""
export async function render(root, params, nav) {
  (globalThis.renders ??= []).push({screen: %(name)s, nav, className: root.className,
    children: root.children.length, activeInRender: nav.active()});
  root.append(Object.assign(document.createElement('p'), {textContent: %(name)s}));
  await globalThis.hooks?.[%(name)s]?.(root, params, nav);
}
"""

LIFE_PRELUDE = r"""
import assert from 'node:assert/strict';
import {consoleErrors, flush} from './harness.js';
const app = document.querySelector('#app');
app.className = 'stale extra';
const {showScreen} = await import('./main.js');
await flush();
const markers = () => app.children.map(node => node.textContent);
const navOf = screen => renders.findLast(entry => entry.screen === screen).nav;
"""


def run_life(node, script):
    """Run `script` after LIFE_PRELUDE with every router screen replaced by LIFE_SPY."""
    spies = {
        f"{name}.js": LIFE_SPY % {"name": f'"{name}"'}
        for name in ("form", "progress", "done", "gallery", "newworld")
    }
    run_ok(node, LIFE_PRELUDE + script, {**harness.web_modules(), **spies})


def test_main_sets_the_app_class_for_each_screen(node):
    run_life(
        node,
        r"""
for (const name of ['done', 'gallery', 'form', 'progress', 'newworld']) {
  app.className = 'stale';
  await showScreen(name);
  const expected = `screen screen-${name}`;
  assert.deepEqual([renders.at(-1).className, app.className], [expected, expected]);
}
""",
    )


def test_main_runs_leave_callbacks_once_in_order_before_clearing_the_dom(node):
    run_life(
        node,
        r"""
const formNav = navOf('form');
const log = [];
formNav.onLeave(() => log.push({dom: markers(), active: formNav.active(), cls: app.className}));
formNav.onLeave(() => { log.push('throws'); throw new Error('leave boom'); });
const twice = () => log.push('twice');
formNav.onLeave(twice);
formNav.onLeave(twice);
await flush();
assert.deepEqual(log, []);
await showScreen('progress');
assert.deepEqual(log, [{dom: ['form'], active: false, cls: 'screen screen-form'}, 'throws',
  'twice', 'twice']);
assert.deepEqual(consoleErrors.map(args => args[0].message), ['leave boom']);
assert.deepEqual(markers(), ['progress']);
assert.equal(renders.at(-1).children, 0);
""",
    )


def test_main_nav_is_frozen_and_active_only_while_its_render_is_current(node):
    run_life(
        node,
        r"""
const form = renders[0];
assert.deepEqual([form.activeInRender, form.nav.active()], [true, true]);
let seen;
form.nav.onLeave(() => { seen = form.nav.active(); });
const pending = showScreen('progress');
assert.equal(form.nav.active(), true);
await pending;
const progressNav = navOf('progress');
assert.deepEqual([seen, form.nav.active(), progressNav.active()], [false, false, true]);
let progressLeaves = 0;
progressNav.onLeave(() => { progressLeaves += 1; });
const count = renders.length;
const [superseded] = await Promise.all([showScreen('done'), showScreen('gallery')]);
assert.equal(superseded, undefined);
assert.deepEqual(renders.slice(count).map(entry => entry.screen), ['gallery']);
assert.equal(progressLeaves, 1);
const states = [progressNav, form.nav, navOf('gallery')].map(nav => nav.active());
assert.deepEqual(states, [false, false, true]);
assert.equal(new Set(renders.map(entry => entry.nav)).size, renders.length);
for (const {nav} of renders) {
  assert.ok(Object.isFrozen(nav));
  assert.deepEqual(Object.keys(nav), ['show', 'onLeave', 'active']);
  assert.equal(nav.show, showScreen);
}
""",
    )


def test_async_screen_replaced_mid_render_writes_nothing_to_the_new_screen(node):
    run_life(
        node,
        r"""
let release;
const gate = new Promise(resolve => { release = resolve; });
const trace = [];
globalThis.hooks = {progress: async (root, params, nav) => {
  await gate;
  trace.push(nav.active());
  if (!nav.active()) return;
  root.append(Object.assign(document.createElement('p'), {textContent: 'late write'}));
}};
let settled = false;
const pending = showScreen('progress').then(() => { settled = true; });
await flush();
assert.deepEqual(markers(), ['progress']);
const progressNav = navOf('progress');
assert.equal(progressNav.active(), true);
await showScreen('done');
assert.deepEqual([progressNav.active(), settled], [false, false]);
release();
await pending;
assert.deepEqual([settled, trace], [true, [false]]);
assert.deepEqual(markers(), ['done']);
assert.equal(navOf('done').active(), true);
""",
    )


def test_harness_head_properties_console_errors_and_fake_timers(node):
    run_ok(
        node,
        r"""
import assert from 'node:assert/strict';
import {consoleErrors, flush, installFakeTimers} from './harness.js';
const app = document.querySelector('#app');
assert.equal(document.head.tagName, 'HEAD');
const link = document.createElement('link');
link.setAttribute('data-x', 'a b');
document.head.append(link);
const heads = ['link[data-x="a b"]', '[data-x]', '[data-x="c"]'].map(q => document.head
  .querySelector(q));
assert.deepEqual(heads, [link, link, null]);
assert.equal(document.querySelector('link'), null);
const blank = document.createElement('input');
assert.deepEqual(['src', 'alt', 'name', 'type', 'value', 'checked'].map(key => blank[key]),
  ['', '', '', '', '', false]);
const img = Object.assign(document.createElement('img'), {src: '/api/x?a=1', alt: 'A world'});
assert.deepEqual([img.getAttribute('src'), img.alt], ['/api/x?a=1', 'A world']);
const radio = Object.assign(document.createElement('input'), {type: 'radio', name: 'mode'});
Object.assign(radio, {value: 'add', checked: true});
app.append(radio);
assert.equal(app.querySelector('input[name="mode"]'), radio);
assert.deepEqual([radio.getAttribute('type'), radio.checked, radio.value], ['radio', true, 'add']);
for (const key of ['hidden', 'disabled', 'open']) {
  const element = document.createElement('details');
  const states = [element[key]];
  element[key] = true;
  states.push(element[key], element.getAttribute(key));
  element[key] = false;
  assert.deepEqual([...states, element.hasAttribute(key)], [false, true, '', false]);
}
assert.deepEqual(consoleErrors, []);
console.error('expected', 1);
assert.deepEqual(consoleErrors, [['expected', 1]]);
const [realInterval, realTimeout] = [setInterval, setTimeout];
const clock = installFakeTimers();
const ticks = [];
const slow = setInterval(tag => ticks.push(tag), 4000, 'slow');
const fast = setInterval(() => ticks.push('fast'), 1000);
clock.advance(3999);
assert.deepEqual(ticks, ['fast', 'fast', 'fast']);
clock.advance(1);
assert.deepEqual(ticks.slice(3), ['slow', 'fast']);
clearInterval(fast);
assert.deepEqual([clock.cleared, clock.active()], [[fast], [slow]]);
assert.deepEqual(clock.created.map(timer => [timer.id, timer.delay]), [[slow, 4000], [fast, 1000]]);
clock.advance(4000);
assert.deepEqual(ticks.slice(5), ['slow']);
assert.equal(setTimeout, realTimeout);
await flush();
clock.restore();
assert.equal(setInterval, realInterval);
""",
    )
