"""Node harness: runs an ES-module test script against web modules with offline fakes.

`run(node, script)` serves every `web/js/*.js` file (or the `modules` given) as a data:
URL. A resolve hook maps `./<name>.js` imported from any of them, including the test
script, to the module named `<name>.js`, so static and dynamic imports both work. The
script may also import `./harness.js`, the fakes installed before it runs:

- `fetch` rejects until a test calls `fakeFetch(handler)`; `response(status, body)`.
- `EventSource` is `FakeEventSource` (`instances`, `emit(event)`, `closed` count).
- `document` is a fresh fake DOM whose body holds `<main id="app">` and whose `head` is an
  empty element (append, querySelector); `innerHTML`, `outerHTML` and `insertAdjacentHTML`
  throw. Selectors: `#id`, `.class`, `tag`, `[attr]`, `[attr="value"]`, `tag[attr="value"]`.
  `src`, `alt`, `name` and `type` reflect string attributes; `hidden`, `disabled` and `open`
  reflect boolean attributes; `checked` (false) and `value` ('') are plain properties.
  Helpers: `findAll`, `find`, `byTag`, `dispatch(element, type)` (returns the listeners'
  results), `flush()`, `installDom()`.
- `consoleErrors` collects the arguments of every `console.error` call (still printed).
- `installFakeTimers()` (optional) swaps `setInterval`/`clearInterval` for spies on a virtual
  clock: `{created, cleared, active(), advance(ms), restore()}`. `setTimeout` stays real.

Nothing touches the network or a browser.
"""

import base64
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

WEB_JS = Path(__file__).resolve().parents[2] / "web" / "js"
TEST_MODULE = "__test__.js"

HOOKS = r"""
let modules = {};
export function initialize(data) { modules = data.modules; }
export async function resolve(specifier, context, nextResolve) {
  const parent = context.parentURL ?? '';
  if (parent.startsWith('data:') && specifier.startsWith('./')) {
    const name = specifier.slice(2);
    if (!Object.hasOwn(modules, name)) throw new Error(`node_harness: no module ${specifier}`);
    return {url: modules[name], shortCircuit: true};
  }
  return nextResolve(specifier, context);
}
"""

