"""Play link: home and done screens offer one tap into Minecraft through /api/server/join."""

from tests.web.test_screen_form import SCREEN_PRELUDE, run_ok


def test_home_and_done_screens_link_to_the_join_redirect(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const plays = root => byTag(root, 'a').filter(link => link.className === 'play');
const form = await import('./form.js');
form.render(app, {}, nav);
await flush();
const [home] = plays(app);
assert.equal(plays(app).length, 1);
assert.equal(home.href, '/api/server/join');
assert.equal(home.textContent, '\u25b6\ufe0f Play in Minecraft');
const done = await import('./done.js');
const doneRoot = document.createElement('main');
await done.render(doneRoot, {jobId: 'j'}, nav);
assert.equal(plays(doneRoot).length, 1);
assert.equal(plays(doneRoot)[0].href, '/api/server/join');
""",
    )
