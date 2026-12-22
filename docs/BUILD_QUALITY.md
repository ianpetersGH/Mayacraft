# Focused build-quality review

`evals/build-quality.yaml` contains eight small-to-big requests covering ground
placement, entrances, furniture, and water builds. Use it for a bounded local
review before a broader campaign. The existing runner ends at validation and
preview; it does not export, publish, or touch a running Minecraft server.

## Run locally

Start with `uv sync` and `make exporter`. The default is an offline fixture run:

```sh
uv run mayacraft eval run --prompts evals/build-quality.yaml \
  --out /tmp/mayacraft-quality-offline --jobs 1 --max-seconds 120
```

This checks the definitions and runner, not generated build quality. For an
authorized live review, confirm `codex login status`, then use a local config:

```toml
[llm]
provider = "codex_cli"
[limits]
llm_timeout_s = 180
```

```sh
uv run mayacraft --config /tmp/mayacraft-quality.toml eval run --live \
  --prompts evals/build-quality.yaml --out /tmp/mayacraft-quality-live \
  --jobs 1 --max-seconds 1500
uv run mayacraft eval gallery /tmp/mayacraft-quality-live/<run>
```

The batch budget stops new prompts; an in-flight prompt may finish its bounded
LLM calls and repairs. Record the model and effort actually used. After a fix,
rerun only relevant IDs with `--subset walk-in-barn cozy-cottage pink-house`.

## What to inspect

A passing `report.json` is not a playability verdict. Read the brief, build script
and canvas as well as the preview. In particular:

- Ground is already below local y=0. On water, untouched y=0..5 is water,
  even though untouched voxels are absent from the preview.
- Follow a two-block-high route from spawn through the entrance. Inspect the
  threshold, the opening behind the real door, and any raised floor or steps.
- Check both bed halves and the lower door half have solid support. Check each
  ladder rung's backing block, the floor opening, and headroom at its landing.
- Look inside hulls and domes: explicit air removes water; untouched cells do not.
  Check the walls and floor enclose the carved space.
- Inspect the silhouette and requested details separately from correctness.
  A decorative door is not a defect unless usable access was requested.

Record plan, design and repair seconds from `llm/*.json`, attempts and wall time
from `result.json`, plus clipping and findings from `report.json`. Keep generated
artifacts outside git. Offline geometry review does not establish behavior after
Bedrock fluid updates or player interaction; record that limit explicitly.
