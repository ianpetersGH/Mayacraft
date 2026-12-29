# Gates and test entry points. See AGENTS.md for when to run which.
UV ?= uv
FAST = not codex and not bds and not ui
LIVE = codex or bds or ui

.PHONY: check test live codemap exporter demo

## check: every gate CI runs (the required `check` job)
check:
	$(UV) run ruff check .
	$(UV) run ruff format --check .
	$(UV) run lint-imports
	$(UV) run python scripts/check_sizes.py
	$(UV) run python scripts/codemap.py --check
	@$(MAKE) --no-print-directory test
	@if [ -f exporter/go.mod ]; then cd exporter && go test ./...; else echo "exporter/go.mod absent: skipping go test"; fi

## test: the fast offline suite; "no tests collected" (exit 5) counts as success
test:
	$(UV) run pytest -q -m "$(FAST)"; rc=$$?; [ $$rc -eq 0 ] || [ $$rc -eq 5 ]

## live: tests that need live Codex, BDS or a browser (on the home server, one run at a time)
live:
	$(UV) run pytest -q -m "$(LIVE)"; rc=$$?; [ $$rc -eq 0 ] || [ $$rc -eq 5 ]

## codemap: regenerate the code map in AGENTS.md from module docstrings
codemap:
	$(UV) run python scripts/codemap.py

## exporter: build the Go binary used by the app and offline exporter tests
exporter:
	cd exporter && go build -o ../.venv/bin/mayacraft-export .

## demo: the web app on this computer with recorded builds; no LLM, Docker or Minecraft needed
demo:
	$(UV) sync
	@$(MAKE) --no-print-directory exporter
	$(UV) run mayacraft demo
