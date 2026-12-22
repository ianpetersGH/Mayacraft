"""Parent panel LLM test: explicit clicks, pending/stale guards and text-only results."""

import pytest

from tests.web import test_screen_admin as admin


def test_test_llm_client_method_response_and_errors(node):
    admin.run_ok(
        node,
        r"""
import assert from 'node:assert/strict';
import {fakeFetch, response} from './harness.js';
import {testLLM} from './api.js';
const body = {status: 'ok', provider: 'fake', reply: 'OK'};
const calls = fakeFetch(() => response(200, body));
assert.deepEqual(await testLLM(), body);
assert.deepEqual(calls.map(call => [call.url, call.options]),
  [['/api/llm/test', {method: 'POST'}]]);
for (const status of [502, 500, 503]) {
  const text = JSON.stringify({error: 'fixture failed'});
  fakeFetch(() => response(status, text));
  await assert.rejects(testLLM(), error => error.status === status && error.body === text);
}
fakeFetch(() => { throw new TypeError('offline'); });
await assert.rejects(testLLM(), /offline/);
""",
    )


def test_click_only_one_pending_call_latency_text_and_repeated_click(node):
    admin.run_ok(
        node,
        admin.PANEL_PRELUDE
        + r"""
await loadPanel(root);
assert.equal(posts().length, 0);
const clock = installFakeTimers();
let resolve;
const requests = fakeFetch((url, options) => {
  assert.equal(url, '/api/llm/test');
  assert.equal(options.method, 'POST');
  return new Promise(done => { resolve = done; });
});
let now = 1000;
Date.now = () => now;
const testing = click('Test LLM');
const test = button('Test LLM');
const llmResult = root.querySelector('.llm-result');
assert.equal(test.disabled, true);
assert.equal(llmResult.textContent, 'Testing LLM…');
await Promise.all(dispatch(test, 'click'));
assert.equal(requests.length, 1);
now = 1025;
resolve(response(200, {status: 'ok', provider: '<b>fake</b>', reply: '<img src=x>'}));
await testing;
assert.equal(test.disabled, false);
assert.equal(llmResult.textContent, 'LLM test succeeded (25 ms): <b>fake</b>: <img src=x>');
assert.equal(llmResult.getAttribute('role'), 'status');
assert.equal(llmResult.children.length, 0);
assert.equal(byTag(root, 'img').length, 0);
const again = click('Test LLM');
assert.equal(requests.length, 2);
resolve(response(200, {status: 'ok', provider: 'fake', reply: 'OK'}));
await again;
assert.equal(clock.created.length, 0);
assert.equal(FakeEventSource.instances.length, 0);
clock.restore();
""",
    )


@pytest.mark.parametrize("network", [False, True])
def test_errors_render_as_text_and_reenable_button(node, network):
    admin.run_ok(
        node,
        admin.PANEL_PRELUDE
        + f"const network = {str(network).lower()};\n"
        + r"""
await loadPanel(root);
const requests = fakeFetch(() => {
  if (network) throw new Error('<b>network lost</b>');
  return response(502, {error: '<script>provider failed</script>'});
});
await click('Test LLM');
const llmResult = root.querySelector('.llm-result');
assert.equal(llmResult.textContent, network ? 'LLM test failed: <b>network lost</b>' :
  'LLM test failed: HTTP 502: <script>provider failed</script>');
assert.equal(llmResult.getAttribute('role'), 'alert');
assert.equal(llmResult.children.length, 0);
assert.equal(button('Test LLM').disabled, false);
assert.equal(requests.length, 1);
""",
    )
