# Mayacraft — Specification (v0.3)

> `AGENTS.md` maps the code, `README.md` has the current status and `docs/DEPLOY.md` says how to
> run it. The eval prompts are `evals/prompts.yaml` (§13).

---

## 1. Goal and non-goals

**Goal.** A kid types (or dictates) a description of almost anything in the physical world —
"a city with roads and cars", "a castle on a hill", "a giant clown face" — presses **Build**,
watches a progress screen, and some minutes later the thing exists in a Minecraft Bedrock world
on the family's local server, ready to join from an iPad. There is no latency target: visible
progress matters, speed does not.

An LLM is the heart of the system. It decides what to build, how big, from which blocks, on what
kind of ground, and then *writes a program* that builds it. The rest of the system is plumbing:
run the program, turn its output into a world file, swap it onto the server, tell the kid.

**Design values (in priority order).**

1. **Delightful for a 7-year-old.** Few inputs, visible progress, forgiving of vague prompts,
   never a stack trace on screen.
2. **Compact and simple.** A hobbyist can read the whole codebase in an evening: one Python app
   plus one small Go binary (the world exporter). No microservices, no message brokers, no auth,
   no plugin frameworks.
3. **Easy to deploy.** `docker compose up` on one Linux box gives you the app and the
   Minecraft server. Log in to an LLM and go. (Not built: the home install runs the app
   natively beside a BDS container, §11.2.)
4. **Model-agnostic by design.** A provider is one small file. v1 ships with the Codex (ChatGPT
   subscription) provider; an OpenAI-compatible provider for local models follows when local
   inference exists (§8.3).
5. **Open-source friendly.** MIT license, no secrets in the repo, only OSI-licensed code
   dependencies. This is a goal kept as long as it makes sense, not an absolute. The Bedrock
   Dedicated Server itself is proprietary but free; it is an external service the container image
   downloads under Mojang's EULA, not a code dependency.

**Non-goals (v1).**

- Security hardening. The app runs on a LAN for a family. Generated code runs in a subprocess
  with limits, not in a security sandbox.
- Multi-user, accounts, quotas, cloud hosting.
- Survival-mode balance, redstone, hostile mobs, quests, or anything "gameplay" beyond placing
  blocks and a few friendly animals (§7.2).
- Photorealistic or competition-grade builds. The bar is "recognisable and fun", rising over time
  through better prompts and parts, not more machinery.
- Java Edition (deferred; see §9.9).
- Local models (deferred; see §8.3).

---

## 2. Primary scenario

1. Parent runs Mayacraft on a home server: the app as a
   user systemd service, the Minecraft Bedrock Dedicated Server (BDS) in a Docker container
   beside it (§11.2).
2. Kid opens Safari on the iPad, goes to `http://<server-ip>:8787`, sees one big text box.
3. Kid types "a pink castle on a hill with a dragon on top", picks **Big**, taps **Build it!**
4. Progress screen shows six friendly steps ticking off with live log lines and, near the end,
   a picture of what was built. (If another build is already running, a "waiting for your turn"
   line comes first.)
5. Completion screen: "**Pink Castle** is ready!" and a **Play in Minecraft** button that opens
   Minecraft and joins the home server (or Play → Servers → *Home*, saved once). The kid is
   placed in front of the castle, facing it (§9.6). Any animals the build asked for are already there.
6. Next time, kid can pick **Add to my world** to build a new thing next to the castle (or in
   an older world), **Change a build** to rework one ("make the towers rainbow"), or
   **New world** to start fresh. Old worlds stay in a gallery (**My worlds**) and can be
   re-loaded. **Day** and **Night** buttons set the sky in the world playing now.

---

## 3. Key decisions

| # | Decision | Why | Alternatives rejected |
|---|----------|-----|-----------------------|
| D1 | **Target Bedrock first**, via the official Bedrock Dedicated Server in Docker. | The player is on an iPad. BDS is official, free, and the `itzg/minecraft-bedrock-server` image is the standard way to run it. | Java server + Geyser/Floodgate proxy: more moving parts, imperfect block mapping, two auth systems. |
| D2 | **Build worlds offline, then swap them onto the server** (stop → repoint → start). | Deterministic, no chunk-loading or command-rate problems, no size limits. A 20-second restart is fine for a kid. | Live `/fill` commands over the console (32,768-block limit per command, unloaded-chunk failures, slow for millions of blocks). `.mcstructure` + `/structure load` (pack reload and chunk-loading unknowns). |
| D3 | **Write world files with a small Go exporter built on Dragonfly's `mcdb` world provider** (`df-mc/dragonfly`, MIT). | Dragonfly is a maintained, MIT-licensed Bedrock server in Go. Its `mcdb` package reads and writes vanilla LevelDB worlds (Mojang's zlib variant via `df-mc/goleveldb`) and `level.dat`, knows every vanilla block state for the Bedrock version it targets, and upgrades older states on read. The curated palette (§7.3) carries explicit Bedrock names and states, so no general block translator is needed. | **Amulet-Core:** since 1.9.35 (Jan 2026) its licence reads "All rights reserved. A licence must be purchased"; PyMCTranslate likewise, and its NBT/LevelDB libraries are non-commercial only. A hand-written Python LevelDB writer: no maintained OSI binding for Mojang's compression, and we would own the format. Placing blocks live through a Script API behavior pack: chunk loading and API churn (revisit for live building, §15 "Later"). Paper + Geyser + WorldEdit paste: reopens D1. |
| D4 | **The LLM writes a Python build script against a small SDK**; the app runs it. | This is how MC-Bench and every serious "LLM builds in Minecraft" effort works: code is the only output format that scales from a snowman to a city. Codex is a coding model. | LLM emits raw block lists (does not scale); LLM emits a declarative scene JSON only (too rigid for "almost anything"). |
| D5 | **Two LLM calls per build (plan, then design) plus a repair loop**; the app owns the loop, providers are dumb text/JSON completion. | Same behaviour for every provider (including future local ones, which cannot be trusted to drive tools); easy to log and replay. | Let an agentic CLI (Codex) run the whole inner loop itself: better for Codex, impossible for llama.cpp, two code paths. May return as an optional mode later. |
| D6 | **Every build produces a new world** in a library; the server serves whichever is "active" via a symlink. "Add to my world" copies the chosen world (by default the active one) and builds into the copy; "Change a build" makes a new world too. | No in-place mutation of a world the server has open; free history and undo; world switching needs no `server.properties` edits. Once a world is active the kid's own edits are saved into it, so reloading an old world brings those edits back too. | Mutate the live world in place (requires coordinated stop + write + start, no undo). |
| D7 | **Vanilla HTML/JS frontend served by the Python backend**, progress over Server-Sent Events. | No build step, no framework churn, fits on one screen, trivially hackable. | React/Vite SPA (heavier for no benefit at this size). |
| D8 | **One build at a time with a FIFO queue**, in-process worker thread, SQLite for job records, world metadata on disk. | It is a family server. Queueing is a list. Nobody is ever told "no" — later requests wait their turn. | Celery/RQ/Redis. Rejecting requests while busy (HTTP 409). |
| D9 | **Python 3.12, FastAPI, uv** for the app; **Go** for the exporter binary only. | numpy and the LLM clients are Python; FastAPI gives SSE and static files in a few lines. Bedrock world tooling with an open licence is best in Go (D3). | Node/TypeScript app (no advantage). Rewriting the exporter in Python (see D3). |

---

## 4. System overview

```
 iPad / browser                       Mayacraft host (Linux)   
┌──────────────┐   HTTP + SSE   ┌──────────────────────────────────────────────┐
│  web UI      │ ─────────────▶ │  FastAPI app  (mayacraft)                     │
│  (vanilla)   │ ◀───────────── │   ├─ jobs: FIFO queue, worker, event bus      │
└──────────────┘                │   ├─ pipeline: plan → design → run → check    │
                                │   │             → export → publish            │
┌──────────────┐  Bedrock/UDP   │   ├─ providers: codex_cli (openai_compat later)│
│  Minecraft   │ ◀────────────▶ │   ├─ sdk: Canvas, shapes, parts, palette      │
│  on iPad     │     19132      │   ├─ world: basemaps, export bundle           │
└──────────────┘                │   │    └─ mayacraft-export (Go, Dragonfly)    │
                                │   └─ server: docker controller (stop/start,   │
                                │              send-command, logs, hot copy)    │
                                │        │  shared volume  /data                │
                                │        ▼                                      │
                                │  Bedrock Dedicated Server container           │
                                │   /data/worlds/active -> library/<world-id>   │
                                └──────────────────────────────────────────────┘
                                          │ HTTPS
                                          ▼
                     LLM: codex exec (ChatGPT subscription)
                     later: llama-server /v1 on a local machine
```

**Components.**

