# Plugin Development and Offline Debugging

SignalDesk can replay the **script export, slide rendering, narration rewriting, TTS, and video composition** stages on their own, without the database, collectors, or frontend, so you can iterate on layouts or connect custom plugins quickly.

## Replay a single stage offline

After installing the Python dependencies (`uv sync --frozen`) and the renderer dependencies (`npm --prefix renderer ci`), generate an offline fixture and replay any stage:

```bash
# 1. Generate offline test input (no network or database access)
uv run python -m scripts.stage_fixture --out storage/stage-input.json

# 2. Export only scripts and subtitle drafts (no Node / LibreOffice needed)
uv run python -m backend.cli stage run export \
  --input storage/stage-input.json --out storage/stage-scripts \
  --outputs scripts,subtitles

# 3. Replay only the built-in landscape/portrait slide rendering
uv run python -m backend.cli stage run ppt \
  --input storage/stage-input.json --out storage/stage-ppt --variant 90s
```

To avoid overwriting existing output, replay commands require `--out` to point to a directory that does not exist yet or is empty. The input `ContentPlan` must contain all three variants: `60s`, `90s`, and `5min`.

- **Slide debugging**: the built-in layouts live in `renderer/render.mjs` (PptxGenJS + ECharts + Sharp).
- **Narration rewrite debugging**: pass additional instructions with `--prompt-file` (up to 8000 characters); add `--live` to call the rewrite online with the instance's configured model and budget.

## Write a command-line plugin

The repository includes a minimal narration plugin example, [`plugins/examples/narration_style.py`](../plugins/examples/narration_style.py). Create `plugins.local.json` locally (replace the command path with an absolute path on your machine):

```json
{
  "plugins": [
    {
      "id": "local-narration",
      "name": "Local narration wording experiment",
      "version": "1.0.0",
      "license": "MIT",
      "capabilities": ["narration"],
      "command": ["python3", "/absolute/path/to/SignalDesk/plugins/examples/narration_style.py"]
    }
  ]
}
```

Load the configuration through an environment variable and test it on its own:

```bash
export SIGNALDESK_PLUGIN_CONFIG_FILE="$PWD/plugins.local.json"
uv run python -m backend.cli stage run narration \
  --input storage/stage-input.json --out storage/stage-narration \
  --plugin local-narration
```

Once you are happy with the result, set `plugins.narration` to `local-narration` in the **Workflow** configuration and enable "Extra narration rewrite" to connect it to the main pipeline.

### Subprocess JSON protocol

A command-line plugin receives a single JSON request on `stdin` and writes a single JSON response to `stdout` (write diagnostic logs to `stderr`). The command is executed directly as an argument array and is never parsed by a shell.

| Capability | Key request fields | Response format |
| --- | --- | --- |
| `ppt` | `operation="render_presentation"`, `plan`, `report`, `variant`, `out`, `options` | `{"files": [{"kind": "presentation", "path": "…pptx", "media_type": "application/vnd.openxmlformats-officedocument.presentationml.presentation"}]}` |
| `narration` | `operation="rewrite_narration"`, `plan`, `report`, `instruction` | `{"plan": <complete ContentPlan>}` (must not alter `scene.id`, durations, or fact references) |
| `tts` | `operation="synthesize_audio"`, `plan`, `report`, `variant`, `out` | `{"files": [{"kind": "audio", "path": "…wav", "media_type": "audio/wav"}]}` |

Security and validation rules:
- Every file path returned by a plugin must be inside the `out` directory passed by the host (no symlinks or out-of-bounds paths), and plugins cannot bypass the host's validation of `fact_ids`, numbers, and content versions.
- The plugin configuration file is specified on the server by the deployer through `SIGNALDESK_PLUGIN_CONFIG_FILE`; the web UI cannot upload or execute arbitrary executables. Command plugins are trusted local code; review third-party plugins before connecting them.

## Connect Presenton (optional slide service)

To use [Presenton](https://github.com/presenton/presenton) (Apache-2.0) instead of the built-in renderer, deploy it as a separate service and register an HTTP plugin of type `ppt` in the plugin configuration with its `url` and `token_ref`, the name of the environment variable that holds the access token. The host submits per-slide Markdown and instructions and validates the returned files when writing them to disk. Failures are reported directly; there is no silent fallback to the built-in renderer.

## Video composition debugging

When the built-in `video-compose` plugin is enabled, the system combines the actually rendered slide pages with the linked audio (uploaded audio or TTS plugin output) into an MP4 through FFmpeg.

You can also build a JSON file containing page and audio paths (`{"frames": ["/path/page.png"], "durations": [2.0], "audio": "/path/voice.wav"}`) to debug a single step:

```bash
uv run python -m backend.cli stage run video \
  --input storage/video-input.json --out storage/video-output.mp4
```

## Module responsibilities

- **Collection**: `backend/collectors/` (outputs `ArticleInput` / `CollectionResult`)
- **Topics and scoring**: `backend/pipeline/topics.py`, `backend/scoring/`, `backend/preferences/`
- **Research and planning**: `backend/research/`, `backend/content/planner.py`
- **Narration and media**: `backend/pipeline/narration.py`, `backend/content/audio.py`, `backend/content/video.py`
- **Slide rendering and plugins**: `renderer/`, `backend/plugins/`
