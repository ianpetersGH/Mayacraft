"""Gallery: every world card links to its .mcworld download, for Minecraft and Realms."""

import re

from tests.web.test_screen_done_gallery import SCREEN_PRELUDE, WEB, run_ok


def test_every_card_links_its_mcworld(node):
    run_ok(
        node,
        SCREEN_PRELUDE
        + r"""
const {render} = await import('./gallery.js');
const worlds = [{created_at, id: 'castle', title: 'Castle', is_active: true},
  {created_at, id: 'w /?#', title: 'Boat', is_active: false}];
fakeFetch(() => response(200, {worlds}));
await render(app, {}, nav);
const cards = byTag(app.querySelector('#worlds'), 'li');
const links = cards.map(card => card.querySelectorAll('.download'));
assert.deepEqual(links.map(found => found.length), [1, 1]);
assert.deepEqual(links.map(([link]) => link.href),
  ['/api/worlds/castle/world.mcworld', '/api/worlds/w%20%2F%3F%23/world.mcworld']);
assert.deepEqual(links.map(([link]) => [link.className, link.textContent]),
  Array(2).fill(['download', 'Download for Realms']));
assert.equal(cards[1].children.at(-1), links[1][0]);  // under the Load button
""",
    )


def test_download_link_style_is_scoped_and_a_touch_target():
    css = (WEB / "css" / "gallery.css").read_text()
    rule = re.search(r"\.screen-gallery a\.download \{([^}]*)\}", css)
    assert rule and "min-height: var(--touch-target)" in rule.group(1)
