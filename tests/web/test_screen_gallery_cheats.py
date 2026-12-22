"""Gallery: every world has a working on/off toggle; pending/stale/errors remain safe."""

import pytest

from tests.web.test_screen_done_gallery import SCREEN_PRELUDE, run_ok


@pytest.mark.parametrize("active_world", [True, False])
@pytest.mark.parametrize("enabled", [True, False])
def test_toggle_sends_explicit_boolean_and_refreshes(node, active_world, enabled):
    run_ok(
        node,
        SCREEN_PRELUDE
        + f"const enabled = {str(enabled).lower()}, playing = {str(active_world).lower()};"
        + r"""
const {render} = await import('./gallery.js');
let value = enabled;
const pending = deferred();
const calls = fakeFetch((url, options) => {
  if (options.method === 'PATCH') { value = !value; return pending.promise; }
  const world = {created_at, id: 'w /?#', title: 'World', is_active: playing, cheats: value};
  return response(200, {worlds: [world]});
});
await render(app, {}, nav);
const caption = value => `Allow cheats: ${value ? 'On' : 'Off'}`;
const toggle = button(caption(enabled));
assert.equal(toggle.getAttribute('aria-pressed'), String(enabled));
const completion = dispatch(toggle, 'click')[0];
assert.ok(byTag(app.querySelector('#worlds'), 'button').every(button => button.disabled));
dispatch(toggle, 'click');
assert.equal(calls.length, 2);
assert.equal(calls[1].url, '/api/worlds/w%20%2F%3F%23/cheats');
assert.equal(calls[1].options.method, 'PATCH');
assert.deepEqual(JSON.parse(calls[1].options.body), {cheats: !enabled});
pending.resolve(response(200, {world: {cheats: !enabled}}));
await completion;
assert.equal(button(caption(!enabled)).disabled, false);
assert.match(status().textContent, /Cheats (on|off): World/);
""",
    )


@pytest.mark.parametrize("leave_early", [False, True])
def test_toggle_failure_and_stale_completion(node, leave_early):
    run_ok(
        node,
        SCREEN_PRELUDE
        + f"const leaveEarly = {str(leave_early).lower()};"
        + r"""
const {render} = await import('./gallery.js');
const pending = deferred();
const calls = fakeFetch((url, options) => options.method === 'PATCH' ? pending.promise
  : response(200, {worlds: [{created_at, id: 'w', title: 'World',
    is_active: true, cheats: false}]}));
await render(app, {}, nav);
const toggle = button('Allow cheats: Off');
const completion = dispatch(toggle, 'click')[0];
if (leaveEarly) leave();
pending.resolve(response(503, {error: 'server busy'}));
await completion;
if (leaveEarly) assert.equal(app.textContent, 'New screen');
else {
  assert.equal(status().textContent, 'The server is busy. Try again in a moment.');
  assert.equal(toggle.disabled, false);
  assert.equal(toggle.textContent, 'Allow cheats: Off');
}
assert.equal(calls.length, 2);
""",
    )
