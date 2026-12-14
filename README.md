<div align="center">

<img src="docs/assets/signaldesk-cover.svg" alt="SignalDesk" width="100%" />

# SignalDesk

**Turn a stream of sources into stories your team can build on.**

A self-hosted workspace for source discovery, evidence-backed research, and presentation-ready content.

[![CI](https://github.com/zhouguuyuan/SignalDesk/actions/workflows/ci.yml/badge.svg)](https://github.com/zhouguuyuan/SignalDesk/actions/workflows/ci.yml)
[![MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[Quick start](#quick-start) · [How it works](#how-it-works) · [Deployment](docs/deployment.md) · [Contributing](CONTRIBUTING.md)

</div>

SignalDesk brings the early stages of editorial work into one place: collect public sources, find relevant developments, investigate the evidence, and shape a story into editable slides and narration. It is built for small content teams, researchers, and independent publishers who want to keep their sources, decisions, and output together.

## Why SignalDesk?

- **From a source to a story.** RSS, Atom, sitemaps, web pages, and adapter-based sources feed the same research and production workflow.
- **Evidence stays close to the draft.** Research reports retain source references; content plans support 60-second, 90-second, and five-minute formats.
- **A shared editorial desk.** Feedback helps rank topics; claims and version locks coordinate work across a team.
- **Editable deliverables.** Export landscape or portrait PPTX files, narration scripts, and subtitle drafts. Video, speech, search, and notifications are optional integrations.
- **A focused workflow you can extend.** Replace a collector, renderer, or narration module while keeping the main production pipeline intact. See the [customization guide](docs/customization.md).

## See the workspace

![SignalDesk workflow configuration and production stages](docs/assets/workflow-localhost.png)

The workflow view brings model settings, budgets, topics, and output options together. The radar and production board handle discovery, topic ownership, and queued work.

| Area | What you can do |
| --- | --- |
| Trend radar | Browse and search events, give interest feedback, open the original source, claim a topic, and start research |
| Production board | Track production progress and inspect queued and failed background jobs |
| Workflow | Configure models, budgets, the active topic, and output options; review the status of the whole pipeline |
| Settings and extensions | Maintain sources and tags, and enable content output capabilities as needed |

## Quick start

### Run with Docker Compose

Requires Git, Python 3, and Docker Compose v2. The stack includes PostgreSQL with pgvector.

```bash
git clone https://github.com/zhouguuyuan/SignalDesk.git
cd SignalDesk
python3 scripts/dev init
docker compose --profile app up --build -d
```

Open **http://localhost:3100**.

1. Sign in as `owner` with the generated password in `admin-password`.
2. In **Workflow**, select a model preset, configure your LLM API key, and review the daily budget.
3. Choose a topic and sources. After collection, open an event in the radar, claim it, and start research and content production.

Model-backed research and writing require a configured provider and may incur charges. Optional media outputs have additional dependencies. Keys stay server-side; keep generated instance files out of Git. Read the [deployment guide](docs/deployment.md) before exposing an instance beyond your machine.

### Try a production stage offline

For local development, use Python 3.12, [uv](https://docs.astral.sh/uv/), and the [native setup guide](docs/quickstart.en.md). You can also inspect script and subtitle export without a database or model call:

```bash
uv sync --frozen
uv run python -m scripts.stage_fixture --out storage/stage-input.json
uv run python -m backend.cli stage run export \
  --input storage/stage-input.json --out storage/stage-scripts \
  --outputs scripts,subtitles
```

Inspect the generated files in `storage/stage-scripts`. PPT rendering and optional video replay are covered in the [stage and plugin guide](docs/plugins.md).

## How it works

```text
Public sources → Topic filtering → Evidence research → Content plan
                                                      ↓
                                    Editable slides + Narration
                                                      ↓
                                           Optional media output
```

The application is a modular monolith: FastAPI, PostgreSQL/pgvector, Next.js, and PptxGenJS. The main application owns citations, budgets, topic claims, and content versions; replaceable modules own collection and output formats.

| Go deeper | Start here |
| --- | --- |
| Run locally or on a server | [Deployment](docs/deployment.md) |
| Add sources, topics, or UI sections | [Customization](docs/customization.md) |
| Build output integrations and replay stages | [Plugins](docs/plugins.md) |
| Work with API and data contracts | [Implementation contract](docs/implementation-contract.md) |
| Develop and run targeted tests | [Contributing](CONTRIBUTING.md) |

## Build with us

Useful contributions start with real workflows: a source adapter, a clearer first-run experience, or a reproducible rendering example. The [community guide](docs/community.md) offers scoped starting points and places to share practical results.

[Report a bug or suggest a feature](https://github.com/zhouguuyuan/SignalDesk/issues/new/choose). Include the version, reproduction steps, and sanitized errors. Report security issues privately through [SECURITY.md](SECURITY.md).

## License

SignalDesk-owned code is [MIT licensed](LICENSE). Optional tools, fonts, and assets retain their own licenses; see [third-party notices](THIRD_PARTY_NOTICES.md).
