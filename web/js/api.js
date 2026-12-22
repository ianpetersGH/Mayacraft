/**
 * API client: the only module that talks to /api (requests and job event streams).
 *
 * Requests and streams:
 * - getBuild(id), listBuilds(), listWorlds(), createWorld(settings), activateWorld(id),
 *   getServer() and restartServer() resolve to the response JSON; a non-2xx response throws an Error with
 *   .status (HTTP status) and .body (response text), the same as postBuild.
 * - getHealth() resolves to {ok: response.ok, httpStatus, ...json} for 200 and 503 alike
 *   (it never throws on an HTTP status); it throws only on network or JSON parse failure.
 * - Every id in a path goes through encodeURIComponent.
 */

/**
 * Submit a build; parent_world_id (add mode only) is omitted when undefined.
 * Example: postBuild({text: "a castle", size_class: "medium", basemap: "grass", mode: "new"}).
 */
export function postBuild({text, size_class, basemap, mode, parent_world_id}) {
  return requestJSON("POST", "/api/builds", {text, size_class, basemap, mode, parent_world_id});
}

/** Follow a job until its terminal event. Example: const close = followEvents(jobId, console.log). */
export function followEvents(jobId, onEvent) {
  const source = new EventSource(`/api/builds/${encodeURIComponent(jobId)}/events`);
  let closed = false;
  const close = () => {
    if (closed) return;
    closed = true;
    source.close();
  };
  // EventSource ignores SSE comment keepalives and delivers only data messages.
  source.onmessage = (message) => {
    const event = JSON.parse(message.data);
    if (event.stage === "job" && ["done", "failed"].includes(event.status)) {
      close();
    }
    onEvent(event);
  };
  return close;
}

/** Build details. Example: const {job, position, brief, report} = await getBuild(jobId). */
export function getBuild(jobId) {
  return requestJSON("GET", `/api/builds/${encodeURIComponent(jobId)}`);
}

/** Jobs, newest first, with queue positions. Example: const {jobs} = await listBuilds(). */
export function listBuilds() {
  return requestJSON("GET", "/api/builds");
}

/** The world library. Example: const {worlds} = await listWorlds(). */
export function listWorlds() {
  return requestJSON("GET", "/api/worlds");
}

/**
 * Make a world from Create New World settings, not yet playing; the seed is a decimal string.
 * Example: const {world} = await createWorld({title: "Wild", terrain: "natural", seed: null}).
 */
export function createWorld(settings) {
  return requestJSON("POST", "/api/worlds", settings);
}

/** Switch the server to a world. Example: const {active_world} = await activateWorld(id). */
export function activateWorld(worldId) {
  return requestJSON("POST", `/api/worlds/${encodeURIComponent(worldId)}/activate`);
}

/** Set either cheat value for any world. Example: await setWorldCheats(id, false). */
export function setWorldCheats(worldId, cheats) {
  return requestJSON("PATCH", `/api/worlds/${encodeURIComponent(worldId)}/cheats`, {cheats});
}

/** Minecraft server state. Example: const {status, active_world, log} = await getServer(). */
export function getServer() {
  return requestJSON("GET", "/api/server");
}

/** Restart the Minecraft server. Example: const {status} = await restartServer(). */
export function restartServer() {
  return requestJSON("POST", "/api/server/restart");
}

/** Readiness, 200 or 503. Example: const {ok, httpStatus, status} = await getHealth(). */
export async function getHealth() {
  const response = await fetch("/api/health", {method: "GET"});
  const body = await response.json();
  return {ok: response.ok, httpStatus: response.status, ...body};
}

async function requestJSON(method, url, body = undefined) {
  const options = body === undefined ? {method} : {
    method, headers: {"Content-Type": "application/json"}, body: JSON.stringify(body),
  };
  const response = await fetch(url, options);
  if (!response.ok) {
    const body = await response.text();
    const error = new Error(`${method} ${url} failed (${response.status}): ${body}`);
    error.status = response.status;
    error.body = body;
    throw error;
  }
  return response.json();
}

/** Set the playing world's time ("day" or "night"). Example: await setTime("night"). */
export function setTime(time) {
  return requestJSON("POST", `/api/server/time/${encodeURIComponent(time)}`);
}

/** Test the selected LLM once. Example: const {provider, reply} = await testLLM(). */
export function testLLM() {
  return requestJSON("POST", "/api/llm/test");
}