| Component | Responsibility |
|-----------|----------------|
| **web** | Kid-facing page: request form (new, add, change), progress (including queue position), completion, world gallery, day/night buttons. Parent panel for server, health and queue status. |
| **api** | REST endpoints + SSE stream. Serves `web/`. |
| **jobs** | FIFO queue (the queued rows in SQLite), one worker thread, per-job event log persisted to `log.jsonl` and fanned out to SSE subscribers; startup reconciliation. |
| **pipeline** | The six stages (§6), the repair loop and change mode. Each stage reads/writes files in the job's directory. |
| **providers** | `complete(messages, json_schema=None) -> str`. v1: the Codex CLI (§8.2), plus `fake` for offline replay. Later: OpenAI-compatible HTTP (§8.3). |
| **palette** | The curated block list with Bedrock mappings and tags (§7.3). |
| **sdk** | The library the generated script imports: `Canvas` (numpy voxel grid), shape primitives, animals, parts library (§7). |
| **world** | Basemap definitions, placement, the export bundle (canvas + palette resolved to Bedrock states), and the Go exporter `mayacraft-export` that writes it into a Bedrock world (§9). |
| **server** | Controls the Minecraft server container: stop, start, wait-until-ready, send console command, follow log, hot copy of the running world, welcome teleport, animal summoning (§9.5). |
| **render** | The isometric preview PNG (§6.4). |
| **evals** | Batch runs of `evals/prompts.yaml` and their HTML gallery (§13). |

Job state and artifacts live in `data/jobs/<job-id>/` (brief.json, build.py, build.<n>.py,
canvas.npz, run.log, report.json, preview.png, llm/, export/, log.jsonl). Worlds live in
`data/worlds/library/<world-id>/`. SQLite at `data/mayacraft.db` indexes jobs; each world owns its `mayacraft.json`.

---

## 5. User experience

### 5.1 Kid screen: "What should we build?"

One page, large type, works on an iPad in Safari (dictation into the text box comes free from iOS).

- **Big text box** (up to 2000 characters): "Tell me what to build." Placeholder examples rotate: *a city with roads and cars*, *a castle on a hill*, *a giant clown face*.
- **Size** (big buttons): Small · Medium · Big · Huge. Default Medium. Maps to a footprint budget (§12).
- **Ground** (big buttons): Grass · Sand · Snow · Water · Stone. Default Grass. Selects the basemap (§9.1). Hidden in add and change mode (the world already has ground).
- **Where**: **New world** (default) · **Add to my world** · **Change a build** (the last two disabled with a hint until a world is active). Add and change show a **Which world?** picker with thumbnails, the world playing now preselected. Change lists only worlds made by a build, hides Size, and the text box asks "What should change?" (§6.1).
- **Build it!** button. One tap. Always available: if a build is already running, the new one joins the queue and the progress screen says so.
- Below the form: **My worlds** (the gallery, §5.4), **New world** (§5.6), **Play in Minecraft** (opens the game and joins the server, §10.2), and **Day** / **Night** buttons that set the time of day in the world playing now; the daylight cycle keeps running.

Everything except the text box is optional; the planner fills gaps. There is deliberately no "style", "materials", or "details" field in v1 — kids put that in the sentence ("pink", "spooky", "made of candy") and the planner reads it. If structured detail inputs prove necessary they are added later as collapsible "More choices" without changing the pipeline (they just pre-fill brief fields).

### 5.2 Progress screen

A vertical list of six steps, each with a friendly name and a Waiting / In progress / Done / Failed marker that updates live. While the job is queued, a line above the steps reads "Waiting for your turn… (2nd in line)" ("Starting now" when it is next).

| Stage (internal) | Shown to kid |
|---|---|
| plan | Thinking about your idea… |
| design | Drawing the plans… |
| run | Building with blocks… (shows "attempt 2 of 4" if repairing) |
| check | Checking it over… (preview image appears here) |
| export | Making your world… |
| publish | Sending it to Minecraft… |

Below the steps: a collapsible "Details" log for the parent (raw event lines). Failures show the job's kid-friendly message, chosen by the kind of failure ("I couldn't build that one. Try describing it a little differently.", "That took too long. Let's try something a bit smaller.", …), plus a **Try again** button back to the form; the technical reason is in Details.

### 5.3 Done screen

"**Pink Castle** is ready!" with the preview image, a **Play in Minecraft** button, and the
written fallback "Or open Minecraft → Play → Servers → **Home**." and "If you got kicked out,
wait a few seconds and join again." (always shown).

Buttons: **See all your worlds** · **Build something new**.

### 5.4 Worlds gallery

Grid of past builds: thumbnail, title, date, size. A world made on the New world screen
(§5.6) shows its settings instead ("Natural, seed 42 · Survival · Easy · Bedrock 1.26.52.3",
the version that generated it) and, for natural terrain, a top-down map of the land around
its spawn as the thumbnail. The active world is
badged "Playing now". Buttons: **Build something new** and **Make a new world**.
Each inactive world has **Load this world** (stop → repoint → start, a few seconds; waits for
the server lock, §9.8, and says the server is busy if it stays taken). Nothing is deleted from
the UI in v1; parents prune `data/worlds/library/` by hand. Thumbnails show the build as
generated, not later edits.

Every world (including starter and legacy build worlds) has an **Allow cheats: On/Off**
button. Both values persist in `mayacraft.json` (`cheats`, a nullable override; old records
fall back to `settings.cheats`, or on for build worlds). A settings world also updates
`settings.cheats`. Add/change copies inherit the toggle. Changing the playing world's
setting stops BDS under the shared lifecycle lock, atomically updates the two level.dat
flags (`commandsEnabled`, `cheatsEnabled`) and metadata, then restarts and confirms
readiness. A failure restores the saved files before restarting the previous setting;
recovery failures are logged, and open world files are never rewritten if stopping
cannot be confirmed. Inactive worlds need no Docker; stopped servers remain stopped.
Downloads normalize the flags on a private snapshot, never the live world. No achievement
history is reset: enabling cheats can permanently disable achievements.

API: `PATCH /api/worlds/{id}/cheats {"cheats": true|false}` -> `{"world": record}`;
strict boolean (422), unknown/unsafe id (404), lock busy (503), write/restart failure
(500). CLI: `mayacraft worlds cheats ID on|off`.

### 5.5 Parent panel (`/admin.html`, no auth)

Server status (running / stopped / starting / error), active world, last 50 server log
lines, health (server, free disk), queued and running builds, and buttons: **Refresh**,
**Restart server** (confirm in a dialog), **Test LLM** (one tiny completion through the configured
provider, with its latency). Not built: provider and Codex login status, **Rebuild
preview**. Configuration itself is file-based (§11); the panel is read-mostly on
purpose.

---

### 5.6 New world screen

