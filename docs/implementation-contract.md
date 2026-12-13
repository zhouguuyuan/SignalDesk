# 模块集成契约

本文件记录当前实现的稳定接口，不是审批、任务状态或文件所有权系统。权威 Pydantic 类型在 `backend/contracts.py`，实例配置在 `backend/pipeline/config.py`，ORM 在 `backend/models/__init__.py`，数据库上下文 `backend.db.db_session()` 提供同步 Session 并在成功退出时提交。

## 采集 adapter registry

`backend.collectors.registry` 是 adapter 能力的唯一注册入口：

- `AdapterSpec` 至少包含 `kind`、`name`、`aliases`、`supports_query`、`can_create`。
- `get_adapter(kind_or_alias)` 按 kind 或 alias 返回同一 spec；未知 kind 必须明确失败，不回退到任意 URL。
- `GET /api/pipeline/catalog` 返回：

```json
{
  "strategies": [{"id": "ai_major", "name": "…", "description": "…", "categories": [{"id": "…", "name": "…"}]}],
  "topic_presets": [{"id": "…", "name": "…", "description": "…", "topic": {"id": "…"}}],
  "adapters": [{"kind": "rss", "name": "…", "aliases": [], "supports_query": true, "can_create": true}]
}
```

catalog 只暴露元信息，不暴露凭据、命令或内部网络地址。`supports_query` 是能力声明；`can_create` 是管理员 API 能否创建该 kind 的声明。来源仍由既有公开 HTTP(S) 校验、SSRF 防护、预算、去重和引用边界约束；本契约不放宽这些边界。

## 主题与预设

`TopicConfig` 的稳定字段包括 `selection_strategy: Literal["ai_major", "keywords"]` 与 `categories: list[str]`，其中 `categories` 默认 `[]`。`config/topic-presets.yaml` 提供 AI 默认与 climate 示例两个模板。预设只用于选择和展示；`get_pipeline_config().topic` 是唯一运行态主题来源，调用方不得读取另一份 topic 配置。

- `ai_major` 继续使用 AI 重大事件的编辑规则、证据门槛和未知态。
- `keywords` 以包含/排除词和类别做可解释准入，不把关键词命中转换成热度、重要性或传播动量。
- 主题切换保留历史事件、人工标签、认领和生产中的项目；采集周期与来源启停不因主题切换改变。

新事件的 `selection` 保留策略版本、`selection_strategy`、选定 `categories` 快照、主题、结果类别、编辑重要性、入选结果与理由；旧记录可以缺少新增快照字段，不补造历史配置。缺失分数继续使用 `null`，不能伪造为零。

## 后端模块入口

- 采集：`async backend.collectors.service.collect_source(kind: str, url: str, options: dict, cursor: dict) -> CollectionResult`。
- 事件集成：`async backend.events.service.collect_and_ingest(source_id: str) -> dict` 自行使用 `db_session`，更新 source/article/event/snapshot；失败时不提交成功游标。`backend.events.service.seed_sources() -> None` 从配置初始化来源。
- 归并：`async backend.events.cluster.choose_event(article: ArticleInput, candidates: list[dict]) -> str | None`，候选包含 `id/title/entities/published_at/url/embedding/model`。
- 评分：`backend.scoring.ranker.score_event(factors: dict, credibility: str, official_breaking: bool = False, *, selection: dict | None = None) -> dict` 返回 `score/coverage/factors/status/notify/reason`。Scheduler 可调用 `backend.jobs.queue.enqueue(session, kind, payload, idempotency_key, event_id=None)`。
- 通知 job：kind 为 `notify`，payload 为 `{event_id, revision}`。ntfy 动作只能引导查看；登录、CSRF 和工作台认领成功后才开始制作。
- LLM：`async backend.llm.client.complete_json(task: str, system: str, data: dict, schema: dict | None = None) -> dict`；`async embed_text(text: str) -> tuple[list[float], str]`。未配置抛 `NotConfigured`，超预算抛 `BudgetExceeded`，不返回假内容；安全、预算和费用日志在此实现。`gateway_plan` 使用已有网关计划路由，不把未知真实费用写成零。
- 研究：`async backend.research.workflows.build_report(event_id: str, title: str, articles: list[dict]) -> ResearchReport`；article 字段为 `id/url/title/content/source_official/discovered_at`。研究链以公开 RSS/source-first 为免费基础，可选私有 SearXNG；首次授权完成后才进入研究任务。
- 内容：`async backend.content.planner.build_plan(report: ResearchReport, report_id: str) -> ContentPlan`；`async regenerate_scene(plan: ContentPlan, report: ResearchReport, variant: str, scene_id: str, instruction: str) -> ContentPlan`。
- 导出：`async backend.content.exporter.export_bundle(plan: ContentPlan, report: ResearchReport, output_dir: Path, options: dict | None = None) -> list[dict]`。返回文件项 `{kind,path,media_type,size}`，`path` 为绝对路径。调用方负责最终移动和 DB 登记；导出器不能写 DB 或自行覆盖用户路径。
- 反馈：`backend.analytics.metrics.summarize(publications: list[dict], metrics: list[dict]) -> dict`。调用方传 `publication.id/event_id/platform/production_minutes/score_snapshot` 和 `metric.publication_id/views/completion_rate/likes/.../recorded_at`。
- 媒体：接口只在 `storage` 下调用 FFmpeg/ASR，返回字幕文件；FFmpeg 或 ASR 未提供时诚实抛 `NotConfigured`，不能把上传或字幕草稿当作识别完成。

