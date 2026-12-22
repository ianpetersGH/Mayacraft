/**
 * Screen router: renders the latest requested screen inside #app.
 * Each screen gets nav.show, nav.active and nav.onLeave.
 * Check nav.active after awaits and in asynchronous callbacks.
 * Register cleanup for timers and streams synchronously during render.
 * Leaving marks the screen inactive, runs cleanup and clears its DOM.
 * Screen styles are linked by index.html and scoped by the app class.
 */

const SCREENS = ["form", "progress", "done", "gallery", "newworld"];
let latest = 0;
let current = null;

/** Show a screen. Example: showScreen("progress", {jobId: "20261005-a1b2", position: 1}). */
export function showScreen(name, params = {}) {
  if (!SCREENS.includes(name)) {
    throw new Error(`Unknown screen: ${String(name)}`);
  }
  const ticket = ++latest;
  return import(`./${name}.js`).then((screen) => {
    if (ticket !== latest) {
      return undefined;
    }
    leave(current);
    const root = document.querySelector("#app");
    root.className = `screen screen-${name}`;
    root.replaceChildren();
    current = {active: true, callbacks: []};
    return screen.render(root, params, navFor(current));
  });
}

function navFor(registry) {
  return Object.freeze({
    show: showScreen,
    onLeave: fn => { registry.callbacks.push(fn); },
    active: () => registry.active,
  });
}

function leave(registry) {
  if (registry === null) {
    return;
  }
  registry.active = false;
  const callbacks = registry.callbacks;
  registry.callbacks = [];
  callbacks.forEach(runSafely);
}

function runSafely(fn) {
  try {
    fn();
  } catch (error) {
    console.error(error);
  }
}

showScreen("form");
