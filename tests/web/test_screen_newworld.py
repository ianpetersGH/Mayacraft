"""New world screen: Create New World settings, the request it sends, and the ready view."""

from tests.web.test_screen_form import SCREEN_PRELUDE, run_ok

PRELUDE = (
    SCREEN_PRELUDE
    + r"""
const WORLD = {id: 'w1', title: 'Wild', settings: {seed: '-1718501946501227358'}};
const ok = url => url === '/api/worlds' ? response(201, {world: WORLD})
  : response(200, {active_world: 'w1'});
const body = calls => JSON.parse(calls.find(call => call.url === '/api/worlds').options.body);
const submit = () => Promise.all(dispatch(app.querySelector('#new-world-form'), 'submit'));
const {render} = await import('./newworld.js');
"""
)

RULES = (
    "{showcoordinates: false, showdaysplayed: false, dofiretick: false, tntexplodes: true, "
    "respawnblocksexplode: true, domobloot: true, naturalregeneration: true, dotiledrops: true, "
    "doimmediaterespawn: false, pvp: true, recipesunlock: true, dodaylightcycle: true, "
    "keepinventory: false, domobspawning: true, mobgriefing: true, doentitydrops: true, "
    "doweathercycle: true, spawnradius: 0, randomtickspeed: 1, playerssleepingpercentage: 100}"
)


def test_defaults_make_a_natural_world_then_play_it(node):
    run_ok(
        node,
        PRELUDE
        + f"const RULES = {RULES};\n"
        + r"""
const calls = fakeFetch(ok);
render(app, {}, nav);
assert.equal(app.querySelector('#ground').hidden, true);
assert.equal(app.querySelector('#more-options').open, false);
await submit();
assert.deepEqual(body(calls), {title: 'My world', terrain: 'natural', seed: null,
  game_mode: 'creative', difficulty: 'peaceful', cheats: true, starting_map: false,
  bonus_chest: false, game_rules: RULES});
assert.deepEqual(calls.map(call => [call.url, call.options.method]),
  [['/api/worlds', 'POST'], ['/api/worlds/w1/activate', 'POST']]);
assert.equal(app.querySelector('#new-world-form').hidden, true);
assert.equal(app.querySelector('#ready').hidden, false);
assert.equal(app.querySelector('#seed-shown').textContent, 'Seed: -1718501946501227358');
const map = app.querySelector('#world-map');
assert.deepEqual([map.src, map.hidden], ['/api/worlds/w1/preview.png', false]);
dispatch(map, 'error');
assert.equal(map.hidden, true);
const [play] = byTag(app.querySelector('#ready'), 'a');
assert.deepEqual([play.className, play.href], ['play', '/api/server/join']);
dispatch(app.querySelector('#worlds-button'), 'click');
assert.deepEqual(shown.at(-1), ['gallery', undefined]);
""",
    )


def test_flat_world_seed_and_settings_reach_the_request(node):
    run_ok(
        node,
        PRELUDE
        + r"""
const calls = fakeFetch(ok);
render(app, {}, nav);
app.querySelector('#seed').value = ' -1718501946501227358 ';
choose('game_mode', 'survival');
choose('difficulty', 'hard');
app.querySelector('#option-keepinventory').checked = true;
app.querySelector('#option-bonus_chest').checked = true;
app.querySelector('#option-randomtickspeed').value = '3';
app.querySelector('#world-name').value = '  Mine  ';
await submit();
let sent = body(calls);
assert.equal(sent.seed, '-1718501946501227358');
assert.deepEqual([sent.title, sent.game_mode, sent.difficulty, sent.bonus_chest],
  ['Mine', 'survival', 'hard', true]);
assert.deepEqual([sent.game_rules.keepinventory, sent.game_rules.randomtickspeed], [true, 3]);
render(app, {}, nav);
const flat = fakeFetch(ok);
choose('terrain_type', 'flat');
assert.equal(app.querySelector('#ground').hidden, false);
assert.equal(app.querySelector('#seed').parentNode.hidden, true);
choose('ground', 'sand');
await submit();
sent = body(flat);
assert.deepEqual([sent.terrain, sent.seed], ['sand', null]);
""",
    )


def test_bad_seed_or_number_is_explained_without_a_request(node):
    run_ok(
        node,
        PRELUDE
        + r"""
const calls = fakeFetch(ok);
render(app, {}, nav);
for (const seed of ['12a', '9223372036854775808', '1.5']) {
  app.querySelector('#seed').value = seed;
  await submit();
  assert.match(app.querySelector('#error').textContent, /seed must be a whole number/);
}
app.querySelector('#seed').value = '-9223372036854775808';
app.querySelector('#option-spawnradius').value = '200';
await submit();
assert.match(app.querySelector('#error').textContent, /Respawn radius .* 0 to 128/);
assert.equal(calls.length, 0);
""",
    )


def test_failures_keep_the_form_and_say_what_happened(node):
    run_ok(
        node,
        PRELUDE
        + r"""
fakeFetch(() => response(422, {detail: 'mayacraft-export: unknown game rule "cows"'}));
render(app, {}, nav);
await submit();
assert.equal(app.querySelector('#error').textContent,
  'Could not make that world: mayacraft-export: unknown game rule "cows"');
assert.equal(app.querySelector('#make-button').disabled, false);
assert.equal(app.querySelector('#ready').hidden, true);
fakeFetch(url => url === '/api/worlds' ? response(201, {world: WORLD}) : response(503, 'busy'));
await submit();
assert.match(app.querySelector('#error').textContent, /saved, but the server is busy/);
fakeFetch(url => url === '/api/worlds' ? response(201, {world: WORLD}) : response(500, 'x'));
await submit();
assert.match(app.querySelector('#error').textContent, /saved, but the server could not open/);
dispatch(app.querySelector('#back-button'), 'click');
assert.deepEqual(shown.at(-1), ['form', undefined]);
""",
    )


def test_leaving_before_the_reply_touches_nothing(node):
    run_ok(
        node,
        PRELUDE
        + r"""
let release;
const reply = response(201, {world: WORLD});
fakeFetch(() => new Promise(resolve => { release = () => resolve(reply); }));
render(app, {}, nav);
const pending = submit();
await flush();
const before = app.querySelector('#status').textContent;
leave();
release();
await pending;
assert.equal(app.querySelector('#status').textContent, before);
assert.equal(app.querySelector('#ready').hidden, true);
""",
    )
