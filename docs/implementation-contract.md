# Module Integration Contract

This file records the stable interfaces of the current implementation. It is not an approval, task status, or file ownership system. The authoritative Pydantic types are in `backend/contracts.py`, instance configuration is in `backend/pipeline/config.py`, the ORM is in `backend/models/__init__.py`, and the database context `backend.db.db_session()` provides a synchronous Session that commits on successful exit.

## Collection adapter registry

`backend.collectors.registry` is the only registration entry point for adapter capabilities:

- `AdapterSpec` contains at least `kind`, `name`, `aliases`, `supports_query`, and `can_create`.
- `get_adapter(kind_or_alias)` returns the same spec for a kind or alias; an unknown kind must fail explicitly and must not fall back to an arbitrary URL.
- `GET /api/pipeline/catalog` returns:

```json
{
  "strategies": [{"id": "ai_major", "name": "…", "description": "…", "categories": [{"id": "…", "name": "…"}]}],
  "topic_presets": [{"id": "…", "name": "…", "description": "…", "topic": {"id": "…"}}],
  "adapters": [{"kind": "rss", "name": "…", "aliases": [], "supports_query": true, "can_create": true}]
}
```

The catalog exposes metadata only, never credentials, commands, or internal network addresses. `supports_query` is a capability declaration; `can_create` declares whether the admin API can create that kind. Sources remain bound by the existing public HTTP(S) validation, SSRF protection, budgets, deduplication, and citation boundaries; this contract does not relax them.

## Topics and presets

The stable fields of `TopicConfig` include `selection_strategy: Literal["ai_major", "keywords"]` and `categories: list[str]`, where `categories` defaults to `[]`. `config/topic-presets.yaml` provides two templates: the AI default and a climate example. Presets are used only for selection and display; `get_pipeline_config().topic` is the only runtime topic source, and callers must not read a second topic configuration.

- `ai_major` keeps the editorial rules, evidence thresholds, and unknown states for major AI events.
- `keywords` uses include/exclude terms and categories for explainable admission and does not turn keyword hits into popularity, importance, or momentum.
- Switching topics preserves historical events, manual tags, claims, and projects in production; collection intervals and source enablement do not change with the topic.

A new event's `selection` keeps the policy version, `selection_strategy`, a snapshot of the selected `categories`, the topic, the resulting category, editorial importance, the admission result, and the reason. Older records may lack the newer snapshot fields; historical configuration is not fabricated. Missing scores stay `null` and must not be faked as zero.

## Backend module entry points

- Collection: `async backend.collectors.service.collect_source(kind: str, url: str, options: dict, cursor: dict) -> CollectionResult`.
- Event integration: `async backend.events.service.collect_and_ingest(source_id: str) -> dict` uses `db_session` itself and updates source/article/event/snapshot; on failure it does not commit a successful cursor. `backend.events.service.seed_sources() -> None` initializes sources from configuration.
- Clustering: `async backend.events.cluster.choose_event(article: ArticleInput, candidates: list[dict]) -> str | None`; candidates contain `id/title/entities/published_at/url/embedding/model`.
- Scoring: `backend.scoring.ranker.score_event(factors: dict, credibility: str, official_breaking: bool = False, *, selection: dict | None = None) -> dict` returns `score/coverage/factors/status/notify/reason`. The scheduler may call `backend.jobs.queue.enqueue(session, kind, payload, idempotency_key, event_id=None)`.
- Notification job: kind `notify`, payload `{event_id, revision}`. ntfy actions can only lead the user to view the event; production starts only after sign-in, CSRF, and a successful claim in the workspace.
- LLM: `async backend.llm.client.complete_json(task: str, system: str, data: dict, schema: dict | None = None) -> dict`; `async embed_text(text: str) -> tuple[list[float], str]`. Raises `NotConfigured` when not configured and `BudgetExceeded` when over budget, and never returns fake content; safety, budget, and cost logging are implemented here. `gateway_plan` uses an existing gateway plan route and does not record an unknown real cost as zero.
- Research: `async backend.research.workflows.build_report(event_id: str, title: str, articles: list[dict]) -> ResearchReport`; article fields are `id/url/title/content/source_official/discovered_at`. The research chain uses public RSS/source-first collection as its free baseline with optional private SearXNG; research jobs start only after the first authorization is complete.
- Content: `async backend.content.planner.build_plan(report: ResearchReport, report_id: str) -> ContentPlan`; `async regenerate_scene(plan: ContentPlan, report: ResearchReport, variant: str, scene_id: str, instruction: str) -> ContentPlan`.
- Export: `async backend.content.exporter.export_bundle(plan: ContentPlan, report: ResearchReport, output_dir: Path, options: dict | None = None) -> list[dict]`. Returns file entries `{kind,path,media_type,size}` where `path` is absolute. The caller handles the final move and database registration; the exporter must not write to the database or overwrite user paths on its own.
- Feedback: `backend.analytics.metrics.summarize(publications: list[dict], metrics: list[dict]) -> dict`. Callers pass `publication.id/event_id/platform/production_minutes/score_snapshot` and `metric.publication_id/views/completion_rate/likes/.../recorded_at`.
- Media: the interface invokes FFmpeg/ASR only under `storage` and returns subtitle files; when FFmpeg or ASR is unavailable it honestly raises `NotConfigured` and must not treat an upload or subtitle draft as completed recognition.

