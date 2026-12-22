/**
 * Parent panel: server, health, queue and a confirmed restart in admin.html.
 *
 * Exports loadPanel(root); auto-runs only when #admin exists. This standalone panel is not
 * a router screen. It uses the API client, renders text only and never polls.
 */

import {element} from "./dom.js";
import {getHealth, getServer, listBuilds, restartServer, testLLM} from "./api.js";

/** Render the parent panel. Example: loadPanel(document.querySelector("#admin")). */
export function loadPanel(root) {
  const panel = element("div", "", "parent-panel");
  const actions = element("div", "", "panel-actions");
  const refreshButton = element("button", "Refresh");
  const restartButton = element("button", "Restart server");
  const llmButton = element("button", "Test LLM");
  refreshButton.type = restartButton.type = llmButton.type = "button";
  const result = element("div", "", "restart-result");
  result.setAttribute("role", "status");
  const llmResult = element("div", "", "llm-result");
  llmResult.setAttribute("role", "status");
  const server = section(panel, "Server");
  const health = section(panel, "Health");
  const queue = section(panel, "Queue");
  actions.append(refreshButton, restartButton, llmButton);
  root.replaceChildren(element("h1", "Parent panel"), actions, result, llmResult, panel);

  let refreshTicket = 0;
  function refresh() {
    const ticket = ++refreshTicket;
    const active = () => ticket === refreshTicket;
    return Promise.all([
      loadSection(server, getServer, renderServer, active),
      loadSection(health, getHealth, renderHealth, active),
      loadSection(queue, listBuilds, renderQueue, active),
    ]);
  }

  async function restart() {
    if (restartButton.disabled || !confirm("Restart the Minecraft server?")) return;
    restartButton.disabled = true;
    restartButton.textContent = "Restarting…";
    result.textContent = "Restarting server…";
    result.setAttribute("role", "status");
    try {
      const data = await restartServer();
      result.textContent = `Server restarted: ${data.status}`;
    } catch (error) {
      result.setAttribute("role", "alert");
      result.textContent = `Restart failed: ${failure(error)}`;
    }
    restartButton.disabled = false;
    restartButton.textContent = "Restart server";
  }

  async function testProvider() {
    if (llmButton.disabled) return;
    llmButton.disabled = true;
    llmResult.textContent = "Testing LLM…";
    llmResult.setAttribute("role", "status");
    const started = Date.now();
    try {
      const data = await testLLM();
      llmResult.textContent = `LLM test succeeded (${Date.now() - started} ms): ` +
        `${data.provider}: ${data.reply}`;
    } catch (error) {
      llmResult.textContent = `LLM test failed: ${failure(error)}`;
      llmResult.setAttribute("role", "alert");
    }
    llmButton.disabled = false;
  }

  refreshButton.addEventListener("click", refresh);
  restartButton.addEventListener("click", restart);
  llmButton.addEventListener("click", testProvider);
  return refresh();
}

function section(panel, title) {
  const card = element("section", "", "panel-section");
  const content = element("div", "", `panel-${title.toLowerCase().replaceAll(" ", "-")}`);
  card.append(element("h2", title), content);
  panel.append(card);
  return content;
}

async function loadSection(content, request, render, active) {
  content.textContent = "Loading…";
  content.removeAttribute("role");
  try {
    const data = await request();
    if (!active()) return;
    render(content, data);
  } catch (error) {
    if (!active()) return;
    content.textContent = `Could not load: ${failure(error)}`;
    content.setAttribute("role", "alert");
  }
}

function renderServer(content, data) {
  const log = element("pre", data.log.slice(-50).join("\n"));
  content.replaceChildren(element("p", `Status: ${data.status}`),
    element("p", `Active world: ${data.active_world ?? "None"}`),
    element("h3", "Last log lines"), log);
}

function renderHealth(content, data) {
  content.replaceChildren(element("p", `Status: ${data.status} (HTTP ${data.httpStatus})`),
    element("p", `Server: ${data.server}`),
    element("p", `Free disk: ${(data.disk_free_bytes / 1e9).toFixed(1)} GB`));
}

function renderQueue(content, data) {
  const jobs = data.jobs.filter(job => ["queued", "running"].includes(job.status))
    .sort((a, b) => (a.position ?? Infinity) - (b.position ?? Infinity));
  const list = element("ul", "", "queue-jobs");
  for (const job of jobs) {
    const row = element("li");
    for (const [label, value] of [
      ["ID", job.id], ["Text", job.text], ["Status", job.status],
      ["Position", job.position ?? "—"],
    ]) row.append(element("p", `${label}: ${value}`));
    list.append(row);
  }
  content.replaceChildren(jobs.length ? list : element("p", "No queued or running builds."));
}

function failure(error) {
  let body = error.body;
  if (typeof body === "string") {
    try { body = JSON.parse(body); } catch { body = null; }
  }
  return `${error.status ? `HTTP ${error.status}: ` : ""}${body?.error ?? error.message}`;
}

const panel = document.querySelector("#admin");
if (panel) {
  loadPanel(panel);
}