FAKES = r"""
export class FakeText {
  constructor(text) { this.nodeType = 3; this.textContent = String(text); this.parentNode = null; }
}

export class FakeElement {
  constructor(tag, ownerDocument) {
    Object.assign(this, {nodeType: 1, tagName: tag.toUpperCase(), ownerDocument,
      parentNode: null, childNodes: [], attributes: {}, listeners: {}, dataset: {}, style: {},
      className: '', disabled: false, hidden: false, value: '', checked: false});
  }
  get id() { return this.attributes.id ?? ''; }
  set id(value) { this.attributes.id = String(value); }
  get src() { return this.attributes.src ?? ''; }
  set src(value) { this.attributes.src = String(value); }
  get alt() { return this.attributes.alt ?? ''; }
  set alt(value) { this.attributes.alt = String(value); }
  get name() { return this.attributes.name ?? ''; }
  set name(value) { this.attributes.name = String(value); }
  get type() { return this.attributes.type ?? ''; }
  set type(value) { this.attributes.type = String(value); }
  get disabled() { return this.hasAttribute('disabled'); }
  set disabled(value) { this.toggleAttribute('disabled', Boolean(value)); }
  get hidden() { return this.hasAttribute('hidden'); }
  set hidden(value) { this.toggleAttribute('hidden', Boolean(value)); }
  get open() { return this.hasAttribute('open'); }
  set open(value) { this.toggleAttribute('open', Boolean(value)); }
  get children() { return this.childNodes.filter(node => node.nodeType === 1); }
  get textContent() { return this.childNodes.map(node => node.textContent).join(''); }
  set textContent(value) {
    const text = value === null || value === undefined ? '' : String(value);
    this.replaceChildren(...(text === '' ? [] : [text]));
  }
  get innerHTML() { throw new Error('innerHTML is not allowed'); }
  set innerHTML(value) { throw new Error('innerHTML is not allowed'); }
  get outerHTML() { throw new Error('outerHTML is not allowed'); }
  set outerHTML(value) { throw new Error('outerHTML is not allowed'); }
  insertAdjacentHTML() { throw new Error('insertAdjacentHTML is not allowed'); }
  get classList() {
    const names = () => this.className.split(/\s+/).filter(Boolean);
    return {
      contains: name => names().includes(name),
      add: (...added) => { this.className = [...new Set([...names(), ...added])].join(' '); },
      remove: (...removed) => {
        this.className = names().filter(name => !removed.includes(name)).join(' ');
      },
    };
  }
  append(...nodes) {
    for (const node of nodes) {
      const child = typeof node === 'string' ? new FakeText(node) : node;
      if (child.parentNode) child.parentNode.removeChild(child);
      child.parentNode = this;
      this.childNodes.push(child);
    }
  }
  appendChild(node) { this.append(node); return node; }
  removeChild(node) {
    this.childNodes = this.childNodes.filter(child => child !== node);
    node.parentNode = null;
    return node;
  }
  remove() { if (this.parentNode) this.parentNode.removeChild(this); }
  replaceChildren(...nodes) {
    for (const child of this.childNodes) child.parentNode = null;
    this.childNodes = [];
    this.append(...nodes);
  }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  getAttribute(name) { return Object.hasOwn(this.attributes, name) ? this.attributes[name] : null; }
  hasAttribute(name) { return Object.hasOwn(this.attributes, name); }
  removeAttribute(name) { delete this.attributes[name]; }
  toggleAttribute(name, force) {
    const on = force === undefined ? !this.hasAttribute(name) : Boolean(force);
    if (on) this.attributes[name] = this.attributes[name] ?? ''; else delete this.attributes[name];
    return on;
  }
  addEventListener(type, listener) { (this.listeners[type] ??= []).push(listener); }
  removeEventListener(type, listener) {
    this.listeners[type] = (this.listeners[type] ?? []).filter(item => item !== listener);
  }
  querySelector(selector) { return findAll(this, matcher(selector))[0] ?? null; }
  querySelectorAll(selector) { return findAll(this, matcher(selector)); }
  focus() {}
}

function matcher(selector) {
  const attribute = /^([a-z][a-z0-9-]*)?\[([\w-]+)(?:="([^"]*)")?\]$/i.exec(selector);
  if (attribute) {
    const [, tag, name, value] = attribute;
    return node => (!tag || node.tagName === tag.toUpperCase()) && node.hasAttribute(name) &&
      (value === undefined || node.getAttribute(name) === value);
  }
  if (selector.startsWith('#')) return node => node.id === selector.slice(1);
  if (selector.startsWith('.')) return node => node.classList.contains(selector.slice(1));
  return node => node.tagName === selector.toUpperCase();
}

export function findAll(root, predicate) {
  const found = [];
  for (const child of root.children) {
    if (predicate(child)) found.push(child);
    found.push(...findAll(child, predicate));
  }
  return found;
}
export const find = (root, predicate) => findAll(root, predicate)[0] ?? null;
export const byTag = (root, tag) => findAll(root, node => node.tagName === tag.toUpperCase());

export function dispatch(element, type, init = {}) {
  const event = {type, target: element, defaultPrevented: false, ...init};
  event.preventDefault ??= () => { event.defaultPrevented = true; };
  return (element.listeners[type] ?? []).map(listener => listener(event));
}

export function installDom() {
  const document = {
    createElement: tag => new FakeElement(tag, document),
    createTextNode: text => new FakeText(text),
    querySelector: selector => document.body.querySelector(selector),
    querySelectorAll: selector => document.body.querySelectorAll(selector),
    getElementById: id => document.body.querySelector('#' + id),
  };
  document.head = new FakeElement('head', document);
  document.body = new FakeElement('body', document);
  const app = document.createElement('main');
  app.id = 'app';
  app.setAttribute('aria-live', 'polite');
  document.body.append(app);
  globalThis.document = document;
  return {document, app};
}

export class FakeEventSource {
  static instances = [];
  constructor(url) {
    Object.assign(this, {url, closed: 0, onmessage: null});
    FakeEventSource.instances.push(this);
  }
  close() { this.closed += 1; }
  emit(event) { this.onmessage({data: JSON.stringify(event)}); }
}

export function response(status, body) {
  return {
    ok: status >= 200 && status < 300, status,
    json: async () => (typeof body === 'string' ? JSON.parse(body) : body),
    text: async () => (typeof body === 'string' ? body : JSON.stringify(body)),
  };
}

export function fakeFetch(handler) {
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({url, options});
    return handler(url, options);
  };
  return calls;
}

export const consoleErrors = [];

export function installFakeTimers() {
  const original = {setInterval: globalThis.setInterval, clearInterval: globalThis.clearInterval};
  const timers = new Map();
  let now = 0;
  let next = 1;
  const clock = {
    created: [],
    cleared: [],
    active: () => [...timers.keys()],
    advance(ms) {
      const target = now + ms;
      for (;;) {
        const due = [...timers.values()].filter(timer => timer.due <= target)
          .sort((a, b) => a.due - b.due || a.id - b.id)[0];
        if (!due) break;
        now = due.due;
        due.due += due.delay;
        due.fn(...due.args);
      }
      now = target;
    },
    restore() { Object.assign(globalThis, original); },
  };
  globalThis.setInterval = (fn, delay = 0, ...args) => {
    const id = next++;
    const step = Math.max(1, Number(delay) || 0);
    timers.set(id, {id, fn, args, delay: step, due: now + step});
    clock.created.push({id, fn, delay});
    return id;
  };
  globalThis.clearInterval = id => {
    clock.cleared.push(id);
    timers.delete(id);
  };
  return clock;
}

export const flush = async (turns = 10) => {
  for (let turn = 0; turn < turns; turn += 1) await new Promise(resolve => setTimeout(resolve, 0));
};

export function install() {
  const error = console.error.bind(console);
  console.error = (...args) => { consoleErrors.push(args); error(...args); };
  globalThis.fetch = async url => { throw new Error(`node_harness: unexpected fetch ${url}`); };
  globalThis.EventSource = FakeEventSource;
  installDom();
}
"""

