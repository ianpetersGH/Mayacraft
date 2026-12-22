# Mayacraft

A self-hosted app that turns a child's sentence ("a pink castle on a hill") into a Minecraft
Bedrock world on a home server. An LLM plans the build and writes a Python script against the
Mayacraft SDK; the app runs and checks it, writes the result into a world and switches the
Bedrock Dedicated Server to it.

## Status

A working personal project, used on one home server. A kid types on a tablet and walks into the
build a minute or two later. It can make a new world, add to an existing one, or change an
earlier build. Builds can have furniture, light and real animals; one tap opens Minecraft on
the server, and the sky buttons switch the world between day and night. Expect to do some setup
yourself: there is no installer.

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

## What you need

- [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 or newer) and Go (version in
  [`exporter/go.mod`](exporter/go.mod)).
- To play: an x86-64 Linux machine with Docker and Docker Compose, and Minecraft Bedrock on a
  device on the same network.
- To make new builds: the [Codex CLI](https://developers.openai.com/codex/cli), logged in. It is
  the only LLM provider today, and it uses your ChatGPT plan or OpenAI API credit. Adding another
  provider is a small job; see the recipe in [`AGENTS.md`](AGENTS.md).

## Try it without an LLM or a server

This replays a recorded build on Linux or macOS and makes a world file, with no account needed:

```sh
git clone https://github.com/ianpetersGH/Mayacraft.git mayacraft
cd mayacraft
uv sync
make exporter
MAYACRAFT_LLM__PROVIDER=fake MAYACRAFT_LLM__FAKE__RESPONSES_DIR=tests/fixtures/llm/generic \
  uv run mayacraft build "a demo" --size small --no-publish
```

The picture is `data/jobs/<job-id>/preview.png` and the world is in `data/worlds/library/`.

## Run it for real

On the Linux machine, after the clone, `uv sync` and `make exporter` above:

1. Log in to the LLM: `codex login` (add `--device-auth` on a machine with no browser).
2. Create `config.toml`, matching the defaults in `deploy/compose.yml`:

   ```toml
   [app]
   data_dir = "./data/dev"

   [server]
   container = "mayacraft-dev-bedrock"
   port = 19133
   ```

3. Read the [Minecraft EULA](https://www.minecraft.net/en-us/eula). If you accept it, create the
   starter world and start the Minecraft server:

   ```sh
   uv run mayacraft init
   MAYACRAFT_BDS_EULA=TRUE docker compose -f deploy/compose.yml up -d
   ```

4. Tell the Minecraft server its address on your network (`server-udp-ports`; see
   [BDS container](docs/DEPLOY.md#bds-container)).
5. Start the app with `uv run mayacraft serve`, then open `http://<server-ip>:8787` on the tablet.

[`docs/DEPLOY.md`](docs/DEPLOY.md) covers running it as a service, the firewall, updates and
backups.

## Where to start in the code

- [`AGENTS.md`](AGENTS.md): the map of the code, layer rules, commands and recipes.
- [`docs/SPEC.md`](docs/SPEC.md): what Mayacraft is and does.
- [`docs/BUILD_QUALITY.md`](docs/BUILD_QUALITY.md): how to review what the LLM builds.
- [`CONTRIBUTING.md`](CONTRIBUTING.md): how to contribute.

## Notice

NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.

The Minecraft server is not part of this repository; the container image downloads it from
Microsoft under the Minecraft EULA.

## License

[MIT](LICENSE)
