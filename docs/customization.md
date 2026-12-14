# Customization and Extension Guide

Common configuration changes (active topic, include/exclude terms, source scope, model group routing, and output toggles) can be made directly on the **Workflow**, **Settings**, and **Plugins** pages without code changes. To extend collectors, topic policies, frontend views, or rendering plugins, modify the module entry points listed below. Cross-module data structures and REST response formats are defined by [`implementation-contract.md`](implementation-contract.md).

## 1. Add a source or adapter

### Add a single RSS / Atom / sitemap source

1. Add an entry to the `sources` list in [`config/sources.yaml`](../config/sources.yaml) (keep `enabled: false` at first):
   ```yaml
   - id: team-feed
     name: Team feed
     kind: rss
     url: https://example.org/feed.xml
     region: overseas
     official: false
     enabled: false
     interval_seconds: 900
     options:
       limit: 20
   ```
2. Run `uv run python -m backend.cli seed` to import the metadata (it does not overwrite `enabled` or `interval_seconds` values an administrator has already changed).
3. Enable the source in **Settings**, then select it in **Workflow** to include it in the current topic's source scope.

### Add a custom collection adapter

- **Entry points**: `backend/collectors/registry.py`, `backend/collectors/`, `tests/unit/test_collector_registry.py`, `tests/unit/test_pipeline_catalog.py`.
- **Approach**: register an `AdapterSpec` in `registry.py` (declaring `kind`, `aliases`, `supports_query`, and `can_create`) and implement the standard `collect_source(kind, url, options, cursor)` so that it returns a `CollectionResult` with original URLs, titles/summaries, and a cursor, consistent with the `GET /api/pipeline/catalog` metadata.
- **Boundaries**: accept only public HTTP(S) sources and keep the existing SSRF validation, deduplication, and budget limits.
- **Verification**:
  ```bash
  uv run pytest -q tests/unit/test_collector_registry.py tests/unit/test_pipeline_catalog.py
  ```

## 2. Change topic policies or categories

- **Entry points**: `backend/pipeline/config.py`, `config/topic-presets.yaml`, `backend/scoring/`, `tests/unit/test_topic_profiles.py`.
- **Notes**: `TopicConfig.selection_strategy` supports `ai_major` (major AI event rules) and `keywords` (matching by include/exclude terms and categories); `categories` defaults to `[]`. Runtime code reads only `get_pipeline_config().topic`; do not add a second topic configuration.
- **Note**: switching topics does not delete historical events, manual tags, claim state, or produced content versions.
- **Verification**:
  ```bash
  uv run pytest -q tests/unit/test_pipeline_config.py tests/unit/test_topic_profiles.py tests/unit/test_pipeline_catalog.py
  ```

## 3. Change frontend branding, columns, or sections

- **Branding and navigation**: the only entry points are `frontend/src/config/site.ts` and `frontend/src/config/navigation.ts`.
- **Pages and feature toggles**: Next.js `frontend/src/app/**/page.tsx` files only assemble routes; logic and display configuration live in `frontend/src/features/{radar,production,workflow,settings,event-detail,content-factory}/`.
  - Radar (`radar/config.ts`): configure `title`, `optionalColumns` (`interest`, `score`, `status`, `feedback`), `showTags`, and `showSelectionReason`.
  - Event detail (`event-detail/config.ts`): configure `showScoreHistory` and `showInterestSummary`.
  - Content studio (`content-factory/config.ts`): configure `showAudioInput`.
- **Example: reduce the radar to "event + status + actions"**: in `frontend/src/features/radar/config.ts`, set `optionalColumns` to `['status']` and `showTags` and `showSelectionReason` to `false`, then run `npm --prefix frontend run dev` for a live preview.
- **Verification**:
  ```bash
  npm --prefix frontend run typecheck
  cd frontend && npx playwright test tests/feature-config.spec.ts tests/radar-flow.spec.ts --workers=1
  ```

## 4. Change slide, narration, or audio plugins

- **Entry points**: `backend/plugins/`, `renderer/`, `backend/content/`, `scripts/stage_fixture.py`.
- **Notes**: `backend/contracts.py` defines `ResearchReport`, `Fact`, `Scene`, and `ContentPlan`. Every scene must keep `fact_ids` and `source_ids`, and all three variants (`60s`, `90s`, `5min`) must be maintained. `renderer/render.mjs` generates editable landscape and portrait PPTX files.
- **Verification**: replay and debug with the offline fixture; no database or real model call is needed:
  ```bash
  uv run python -m scripts.stage_fixture --out storage/stage-input.json
  uv run python -m backend.cli stage run ppt --input storage/stage-input.json --out storage/stage-ppt
  uv run pytest -q tests/unit/test_plugins.py tests/unit/test_optional_outputs.py tests/unit/test_video.py
  ```

## Registration, tags, and interest feedback

- **Accounts and invitation registration**: registration is disabled by default. To enable it, generate an Argon2 registration key hash with `uv run python -m backend.cli registration-key-hash` and set `SIGNALDESK_REGISTRATION_ENABLED=true` and `SIGNALDESK_REGISTRATION_KEY_HASH` on the server.
- **Tags and interest**: administrators maintain tags and exploration-rate settings in **Settings**; each member keeps one vote per event (like / dislike / withdraw). Votes influence ranking and filtering together without changing historical data or permission boundaries. Related tests: `tests/unit/test_preferences.py` and `frontend/tests/preferences-flow.spec.ts`.

## Model routing and scoring rules

- **Model routing**: managed by `backend/pipeline/config.py` and the instance `instance.json` (`default → intelligence/production → task`). `config/models.yaml` is kept only as a compatibility fallback for older instances.
- **Entities and scoring weights**: defined in `config/entities.yaml`, `config/scoring.yaml`, and `backend/scoring/`. After changing rules, preview the reassessment impact with `uv run python -m backend.cli selection-reassess --dry-run`.
