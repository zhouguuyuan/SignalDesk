# Contributing

Thank you for your interest in SignalDesk! The project mainly serves small, self-hosting content and research teams. Bug fixes, documentation improvements, new collectors, and rendering plugins are all welcome.

## Local development environment

1. Fork or clone the repository and create a branch:
   ```bash
   git clone https://github.com/zhouguuyuan/SignalDesk.git
   cd SignalDesk
   git checkout -b feat/your-change
   ```
2. Prepare Python 3.12 (`uv`), Node.js 22, and a local PostgreSQL/pgvector instance as described in [`README.md`](README.md). Development and tests only need fixtures or mocks; no production keys are required.
3. Before changing code, use [`docs/customization.md`](docs/customization.md) to find the module's single configuration/registration entry point. For fields that cross the frontend/backend boundary, also consult [`docs/implementation-contract.md`](docs/implementation-contract.md).

## Module index

- **Sources, entities, scoring, and collection**: `config/`, `backend/collectors/`, `backend/events/`, `backend/scoring/`
- **Topic policies and pipeline configuration**: `backend/pipeline/config.py`, `config/topic-presets.yaml`
- **Content plans, export, and slide rendering**: `backend/contracts.py`, `backend/content/`, `renderer/`, `backend/plugins/`
- **Frontend workspace**: `frontend/src/config/` and `frontend/src/features/`
- **Database migrations**: `alembic/versions/` (schema changes need a migration and compatibility notes)

## Common checks

Run the tests that match the scope of your change:

```bash
# Python lint and unit tests
uv run ruff check backend tests scripts
uv run pytest -q tests/unit

# Slide renderer tests
node --test renderer/tests/layouts.test.mjs renderer/tests/export.test.mjs

# Offline narration and slide stage replay
uv run python -m scripts.stage_fixture --out storage/stage-input.json
uv run python -m backend.cli stage run export \
  --input storage/stage-input.json --out storage/stage-scripts \
  --outputs scripts,subtitles

# Frontend type checking, build, and Playwright E2E
npm --prefix frontend run typecheck
npm --prefix frontend run build
(cd frontend && npx playwright install chromium && npx playwright test --workers=1)
```

If related checks did not run because PostgreSQL, LibreOffice, or FFmpeg is not installed locally, say so in the PR.

## Commits and pull requests

- Keep each commit focused on a single issue, with a concise message describing the purpose of the change.
- Never commit `.env`, `admin-password`, `instance.json`, `storage/`, database files, real logs, or any credentials.
- When opening a PR, follow the [PR template](.github/pull_request_template.md) to describe affected modules, verification commands, and any documentation or contract changes that must be kept in sync.
- If you find a security vulnerability, do not disclose it in a public issue; report it privately through [`SECURITY.md`](SECURITY.md).
