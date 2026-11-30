# SignalDesk · English quickstart

An open-source, self-hosted workspace for **public information → topic/interest filtering → evidence-backed research → content plans → slides and narration → optional video**.

SignalDesk is a modular monolith, not a general-purpose n8n replacement. The workflow is fixed and visible; its presentation, narration and audio implementations can be replaced. A deployment serves one team, with no three-person limit. AI is the default topic, not the only supported topic.

## Docker Compose

Prerequisites: Git, Python 3, Docker Engine/Desktop and Compose v2.24+.

```bash
git clone https://github.com/zhouguuyuan/SignalDesk.git
cd SignalDesk
python3 scripts/dev init
docker compose --profile app up --build -d
```

Open **http://localhost:3100**. Sign in as `owner` using the generated local `admin-password` file. Do not commit or share that file or `.env`.

In **Workflow**, select a model preset, enter your LLM API key, explicitly confirm the daily budget and save. The default provider preset supplies endpoint, model and pricing; a single LLM key is the only required external secret on this route. Database credentials and the initial administrator password are generated internally. Custom providers and optional services require their own configuration.

**Verification boundary:** this iteration exercised native localhost, not container startup. Compose templates/configuration are statically checked; a Docker socket permission denial was not bypassed.

## Native development

Requires Python 3.12, uv, Node.js 22/npm and an existing PostgreSQL database with pgvector. LibreOffice/Poppler are optional for real slide previews; FFmpeg/ffprobe are optional for video/media.

```bash
uv sync --frozen
npm --prefix renderer ci
npm --prefix frontend ci
uv run python scripts/dev init --instance-dir ./instance
# Set SIGNALDESK_DATABASE_URL in the generated instance/.env.
scripts/dev setup --native --instance-dir ./instance
scripts/dev start --instance-dir ./instance
```

Open localhost:3100. The password is in `instance/admin-password`. `--native` skips Docker and dependency installation. To work independently:

```bash
scripts/dev start --instance-dir ./instance --only api,worker --api-port 8288
scripts/dev start --instance-dir ./instance --only frontend --api-port 8288 --port 3200
```

Native Windows/macOS were not tested in this iteration. Windows users should prefer Docker Desktop or WSL.

## Configure your workflow

- Choose sources, topic ID/name, include/exclude terms, tags and outputs. Non-AI topics use explicit text matching rather than AI-only rules; a match does not fabricate importance, popularity or notification eligibility.
- Model routing is **default → intelligence/production group → task override**. Groups may use different endpoints, models and keys; all share the daily budget. Unknown prices block the relevant inference instead of being recorded as zero.
- Narration text is not speech. Draft subtitles are estimated timings, not ASR alignment. Embedding, TTS, ASR, search, Presenton and notifications are optional, separately configured capabilities.
- Install the bundled `video-compose` plugin to append a video node. It uses actual slide pages and actual uploaded/generated audio with FFmpeg. Missing inputs remain blocked. Uninstalling preserves historical artifacts.
- The plugin page enables trusted bundled code; it does not download and execute arbitrary third-party packages. Command plugins are trusted deployment code, **not a security sandbox**.

## Replay a single stage offline

```bash
uv run python -m scripts.stage_fixture --out storage/stage-input.json
uv run python -m backend.cli stage run export \
  --input storage/stage-input.json --out storage/stage-scripts \
  --outputs scripts,subtitles
uv run python -m backend.cli stage run ppt \
  --input storage/stage-input.json --out storage/stage-ppt
```

These are clearly labelled fixtures: no network, model inference or database writes. They do not demonstrate real research quality. Existing inputs/output directories are not overwritten.

See [plugin contracts](plugins.md), [deployment and HTTPS](deployment.md), [contributing](../CONTRIBUTING.md) and [third-party notices](../THIRD_PARTY_NOTICES.md). The main UI/docs are currently Chinese. MIT covers this project's own code, not third-party news, images, voices, models or services.