## Node renderer and plugins

Execution:

```bash
node renderer/render.mjs --input /absolute/input.json --out /absolute/outputdir --variant 90s
```

The input JSON is `{plan: ContentPlan, report: ResearchReport}`; the stdout JSON output is `{files:[{kind,path,media_type,size}]}`, diagnostics go to stderr, and files are written only inside `outputdir`. The renderer produces `presentation/landscape.pptx`, `presentation/portrait.pptx`, and `assets/cover.png`, and generates charts only when comparable real data exists; the renderer does not rely on a browser executing external web pages. `--variant` accepts 60s, 90s, or 5min and defaults to 90s. The exporter calls all three; 90s keeps the canonical paths and other durations live under `variants/{variant}/presentation/`. Actual page previews are a separate acceptance step and are not implied by the existence of a PPTX file.

`render_presentation`, `rewrite_narration`, and `synthesize_audio` in `backend.plugins` are synchronous adapter boundaries; the host owns facts, output paths, content versions, and registration. Command plugins are trusted deployment code, not a security sandbox, and no unknown code is downloaded from or executed for web pages. Narration plugins must not change scene IDs or durations, and all output must pass the host's path and fact validation.

## REST contract

The frontend's same-origin `/api/*` is forwarded by Next rewrites to `SIGNALDESK_API_URL`, which defaults to `http://127.0.0.1:8188`; the browser never holds API or model keys. The container frontend is built with the `http://api:8188` service DNS name and runs on 3100; changing the proxy target requires rebuilding the frontend. See the README for deployment topology.

- `GET /api/health`.
- `GET /api/system/deployment` is readable by admins only (401 when signed out, 403 for non-admins) and returns `schema:'signaldesk.deployment/1'`, the observation time, running/installed versions (`null` when unknown), deployment mode, database connectivity, migration version, queue counts, disk information, and read-only maintenance commands. `checks_complete` means the database queries ran completely, not that the system is ready overall; without independent liveness or recovery evidence, the worker, scheduler, and backups explicitly return `status:'unknown'` and `generation_verified:false`. It does not return database URLs, credentials, or underlying exceptions, and it does not run migrations, start/stop services, collect, or call models.
- `GET /api/auth/options` → `{login_mode:'key'|'account',registration_enabled:bool}` without returning secrets. `POST /api/auth/login` `{username,password}` → `{user:{id,username,role},csrf_token}` + HttpOnly cookie `signaldesk_session`; `GET /api/auth/me` returns the same structure; `POST /api/auth/logout`. Every signed-in write operation carries `X-CSRF-Token`.
- `POST /api/auth/register` `{username,password,registration_key}` → 201 with the same response as sign-in, creating a fixed editor; an account is created only when registration is enabled by configuration and the registration key verifies. Usernames are 3–100 lowercase ASCII letters/digits/underscores/hyphens starting with a letter or digit; passwords are 12–1024 characters. Extra fields, duplicate usernames, and reuse of the admin password as a registration key are rejected. `POST /api/auth/key` `{key}` is available only in the legacy key mode; `POST /api/auth/ntfy/login` is a fixed-mode adapter that keeps same-origin and session security.
- `GET /api/tags` → `{items:[tag],preferences:{enabled,threshold,exploration_rate}}`; admin `POST /api/tags` / `PATCH /api/tags/{id}` return the full tag directly. Admin `PATCH /api/settings/preferences` returns the policy directly. Editor/admin `PUT /api/events/{id}/feedback` `{value:-1|0|1}` or `PUT /api/events/{id}/tags` `{tag_ids:[id]}` → `{tags,interest_score,interest_allowed,interest_reason,exploring,my_feedback,feedback:{likes,dislikes}}`; feedback identity comes only from the current User.id, and 0 withdraws. Event lists and detail events include these fields in bulk.
- `GET /api/events?status=&q=&sort=interest&tag_id=&page=1&limit=50&include_all=false` → `{items:[event],total,page,limit}`. By default SQL filters to the current active topic: AI uses the major-event threshold and non-AI topics use explicit topic admission; unknown importance is never faked as a number, and claimed/in-production/published work is kept. `include_all=true` shows all history. An event has its ORM fields plus `article_count`; `selection` contains the policy version, topic, category, editorial importance, admission result, and reason. `GET /api/events/{id}` → `{event,articles,snapshots,report,project,plan,artifacts,jobs}`.
- `POST /api/events/{id}/claim` → `{event_id,job_id,status}`; `POST /api/events/{id}/decision` `{action:'observe'|'ignore'}`; `POST /api/events/{id}/research` explicitly retries research.
- `GET /api/jobs` → `{items:[job]}`; `POST /api/jobs/{id}/retry`.
- `PATCH /api/projects/{id}/plan` `{expected_version:int, plan:ContentPlan}` → `{version,plan}`; conflicts return 409.
- `POST /api/projects/{id}/regenerate` `{expected_version,variant,scene_id,instruction}`; `/narration` with the same structure rewrites only the narration into a new plan version and does not export automatically. `POST /api/projects/{id}/render` `{expected_version,audio_media_id?,run_spec?}` → `{job_id,status,version}`. The server overrides client routing/revision; when the export configuration or one-off audio changes and artifacts or render jobs already exist, a new content version is cloned and the old files are kept.
- `GET /api/artifacts/{id}/download` downloads after sign-in.
- `GET /api/sources` → `{items:[source]}`; `POST /api/sources/{id}/collect` → job; admin `PATCH /api/sources/{id}` updates `enabled/interval_seconds`; admin `POST /api/sources` `{name,url,kind?,official?,allow_http?,interval_seconds?}` → 201 source. Only validated public RSS/Atom/Sitemap/Page sources are accepted; a duplicate URL returns 409, and the frontend cannot add internal-network collection allowlist entries.
- `GET /api/settings` → non-secret settings, provider status, budget usage, and scoring weights; admin `PATCH /api/settings/scoring` updates weights, which must be numeric and sum to 1.
- `GET /api/publications` → `{items:[publication with metrics]}`; `POST /api/publications` `{event_id,platform,title,external_id?,published_at,duration_seconds,production_minutes}`.
- `POST /api/publications/{id}/metrics` `{window,views?,completion_rate?,likes?,comments?,shares?,followers?,recorded_at?}`; an explicit observation time must include a time zone. The same content at the same time is idempotent; different content at the same time returns 409.
- `GET /api/analytics` → the summarize result; unknown data is never faked as zero.
- `POST /api/events/{id}/media` multipart file; `POST /api/media/{id}/align` creates a job. Upload IDs are generated by the server; arbitrary paths are not accepted.

