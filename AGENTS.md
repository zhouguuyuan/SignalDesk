# SignalDesk agent entry

## Before starting

1. Read the relevant customization guidance in [`docs/customization.md`](docs/customization.md). Reuse each module's single configuration or registration entry point instead of duplicating configuration or bypassing existing logic.
2. For cross-module fields, API responses, or data migrations, consult [`docs/implementation-contract.md`](docs/implementation-contract.md) and `backend/contracts.py`.
3. Run relevant checks and tests from [`CONTRIBUTING.md`](CONTRIBUTING.md), and report the commands actually run and their results.

## Architectural boundaries

- SignalDesk is a modular monolith with one pipeline: `public collection → topic filtering → evidence research → content planning → slides/narration → optional media output`. Extend existing protocols rather than creating parallel pipelines.
- The active topic's only runtime entry point is `get_pipeline_config().topic`; `config/topic-presets.yaml` supplies presets only.
- Browsers never hold model or service keys. The server manages secrets through `instance.json` (`0600`) or environment variables; APIs return configuration presence only.
- Collection accepts only public HTTP(S) sources validated against SSRF. Command plugins are trusted local code supplied by the deployer; web pages must not supply arbitrary shell commands or remote download-and-execute operations.
- Never commit `.env`, `admin-password`, `instance.json`, `storage/`, databases, real logs, or credentials. Report security issues through [`SECURITY.md`](SECURITY.md).

## Entry point reference

| Change area | Canonical entry point |
| --- | --- |
| Sources / adapters | `config/sources.yaml`, `backend/collectors/` |
| Topic policies / categories | `backend/pipeline/config.py`, `config/topic-presets.yaml` |
| Frontend branding / columns / sections | `frontend/src/config/`, `frontend/src/features/` |
| Slides / narration / audio plugins | `backend/plugins/`, `renderer/`, `scripts/stage_fixture.py` |
| API / cross-module contracts | `docs/implementation-contract.md`, `backend/contracts.py` |
