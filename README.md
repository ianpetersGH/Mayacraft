<p align="center">
  <img src="docs/images/hero.png" alt="Mayacraft: a kid types 'a pink castle on a hill' and gets a pink castle with purple towers on a green hill" width="900">
</p>

<p align="center">
  <b>Turn a child's sentence into a Minecraft Bedrock world on your home server.</b>
</p>

<p align="center">
  <a href="https://github.com/ianpetersGH/Mayacraft/actions/workflows/ci.yml"><img src="https://github.com/ianpetersGH/Mayacraft/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.12%2B-3776ab" alt="Python 3.12 or newer">
  <img src="https://img.shields.io/badge/Minecraft-Bedrock-5b8731" alt="Minecraft Bedrock">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2f7d32" alt="MIT license"></a>
</p>

<p align="center">
  <a href="#try-it-in-two-minutes">Try the demo</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#run-it-for-real">Run it for real</a> ·
  <a href="#safety-read-this-first">Safety</a>
</p>

---

Mayacraft is a small self-hosted app for families. A kid types what they want ("a pink castle
on a hill") on a tablet, an AI plans it and writes a build script, and a minute or two later the
kid walks into it in Minecraft on the family's own server.

It is a working personal project, used on one home server. It is not a product: expect to do
some setup yourself.

## See it

<p align="center">
  <img src="docs/images/how-it-works.png" alt="Three tablet screens: the form with 'a pink castle on a hill' typed in, the progress list, and 'Pink Castle is ready!' with a Play in Minecraft button" width="900">
</p>

A sentence in, a world out. These are real outputs of the build pipeline:

<p align="center">
  <img src="docs/images/builds.png" alt="Four builds with the sentence that made each: a pink castle, a village with six cottages, a garden with a blue clubhouse, and a turtle with a pink flower" width="900">
</p>

## Try it in two minutes

No AI account, no Docker and no Minecraft server needed. You need
[uv](https://docs.astral.sh/uv/) and [Go](https://go.dev/dl/) on macOS or Linux (on Windows, use
WSL).

```sh
git clone https://github.com/ianpetersGH/Mayacraft.git mayacraft
cd mayacraft
make demo
```

Then open <http://127.0.0.1:8787> and tap **Build it!**

What the demo does:

- It runs the real web app and the real build pipeline on your computer only.
- Whatever you type, it replays one recorded build, the pink castle in
  [`examples/pink-castle`](examples/pink-castle). Nothing is sent to an AI.
- **My worlds** starts with three more example worlds to look at.
- There is no Minecraft server behind it, so **Play in Minecraft** has nothing to join. Every
  world is still a real Bedrock world: **Download for Realms** gives you a `.mcworld` file.
- Its data lives in `data/demo`. Delete that folder to start over.

## What it can do

<table>
<tr>
<td width="62%" valign="top">

- **New world.** A fresh world with the build in front of you when you join.
- **Add to my world.** Put a new build next to the ones already there.
- **Change a build.** "Make the towers rainbow" reworks an earlier build.
- **Furniture, light and animals.** Beds and doors that work, lamps, and real cats, horses and
  other friendly animals.
- **My worlds.** Every build is kept. Load an old world again with one tap.
- **Play in Minecraft.** One button opens Minecraft and joins the home server.
- **Day and Night.** Sky buttons switch the world you are playing.
- **Download for Realms.** Save any world as a `.mcworld` file.
- **Built for kids.** Big buttons, six friendly progress steps, and never an error dump on
  screen.

</td>
<td width="38%" valign="top">
  <img src="docs/images/my-worlds.png" alt="The My worlds page with a card for each world: Pink Castle (playing now), Village Lantern Green, Tiny Flower Turtle and Garden Blue Clubhouse" width="320">
</td>
</tr>
</table>

## How it works

```mermaid
flowchart LR
    A["A sentence<br>from a kid"] --> B["Plan<br><i>AI writes a brief</i>"]
    B --> C["Design<br><i>AI writes a build script</i>"]
    C --> D["Run and check<br><i>the app runs it</i>"]
    D -- "something is off" --> R["Repair<br><i>AI fixes the script</i>"]
    R --> D
    D --> E["Export<br><i>a real Bedrock world</i>"]
    E --> F["Publish<br><i>server switches to it</i>"]
```

- The AI never places blocks itself. It writes a short Python script against a small building
  kit (boxes, domes, towers, houses, trees and more), and the app runs that script.
- The app checks the result, draws a preview picture and asks the AI to fix the script if
  something is off, up to three times.
- A small Go program writes the blocks into a real world file, and the app switches the
  Bedrock Dedicated Server to it.
- One Python app plus one small Go binary. No accounts, no cloud service of its own.

[`docs/SPEC.md`](docs/SPEC.md) has the full design and the reasons behind it.

## Safety: read this first

- **Keep it on your home network.** There is no login. Anyone who can open the web page can
  start builds, switch worlds and restart the Minecraft server. Never forward port 8787 from
  the internet or put the app on a public host.
- **It runs code written by an AI, and that code is not sandboxed.** Each build script runs as
  the user that runs Mayacraft, with a time limit and (on Linux) a memory limit. The checks before
  it catch mistakes, not malicious code: a script could read that user's files, including the
  Codex login, or use Docker, which amounts to full control of the machine. Use a dedicated
  account on a machine you can afford to rebuild.
- What a child types is sent to the LLM provider you configure.

The demo is different: it listens on your own computer only and replays a script that is in
this repository.

## Run it for real

### What you need

- [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 or newer) and Go (version in
  [`exporter/go.mod`](exporter/go.mod)).
- An x86-64 Linux machine with Docker and Docker Compose, and Minecraft Bedrock on a device on
  the same network.
- The [Codex CLI](https://developers.openai.com/codex/cli), logged in. It is the only LLM
  provider today, and it uses your ChatGPT plan or OpenAI API credit. Adding another provider is
  a small job; see the recipe in [`AGENTS.md`](AGENTS.md).

### Steps

On the Linux machine:

1. Get the code and build it:

   ```sh
   git clone https://github.com/ianpetersGH/Mayacraft.git mayacraft
   cd mayacraft
   uv sync
   make exporter
   ```

2. Log in to the LLM: `codex login` (add `--device-auth` on a machine with no browser).
3. Create `config.toml`, matching the defaults in `deploy/compose.yml`:

   ```toml
   [app]
   data_dir = "./data/dev"

   [server]
   container = "mayacraft-dev-bedrock"
   port = 19133
   ```

4. Read the [Minecraft EULA](https://www.minecraft.net/en-us/eula). If you accept it, create the
   starter world and start the Minecraft server:

   ```sh
   uv run mayacraft init
   MAYACRAFT_BDS_EULA=TRUE docker compose -f deploy/compose.yml up -d
   ```

5. Tell the Minecraft server its address on your network (`server-udp-ports`; see
   [BDS container](docs/DEPLOY.md#bds-container)).
6. Start the app with `uv run mayacraft serve`, then open `http://<server-ip>:8787` on the tablet.

[`docs/DEPLOY.md`](docs/DEPLOY.md) covers running it as a service, the firewall, updates and
backups.

## Where to start in the code

- [`AGENTS.md`](AGENTS.md): the map of the code, layer rules, commands and recipes.
- [`docs/SPEC.md`](docs/SPEC.md): what Mayacraft is and does.
- [`docs/BUILD_QUALITY.md`](docs/BUILD_QUALITY.md): how to review what the LLM builds.
- [`examples`](examples) and [`prompts/examples`](prompts/examples): build scripts to read.
- [`CONTRIBUTING.md`](CONTRIBUTING.md): how to contribute.

## Notice

NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.

The Minecraft server is not part of this repository; the container image downloads it from
Microsoft under the Minecraft EULA.

## License

[MIT](LICENSE)
