/**
 * New world screen: Minecraft's Create New World options, then the server switches to it.
 *
 * Screen contract: render(root, params, nav) builds the DOM with createElement and
 * textContent only. A name (max 60 characters, default "My world"); world type Natural
 * (Bedrock's own terrain from a seed, the default) or Flat with the five grounds; a seed box
 * for Natural (empty means random; digits sent as a string so 64-bit seeds stay exact);
 * game mode and difficulty (defaults creative and peaceful); and "More options", a <details>
 * with cheats, starting map, bonus chest, the switches in RULES and the numbers in NUMBERS.
 * Submit calls createWorld then activateWorld, with progress as text; then it shows the
 * world's map (hidden if it has none), the seed, the Play in Minecraft link and My worlds.
 * Async completions write only while nav.active().
 */

import {label, radioGroup} from "./dom.js";
import {activateWorld, createWorld} from "./api.js";
import {playLink} from "./play.js";

const CHOICES = [
  {name: "terrain_type", label: "World type", value: "natural",
    options: [["natural", "Natural"], ["flat", "Flat"]]},
  {name: "ground", label: "Ground", value: "grass",
    options: [["grass", "Grass"], ["sand", "Sand"], ["snow", "Snow"], ["water", "Water"],
      ["stone", "Stone"]]},
  {name: "game_mode", label: "Game mode", value: "creative",
    options: [["creative", "Creative"], ["survival", "Survival"], ["adventure", "Adventure"]]},
  {name: "difficulty", label: "Difficulty", value: "peaceful",
    options: [["peaceful", "Peaceful"], ["easy", "Easy"], ["normal", "Normal"],
      ["hard", "Hard"]]},
];

// level.dat game rules: [name, caption, default]. Fire spread starts off, as in every world.
const RULES = [
  ["showcoordinates", "Show coordinates", false], ["showdaysplayed", "Show days played", false],
  ["dofiretick", "Fire spreads", false], ["tntexplodes", "TNT explodes", true],
  ["respawnblocksexplode", "Respawn blocks explode", true], ["domobloot", "Mob loot", true],
  ["naturalregeneration", "Natural regeneration", true], ["dotiledrops", "Tile drops", true],
  ["doimmediaterespawn", "Immediate respawn", false], ["pvp", "Friendly fire", true],
  ["recipesunlock", "Recipes unlock", true], ["dodaylightcycle", "Daylight cycle", true],
  ["keepinventory", "Keep inventory", false], ["domobspawning", "Mob spawning", true],
  ["mobgriefing", "Mob griefing", true], ["doentitydrops", "Entities drop loot", true],
  ["doweathercycle", "Weather cycle", true],
];

// Whole-number game rules: [name, caption, default, max].
const NUMBERS = [
  ["spawnradius", "Respawn radius", 0, 128], ["randomtickspeed", "Random tick speed", 1, 4096],
  ["playerssleepingpercentage", "Sleeping players needed (%)", 100, 101],
];

const OPTIONS = [["cheats", "Cheats", true], ["starting_map", "Starting map", false],
  ["bonus_chest", "Bonus chest", false]];

/** Render the New world screen. Example: render(document.querySelector("#app"), {}, nav). */
export function render(root, params, nav) {
  const heading = Object.assign(document.createElement("h1"), {textContent: "Make a new world"});
  const form = Object.assign(document.createElement("form"), {id: "new-world-form"});
  const name = Object.assign(document.createElement("input"), {
    id: "world-name", name: "title", type: "text", maxLength: 60, value: "My world",
  });
  form.append(label("world-name", "Name"), name);
  const [type, ground, mode, difficulty] = CHOICES.map(radioGroup);
  const seed = Object.assign(document.createElement("input"), {
    id: "seed", name: "seed", type: "text", inputMode: "numeric", placeholder: "Random",
  });
  const seedBox = document.createElement("div");
  seedBox.append(label("seed", "Seed (leave empty for a random one)"), seed);
  form.append(type.fieldset, ground.fieldset, seedBox, mode.fieldset, difficulty.fieldset);
  const showType = () => {
    ground.fieldset.hidden = type.value() !== "flat";
    seedBox.hidden = type.value() === "flat";
  };
  type.inputs.forEach(input => input.addEventListener("change", showType));
  showType();
  const more = moreOptions();
  const button = Object.assign(document.createElement("button"), {
    id: "make-button", type: "submit", textContent: "Make my world!",
  });
  form.append(more.details, button);
  const status = Object.assign(document.createElement("p"), {id: "status"});
  status.setAttribute("role", "status");
  const errorMessage = Object.assign(document.createElement("p"), {id: "error"});
  errorMessage.setAttribute("role", "alert");
  const ready = readySection(nav);
  const back = Object.assign(document.createElement("button"), {
    id: "back-button", type: "button", textContent: "Back",
  });
  const goBack = () => nav.show("form");
  back.addEventListener("click", goBack);
  root.append(heading, form, status, errorMessage, ready.section, back);

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    errorMessage.textContent = "";
    const problem = more.problem() || seedProblem(seed.value, type.value());
    if (problem) {
      errorMessage.textContent = problem;
      return undefined;
    }
    const flat = type.value() === "flat";
    const payload = {
      title: name.value.trim() || "My world", terrain: flat ? ground.value() : "natural",
      seed: flat || !seed.value.trim() ? null : seed.value.trim(),
      game_mode: mode.value(), difficulty: difficulty.value(), ...more.values(),
    };
    button.disabled = true;
    status.textContent = "Making your world...";
    let world;
    try {
      ({world} = await createWorld(payload));
      if (!nav.active()) return undefined;
      status.textContent = "Starting your world on the server. This takes about a minute...";
      await activateWorld(world.id);
      if (!nav.active()) return undefined;
    } catch (error) {
      if (!nav.active()) return undefined;
      status.textContent = "";
      errorMessage.textContent = failure(world, error);
      button.disabled = false;
      return undefined;
    }
    heading.hidden = form.hidden = back.hidden = true;
    status.textContent = "";
    return ready.show(world);
  });
}