## Node 渲染器与插件

执行：

```bash
node renderer/render.mjs --input /absolute/input.json --out /absolute/outputdir --variant 90s
```

input JSON 为 `{plan: ContentPlan, report: ResearchReport}`；输出 JSON stdout 为 `{files:[{kind,path,media_type,size}]}`，诊断写 stderr，且只在 `outputdir` 内写文件。渲染器生成 `presentation/landscape.pptx`、`presentation/portrait.pptx`、`assets/cover.png`，有可比真实数据时才生成图表；渲染器不依赖浏览器执行外部网页。`--variant` 接受 60s、90s、5min，默认 90s；导出器分别调用三版，90s 保留 canonical 路径，其他时长位于 `variants/{variant}/presentation/`。实际页面预览属于独立验收，不因 PPTX 文件存在而自动成立。

`backend.plugins` 的 `render_presentation`、`rewrite_narration`、`synthesize_audio` 是同步适配边界；宿主负责事实、输出路径、内容版本与登记。命令插件是受信任部署代码，不是安全沙箱，不从网页下载或执行陌生代码。口播插件不得修改 scene ID 或时长，所有输出必须通过宿主路径和事实校验。

## REST 契约

前端同源 `/api/*` 由 Next rewrites 转发 `SIGNALDESK_API_URL`，默认 `http://127.0.0.1:8188`；浏览器不持有 API 或模型密钥。容器前端在构建时使用 `http://api:8188` 服务 DNS 并运行于 3100；修改代理目标需要重建前端，部署拓扑见 README。

- `GET /api/health`。
- `GET /api/system/deployment` 仅 admin 可读（未登录 401、非 admin 403），返回 `schema:'signaldesk.deployment/1'`、观测时间、运行/安装版本（未知为 `null`）、部署模式、数据库连通性、迁移版本、队列计数、磁盘信息及只读维护命令。`checks_complete` 表示数据库查询完整执行，不是整体就绪；worker、scheduler 与备份没有独立存活或恢复证据时明确返回 `status:'unknown'`，`generation_verified:false`。不返回数据库 URL、凭据或底层异常，不执行迁移、启停、采集或模型调用。
- `GET /api/auth/options` → `{login_mode:'key'|'account',registration_enabled:bool}`，不返回秘密。`POST /api/auth/login` `{username,password}` → `{user:{id,username,role},csrf_token}` + HttpOnly cookie `signaldesk_session`；`GET /api/auth/me` 同结构；`POST /api/auth/logout`。所有登录后的写操作带 `X-CSRF-Token`。
- `POST /api/auth/register` `{username,password,registration_key}` → 201，同登录响应并创建固定 editor；只在配置开放且注册码验证成功时创建账号。用户名为 3–100 位小写 ASCII 字母/数字/下划线/连字符且首位字母或数字，密码 12–1024 位；拒绝额外字段、重复用户名、管理员密码复用注册码。`POST /api/auth/key` `{key}` 仅旧密钥模式可用；`POST /api/auth/ntfy/login` 为固定模式适配器，沿用同源与会话安全。
- `GET /api/tags` → `{items:[tag],preferences:{enabled,threshold,exploration_rate}}`；admin `POST /api/tags` / `PATCH /api/tags/{id}` 直接返回完整 tag。`PATCH /api/settings/preferences` admin 直接返回策略。editor/admin `PUT /api/events/{id}/feedback` `{value:-1|0|1}` 或 `PUT /api/events/{id}/tags` `{tag_ids:[id]}` → `{tags,interest_score,interest_allowed,interest_reason,exploring,my_feedback,feedback:{likes,dislikes}}`；反馈身份只取当前 User.id，0 撤销。事件列表和详情 event 批量附带上述字段。
- `GET /api/events?status=&q=&sort=interest&tag_id=&page=1&limit=50&include_all=false` → `{items:[event],total,page,limit}`；默认 SQL 筛选当前活动主题；AI 使用重大事件门槛，非 AI 使用显式主题准入，不把未知重要性伪造为数值，并保留已认领/制作/发布工作；`include_all=true` 查看全部历史。event 为 ORM 字段另有 `article_count`，`selection` 包含策略版本、主题、类别、编辑重要性、入选结果与理由。`GET /api/events/{id}` → `{event,articles,snapshots,report,project,plan,artifacts,jobs}`。
- `POST /api/events/{id}/claim` → `{event_id,job_id,status}`；`POST /api/events/{id}/decision` `{action:'observe'|'ignore'}`；`POST /api/events/{id}/research` 明确重试研究。
- `GET /api/jobs` → `{items:[job]}`；`POST /api/jobs/{id}/retry`。
- `PATCH /api/projects/{id}/plan` `{expected_version:int, plan:ContentPlan}` → `{version,plan}`；冲突返回 409。
- `POST /api/projects/{id}/regenerate` `{expected_version,variant,scene_id,instruction}`；同结构的 `/narration` 仅重写口播为新计划版本，不自动导出。`POST /api/projects/{id}/render` `{expected_version,audio_media_id?,run_spec?}` → `{job_id,status,version}`。服务端覆盖客户端 routing/revision；更换导出配置或单次音频时，若已有工件或渲染任务则克隆新内容版本，保留旧文件。
- `GET /api/artifacts/{id}/download` 登录后下载。
- `GET /api/sources` → `{items:[source]}`；`POST /api/sources/{id}/collect` → job；`PATCH /api/sources/{id}` admin 更新 `enabled/interval_seconds`，admin `POST /api/sources` `{name,url,kind?,official?,allow_http?,interval_seconds?}` → 201 source；只接受经校验的公开 RSS/Atom/Sitemap/Page，同 URL 返回 409，不能通过前端添加内网抓取白名单。
- `GET /api/settings` → 非秘密设置、providers 状态、预算用量和评分权重；`PATCH /api/settings/scoring` admin 更新权重，仅允许数值且总和为 1。
- `GET /api/publications` → `{items:[publication含metrics]}`；`POST /api/publications` `{event_id,platform,title,external_id?,published_at,duration_seconds,production_minutes}`。
- `POST /api/publications/{id}/metrics` `{window,views?,completion_rate?,likes?,comments?,shares?,followers?,recorded_at?}`；显式观测时间必须含时区，同时间相同内容幂等，同时间不同内容返回 409。
- `GET /api/analytics` → summarize 结果，未知数据不伪造为零。
- `POST /api/events/{id}/media` multipart file；`POST /api/media/{id}/align` 创建 job。上传 id 由服务端生成，不接受任意路径。

