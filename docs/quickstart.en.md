# SignalDesk · English Quickstart

An open-source, self-hosted editorial workbench that connects **source collection → topic & interest filtering → evidence-backed research → content plans → slides & narration → optional video composition**.

SignalDesk is built as a modular monolith rather than a free-form node editor like n8n: the core workflow stays predictable while slide renderers, narration plugins, TTS/ASR providers, and collectors can be swapped cleanly.

## Quickstart (Docker Compose)

Requires Git, Python 3, and Docker Engine / Desktop with Compose v2.

```bash
git clone https://github.com/zhouguuyuan/SignalDesk.git
cd SignalDesk
python3 scripts/dev init
docker compose --profile app up --build -d
```

Open **http://localhost:3100** and sign in with username `owner` and the password written to the generated `admin-password` file. Then open **Workflow**, pick a model preset, enter your LLM API key, confirm the daily budget, and save.

## Native Local Setup

Requires Python 3.12, [uv](https://docs.astral.sh/uv/), Node.js 22, and a PostgreSQL instance with `pgvector`. LibreOffice / Poppler are optional for slide previews, and FFmpeg is optional for video composition.

```bash
uv sync --frozen
npm --prefix renderer ci
npm --prefix frontend ci

uv run python scripts/dev init --instance-dir ./instance
# Set SIGNALDESK_DATABASE_URL in ./instance/.env
scripts/dev setup --native --instance-dir ./instance
scripts/dev start --instance-dir ./instance
```

The workbench runs at **http://localhost:3100** (admin password in `instance/admin-password`). To run backend and frontend separately:

```bash
scripts/dev start --instance-dir ./instance --only api,worker --api-port 8288
scripts/dev start --instance-dir ./instance --only frontend --api-port 8288 --port 3200
```

## Key Design Notes

- **Model routing**: Resolves `default → intelligence / production group → task override`, sharing one daily budget cap. API keys are stored server-side with `0600` permissions and never sent to the browser.
- **Custom topics**: Ships with an AI major-events preset, and supports custom keyword topics (`include`, `exclude`, search queries, tags, and scoped sources). Switching topics preserves existing history, claims, and content versions.
- **Optional capabilities**: Embedding, TTS, ASR, SearXNG search, Presenton, and notifications (ntfy / Feishu) are opt-in. Install the bundled `video-compose` plugin from the Plugins page to append FFmpeg slide+audio MP4 export at the end of the pipeline.
- **Offline stage replay**: Test slide layout or script exports without a database or live LLM calls:

```bash
uv run python -m scripts.stage_fixture --out storage/stage-input.json
uv run python -m backend.cli stage run export \
  --input storage/stage-input.json --out storage/stage-scripts \
  --outputs scripts,subtitles
uv run python -m backend.cli stage run ppt \
  --input storage/stage-input.json --out storage/stage-ppt
```

For full documentation (currently primarily in Chinese), see [workflow.md](workflow.md), [plugins.md](plugins.md), [deployment.md](deployment.md), [CONTRIBUTING.md](../CONTRIBUTING.md), and [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).
