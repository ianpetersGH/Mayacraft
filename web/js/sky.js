/**
 * Sky controls: Day and Night buttons that set the time in the world playing now.
 *
 * skyControls(nav) returns a section; a click calls setTime and reports the result as
 * text in a status line, only while nav.active().
 */

import {setTime} from "./api.js";

const TIMES = [
  ["day", "\u2600\ufe0f Day", "It's daytime in your world."],
  ["night", "\ud83c\udf19 Night", "It's night in your world. Look for glowing things!"],
];

/** The sky section. Example: root.append(skyControls(nav)). */
export function skyControls(nav) {
  const section = Object.assign(document.createElement("section"), {id: "sky"});
  const status = Object.assign(document.createElement("p"), {id: "sky-status"});
  status.setAttribute("role", "status");
  const buttons = TIMES.map(([time, caption, done]) => {
    const button = Object.assign(document.createElement("button"), {
      id: `sky-${time}`, type: "button", textContent: caption,
    });
    button.addEventListener("click", async () => {
      buttons.forEach(other => { other.disabled = true; });
      status.textContent = "Changing the sky...";
      try {
        await setTime(time);
        if (nav.active()) status.textContent = done;
      } catch {
        if (nav.active()) status.textContent = "The sky didn't change. Is the server running?";
      } finally {
        if (nav.active()) buttons.forEach(other => { other.disabled = false; });
      }
    });
    return button;
  });
  section.append(...buttons, status);
  return section;
}