Minecraft's Create New World options, with no build: **Name**; **World type** Natural
(Bedrock's own terrain from a seed, the default) or Flat with the five grounds; **Seed**
(Natural only; empty picks a random one); **Game mode** (Creative); **Difficulty**
(Peaceful); and **More options**: cheats, starting map, bonus chest and the game rules
(show coordinates, fire spreads (off, as in every world), TNT explodes, keep inventory,
daylight and weather cycles, mob spawning, respawn radius, random tick speed, ...).
**Make my world!** saves it to the library (`POST /api/worlds`), then loads it like
**Load this world**, and shows "**Wild** is ready!" with the seed and **Play in Minecraft**.
Players start at the spawn BDS picks; there is no welcome teleport. The world's difficulty
is sent to the server after every load, since server.properties may override level.dat. Its
first load records the BDS version from the startup log as `bedrock_version` in
`mayacraft.json` (same seed + version + settings = same terrain); builds added to it inherit
its settings and version. A natural world's first load also draws its map (`preview.png`):
the server generates 128 x 128 blocks around the spawn (ticking areas), the world is
hot-copied, and `render/worldmap.py` colours each column's top block with hill shading.

## 6. Pipeline

Each build is a `Job` (`queued → running → done | failed`). The worker runs stages in order;
each stage emits events `{ts, stage, status: started|progress|done|failed, message, data?}`,
and every job ends with one `job` event (`done`, or `failed` with the kid-friendly message).
All inputs and outputs are files in the job directory, so any stage can be re-run by hand for
debugging (`mayacraft rerun <job-id> --from design` copies the inputs into a new job).

A request has a `mode`: `new` (a fresh world), `add` (into a copy of a chosen library world,
default the one playing now) or `change` (rework the build behind a chosen world from a short
instruction: `text` is the change). Change mode starts from that world's `brief.json` and
`build.py` (`pipeline/change.py`) and is exported the way the original was made (§6.5).

### 6.1 Stage `plan` → `brief.json`

**Input:** the request (`text`, `size_class`, `basemap`, `mode`; in change mode the old brief
as `changing`, with its size class and basemap), the size budgets, the palette summary, the
parts catalogue (names, signatures + one-line descriptions).
**LLM call:** one completion with a JSON schema (`prompts/brief.schema.json`).
**Output:** a `Brief` (`models.py`):

```jsonc
{
  "title": "Pink Castle on a Hill",          // ≤ 40 chars, becomes the world name
  "summary": "A pink-stone castle with four round towers on a grassy hill; a dragon perches on the keep.",
  "size_class": "big",                       // small|medium|big|huge; echoes or lowers the kid's choice
  "footprint": { "w": 140, "d": 140, "h": 90 },   // blocks, within the size budget
  "basemap": "grass",
  "scale": "1 block ≈ 1 m. Castle walls 12 high, towers 24 high, hill rises 20.",
  "orientation": "Main gate faces south (+z). Player spawns south of the gate looking north.",
  "components": [
    { "name": "hill",   "how": "heightmap: gaussian mound radius 55, peak 20", "materials": ["grass_block","dirt","stone"] },
    { "name": "curtain wall", "how": "parts.wall around a 70x70 square on the plateau", "materials": ["pink_concrete","pink_terracotta"] },
    { "name": "towers", "how": "parts.tower x4 at corners, radius 5, height 24, conical roofs", "materials": ["pink_concrete","purple_concrete"] },
    { "name": "keep",   "how": "box 24x24x18 centred, crenellations, windows", "materials": ["pink_concrete","glass"] },
    { "name": "dragon", "how": "primitives: body cylinder, neck, head, wings as thin boxes", "materials": ["lime_concrete","black_concrete"] }
  ],
  "palette": ["pink_concrete","pink_terracotta","purple_concrete","grass_block","dirt","stone","glass","lime_concrete","black_concrete","oak_planks"],
  "spawn": { "x": 70, "z": 135, "facing": "north" },   // local coords
  "notes": "Keep the dragon simple and chunky so it reads from a distance."
}
```

**Schema rules.** Codex's `--output-schema` uses OpenAI strict structured outputs: every
property is listed in `required`, every object has `additionalProperties: false`, and optional
values are expressed as nullable types. Keep the schema to plain objects, arrays, strings,
integers and enums so that the same file will also convert under llama.cpp's
JSON-schema-to-grammar when the local provider lands. Limits are enforced after the call, not
in the schema.

**Rules enforced after the call:** the response is checked against the schema; `size_class`
lowered to the kid's choice if above it (change mode may grow up to huge); footprint clipped
to that class's budget; basemap forced to the request's (new) or the old brief's (change);
palette and component materials filtered to known block ids (unknown ids dropped with a
warning event); `title` sanitised to a file-safe world name (≤ 40 chars). If the model
returns unparsable JSON, retry once with the parse error appended.

**App-added fields.** After validation the app adds fields the LLM does not produce, and writes
the result as `brief.json`: `seed` (int from a hash of the request, for deterministic
scripts), `water_depth` (int, 0 except on the water basemap) and `budget` (`{w, d, h}` maxima
for the size class).

The brief is also the readable "plan" (`GET /api/builds/{id}` returns it; the kid page shows only
its title), so it doubles as an explainability artifact.

### 6.2 Stage `design` → `build.py`

**Input:** `brief.json`, the SDK reference (auto-generated from `Canvas` and part docstrings,
parts with signatures; ~3–4k tokens), the palette list with tags, and two of the three worked
examples (small, medium, big) chosen by size class. The prompt also carries the furniture,
insides and animals guidance (§8.5). In change mode `prompts/change.md` is appended with the
change and the old `build.py` to start from (keep everything the player did not ask to change).
**LLM call:** one completion asking for a single Python module that defines
`build(c: Canvas, brief: dict) -> None`. Response is fenced code; the app extracts the first
Python block.
**Static checks before running** (`pipeline/script_check.py`, at the start of each run
attempt): parses with `ast`; imports limited to `mayacraft.sdk`, `math`, `random`,
`itertools`, `numpy` (so no `os`, `subprocess` or network modules); a top-level `build` with
two parameters; no calls to `open`, `exec`, `eval`, `compile`, `__import__`, `input` or
`breakpoint`. Violations go straight to a repair attempt with the reason.
These checks catch mistakes, not malice (see §6.3 for the isolation steps).

### 6.3 Stage `run` → `canvas.npz`

Executes `build.py` in a **fresh subprocess**: `python -m mayacraft.sdk.runner <job-dir>` with
`cwd` = job dir, `PYTHONPATH` = the app's source root, an allowlisted environment (no tokens,
Docker or Codex settings) with a private `HOME` and `TMPDIR` inside the job dir, wall-clock
timeout (default 120 s), memory limit via `RLIMIT_AS` (default 3 GB; skipped on macOS),
stdout/stderr captured to `run.log` (first 960 KiB and last 64 KiB). The child starts in its
own session and its whole process group is SIGKILLed when it exits or times out. It runs
as the app's user — not a sandbox. The runner constructs the `Canvas` from the brief's footprint, calls `build`, and saves the canvas
(uint16 block array + canvas palette + clipped count + animals) as `canvas.npz`.

**Repair loop:** on a static-check violation, exception, timeout, or validation failure (§6.4)
the app makes a `repair` LLM call with the brief, the script, the failure (the last 60 lines
of `run.log` or the failing validator messages), the SDK reference and the instruction to
return the whole corrected module. Up to `max_attempts` repairs (default 3, so 4 attempts in
all); the run stage therefore runs check after each attempt, and check runs once more as its
own stage. Each attempt is kept (`build.1.py`, `build.2.py`…) for debugging and evals.

### 6.4 Stage `check` → `report.json`, `preview.png`

Deterministic validators on the canvas (`pipeline/validators.py`; rule names in brackets):

| Check | Action |
|---|---|
| Non-empty: at least `max(200, 2% of w·d)` non-air blocks [`non_empty`] | fail → repair |
| Block ids all in palette [`palette`] | fail → repair (lists up to 10 offenders) |
| Out-of-bounds writes [`clipped`] | already clipped by `Canvas` with a counter; warn if > 5% of writes |
| Total non-air blocks ≤ `max_blocks` [`max_blocks`] | fail → repair ("simplify") |
| Nothing above `h` or below `-16` | clipped by `Canvas` |
| Blocks tagged `gravity` or `needs_support` (§7.3) with nothing under them [`unsupported`] | warn, counted in the report |

Animals are checked when the script places them (§7.2); a bad one fails the run and goes to
repair. `report.json` holds the status (`pass`, `warn` or `fail`), block counts, canvas size,
the clipped count and the findings.

Then the **preview renderer** produces an isometric PNG (visible surface voxels, colours from
the palette, 1024 × 1024 px, a few seconds for millions of blocks). It is shown to the kid,
copied into the world as its thumbnail, and used by the evals gallery (§13).

*Deferred (v2):* a vision-model critique pass that compares the preview to the brief and asks
for a revision. Only enabled for providers that accept images.

### 6.5 Stage `export` → `data/worlds/library/<world-id>/`

The world id is the job id (e.g. `20261009185934-856ac063`); an existing world is never
overwritten. A change is exported the way its world was made: a change to a new-world build
makes a new world, a change to an added build is redone into a fresh copy of that build's
parent world. The changed world stays in the library.

