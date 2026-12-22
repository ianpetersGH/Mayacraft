/**
 * Form screen: a child's build idea, size, ground and destination choices.
 *
 * Screen contract: render(root, params, nav) builds the DOM with createElement and
 * textContent only. A large text box (rows 6, max 2000 characters) and size, ground and
 * mode choices defaulting to medium, grass and new; submit calls postBuild, shows any
 * error as text, then calls nav.show("progress", {jobId, position}). Async completions
 * and placeholder ticks write only while nav.active(); nav.onLeave disposes the timer.
 * Choosing "Add to my world" or "Change a build" first loads the world list into a
 * "Which world?" picker (the playing world preselected; its id is sent as parent_world_id);
 * for a change it lists only worlds made by a build, hides size and ground, and the text
 * is what should change. "My worlds" shows the gallery; "New world" the newworld screen; "Play in Minecraft" opens
 * the game (play.js); Day and Night set the sky (sky.js).
 */

import {label, radioGroup, previewImage, STARTER_WORLD_ID} from "./dom.js";
import {getHealth, listWorlds, postBuild} from "./api.js";
import {playLink} from "./play.js";
import {skyControls} from "./sky.js";


const EXAMPLES = ["a city with roads and cars", "a castle on a hill", "a giant clown face"];

const CHOICES = [
  {
    id: "size-class",
    name: "size_class",
    label: "Size",
    value: "medium",
    options: [["small", "Small"], ["medium", "Medium"], ["big", "Big"], ["huge", "Huge"]],
  },
  {
    id: "basemap",
    name: "basemap",
    label: "Ground",
    value: "grass",
    options: [["grass", "Grass"], ["sand", "Sand"], ["snow", "Snow"], ["water", "Water"],
      ["stone", "Stone"]],
  },
  {id: "mode", name: "mode", label: "Where", value: "new",
    options: [["new", "New world"], ["add", "Add to my world"], ["change", "Change a build"]]},
];

/** Render the form. Example: render(document.querySelector("#app"), {}, nav). */
export function render(root, params, nav) {
  const form = Object.assign(document.createElement("form"), {id: "build-form"});
  const text = Object.assign(document.createElement("textarea"), {
    id: "text", name: "text", rows: 6, maxLength: 2000, required: true, placeholder: EXAMPLES[0],
  });
  const prompt = label("text", "Tell me what to build.");
  form.append(prompt, text);
  const groups = CHOICES.map(radioGroup);
  for (const group of groups) form.append(group.fieldset);
  const [size, ground, mode] = groups;
  const add = mode.inputs.find(input => input.value === "add");
  const change = mode.inputs.find(input => input.value === "change");
  add.disabled = change.disabled = true;
  const hint = Object.assign(document.createElement("p"), {
    id: "add-hint", hidden: true, textContent: "Build a world first, then you can add to it.",
  });
  add.setAttribute("aria-describedby", hint.id);
  change.setAttribute("aria-describedby", hint.id);
  mode.fieldset.append(hint);
  const picker = worldPicker(nav);
  form.append(picker.fieldset);
  for (const input of mode.inputs) {
    input.addEventListener("change", () => {
      ground.fieldset.hidden = add.checked || change.checked;
      size.fieldset.hidden = change.checked;
      prompt.textContent = change.checked ? "What should change?" : "Tell me what to build.";
      picker.show(mode.value());
    });
  }
  const button = Object.assign(document.createElement("button"), {
    id: "build-button", type: "submit", textContent: "Build it!",
  });
  form.append(button);
  const errorMessage = Object.assign(document.createElement("p"), {id: "error"});
  errorMessage.setAttribute("role", "alert");
  const heading = Object.assign(document.createElement("h1"), {textContent: "What should we build?"});
  const worlds = Object.assign(document.createElement("button"), {
    id: "worlds-button", type: "button", textContent: "My worlds",
  });
  const showWorlds = () => nav.show("gallery");
  worlds.addEventListener("click", showWorlds);
  const newWorld = Object.assign(document.createElement("button"), {
    id: "new-world-button", type: "button", textContent: "New world",
  });
  const showNewWorld = () => nav.show("newworld");
  newWorld.addEventListener("click", showNewWorld);
  root.append(heading, form, errorMessage, worlds, newWorld, playLink(), skyControls(nav));

  let example = 0;
  const timer = setInterval(() => {
    if (!nav.active()) return;
    example = (example + 1) % EXAMPLES.length;
    text.placeholder = EXAMPLES[example];
  }, 4000);
  nav.onLeave(() => clearInterval(timer));
  checkHealth([add, change], hint, nav);

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    errorMessage.textContent = "";
    button.disabled = true;
    let submitted;
    try {
      const payload = {text: text.value, size_class: size.value(), mode: mode.value()};
      if (payload.mode === "new") payload.basemap = ground.value();
      if (payload.mode !== "new") payload.parent_world_id = picker.value();
      submitted = await postBuild(payload);
      if (!nav.active()) return undefined;
    } catch (error) {
      if (!nav.active()) return undefined;
      errorMessage.textContent = error instanceof Error ? error.message : String(error);
      button.disabled = false;
      return undefined;
    }
    button.disabled = false;
    return nav.show("progress", {jobId: submitted.job_id, position: submitted.position});
  });
}


function worldPicker(nav) {
  const fieldset = Object.assign(document.createElement("fieldset"), {id: "world", hidden: true});
  const choices = Object.assign(document.createElement("div"), {className: "choices"});
  fieldset.append(Object.assign(document.createElement("legend"), {textContent: "Which world?"}),
    choices);
  let inputs = [];
  let loading = false;
  let wanted = "new";

  async function load() {
    loading = true;
    try {
      const {worlds} = await listWorlds();
      if (!nav.active()) return;
      inputs = (Array.isArray(worlds) ? worlds : []).map(worldChoice);
      update();
    } catch {
      if (nav.active()) loading = false;  // the build still goes to the playing world
    }
  }

  function worldChoice(world) {
    const input = Object.assign(document.createElement("input"), {
      id: `world-${world.id}`, type: "radio", name: "parent_world_id", value: world.id,
      checked: Boolean(world.is_active),
    });
    input.dataset.build = world.job_id && world.job_id !== STARTER_WORLD_ID ? "yes" : "no";
    const option = label(input.id, "");
    option.className = "choice world-choice";
    option.append(input);
    const preview = previewImage(world);
    if (preview) option.append(preview);
    const caption = world.is_active ? `${world.title} (playing now)` : world.title;
    option.append(Object.assign(document.createElement("span"), {textContent: caption}));
    choices.append(option);
    return input;
  }

  function offered() {
    return inputs.filter(input => wanted === "add" || input.dataset.build === "yes");
  }

  function update() {
    const shown = offered();
    for (const input of inputs) input.parentNode.hidden = !shown.includes(input);
    if (shown.length && !shown.some(input => input.checked)) shown[0].checked = true;
    fieldset.hidden = wanted === "new" || shown.length === 0;
  }

  return {
    fieldset,
    show(mode) {
      wanted = mode;
      update();
      if (mode !== "new" && !loading) load();
    },
    value: () => offered().find(input => input.checked)?.value,
  };
}

async function checkHealth(inputs, hint, nav) {
  let disabled = true;
  try {
    const health = await getHealth();
    if (!nav.active()) return;
    disabled = health.active_world == null;
  } catch {
    if (!nav.active()) return;
  }
  for (const input of inputs) input.disabled = disabled;
  hint.hidden = !disabled;
}
