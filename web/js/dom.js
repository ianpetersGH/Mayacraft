/** Shared DOM controls and world thumbnails. */

// Mirrors mayacraft.paths.STARTER_WORLD_ID: the starter world has no build job.
export const STARTER_WORLD_ID = "starter";

export function element(tag, text = "", className = "") {
  return Object.assign(document.createElement(tag), {textContent: text, className});
}

export function previewImage(world, alt = "") {
  const source = world.job_id && world.job_id !== STARTER_WORLD_ID
    ? `/api/builds/${encodeURIComponent(world.job_id)}/preview.png`
    : world.preview ? `/api/worlds/${encodeURIComponent(world.id)}/preview.png` : null;
  return source ? Object.assign(element("img"), {src: source, alt}) : null;
}

export function radioGroup(choice) {
  const fieldset = Object.assign(document.createElement("fieldset"), {id: choice.id ?? choice.name});
  const legend = Object.assign(document.createElement("legend"), {textContent: choice.label});
  const choices = Object.assign(document.createElement("div"), {className: "choices"});
  const inputs = choice.options.map(([value, caption]) => {
    const input = Object.assign(document.createElement("input"), {
      id: `${choice.name}-${value}`, type: "radio", name: choice.name, value,
      checked: value === choice.value,
    });
    const option = label(input.id, "");
    option.className = "choice";
    option.append(input, Object.assign(document.createElement("span"), {textContent: caption}));
    choices.append(option);
    return input;
  });
  fieldset.append(legend, choices);
  return {fieldset, inputs, value: () => inputs.find(input => input.checked).value};
}

export function label(target, caption) {
  return Object.assign(document.createElement("label"), {htmlFor: target, textContent: caption});
}