1. **Bundle.** Write `export/` in the job dir: the canvas as a raw little-endian uint16 voxel
   array (`voxels.bin`) plus `manifest.json` (dimensions, world origin, basemap and its ground
   layers, and the canvas palette resolved through the palette to Bedrock `name` + `states`
   per index, plus block-entity `nbt` such as a bed's colour). Python owns all palette
   knowledge; the Go exporter only places what it is told (`exporter/FORMAT.md`).
2. **Target world.** New world: `mayacraft-export new-world --spec <level.json> <dir>` (the
   spec carries name, spawn, game type, cheats, game rules and the basemap's ground layers)
   creates a world directory containing only `level.dat` and `levelname.txt` (§9.1). Add to my
   world, under the server lock (§9.8): if the chosen world is the one playing, take a
   **hot copy** of it into the new library directory while the server keeps running (§9.5);
   edits the kid makes between the copy and the restart are lost, and the window is a minute
   or two. Any other library world is copied plainly. The parent's `mayacraft.json` and
   preview are not copied.
3. **Origin.** New world: canvas centred on x=0,z=0, local y=0 on the basemap surface (§9.2).
   Add mode: 16 blocks east of the bounding box of the parent world's builds, recorded in the
   new world's `mayacraft.json`. Natural terrain (§9.1): near the player online (else the
   builds' centre, else the spawn), a running server first generates the search area with
   ticking areas, then after the copy the smoothest dry site is levelled with a pad (written
   before the build, bundle `export-pad/`) and local y=0 sits on it.
4. **Write.** `mayacraft-export write <world-dir> <bundle-dir>`: for each 16×16 column the
   canvas touches, load the column if the world has it or create one with the basemap's ground
   layers (so created chunks match the ones BDS generates around them), set blocks by runtime
   ID, write block entities for beds and chests, store the column. An unknown Bedrock name or
   state is a non-zero exit listing the offenders (never expected: every palette variant is
   covered by the round-trip test). Then `mayacraft-export verify <world-dir> <bundle-dir>`
   reads the blocks back and compares them with the bundle.
5. **level.dat** (new worlds only; add mode keeps the parent's). Set `LevelName`, spawn (from
   the brief, placed on the ground surface), game type creative, cheats enabled, clear weather,
   player permission level member (a world's own level overrides the server's default, and
   the visitor level would stop players building, breaking or opening doors), and two game
   rules: `dofiretick` off (lava in a volcano build must not burn the village down)
   and `spawnradius` 0 (players appear exactly at spawn). Write `levelname.txt`.
6. Write `mayacraft.json` beside `level.dat`: job id, title, origin, bounding box (in add mode
   including the parent's builds), basemap, created-at, parent world id (for add mode), the
   spawn and facing target for §9.6, and the build's animals in world coordinates (§6.6).
   Copy `preview.png` beside it.

### 6.6 Stage `publish`

1. Take the **server lock** (§9.8), shared with world activation (§5.4) and server restart.
2. `server.stop()` — `docker stop` with a 60 s timeout; the itzg image turns SIGTERM into a
   graceful `stop`.
3. Repoint `data/worlds/active` → `library/<world-id>` (create temp symlink, `rename` over).
4. `server.start()`; wait for `Server started.` in the container log (timeout 120 s).
5. Emit `done`; the welcome poller reads the active world from disk (§9.6);
   release the lock.
6. **Animals.** If the build placed animals (§7.2), take the lock again and, per batch of up
   to eight chunks, add a preloaded ticking area for each chunk, wait until a `testforblock`
   answers in every one (an unloaded chunk cannot hold a summon; 15 s limit), send
   `summon <kind> ["<name>"] x y z` for each animal, count the summoned replies in the log and
   remove the areas. This happens once, at publish; activating the world later does not
   summon again (the animals live in the world). Failures only emit progress events
   ("The animals could not come"); they never fail the job.

An ordinary exception during the stop/swap/start operation triggers a best-effort restore of
the previous target and server restart. Recovery failures are logged; they do not add recovery
notes to the job error. Ctrl-C interrupts the operation without rollback. Startup reconciliation
repairs an invalid active link and starts a stopped server; it does not undo a valid world swap.

**Startup reconciliation.** When the app starts it makes sure `worlds/active` exists and points
at a library world (the newest, or the starter world, §9.4), marks any job left `running` by a previous process as failed, keeps queued jobs
for the queue, and starts the server if it is stopped.

### 6.7 How the three example prompts flow

| Prompt | Plan highlights | Design highlights |
|---|---|---|
| "a city with buildings and roads and cars" | huge, grass, components: road grid, 3 building types, parked cars, trees | loops over a grid calling `parts.road`, `parts.building` with varied heights/materials, `parts.car` at intervals |
| "a castle on a hill" | big, grass, hill + wall + towers + keep + gate | `c.heightmap` for the hill, `c.height_at` to sit parts on the plateau, `parts.wall`/`parts.tower` |
| "a giant clown face" | medium, grass, a flat 2-D face standing upright (billboard) | hand-authored 2-D grid or primitives (`c.disc`, `c.ellipse`) stamped as a 1-block-thick vertical slab, red nose as a `c.sphere` |

The point: when a part fits, use it; when it does not, fall back to primitives or pixel grids.
"Almost anything" is covered by the primitives; quality for common things rises as parts grow.
`evals/prompts.yaml` extends this table to 40 prompts.

---

## 7. Build SDK

The SDK is the contract between the LLM and the world. It is small on purpose, has excellent
docstrings (they *are* the prompt), and is fully deterministic given a seed.

### 7.1 Coordinate frame

- Right-handed, Minecraft-like: **x east, y up, z south**.
- `x ∈ [0, w)`, `z ∈ [0, d)`, `y ∈ [-16, h)`.
- **`y = 0` is the first block above the ground surface.** Negative `y` digs into the basemap
  (moats, foundations, lakes); basemap ground is deep enough for this (§9.1). The exporter maps
  to world coordinates.
- Writes outside the canvas are silently clipped and counted. The LLM never has to think about
  world coordinates, sea level, or build limits.

### 7.2 `Canvas`

```python
class Canvas:
    width: int; depth: int; height: int          # from the brief
    def set(self, x, y, z, block: str) -> None
    def get(self, x, y, z) -> str                 # "air" if empty
    def box(self, x0,y0,z0, x1,y1,z1, block, hollow=False, thickness=1)   # inclusive corners
    def line(self, p0, p1, block, thickness=1)
    def sphere(self, cx,cy,cz, r, block, hollow=False)
    def ellipsoid(self, cx,cy,cz, rx,ry,rz, block, hollow=False)
    def cylinder(self, cx,y0,cz, r, h, block, hollow=False, axis="y")
    def cone(self, cx,y0,cz, r, h, block, hollow=False)
    def pyramid(self, x0,y0,z0, base, h, block, hollow=False)
    def dome(self, cx,y0,cz, r, block, hollow=True)
    def disc(self, cx,y,cz, r, block, axis="y")
    def ellipse(self, cx,y,cz, ra, rb, block, axis="y")
    def prism(self, polygon_xz, y0, h, block)      # roads, plazas, odd footprints
    def heightmap(self, fn_or_array, top="grass_block", fill="dirt", base="stone")
    def height_at(self, x, z) -> int               # top solid block + 1 (where to stand)
    def stamp(self, other: "Canvas", x, y, z, rotate=0, mirror=False, skip_air=True)
    def replace(self, old, new, region=None)
    def clear(self, region)
    def pixels(self, grid: list[str], x, y, z, plane="xy", legend: dict[str,str])  # 2-D art
    def animal(self, kind, x, y, z, name="")      # a living mob, summoned at publish
    def count(self) -> int                         # non-air blocks
    # save(path) / Canvas.load(path): canvas.npz, used by the runner, not by scripts
```

The method docstrings are the API reference the design prompt shows (`sdk/reference.py`);
masks come from `sdk/shapes.py`, `terrain.py` and `pixels.py`.

**Untouched vs air.** Canvas cells start *untouched*: the exporter leaves whatever the basemap
or the existing world has there. Writing `"air"` (or calling `clear()`) *carves*: it replaces
ground, water or an earlier build. Moats, cellars, and ship hulls below the waterline need
explicit air. `get()` returns `"air"` for untouched cells; `count()` and the preview ignore both.

Block arguments are **palette ids** (strings). Ids and properties use the Java-style spelling
models know best: `"oak_stairs[facing=north,half=bottom]"`, `"oak_log[axis=x]"`,
`"stone_slab[type=top]"`. The palette (§7.3), not a translator, maps them to Bedrock.

**Animals.** `c.animal(kind, x, y, z, name="")` asks for a real, living animal standing at
that cell: one of 35 Bedrock kinds that are safe in a peaceful creative world
(`sdk/animals.py`: cat, cow, panda, polar_bear, …), at most 30 per build, names up to 20
letters, digits and spaces. It is not a block: the canvas keeps the list, export stores it in
world coordinates in `mayacraft.json`, and publish summons it (§6.6). An unknown kind, bad name or a 31st animal raises, which sends the script to
repair; an animal outside the canvas is clipped and counted. Giant animals to climb on are
still built from blocks.

### 7.3 Palette

`mayacraft/palette/data/*.json`, one file per family (basics, colours, fluids, furniture,
light, nature, stone, wood): a curated list of **320 blocks, 838 variants** (wool, concrete,
terracotta, glass incl. colours, planks/logs/leaves of each wood, stone family, bricks,
sandstone, quartz, prismarine, ice/snow, water/lava, lanterns, torches, fences, stairs/slabs
for the main materials, flowers, grass, farmland, rails, glowstone, sea lantern, beds, doors,
ladders, chests…). Each entry:

```jsonc
{
  "id": "oak_stairs",                     // Java-style id the SDK and the LLM use
  "bedrock": "minecraft:oak_stairs",      // Bedrock block name
  "states": { "minecraft:corner": "none" },  // fixed Bedrock states, if any
  "props": {                              // allowed Java-style properties → Bedrock states;
                                          // the first value listed is the default
    "facing": { "state": "weirdo_direction", "values": { "north": 3, "south": 2, "west": 1, "east": 0 } },
    "half":   { "state": "upside_down_bit",  "values": { "bottom": false, "top": true } }
  },
  "tags": ["stairs", "wood", "roof", "colour:brown"],
  "color": [162, 130, 78]                 // RGB for previews
}
```

A property may map to a block-entity tag instead of a state (`"nbt": "color"` on `bed`, for
its 16 colours). Mapping values are data, verified for every variant by the exporter
round-trip test (`tests/palette/test_roundtrip.py`). Anything not in the list is rejected by
the validator, which keeps export failures at zero.

**Block entities.** Beds (with colour) and chests (empty) are in the palette; the exporter
writes their block entities. Doors and beds are two blocks whose halves must match, so
`parts.door` and `parts.bed` place them (§7.4). Still excluded: other blocks that need
block-entity data (signs, banners, flower pots, beacons, item frames), and glass panes are not
in the palette. The planner substitutes ("a sign that says Alex" → `parts.sign_text`).

**Behaviour tags** the prompts explain and the checker warns about:

| Tag | Blocks (examples) | What goes wrong |
|---|---|---|
| `gravity` | sand, red sand, gravel, concrete powder | falls when anything nearby updates if nothing is under it |
| `needs_support` | torches, flowers, saplings, crops, rails, carpets, cactus | pops off without the right block below (cactus also breaks next to solid blocks) |
| `fluid` | water, lava | flows out if not contained |
| `needs_water` | live coral blocks and coral | turns to dead coral away from water |

The prompt shows the palette grouped by tag so a model can find "something pink that is a wall".

### 7.4 Parts library (v1)

Deterministic generators returning a `Canvas` to `stamp`, one module each in `sdk/parts/`
(discovered automatically; parts never import each other). Each has a short docstring with its
footprint rule and 1–2 example calls. Current set (17, each < 80 lines):

`house(w, d, floors, wall, roof, style="gable")`, `building(w, d, floors, wall, window, flat_roof=True)`,
`tower(radius, height, wall, roof="cone")`, `wall(length, height, block, crenellated=True)`,
`gate(width, height, block)`, `road(length, width, block="gray_concrete", lines=True)`,
`bridge(length, width, deck, rail)`, `tree(kind="oak", height=7)`, `fence_ring(w, d, block)`,
`car(color)`, `boat(color)`, `fountain(radius)`, `flag(pole_h, color)`, `statue_block_person(h)`,
`sign_text(text, block)` (3×5 pixel font), `bed(color="red", facing="north")` (both halves, a
bed the player can sleep in), `door(wood="oak", facing="south", hinge="left")` (both halves, opens).

Growing this library is the main lever on build quality and is the kind of contribution that
is easy for outsiders to make.

### 7.5 Generated-script contract

```python
# build.py — produced by the LLM
from mayacraft.sdk import Canvas, parts
import math, random

def build(c: Canvas, brief: dict) -> None:
    random.seed(brief["seed"])
    W, D, H = c.width, c.depth, c.height
    c.heightmap(lambda x, z: 20 * math.exp(-(((x-W/2)**2 + (z-D/2)**2) / (2*45**2))))
    top = c.height_at(W//2, D//2)
    c.stamp(parts.wall(70, 12, "pink_concrete"), W//2-35, top, D//2-35)
    for dx, dz in [(-35,-35),(35,-35),(-35,35),(35,35)]:
        c.stamp(parts.tower(5, 24, "pink_concrete", roof="purple_concrete"), W//2+dx-5, top, D//2+dz-5)
    # ... keep, gate, dragon
```

Requirements: pure function of `(c, brief)`; finishes within the time limit; uses only the
allowed imports; no I/O. The runner enforces the rest.

---

## 8. LLM providers

### 8.1 Interface

```python
class Provider(Protocol):
    name: str
    def complete(self, messages: list[Message], *, json_schema: dict | None = None,
                 max_tokens: int | None = None, timeout_s: float = 900,
                 reasoning_effort: str | None = None) -> str: ...
    def supports_images(self) -> bool: ...   # for the v2 critique pass
```

Messages are `{role: system|user|assistant, content: str}`. When `json_schema` is given the
provider must return a JSON document conforming to it (or raise `ProviderError`). The pipeline
does *everything else* — prompting, extraction, retries — so providers stay small
(`codex_cli.py` is about 150 lines).
`[llm] provider` picks one (`providers/__init__.py`): `codex_cli` (§8.2) or `fake`, which
replays numbered response files from `[llm.fake] responses_dir` for offline tests, evals and
`rerun --reuse-llm`.

Child processes (the build runner, `codex exec`, `docker logs --follow`) start in their own
session and are stopped with a process-group SIGKILL on timeout, error or close. Nothing about
signal handling is required of the host or an embedding program.

### 8.2 `codex_cli` (v1: ChatGPT/Codex subscription)

- Shells out to `codex exec` in non-interactive mode, prompt on **stdin** (`codex exec -`),
  flags: `--sandbox read-only --ephemeral --skip-git-repo-check --ignore-user-config
  -C <empty scratch dir>`, `-m <model>` when configured, `-c service_tier=fast` unless
  `service_tier` is set empty (fast mode: about 2x speed for more subscription usage),
  `-c model_reasoning_effort=<effort>` when configured (`plan_effort`, `design_effort`,
  `repair_effort`, falling back to `reasoning_effort`), `-o <file>` to capture the final
  message, and `--output-schema <schema.json>` when a JSON schema is requested (strict-mode
  rules, §6.1).
  `--ignore-user-config` keeps personal Codex settings and MCP servers out of builds; auth still
  comes from `CODEX_HOME`. Each call runs in a fresh temporary directory; the messages go in
  as `[role]` blocks; `codex exec` starts in its own session and its process group is
  SIGKILLed on timeout or exit (§8.1).
- Authentication is whatever `codex login` stored in `~/.codex/auth.json` (ChatGPT account;
  `codex login --device-auth` on a headless host), or `CODEX_API_KEY` if a user prefers API
  billing. In Docker, `~/.codex` is bind-mounted **read-write**: Codex refreshes the ChatGPT
  token in `auth.json`, and a read-only mount fails once the token expires. *Not built yet:*
  login status in `/api/health` and the parent panel.
- *Not built:* Codex `--json` progress events; the job log shows no Codex "thinking" while
  it works.
- Requires Node and the `@openai/codex` package in the app image (or run the app natively).

### 8.3 `openai_compat` (later: local models)

Not built. Would let Mayacraft use a local model or any OpenAI-compatible service.

- `POST {base_url}/v1/chat/completions` with `model`, `messages`, `temperature`, `max_tokens`.
- Structured output: llama.cpp's `llama-server` accepts
  `response_format: {"type": "json_schema", "schema": {...}}`; the OpenAI API and most hosted
  services expect `{"type": "json_schema", "json_schema": {"name": ..., "schema": ...}}`.
  Config key `schema_style = "llama_cpp" | "openai"` picks the shape. Ollama, LM Studio, vLLM
  and OpenRouter all fit one of the two.
- Expect the design prompt to be 15–20k tokens in and several thousand out; on consumer
  hardware that is minutes per attempt, which is acceptable (§1).
- Optional `api_key` header; none for local.
- A per-stage provider override (plan local, design on Codex) is one config key if local
  quality turns out uneven.

### 8.4 `claude_cli` (optional, later)

Not built. Same shape using `claude -p --output-format json`; not required for v1.

### 8.5 Prompts

Live in `prompts/` as Markdown with `{placeholders}`; no templating engine beyond `str.format`.

- `plan.md` — role, kid context ("the user is seven; be generous and literal"), size budgets,
  basemap meanings, the add and change mode rules, palette by tag (including the behaviour
  tags, §7.3), parts catalogue, output schema reminder.
- `brief.schema.json` — the strict JSON schema for the plan call (§6.1).
- `design.md` — the SDK reference (generated), coordinate frame, "only use these imports",
  layout and access rules, behaviour tags, and guidance for real furniture (beds, doors,
  ladders, chests), insides the player can live in (carved, lit, door facing spawn, floors joined by
  stairs or ladders) and animals; the brief, examples chosen by size class, "return one fenced
  Python block".
- `change.md` — appended to the design prompt in change mode: the change and the old
  `build.py`, "keep everything they did not ask to change".
- `repair.md` — the brief, previous script, error/validator report, attempt number, SDK
  reference, "return the whole corrected module".
- `examples/` — three vetted `(brief.json, build.py)` pairs (small, medium, big). These are
  also the smoke tests for the SDK and exporter (§13).

Every LLM exchange is written to the job dir (`llm/<n>-<stage>.json`: messages, schema,
reasoning effort, response or error, elapsed seconds) for replay.

---

## 9. World and server

### 9.1 Basemaps (v1: flat only)

A basemap is a **template world directory** with a `level.dat` (and `levelname.txt`) and no
chunks, written by `mayacraft-export new-world` from a small table, so new basemaps are a
dictionary entry. `level.dat` sets `Generator = 2` and a `FlatWorldLayers` JSON string; BDS
generates flat chunks on demand from it, so templates are tiny and infinite. Spike A confirms
that BDS honours custom `FlatWorldLayers` in an existing `level.dat`; if it does not, the
exporter writes ground into a margin of chunks around each build instead.

Every basemap has **24 blocks of ground** above the world floor (y −64), so local `y` down to
−16 always lands in diggable ground, never below bedrock.

| id | Layers, bottom → top (palette ids) | biome | surface (first air) |
|---|---|---|---|
| grass | bedrock×1, stone×20, dirt×2, grass_block×1 | plains | y −40 |
| sand | bedrock×1, stone×20, sandstone×2, sand×1 | desert | y −40 |
| snow | bedrock×1, stone×20, dirt×2, snow_block×1 | snowy plains | y −40 |
| stone | bedrock×1, stone×23 | plains | y −40 |
| water | bedrock×1, stone×20, sand×3, water×6 | ocean | floor y −40, water to y −35 |

For `water` the planner is told the ground is under 6 blocks of water, so scripts build an
island or platform first (local `y=0` is still the first block above the solid floor; the brief
carries `water_depth = 6`).

*Natural terrain:* the `natural` id is not a basemap: `new-world` writes a seeded
infinite `level.dat` (`Generator=1`, `RandomSeed`, the Create New World settings in
`WorldSettings`) and BDS generates the terrain. The New world screen (§5.6) makes these
worlds. Add mode into them (`pipeline/natural.py`): `world/site.py` reads the terrain
from `heights --through` (ground under trees, plants and water) and picks a smooth footprint,
preferring dry ground near a point and away from earlier builds. `world/pad.py` levels it:
fill or cut to the pad, clear above, slope a margin back to the land. If the footprint includes
water, the pad rises above its surface so an ocean site does not put the build on the seabed.

Verified with BDS 1.26.52.3:
- BDS generates natural terrain from the pre-made `level.dat` (`Generator=1`, `RandomSeed`
  kept); the same seed gives identical terrain (16,384 of 16,384 columns), another seed does not.
- server.properties `difficulty` overrides and rewrites the world's `Difficulty` on every
  start (hence the re-send after each load, §5.6); `allow-cheats=true` turns `commandsEnabled`
  on, while `cheatsEnabled` keeps the world's value (the earlier seeded-world experiment;
  an idle no-player boot does not necessarily rewrite either flag). Mayacraft now sets
  both flags offline when the toggle changes, and confirms BDS's runtime setting after
  managed startup (§9.7).
- BDS saves a generated chunk only after something in it changes, and writes it a few seconds
  later; `server/area.py` touches every chunk (barrier fill at y 319, then air) and
  `natural.generate_and_copy` copies only once `heights` finds no missing chunks.
- The exporter's load and re-save of BDS-generated chunks round-trips: BDS reloads them, keeps
  the written blocks and leaves the rest of the chunk unchanged.
- Natural creation now writes BDS's all-MinInt32 unset spawn. BDS chooses native X/Z on
  first load; `SpawnY` may remain 32767, so terrain previews and add placement use the chosen
  X/Z without requiring a resolved height. The old (0, 32767, 0) default skipped that search.
  Bonus chests generate near the chosen spawn when its chunks load, even without a player.
  A real first join onto the chosen spawn has not been tested yet.

### 9.2 Placement

World origin for a new world: canvas corner at `(-w/2, -40, -d/2)`, i.e. local `y=0` is world
`y=-40`, so the build is centred on 0,0. World spawn is set from the brief (local → world,
clamped into the canvas) and placed on the first standable cell; the facing target is the
canvas centre at that height. Add-mode origin: the parent world's bounding box (all its builds)
max-x + 16, its min z (`world/placement.py`).

### 9.3 Exporter (`mayacraft-export`, Go)

- Go module in `exporter/` (formats, exit codes and stderr in `exporter/FORMAT.md`).
  `make exporter` builds it into the venv's `bin/`. It depends on
  a pinned Dragonfly release.
- Subcommands: `new-world --spec <level.json> <dir>` (level spec → `level.dat`,
  `levelname.txt`), `write <world> <bundle>` (bundle → world), `verify <world> <bundle>` (read
  the written blocks back and compare with the bundle; run after every write, and by tests),
  `heights [--through <regexp>] <world> <x0> <z0> <x1> <z1>` (terrain columns), and
  `set-cheats <world> true|false` (offline level.dat toggle).
- Uses Dragonfly's `mcdb` to open or create the world, `chunk` to build columns, and
  `world.BlockByName` → `world.BlockRuntimeID` to turn `(name, states)` into runtime IDs.
  Dragonfly registers every vanilla block state (unimplemented blocks as generic states), so any
  state the palette names can be written. Block entities (beds, chests) are written from a
  small table in `blockentity.go`, since the exporter does not register Dragonfly's block
  implementations. `mcdb/leveldat` writes `LevelName`, spawn, `GameType`, cheats,
  `Generator`, `FlatWorldLayers`, game rules, clear weather and the player permission level.
- **Version pinning.** Dragonfly targets one Bedrock version at a time. BDS (`VERSION` in
  compose) is pinned to the same Bedrock version as the pinned Dragonfly release, or newer: BDS
  upgrades older block states on load but cannot read newer ones. Today: Dragonfly v0.11.6
  (Bedrock 1.26.60) and BDS 1.26.60.6 (`AGENTS.md`, Version pins). Bump both together, with
  the round-trip and boot smoke tests as the gate.
- Performance target: 5 M blocks in < 60 s on the host (column-batched writes).

### 9.4 World library and the active symlink

```
data/worlds/
  active -> library/20261009185934-856ac063        (relative symlink; BDS LEVEL_NAME=active)
  library/
    starter/                     (empty grass world created by `mayacraft init`)
    20261009185934-856ac063/     level.dat  levelname.txt  db/  mayacraft.json  preview.png
    20261009185923-8e89c8bd/
```

A world's id is the id of the job that made it (`<UTC yyyymmddHHMMSS>-<8 hex>`); the title
lives in `mayacraft.json` (and, for new worlds, `level.dat`). BDS runs with `LEVEL_NAME=active`. Switching worlds
uses the active link to select BDS's world; managed startup also reapplies its cheats setting
in `server.properties` (§9.7). The library metadata and active symlink are the world store.

**First boot.** If `worlds/active` does not exist when BDS first starts, BDS creates a real
directory there and every later symlink swap fails. So `mayacraft init` (run by the app on
start) creates `library/starter` from the grass basemap and points `active` at it. Run
`mayacraft init` on the data dir before the BDS container's first start (§11.2).

### 9.5 Server controller

```python
class ServerController(Protocol):
    def status(self) -> "running|stopped|starting"
    def stop(self, timeout_s=60) -> None     # graceful
    def start(self) -> None
    def wait_ready(self, timeout_s=120) -> None   # 'Server started.' in logs
    def send_command(self, cmd: str) -> None
    def tail(self, n=50) -> list[str]
    def logs_since(self, since: str) -> list[str]  # ISO timestamp; readiness/console replies
    def hot_copy(self, dest: Path) -> None   # copy the running world without stopping it
```

`hot_copy` uses BDS's backup commands: `save hold`, then `save query` until it reports the
file list, copy exactly those files truncated to the listed lengths, then `save resume`. It
requires its caller to hold the shared server lock across the copy.

Implementation: `DockerController` (`server/docker.py`) uses the host's Docker CLI:
`docker inspect/stop/start/logs`, and for console commands
`docker exec --user <owner of /data> <container> /bin/sh -c <script>`,
which finds the `bedrock_server-<version>` process with `pidof` and writes the line to its
stdin (the image's `send-command` helper fails on unreadable `/proc` entries). The welcome
poller and console helpers read `logs_since(ts)`; there is no streaming log follower.
BDS has no macOS build, so anything that needs it runs on the Linux host (§11.3).

### 9.6 Welcome teleport

After a publish, the first time each player spawns in the new world (BDS logs
`Player Spawned: <name> xuid: …`), the app sends
`tp "<name>" <spawn x y z> facing <build centre>`. Bedrock's `level.dat` has no spawn facing,
and in add mode the copied world remembers where the kid last stood, so this is what puts them
in front of the new build, looking at it. `serve` runs one daemon poller in `server/welcome.py`
that reads fresh spawn logs about once a second and gets spawn and face from the active
world’s `mayacraft.json`. Each player is teleported once per server start. A serve restart
needs no in-memory target; the next join reads it from disk.

### 9.7 Server settings (compose defaults)

`GAMEMODE=creative`, `DIFFICULTY=peaceful`, `DEFAULT_PLAYER_PERMISSION_LEVEL=member`,
`SERVER_NAME=Home`, `LEVEL_NAME=active`, `ONLINE_MODE=true` (set `false` only if a player has
no Microsoft account), `VERSION` pinned (§9.3), port `19133/udp` in `deploy/compose.yml`
(the app's `[server] port` defaults to 19132 and must match for the Play link). The compose
file leaves `ALLOW_CHEATS` unset. On every Mayacraft-controlled start (publish, activation,
restart and CLI), `DockerController.start` captures the active world's toggle; `wait_ready` sends
`changesetting allow-cheats true|false`, requires its fresh success log, then atomically
updates and reads back **`/data/server.properties` inside the BDS container**. The server
property is not world-local: the BDS container mounts the app data root at `/data`. Applying
after the entrypoint also supports older containers with a conflicting `ALLOW_CHEATS` env,
without recreating them. Direct external Docker restarts bypass this runtime reapply; remove
the conflicting env
or use Mayacraft's restart control. Failure to confirm the setting fails readiness. A
world's own
`level.dat` permission level overrides the server's `member` default, so exported worlds set
member there too (§6.5). The iPad adds the server once under Play → Servers → Add Server
with the LAN IP; thereafter every published world appears under the same entry.

### 9.8 Server lock

Publish (§6.6), world activation (§5.4) and `POST /api/server/restart` stop and start the
server, so all take one lock (`server/base.py`): reentrant, held across the whole
stop/repoint/start/wait, and both a thread lock and an `flock` on `/tmp/mayacraft-server.lock`,
so CLI processes and the web app exclude each other. Waiting gives up after 3 minutes (503 from
the API). Add-mode export takes it while it reads and copies the parent world, and publish
takes it again to summon animals. Plan, design, run and check never touch the server; the
Day/Night buttons only send `time set` and take no lock.

### 9.9 Java target (deferred)

Not built. With Amulet ruled out (D3), a Java target would use a Java Anvil writer (a simpler
format with MIT-licensed libraries) or Paper with schematic paste. Palette ids stay Java-style
so either remains cheap to add.

---

## 10. Data model and HTTP API

### 10.1 Records (SQLite jobs, disk worlds)

`jobs(id, created_at, text, size_class, basemap, mode, provider, status, stage, world_id,
error, title, parent_world_id)` is the only SQLite table. World records come from each
world’s `mayacraft.json` and the active symlink. `mode` is `new|add|change`; a job's `parent_world_id` is the
world it adds to or changes. `status` is `queued|running|done|failed`; the queued rows are the
queue, and position is derived from `created_at` order of queued jobs. At most one world is
active. Everything else is files in the job/world directories.

### 10.2 Endpoints

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/builds` | body `{text, size_class?, basemap?, mode?, parent_world_id?}` → 201 `{job_id, position}` (0 = starting now). `text` 1–2000 chars; `parent_world_id` is for add (default: the world playing now) and required for change (the world must have a build); invalid → 422 |
| `GET` | `/api/builds` | the newest 50 jobs, each with its queue position |
| `GET` | `/api/builds/{id}` | job record + position + brief + report |
| `GET` | `/api/builds/{id}/events` | **SSE** stream; replays history then follows live, `: keepalive` after 15 s idle, ends after the `job` event |
| `GET` | `/api/builds/{id}/preview.png` | preview image |
| `GET` | `/api/builds/{id}/files/{name}` | brief.json, build.py, run.log, report.json (for debugging) |
| `GET` | `/api/worlds` | library listing, newest first; each record carries `basemap` and, for worlds made from settings, `settings` (seed as a decimal string) |
| `GET` | `/api/worlds/{id}/preview.png` | the world's own `preview.png` (a natural world's map); 404 if none |
| `GET` | `/api/worlds/{id}/world.mcworld` | the world as a `.mcworld` named after its title: `level.dat`, `levelname.txt` and `db/` (once BDS has loaded it) at the zip root, plus `world_icon.jpeg` from its preview, no `mayacraft.json`; the world playing now is hot-copied first. Opening it imports the world into Minecraft on a phone or PC, and Realms' Edit World → Replace World puts it on a Realm (Mayacraft never talks to Realms). Animals and the welcome teleport are BDS commands, so they do not travel; spawn does (`level.dat`). 404 for an unknown world, 503 if the server lock stays busy |
| `POST` | `/api/worlds` | body `{title, terrain, seed?, game_mode, difficulty, cheats, bonus_chest, starting_map, game_rules}` (§5.6; `terrain` is `natural` or a basemap id, `seed` an integer or decimal string) → 201 `{world}`, not yet active; invalid → 422 |
| `POST` | `/api/worlds/{id}/activate` | stop → repoint → start; waits for the server lock (503 if it stays busy), 404 for an unknown world |
| `GET` | `/api/server` | status, active world, last 50 log lines |
| `POST` | `/api/server/restart` | stop → start on the same world, under the server lock |
| `GET` | `/api/server/join` | 302 to `minecraft://connect/?serverUrl=<host the page came from>&serverPort=<[server] port>`, which opens Bedrock on the iPad and joins (undocumented by Mojang; the written steps stay as the fallback) |
| `POST` | `/api/server/time/{day\|night}` | `time set` in the world playing now; 503 if the console command fails |
| `POST` | `/api/llm/test` | one tiny completion through the configured provider (parent panel) |
| `GET` | `/api/health` | 200 once `worlds/active` resolves to a library world, else 503 `starting`; body reports active world, server status, disk free |
| `GET` | `/` , `/admin.html` | static pages |

There is no login, but `api/guard.py` answers 403 to requests that another website makes a home
browser send: a change (`POST`, `PATCH`) whose `Origin` is not the address the page is served
from, and any request for a public host name (DNS rebinding). IP addresses, names without a
dot, and `.local`, `.lan`, `.home`, `.internal` and `.home.arpa` names always work; list others
in `[app] allowed_hosts`. Requests without an `Origin`, such as curl's, are allowed.

SSE event: `{"ts": "...", "stage": "run", "status": "progress", "message": "attempt 2/4", "data": {...}}`.
A queued job emits `{"stage": "queue", "status": "progress", "data": {"position": 2}}` whenever
its position changes. The last event is `{"stage": "job", "status": "done" | "failed", ...}`.

### 10.3 CLI (same code paths, for debugging and evals)

`mayacraft [--config PATH] <command>`, reading `./config.toml` by default:

- `init` — data dirs, starter world, `active` link.
- `serve [--port N]` — the web app under uvicorn on 0.0.0.0, with startup reconciliation.
- `build "a castle on a hill" [--size S] [--ground BASEMAP] [--mode new|add] [--no-publish]`
  — one job in the foreground (add mode goes into the world playing now; no change mode).
- `rerun <job> --from STAGE [--to STAGE] [--no-publish] [--reuse-llm]` — a new job from the
  old one's saved inputs; `--reuse-llm` replays its recorded LLM responses.
- `publish <world-id>` — activate a library world.
- `worlds list`; `worlds export <id> [-o PATH]` — the world as a `.mcworld` (as
  `GET /api/worlds/{id}/world.mcworld`), to a file or directory, default `./<title>.mcworld`.
- `eval run`, `eval gallery <run-dir>` (§13).

The installed command is `mayacraft.cli.main:main`.

---

## 11. Configuration and deployment

### 11.1 `config.toml`

```toml
[app]
port = 8787
allowed_hosts = ""                # comma-separated extra host names (§10.2)
data_dir = "./data"
max_attempts = 3
script_timeout_s = 120

[llm]
provider = "codex_cli"            # or "fake"

[llm.codex_cli]
model = ""                        # empty = Codex default
service_tier = "fast"             # Codex fast mode; "" = standard speed
reasoning_effort = ""             # empty = Codex default; fallback for the stage keys
plan_effort = ""                  # "", minimal, low, medium, high, xhigh
design_effort = ""
repair_effort = ""

[llm.fake]
responses_dir = ""                # numbered response files to replay

[world]
exporter = "mayacraft-export"     # binary on PATH

[server]
container = "mayacraft-bedrock"
port = 19132                      # Bedrock UDP port; the Play link joins it
```

`[limits]`, `[limits.max_side]` and `[limits.max_height]` hold the §12 values;
`config.example.toml` lists every key with its default. The CLI reads `./config.toml` unless
`--config PATH` is given. Environment variables override any key, a double underscore
descending one level (`MAYACRAFT_LLM__PROVIDER=codex_cli`,
`MAYACRAFT_LLM__CODEX_CLI__MODEL=...`). Unknown keys are an error.

### 11.2 Running it

**Native app, BDS in Docker.** `uv run mayacraft serve` on port 8787 as a user systemd unit
(`deploy/mayacraft-serve.service`; needs `loginctl enable-linger` once), from a checkout with
the exporter built into the venv (`uv sync`, then `make exporter`). BDS runs alone in Docker from
`deploy/compose.yml` (`itzg/minecraft-bedrock-server`, `VERSION` pinned, the app's data
dir bound at `/data`, port 19133; see `docs/DEPLOY.md`); set `[server] container` and `port` to
match it. The app drives it with the host's Docker CLI and calls `codex` with the host's Codex login.

### 11.3 Host and development

Anything that needs BDS runs on x86-64 Linux (there is no macOS build). Development works on
Linux or macOS: `make check` is offline and needs neither BDS nor an LLM. The world library in
the data dir is the one irreplaceable thing in the system: back it up.

---

## 12. Limits and defaults

| Parameter | Default | Note |
|---|---|---|
| Size budget (max side, blocks): small / medium / big / huge | 24 / 64 / 160 / 384 | planner may go smaller, never larger (change mode may grow it) |
| Height budget | 32 / 64 / 128 / 192 | local y; world cap is 319, local y=0 is world −40 |
| Max non-air blocks | 20 M | ~ a dense 384×384×130 city |
| Script wall-clock | 120 s | per attempt |
| Script memory | 3 GB | `RLIMIT_AS` (Linux; skipped on macOS) |
| Repair attempts | 3 | total run attempts = 1 + 3 |
| LLM call timeout | 15 min | hang protection only; there is no latency target |
| Concurrent builds | 1 | FIFO queue, unlimited depth, UI shows position |
| Request text | 1–2000 chars | |
| Animals per build | 30 | `sdk/animals.py` |
| Export speed target | ≥ 100k blocks/s | column-batched writes |
| Server restart budget | ≤ 60 s stop + ≤ 120 s start | |
| Server lock wait | 3 min | then the API answers 503 |
| Preview | 1024 × 1024 px isometric | |

Budgets, block cap, timeouts, attempts and preview size are config keys (`[app]`, `[limits]`,
§11.1); the text, animal and lock-wait limits are fixed in code; the export speed is a
target, not a setting. The queue has one worker.

---

## 13. Quality and evals

- **Unit tests** (offline, mirroring the source tree): SDK geometry (shapes fill the expected
  voxels), palette validity, exporter round-trip (bundle → `mayacraft-export write` → `verify`
  reads back identical blocks, covering every palette entry and property value), symlink
  swap, brief post-processing, API, CLI and web screens.
- **Smoke test:** the three `prompts/examples` run without an LLM (fixed brief + script)
  through run, check, and export + verify with the real Go binary
  (`tests/prompts/test_examples_export.py`). Publish is not part of it.
- **Gates:** `make check` runs ruff, format, import layers, file sizes, the code map, the fast
  tests (including those marked `exporter`) and the Go tests; it is the CI gate. `make live`
  runs the tests marked `codex`, `bds` or `ui` on the home server, for maintainers only.
  CI runs `make check` on GitHub-hosted `ubuntu-latest` runners, configured in
  `.github/workflows/ci.yml`.
- **Eval prompts:** `evals/prompts.yaml`
  holds 40 prompts tiered from a few words to a long paragraph, across size classes, basemaps,
  add mode, and deliberately out-of-scope requests. Each has a `look_for` list for the human reviewer and the SDK features it
  `exercises`.
- **Eval gallery:** `mayacraft eval run` runs plan, design and repair through the preview (no
  export) for every prompt or a `--subset`, into `evals/out/<run>/`. Use `--subset smoke`
  for the ten-prompt smoke set, `tier1`–`tier4` for a tier, or a prompt id. It uses the fake provider
  unless `--config` names a live one and `--live` is given. `mayacraft eval gallery <run-dir>`
  writes an HTML gallery of previews + attempt counts + timings. Human eyeball is the metric;
  the galleries of two prompt versions or two models are how prompt and parts work gets judged. No automated
  scoring in v1.
- **Replay:** every LLM exchange is stored, so a failing job can be re-run against a new prompt
  without re-spending model time (`rerun --from design --reuse-llm`).

---

## 14. Repository layout

```
mayacraft/
  README.md  LICENSE (MIT)  AGENTS.md  CONTRIBUTING.md  Makefile  pyproject.toml
  config.example.toml  uv.lock
  docs/               SPEC.md DEPLOY.md
  mayacraft/
    models.py config.py paths.py errors.py
    palette/          ids.py summary.py data/*.json (8 family files)
    sdk/              canvas.py grid.py shapes.py terrain.py pixels.py animals.py choices.py
                      reference.py runner.py parts/
    render/           preview.py worldmap.py
    world/            basemaps.py placement.py bundle.py exporter.py library.py leveldat.py
                      mcworld.py pad.py site.py
    providers/        base.py codex_cli.py fake.py
    server/           base.py docker.py hotcopy.py animals.py area.py position.py
                      serverprops.py version.py welcome.py
    pipeline/         plan design run check export publish job repair change llm
                      validators script_check context cheats download natural world_preview
    jobs/             queue.py events.py store.py startup.py
    api/              app.py builds.py worlds.py downloads.py server.py health.py llm.py
                      guard.py
    cli/              main.py build.py worlds.py serve.py evals.py
    evals/            run.py budget.py gallery.py
  exporter/           go.mod go.sum main.go level.go bundle.go write.go blockentity.go
                      verify.go heights.go cheats.go rules.go FORMAT.md *_test.go testdata/
  prompts/            plan.md design.md repair.md change.md rules.md brief.schema.json examples/
  web/                index.html admin.html style.css js/ css/
  deploy/             compose.yml mayacraft-serve.service
  evals/              prompts.yaml
  scripts/            check_sizes.py codemap.py
  tests/              mirrors mayacraft/; fixtures/, fakes.py, asgi.py, web/, prompts/
  .github/workflows/  ci.yml
```

Packages are layered (models/config/paths/errors/palette → sdk → render/world/providers/server →
pipeline → jobs → api/cli/evals), enforced by `lint-imports`; `AGENTS.md` has the rules and a
generated one-line map of every Python module.

---

## 15. Later work

`openai_compat` provider and local models; provider and login status in the parent panel; Codex
progress in the job log; gallery polish; live incremental building (Script API behavior pack, so
the kid watches it appear); vision critique pass; Java target; voice input; more parts.

---

## 16. Risks and spikes

| Risk | Impact | Mitigation |
|---|---|---|
| Dragonfly-written worlds do not load cleanly in BDS (chunk version or finalisation flags, biome data, flat-layer mismatch). | Exporter unusable. | Settled in practice: exporter worlds load in the pinned BDS and are played regularly. Fallback inside D3 was: write ground into a margin of chunks around the build. Beyond that, the alternatives recorded in D3 (Script API placement; Paper + Geyser). |
| Dragonfly / BDS version skew. | Worlds fail to load after a BDS update. | Pin both, bump together, round-trip + boot smoke test on every bump. |
| Bedrock block-state mapping errors (stairs, slabs, logs). | Odd orientations. | Mappings are data in `palette/data/*.json`; round-trip test per variant; each property family checked in-game once. |
| A second toolchain (Go) in a Python project. | Contributor friction. | The exporter is one small module with a stable CLI, built with `make exporter`. |
| Codex subscription rate limits or long latencies. | Builds wait. | No latency target; queue + progress UI; fast mode by default; cached LLM replay for debugging. |
| Codex auth token expires. | Builds fail. | Read-write `~/.codex`; **Test LLM** button; login status in `/api/health` and the parent panel not built yet. |
| Symlinked world dir misbehaves in BDS. | World switching fails. | Works (Spike A, daily use); fallback would be `rsync` into a fixed `worlds/active` directory. |
| Generated code hangs or eats memory. | Worker stuck. | Subprocess with wall-clock and `RLIMIT_AS`; kill group on exit or timeout; scripts run as the app user. |
| Placed blocks misbehave on load (falling sand, popped torches, flowing water, dead coral, lava fires). | Builds degrade the moment the kid looks at them. | Behaviour tags in the palette and prompts; checker warnings; `dofiretick` off. |

---

## 17. References

- MC-Bench (LLMs write code to build in Minecraft; human-voted): https://mcbench.ai
- Dragonfly (MIT Bedrock server in Go; `server/world/mcdb`, `server/world/chunk`):
  https://github.com/df-mc/dragonfly
- Dragonfly's LevelDB fork with Mojang's compression: https://github.com/df-mc/goleveldb
- Bedrock `level.dat` fields (`Generator`, `FlatWorldLayers`, spawn) and LevelDB key layout:
  https://minecraft.wiki/w/Bedrock_Edition_level_format
- Bedrock Dedicated Server, including `save hold` / `save query` / `save resume`:
  https://minecraft.wiki/w/Bedrock_Dedicated_Server
- `itzg/minecraft-bedrock-server` (worlds under `/data/worlds/<LEVEL_NAME>`, `send-command`,
  `VERSION` pinning): https://github.com/itzg/docker-minecraft-bedrock-server
- Codex CLI non-interactive mode (`codex exec`, `--output-schema`, `--json`, stdin prompt):
  https://developers.openai.com/codex/noninteractive
- OpenAI structured outputs, strict-mode schema rules:
  https://platform.openai.com/docs/guides/structured-outputs
- llama.cpp server OpenAI-compatible API with `response_format` JSON schema (for §8.3):
  https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md
- Minecraft usage guidelines (naming, the "not an official product" notice): https://www.minecraft.net/en-us/usage-guidelines
- Amulet licence, for the record (why D3 changed): https://www.amuletmc.com/
