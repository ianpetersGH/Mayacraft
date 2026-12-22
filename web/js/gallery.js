/**
 * Gallery screen: the world library, inclusive build sizes, the settings of worlds made on
 * the New world screen, world activation, a .mcworld download per world (to import into
 * Minecraft and put on a Realm), and buttons to build or make a new world.
 */

import {element, previewImage} from "./dom.js";
import {activateWorld, listWorlds, setWorldCheats} from "./api.js";
import {playLink} from "./play.js";


/** Render the world library. Example: await render(root, {}, nav). */
export async function render(root, params, nav) {
  const heading = Object.assign(document.createElement("h1"), {textContent: "Your worlds"});
  const status = Object.assign(document.createElement("p"), {textContent: "Loading worlds..."});
  status.setAttribute("role", "status");
  const list = Object.assign(document.createElement("ul"), {id: "worlds"});
  const again = Object.assign(document.createElement("button"), {
    type: "button", textContent: "Build something new",
  });
  const buildNew = () => nav.show("form");
  again.addEventListener("click", buildNew);
  const makeWorld = Object.assign(document.createElement("button"), {
    type: "button", textContent: "Make a new world",
  });
  const showNewWorld = () => nav.show("newworld");
  makeWorld.addEventListener("click", showNewWorld);
  root.append(heading, status, list, again, makeWorld);
  let loads = [];
  let pending = false;

  try {
    const {worlds} = await listWorlds();
    if (!nav.active()) return;
    showWorlds(worlds);
    status.textContent = worlds.length === 0 ? "No worlds yet." : "";
  } catch (error) {
    if (!nav.active()) return;
    status.textContent = `Could not load worlds: ${error instanceof Error ? error.message : error}`;
  }

  function showWorlds(worlds) {
    loads = [];
    list.replaceChildren();
    for (const world of worlds) {
      const item = document.createElement("li");
      item.append(element("span", world.title, "title"), element("p", world.created_at.slice(0, 10), "date"));
      if (world.bbox || !world.settings) item.append(element("p", sizeText(world.bbox), "size"));
      if (world.settings) item.append(element("p", settingsText(world), "settings"));
      const preview = previewImage(world, world.title);
      if (preview) item.append(preview);
      if (world.is_active) {
        item.append(element("span", "Playing now", "badge"), playLink());
      } else {
        const button = Object.assign(document.createElement("button"), {
          type: "button", textContent: "Load this world", disabled: pending,
        });
        const onClick = () => loadWorld(world);
        button.addEventListener("click", onClick);
        loads.push(button);
        item.append(button);
      }
      const enabled = world.cheats ?? world.settings?.cheats ?? true;
      const toggle = Object.assign(document.createElement("button"), {
        type: "button", textContent: `Allow cheats: ${enabled ? "On" : "Off"}`, disabled: pending,
      });
      toggle.setAttribute("aria-pressed", String(enabled));
      const onToggle = () => changeCheats(world, !enabled);
      toggle.addEventListener("click", onToggle);
      loads.push(toggle);
      item.append(toggle, element("p", world.is_active
        ? "Changing cheats restarts the server. Cheats can disable achievements permanently."
        : "Cheats can disable achievements permanently.", "cheats-help"));
      item.append(Object.assign(document.createElement("a"), {
        href: `/api/worlds/${encodeURIComponent(world.id)}/world.mcworld`,
        className: "download", textContent: "Download for Realms",
      }));
      list.append(item);
    }
  }

  function disableLoads(disabled) {
    loads.forEach(button => { button.disabled = disabled; });
    list.querySelectorAll(".play").forEach(link => { link.hidden = disabled; });
  }

  async function changeCheats(world, cheats) {
    if (pending || !nav.active()) return;
    pending = true;
    disableLoads(true);
    status.textContent = "Saving cheats setting...";
    try {
      await setWorldCheats(world.id, cheats);
      if (!nav.active()) return;
      const {worlds} = await listWorlds();
      if (!nav.active()) return;
      showWorlds(worlds);
      status.textContent = `Cheats ${cheats ? "on" : "off"}: ${world.title}`;
    } catch (error) {
      if (!nav.active()) return;
      status.textContent = error.status === 503 ? "The server is busy. Try again in a moment."
        : "Could not change cheats. Your previous setting was restored if recovery succeeded.";
    } finally {
      if (nav.active()) { pending = false; disableLoads(false); }
    }
  }

  async function loadWorld(world) {
    if (pending) return;
    pending = true;
    disableLoads(true);
    try {
      await activateWorld(world.id);
      if (!nav.active()) return;
      const {worlds} = await listWorlds();
      if (!nav.active()) return;
      showWorlds(worlds);
      status.textContent = `Now playing: ${world.title}`;
    } catch (error) {
      if (!nav.active()) return;
      status.textContent = loadError(error.status);
    } finally {
      if (nav.active()) {
        pending = false;
        disableLoads(false);
      }
    }
  }
}


const CAPITAL = word => word.charAt(0).toUpperCase() + word.slice(1);

// A world made on the New world screen: "Natural, seed 42 · Survival · Easy · Bedrock 1.26.52.3".
function settingsText(world) {
  const {seed, game_mode: mode, difficulty} = world.settings;
  const terrain = world.basemap === "natural" ? `Natural, seed ${seed}`
    : `Flat ${String(world.basemap)}`;
  const parts = [terrain, CAPITAL(String(mode)), CAPITAL(String(difficulty))];
  if (world.bedrock_version) parts.push(`Bedrock ${world.bedrock_version}`);
  return parts.join(" · ");
}

function sizeText(bbox) {
  if (!bbox) return "Size unknown";
  const [width, height, depth] = bbox.max.map((value, axis) => value - bbox.min[axis] + 1);
  return `${width} × ${depth} blocks, ${height} high`;
}

function loadError(status) {
  if (status === 503) return "The server is busy. Try again in a moment.";
  if (status === 404) return "That world is missing.";
  return "Could not load that world.";
}