/** The hidden "is ready" section: title, seed, Play in Minecraft and My worlds. */
function readySection(nav) {
  const section = Object.assign(document.createElement("section"), {id: "ready", hidden: true});
  const title = document.createElement("h1");
  const map = Object.assign(document.createElement("img"), {id: "world-map", alt: "", hidden: true});
  const hideMap = () => { map.hidden = true; };  // no map yet: the land was not generated
  map.addEventListener("error", hideMap);
  const seed = Object.assign(document.createElement("p"), {id: "seed-shown"});
  const worlds = Object.assign(document.createElement("button"), {
    id: "worlds-button", type: "button", textContent: "My worlds",
  });
  const showWorlds = () => nav.show("gallery");
  worlds.addEventListener("click", showWorlds);
  section.append(title, map, seed, playLink(), worlds);
  return {
    section,
    show(world) {
      const value = world.settings && world.settings.seed;
      title.textContent = `${world.title} is ready!`;
      map.src = `/api/worlds/${encodeURIComponent(world.id)}/preview.png`;
      map.hidden = false;
      seed.textContent = value ? `Seed: ${value}` : "";
      seed.hidden = !value;
      section.hidden = false;
    },
  };
}

function failure(world, error) {
  if (!world) {
    const detail = error && error.status === 422 ? `: ${detailOf(error.body)}` : ".";
    return `Could not make that world${detail}`;
  }
  if (error && error.status === 503) {
    return "Your world is saved, but the server is busy. Load it from My worlds in a moment.";
  }
  return "Your world is saved, but the server could not open it. Try loading it from My worlds.";
}

function detailOf(body) {
  try {
    const {detail} = JSON.parse(body);
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail) && detail[0] && detail[0].msg) return detail[0].msg;
  } catch {
    // not JSON: fall through to the raw text
  }
  return String(body || "invalid settings");
}

function seedProblem(value, type) {
  const text = value.trim();
  if (type === "flat" || text === "") return "";
  if (/^-?\d{1,20}$/.test(text)) {
    const seed = BigInt(text);
    if (seed >= -(2n ** 63n) && seed < 2n ** 63n) return "";
  }
  return "The seed must be a whole number, like 12345 or -987654321.";
}

function moreOptions() {
  const details = Object.assign(document.createElement("details"), {id: "more-options"});
  const grid = Object.assign(document.createElement("div"), {className: "choices"});
  details.append(Object.assign(document.createElement("summary"), {textContent: "More options"}),
    grid);
  const boxes = [...OPTIONS, ...RULES].map(([key, caption, value]) => {
    const input = Object.assign(document.createElement("input"), {
      id: `option-${key}`, name: key, type: "checkbox", checked: value,
    });
    const option = label(input.id, "");
    option.className = "choice";
    option.append(input, Object.assign(document.createElement("span"), {textContent: caption}));
    grid.append(option);
    return input;
  });
  const numbers = NUMBERS.map(([key, caption, value, max]) => {
    const input = Object.assign(document.createElement("input"), {
      id: `option-${key}`, name: key, type: "number", value: String(value), min: "0",
      max: String(max), step: "1", inputMode: "numeric",
    });
    input.dataset.max = String(max);
    input.dataset.caption = caption;
    details.append(label(input.id, caption), input);
    return input;
  });
  return {
    details,
    problem() {
      const bad = numbers.find(input => !/^\d+$/.test(input.value.trim()) ||
        Number(input.value) > Number(input.dataset.max));
      return bad ? `${bad.dataset.caption} must be a whole number from 0 to ${bad.dataset.max}.` : "";
    },
    values() {
      const flags = Object.fromEntries(boxes.map(input => [input.name, input.checked]));
      const gameRules = Object.fromEntries(RULES.map(([key]) => [key, flags[key]]));
      for (const input of numbers) gameRules[input.name] = Number(input.value.trim());
      return {cheats: flags.cheats, starting_map: flags.starting_map,
        bonus_chest: flags.bonus_chest, game_rules: gameRules};
    },
  };
}
