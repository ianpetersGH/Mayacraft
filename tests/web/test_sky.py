"""Sky controls: Day and Night set the playing world's time and report it as text."""

from tests.web.test_screen_form import SCREEN_PRELUDE, run_ok


def test_night_and_day_buttons_set_the_sky(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const {render} = await import('./form.js');
render(app, {}, nav);
await flush();
const skyStatus = app.querySelector('#sky-status');
assert.equal(skyStatus.getAttribute('role'), 'status');
let calls = fakeFetch(() => response(200, {time: 'night'}));
await Promise.all(dispatch(app.querySelector('#sky-night'), 'click'));
assert.equal(calls[0].url, '/api/server/time/night');
assert.equal(calls[0].options.method, 'POST');
assert.equal(skyStatus.textContent, "It's night in your world. Look for glowing things!");
assert.equal(app.querySelector('#sky-day').disabled, false);
calls = fakeFetch(() => response(503, {error: 'down'}));
await Promise.all(dispatch(app.querySelector('#sky-day'), 'click'));
assert.equal(calls[0].url, '/api/server/time/day');
assert.equal(skyStatus.textContent, "The sky didn't change. Is the server running?");
fakeFetch(() => response(200, {time: 'day'}));
const pending = dispatch(app.querySelector('#sky-day'), 'click');
leave();
await Promise.all(pending);
assert.equal(skyStatus.textContent, 'Changing the sky...');
""",
    )
