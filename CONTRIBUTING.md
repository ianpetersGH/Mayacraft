# Contributing

Mayacraft is built mostly by AI agents; people and their agents follow the same rules.

1. Read [`AGENTS.md`](AGENTS.md): layer rules, commands and the recipes (add a part, a
   validator, a provider, ...). [`README.md`](README.md#what-it-can-do) summarizes what it does
   today, and `make demo` shows the app with no setup.
2. Run `uv sync`, make your change with tests on a branch, and run `make check`. It must pass
   before you open a pull request; CI runs the same `make check` on GitHub-hosted Ubuntu
   runners. Live tests (`make live`) need a Linux host with
   Docker, so they are not part of CI.
3. One change per pull request. It merges when CI is green.

By contributing you agree that your work is released under the [MIT License](LICENSE).
