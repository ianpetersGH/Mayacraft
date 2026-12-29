# Examples

Recorded builds for the offline demo (`make demo`, see the [README](../README.md#try-it-in-two-minutes)).

Each folder holds the two things the LLM writes for a build:

- `brief.json`: the plan (title, size, materials, where the player spawns).
- `build.py`: the build script, written against the [`mayacraft.sdk`](../mayacraft/sdk) Canvas.

The demo replays `pink-castle` for every build, so no LLM is called. The script reads its sizes
from the canvas, so it still fits when you pick Small.

More worked examples, the ones the LLM itself is shown, are in
[`prompts/examples`](../prompts/examples). The demo adds them to **My worlds**.