接口错误统一 FastAPI `detail`：未配置显示具体缺失配置，未登录 401，权限不足 403，版本冲突 409，非法输入 422。所有时间为 ISO8601，分数缺失为 `null`，前端空态不使用演示数据。

## 固定链路、配置与前端装配

- `GET /api/pipeline/config` → `{config,secrets:{ref:bool},presets,initialized}`；admin `PUT` 同路径接收 `{config,expected_revision,secrets}`。版本冲突 409；空字符串保留 key，null 删除引用，不返回真实 key。
- `GET /api/pipeline/catalog` → 本文件“采集 adapter registry”中的 `strategies/topic_presets/adapters`。它只描述可选能力；保存后的活动主题仍来自 `get_pipeline_config().topic`。
- admin `POST /api/pipeline/test-connection` `{task}` 只探测所选路由的 `/models`；返回 `{ok,models,message}`，不代表推理/账单验收。
- `GET /api/pipeline/graph?event_id=` → `{nodes,edges,revision,topic}`；无事件时只显示配置/依赖，有事件时读取真实 project/job，不虚构任务成功。
- `GET /api/plugins` → `{items}`；admin `POST /api/plugins/video-compose/install` / `uninstall` 启停随代码附带的视频实现，未知 ID 为 404，不下载第三方代码。
- `backend.pipeline.config` 是配置唯一入口，路由为默认→分组→任务。`RunSpec` 保存非秘密阶段、插件、prompt 和路由快照，附于既有 project/job；密钥仍从服务端按引用读取。
- 前端 `app/**/page.tsx` 是薄路由，委托 `frontend/src/features/{radar,production,workflow,settings,event-detail,content-factory}/page.tsx`；品牌唯一入口是 `frontend/src/config/site.ts`，导航解析唯一入口是 `frontend/src/config/navigation.ts`。feature 配置只控制展示：雷达可调 `optionalColumns`、`showTags`、`showSelectionReason`，事件详情可调 `showScoreHistory`、`showInterestSummary`，内容工厂可调 `showAudioInput`。这些开关不改变 REST、权限、预算或版本协议。

## 数据库迁移约束

`alembic/versions/0002_gateway_usage.py` 只向 `model_calls` 添加 `billing_mode` 和 `requested_model` 两列。旧代码回退时可保留这些列；结构降级必须先备份并由管理员授权，不得通过删除数据卷或整库重建绕过兼容处理。

`0003_ai_selection` 增加事件选题证据；`0004_tag_preferences` 增加标签/投票与中立种子；`0005_pipeline_routes` 增加 `content_projects.run_spec`、`model_calls.route_profile/route_revision`。主题 `selection_strategy/categories` 由现有 JSON/配置字段承载；若后续需要结构变更，须同步补齐迁移与回滚说明。
