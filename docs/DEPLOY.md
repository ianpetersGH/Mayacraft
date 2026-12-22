# Deployment

Mayacraft runs on one x86-64 Linux home server: the app natively under a user systemd unit, and
the Bedrock Dedicated Server (BDS) in a Docker container that the app stops, starts and sends
console commands to. The repository's Compose file runs BDS only; the app runs from its checkout.
The examples use a dedicated host account called `mayacraft`; any account in the `docker` group
works.

**Keep it on your home network.** The app has no login and runs code written by an LLM without a
sandbox (see "Safety" in `README.md`). Never forward TCP 8787 from the internet.

## What runs where

| Piece | Setup |
|---|---|
| Host account | `mayacraft`, in the `docker` group, linger enabled; no sudo needed |
| Code | clone at `~/mayacraft`; untracked `config.toml` in the clone |
| App | user unit `mayacraft-serve` (`deploy/mayacraft-serve.service`): `uv run mayacraft serve`, TCP 8787 on all interfaces |
| BDS | container `mayacraft-dev-bedrock`, image `itzg/minecraft-bedrock-server`, BDS 1.26.60.6, TCP + UDP 19133 |
| Data | one directory, the app's `[app] data_dir` and the container's `/data` |
| Codex | Codex CLI logged in as the app user (credentials in `~/.codex`) |
| Tools | `uv`, `go`, `codex` and `docker` on the app user's `PATH` |

The data directory holds `mayacraft.db`, `jobs/<job-id>/`, `worlds/library/<world-id>/` and
`worlds/active -> library/<world-id>`, next to BDS's own files (`bedrock_server-*`,
`server.properties`, `allowlist.json`, `permissions.json`). BDS loads `worlds/active`
(`LEVEL_NAME=active`); publishing a build repoints the link and restarts the container.

## Install (once)

As the app user, with Docker, Go (>= the `go` line in `exporter/go.mod`), uv and the Codex CLI
on `PATH`:

```sh
git clone https://github.com/ianpetersGH/Mayacraft.git ~/mayacraft
cd ~/mayacraft
uv sync
make exporter
codex login --device-auth
codex login status
```

The exporter goes into `.venv/bin`, which `uv run` puts on `PATH`; `[world] exporter` names it.

## Configure

`mayacraft` reads `./config.toml` (or `--config PATH`); every key is optional and
`config.example.toml` lists them all with their defaults. Any key can also be set from the
environment as `MAYACRAFT_<SECTION>__<KEY>` (e.g. `MAYACRAFT_APP__PORT=8788`). Unknown keys are
an error. To match the defaults in `deploy/compose.yml`:

```toml
[app]
data_dir = "./data/dev"                    # the BDS container binds it at /data

[llm]
provider = "codex_cli"

[server]
container = "mayacraft-dev-bedrock"        # the BDS container
port = 19133                               # BDS's join port, for the Play link
```

`[server] port` (default 19132) is where the kid page's **Play in Minecraft** link sends the
iPad (`GET /api/server/join`); it must be the port players join on.

Codex options live in `[llm.codex_cli]`: `model` and the efforts default to Codex's own;
`service_tier = "fast"` (the default) asks for Codex fast mode, which is quicker and spends more
of the subscription. Set `service_tier = ""` to use the Codex default tier.

Generated `build.py` runs as the app user, after static checks, in a subprocess with
`script_timeout_s`, an `RLIMIT_AS` of `[limits] script_memory_bytes` and a process-group kill.
There is no UID isolation.

## BDS container

