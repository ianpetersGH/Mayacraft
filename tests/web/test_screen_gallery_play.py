"""Gallery Play link: follow the active world and hide while the server is switching."""

import pytest

from tests.web.node_harness import run_ok
from tests.web.test_screen_done_gallery import SCREEN_PRELUDE


@pytest.mark.parametrize("succeeds", [True, False])
def test_play_waits_for_world_switch_and_recovers_after_failure(node, succeeds):
    run_ok(
        node,
        SCREEN_PRELUDE
        + f"const succeeds = {str(succeeds).lower()};"
        + r"""
const {render} = await import('./gallery.js');
const activation = deferred();
const worlds = [
  {created_at, id: 'old', title: 'Barn', is_active: true},
  {created_at, id: 'new', title: 'Castle', is_active: false},
];
let reads = 0;
fakeFetch((url, options) => options.method === 'POST' ? activation.promise :
  response(200, {worlds: ++reads === 1 ? worlds : worlds.map(world =>
    ({...world, is_active: world.id === 'new'}))}));
await render(app, {}, nav);
const oldPlay = app.querySelector('.play');
assert.equal(oldPlay.hidden, false);
const switching = dispatch(button('Load this world'), 'click')[0];
assert.equal(oldPlay.hidden, true);
activation.resolve(response(succeeds ? 200 : 503, succeeds ? {active_world: 'new'} : {}));
await switching;
const cards = byTag(app.querySelector('#worlds'), 'li');
const playingCard = cards[succeeds ? 1 : 0];
const inactiveCard = cards[succeeds ? 0 : 1];
assert.equal(playingCard.querySelector('.play').hidden, false);
assert.equal(playingCard.querySelector('.play').href, '/api/server/join');
assert.equal(inactiveCard.querySelector('.play'), null);
""",
    )
