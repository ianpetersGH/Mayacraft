/**
 * Progress screen: six friendly build steps, queue position, preview and event details.
 *
 * Consumes the API and router lifecycle contracts. The stream callback checks
 * nav.active() before writing; leaving disposes the stream once, including after the API
 * has already auto-closed it on a terminal event. Server text is never parsed as HTML.
 */

import {element} from "./dom.js";
import {followEvents} from "./api.js";

const STAGES = [
  ["plan", "Thinking about your idea…"],
  ["design", "Drawing the plans…"],
  ["run", "Building with blocks…"],
  ["check", "Checking it over…"],
  ["export", "Making your world…"],
  ["publish", "Sending it to Minecraft…"],
];
const MARKERS = {waiting: "Waiting", active: "In progress", done: "Done", failed: "Failed"};

/** Render progress. Example: render(root, {jobId: "20261005-a1b2", position: 2}, nav). */
export function render(root, {jobId, position} = {}, nav) {
  const panel = element("section", "", "progress-panel");
  const heading = element("h1", "Building your world");
  const queue = element("p");
  queue.id = "queue-position";
  queue.setAttribute("role", "status");
  updateQueue(queue, position);
  const list = element("ol", "", "progress-steps");
  list.setAttribute("aria-label", "Build steps");
  const steps = new Map(STAGES.map(([stage, label]) => [stage, createStep(stage, label, list)]));
  const preview = element("img", "", "progress-preview");
  preview.alt = "Preview of your build";
  preview.hidden = true;
  const details = element("details");
  const events = element("ul");
  events.id = "events";
  details.append(element("summary", "Details"), events);
  panel.append(heading, queue, list, preview, details);
  root.append(panel);

  let pipelineStarted = false;
  let streamClosed = false;
  let left = false;
  const close = followEvents(jobId, (event) => {
    if (!nav.active() || left || streamClosed) return;
    const line = element("li");
    line.textContent = `${event.ts ?? ""} ${event.stage} ${event.status} ${event.message ?? ""}`;
    events.append(line);
    if (event.stage === "queue" && !pipelineStarted) {
      updateQueue(queue, event.data?.position);
    }
    const step = steps.get(event.stage);
    if (step) {
      pipelineStarted = true;
      queue.hidden = true;
      updateStep(step, event);
      if (event.stage === "check" && event.status === "done") {
        preview.src = `/api/builds/${encodeURIComponent(jobId)}/preview.png`;
        preview.hidden = false;
      }
    }
    if (event.stage === "job" && ["done", "failed"].includes(event.status)) {
      // followEvents closes BEFORE this callback; record that before navigation can leave.
      streamClosed = true;
      if (event.status === "done") {
        nav.show("done", {jobId});
      } else {
        const failed = element("p", event.message ?? "");
        failed.setAttribute("role", "alert");
        const retry = element("button", "Try again");
        retry.type = "button";
        retry.addEventListener("click", () => nav.show("form"));
        panel.append(failed, retry);
      }
    }
  });
  nav.onLeave(() => {
    left = true;
    if (streamClosed) return;
    streamClosed = true;
    close();
  });
}


function createStep(stage, label, list) {
  const node = element("li");
  node.setAttribute("data-stage", stage);
  node.setAttribute("data-state", "waiting");
  const marker = element("span", MARKERS.waiting, "progress-marker");
  const attempt = element("span", "", "progress-attempt");
  node.append(marker, element("span", label, "progress-label"), attempt);
  list.append(node);
  return {node, marker, attempt};
}

function updateStep(step, event) {
  const state = {started: "active", done: "done", failed: "failed"}[event.status];
  if (state) {
    step.node.setAttribute("data-state", state);
    step.marker.textContent = MARKERS[state];
  }
  if (event.stage === "run" && event.status === "progress") {
    const {attempt, total} = event.data ?? {};
    if (Number.isInteger(attempt) && Number.isInteger(total) && attempt >= 1 && total >= attempt) {
      step.attempt.textContent = ` (attempt ${attempt} of ${total})`;
    }
  }
}

function updateQueue(queue, position) {
  queue.hidden = !Number.isInteger(position) || position < 0;
  if (queue.hidden) return;
  queue.textContent = position === 0 ? "Starting now" :
    `Waiting for your turn… (${ordinal(position)} in line)`;
}

function ordinal(position) {
  const lastTwo = position % 100;
  const suffix = lastTwo >= 11 && lastTwo <= 13 ? "th" :
    ({1: "st", 2: "nd", 3: "rd"}[position % 10] ?? "th");
  return `${position}${suffix}`;
}