Read and accept the [Minecraft EULA](https://www.minecraft.net/en-us/eula) first;
`deploy/compose.yml` defaults `EULA` to `FALSE`. The bind source must exist and BDS needs
`worlds/active`, so create the starter world before the first start:

```sh
cd ~/mayacraft
uv run mayacraft init                     # prints "starter"; creates jobs/ and worlds/
MAYACRAFT_BDS_EULA=TRUE docker compose -f deploy/compose.yml up -d
docker logs --tail 50 mayacraft-dev-bedrock   # wait for "Server started."
```

`MAYACRAFT_DEV_DATA_DIR` must equal `[app] data_dir` and `MAYACRAFT_DEV_CONTAINER` must equal
`[server] container` (defaults: `../data/dev` relative to `deploy/`, and
`mayacraft-dev-bedrock`). The file sets creative, peaceful, member permission, online mode,
server name `Home`, BDS port 19133 (published TCP and UDP) and `restart: unless-stopped`. It sets
no `ALLOW_CHEATS`: on managed start/restart the app confirms `changesetting allow-cheats`
and updates **`/data/server.properties` inside BDS**, not a file in the world directory
(SPEC §9.7). This also works with older containers whose `ALLOW_CHEATS` environment is
still set; the runtime setting is applied after the entrypoint. Use Mayacraft's restart button,
not a direct Docker restart, when that legacy environment conflicts with the selected world.

For NetherNet behind Docker, set `server-udp-ports` in `/data/server.properties` to
`<reachable-host-IP>:19133:19133` (public IP/port and container port), matching the published
UDP port. An empty value uses ephemeral UDP ports that this Compose file does not publish.
The official archive’s `bedrock_server_how_to.html` documents this mapping syntax.

Every gallery card has **Allow cheats: On/Off**, including the starter and older build
worlds. CLI: `mayacraft worlds cheats WORLD_ID on` (or `off`). The playing server restarts
under the lifecycle lock; an inactive world's update needs no Docker access, and a stopped
server stays stopped. Rebuild the exporter along with this app update (`set-cheats` is a
new offline subcommand). After upgrading, restart BDS through Mayacraft once to synchronize
an already-running world; restarting only the app does not restart BDS. Turning cheats off
does **not** promise to restore achievements.

To limit who can join, set `allow-list=true` in `server.properties` in the data dir and add each
player with the console command `allowlist add <gamertag>`.

BDS version bumps follow AGENTS.md "Version pins" (`VERSION` in `deploy/compose.yml` together
with Dragonfly), then recreate the container.

## Run the app as a user service

```sh
sudo loginctl enable-linger mayacraft     # once, by an admin, so the unit runs without a login
mkdir -p ~/.config/systemd/user
cp ~/mayacraft/deploy/mayacraft-serve.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now mayacraft-serve
```

The unit runs `/usr/local/bin/uv run mayacraft serve` in `%h/mayacraft` with
`PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin`, so `uv`, `codex` and `docker` must be in
those directories. `Restart=on-failure`; exit status 143 (SIGTERM) counts as a clean stop.

On start, `serve` repairs a missing or broken `active` link, marks jobs left `running` as failed
("interrupted: the app restarted"), keeps `queued` jobs for the queue, ensures the starter world,
and starts the BDS container if it is stopped. It then serves the kid page at `/`, the parent
panel at `/admin.html` and the API under `/api` on
`[app] port` (8787). World listings read each directory's `mayacraft.json`; SQLite stores jobs.

The app has no authentication: the LAN is the boundary. It refuses requests that come from other
websites. If you open it by a public-style name such as `craft.example.com` instead of an IP
address, set `[app] allowed_hosts = "craft.example.com"`, or every page answers 403.

Open TCP 8787 to the LAN only, e.g.
`sudo ufw allow from <lan-cidr> to any port 8787 proto tcp`. Players join the host on port
19133. This firewall step needs a host administrator; the app account has no sudo.
Use the actual home LAN CIDR (check `ip -brief addr`), not an assumed `/24`.

### Check the iPad path

On the iPad's home Wi-Fi, open `http://<server-lan-ip>:8787/` directly in Safari and
bookmark it. A successful page through an SSH tunnel does not verify this path: the Play
link uses the page's hostname, so a `localhost` tunnel link points Minecraft at the iPad itself.

If the page times out, check `ss -ltn 'sport = :8787'` and
`curl -I http://<server-lan-ip>:8787/` on the host, then try the same URL from another LAN
device. A listening app that responds locally but times out remotely may be blocked by the
host firewall; an administrator can check UFW and allow TCP 8787 from the home LAN only.

Tap **Play in Minecraft** on the home page, completion screen or playing world's gallery
card. The browser may ask to open Minecraft. If the link does not join, use the saved
**Home** server in Minecraft → Play → Servers (save the host's LAN IP and `[server] port`
once). If Minecraft reports Terracotta / InitialConnection-149, check iPad **Settings →
Privacy & Security → Local Network → Minecraft** and enable local network access, then retry.
Check both direct page access and the Play link on the physical iPad.

## Deploy an update

```sh
cd ~/mayacraft
git pull --ff-only
uv sync
(cd exporter && go build -o ../.venv/bin/mayacraft-export .)   # only when exporter/ changed
systemctl --user restart mayacraft-serve
```

A restart fails any build that is running; check the parent panel or `GET /api/builds` first.
BDS keeps running across an app restart. If `deploy/mayacraft-serve.service` changed, copy it
again and reload before restarting:

```sh
cp ~/mayacraft/deploy/mayacraft-serve.service ~/.config/systemd/user/
systemctl --user daemon-reload
```

## Status, logs and restarts

```sh
systemctl --user status mayacraft-serve
journalctl --user -u mayacraft-serve -f                # app log
curl -fsS http://127.0.0.1:8787/api/health            # status, active_world, server, disk_free_bytes
curl -fsS http://127.0.0.1:8787/api/server            # BDS status, active world, recent log lines
curl -fsS -X POST http://127.0.0.1:8787/api/llm/test  # one tiny Codex completion
docker logs --tail 100 -f mayacraft-dev-bedrock     # BDS log
```

Each build's files are in `<data_dir>/jobs/<job-id>/`: `log.jsonl` (events), `brief.json`,
`build.py`, `run.log`, `report.json`, `preview.png`, `llm/` (prompts and responses). Names are
in `mayacraft/paths.py`.

Restart BDS on the same world from the parent panel or with
`curl -X POST http://127.0.0.1:8787/api/server/restart`; it takes the app's server lock, so it
cannot collide with a publish. Restart the app with `systemctl --user restart mayacraft-serve`.

## Backups

The repo sets up none. The state to keep is the data dir, `config.toml` and `~/.codex`
(credentials: keep private). For a consistent copy, wait until no build is running, stop the app
(`systemctl --user stop mayacraft-serve`), then BDS (`docker stop -t 75 <container>`), copy,
and start the app again; it starts the stopped container itself.