BOOTSTRAP = r"""
import {register} from 'node:module';
const modules = JSON.parse(%s);
register(%s, {data: {modules}});
const harness = await import(modules['harness.js']);
harness.install();
await import(modules[%s]);
"""


def data_url(source: str) -> str:
    """Encode an ES module as a data: URL. Example: `data_url("export const a = 1;")`."""
    return "data:text/javascript;base64," + base64.b64encode(source.encode()).decode()


def web_modules() -> dict[str, str]:
    """Return every web/js module source by file name, e.g. `{"api.js": "..."}`."""
    return {path.name: path.read_text() for path in sorted(WEB_JS.glob("*.js"))}


def require_node() -> str:
    """Return the node path; fail when the CI env var is set, else skip, if it is missing."""
    node = shutil.which("node")
    if node is None:
        reason = "node is not on PATH: cannot run the JavaScript checks"
        if "CI" in os.environ:
            pytest.fail(reason)
        pytest.skip(reason)
    return node


def run(node: str, script: str, modules: dict[str, str] | None = None) -> tuple[int, str]:
    """Run `script` as an ES module with `modules` (default: web/js) and the fakes.

    Returns the exit code and the combined stdout and stderr.
    Example: `code, output = run(node, "import {getHealth} from './api.js';")`.
    """
    sources = web_modules() if modules is None else dict(modules)
    sources["harness.js"] = FAKES
    sources[TEST_MODULE] = script
    urls = {name: data_url(source) for name, source in sources.items()}
    bootstrap = BOOTSTRAP % (
        json.dumps(json.dumps(urls)),
        json.dumps(data_url(HOOKS)),
        json.dumps(TEST_MODULE),
    )
    result = subprocess.run(
        [node, "--input-type=module"],
        input=bootstrap,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return result.returncode, result.stdout + result.stderr


def run_ok(node, script, modules=None):
    """Run an offline browser script and report its Node diagnostics on failure."""
    code, output = run(node, script, modules)
    assert code == 0, output