API errors use the FastAPI `detail` field consistently: unconfigured features name the specific missing configuration, signed-out requests get 401, insufficient permissions 403, version conflicts 409, and invalid input 422. All times are ISO 8601, missing scores are `null`, and frontend empty states never use demo data.

## Fixed pipeline, configuration, and frontend assembly

- `GET /api/pipeline/config` → `{config,secrets:{ref:bool},presets,initialized}`; admin `PUT` on the same path accepts `{config,expected_revision,secrets}`. Version conflicts return 409; an empty string keeps a key, null deletes the reference, and real keys are never returned.
- `GET /api/pipeline/catalog` → the `strategies/topic_presets/adapters` described under "Collection adapter registry" above. It describes optional capabilities only; the saved active topic still comes from `get_pipeline_config().topic`.
- Admin `POST /api/pipeline/test-connection` `{task}` probes only `/models` on the selected route and returns `{ok,models,message}`; it is not inference or billing acceptance.
- `GET /api/pipeline/graph?event_id=` → `{nodes,edges,revision,topic}`. Without an event it shows only configuration/dependencies; with an event it reads the real project/job and never fabricates job success.
- `GET /api/plugins` → `{items}`; admin `POST /api/plugins/video-compose/install` / `uninstall` enables or disables the video implementation shipped with the code. Unknown IDs return 404, and no third-party code is downloaded.
- `backend.pipeline.config` is the single configuration entry point, with routing default → group → task. `RunSpec` stores non-secret stages, plugins, prompts, and a routing snapshot attached to the existing project/job; keys are still read on the server by reference.
- Frontend `app/**/page.tsx` files are thin routes that delegate to `frontend/src/features/{radar,production,workflow,settings,event-detail,content-factory}/page.tsx`. The only branding entry point is `frontend/src/config/site.ts`, and the only navigation resolution entry point is `frontend/src/config/navigation.ts`. Feature configuration controls display only: the radar can adjust `optionalColumns`, `showTags`, and `showSelectionReason`; event detail can adjust `showScoreHistory` and `showInterestSummary`; the content studio can adjust `showAudioInput`. These toggles do not change REST, permission, budget, or versioning protocols.

## Database migration constraints

`alembic/versions/0002_gateway_usage.py` only adds two columns, `billing_mode` and `requested_model`, to `model_calls`. These columns can stay when rolling back to older code; a structural downgrade requires a backup first and administrator authorization, and compatibility must not be bypassed by deleting data volumes or rebuilding the whole database.

`0003_ai_selection` adds event selection evidence; `0004_tag_preferences` adds tags/votes and neutral seeds; `0005_pipeline_routes` adds `content_projects.run_spec` and `model_calls.route_profile/route_revision`. Topic `selection_strategy/categories` are carried by existing JSON/configuration fields; any future schema change must include migrations and rollback notes.
