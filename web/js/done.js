/**
 * Done screen: the finished world's title, preview and Minecraft join instructions.
 */

import {getBuild} from "./api.js";
import {playLink} from "./play.js";

/** Render completion. Example: await render(root, {jobId: "20261005-a1b2"}, nav). */
export async function render(root, {jobId}, nav) {
  const heading = Object.assign(document.createElement("h1"), {
    textContent: "Your world is ready!",
  });
  const preview = Object.assign(document.createElement("img"), {
    src: `/api/builds/${encodeURIComponent(jobId)}/preview.png`, alt: "Your new world",
  });
  const join = Object.assign(document.createElement("p"), {
    textContent: "Or open Minecraft → Play → Servers → Home.",
  });
  const rejoin = Object.assign(document.createElement("p"), {
    textContent: "If you got kicked out, wait a few seconds and join again.",
  });
  const actions = Object.assign(document.createElement("div"), {className: "actions"});
  actions.append(button("See all your worlds", "gallery", nav),
    button("Build something new", "form", nav));
  root.append(heading, preview, playLink(), join, rejoin, actions);

  try {
    const {job} = await getBuild(jobId);
    if (!nav.active()) return;
    if (job?.title) heading.textContent = `${job.title} is ready!`;
  } catch {
    if (!nav.active()) return;
    // The initial heading is also the fallback when build details are unavailable.
  }
}

function button(caption, screen, nav) {
  const element = Object.assign(document.createElement("button"), {
    type: "button", textContent: caption,
  });
  const onClick = () => nav.show(screen);
  element.addEventListener("click", onClick);
  return element;
}
