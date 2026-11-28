# 模块集成契约

本文件记录当前实现的稳定接口，不是审批、任务状态或文件所有权系统。权威 Pydantic 类型在 `backend/contracts.py`，ORM 在 `backend/models/__init__.py`，设置在 `backend/settings.py`，数据库上下文 `backend.db.db_session()` 提供同步 Session 并在成功退出时提交。

## 后端模块入口

- 采集：`async backend.collectors.service.collect_source(kind: str, url: str, options: dict, cursor: dict) -> CollectionResult`。
- 事件集成：`async backend.events.service.collect_and_ingest(source_id: str) -> dict` 自行使用 `db_session`，更新 source/article/event/snapshot；失败时不提交成功游标。`backend.events.service.seed_sources() -> None` 从配置初始化来源。
- 归并：`async backend.events.cluster.choose_event(article: ArticleInput, candidates: list[dict]) -> str | None`，候选包含 `id/title/entities/published_at/url/embedding/model`。
- 评分：`backend.scoring.ranker.score_event(factors: dict, credibility: str, official_breaking: bool = False) -> dict` 返回 `score/coverage/factors/status/notify/reason`。Scheduler 可调用 `backend.jobs.queue.enqueue(session, kind, payload, idempotency_key, event_id=None)`。
- 通知 job：kind 为 `notify`，payload 为 `{event_id, revision}`。ntfy 动作只能引导查看；登录、CSRF 和工作台认领成功后才开始制作。
- LLM：`async backend.llm.client.complete_json(task: str, system: str, data: dict, schema: dict | None = None) -> dict`；`async embed_text(text: str) -> tuple[list[float], str]`。未配置抛 `NotConfigured`，超预算抛 `BudgetExceeded`，不返回假内容；安全、预算和费用日志在此实现。`gateway_plan` 使用已有网关计划路由，不把未知真实费用写成零。
- 研究：`async backend.research.workflows.build_report(event_id: str, title: str, articles: list[dict]) -> ResearchReport`；article 字段为 `id/url/title/content/source_official/discovered_at`。研究链以公开 RSS/source-first 为免费基础，可选私有 SearXNG；首次授权完成后才进入研究任务。
- 内容：`async backend.content.planner.build_plan(report: ResearchReport, report_id: str) -> ContentPlan`；`async regenerate_scene(plan: ContentPlan, report: ResearchReport, variant: str, scene_id: str, instruction: str) -> ContentPlan`。
- 导出：`async backend.content.exporter.export_bundle(plan: ContentPlan, report: ResearchReport, output_dir: Path) -> list[dict]`。返回文件项 `{kind,path,media_type,size}`，`path` 为绝对路径。调用方负责最终移动和 DB 登记；导出器不能写 DB 或自行覆盖用户路径。
- 反馈：`backend.analytics.metrics.summarize(publications: list[dict], metrics: list[dict]) -> dict`。调用方传 `publication.id/event_id/platform/production_minutes/score_snapshot` 和 `metric.publication_id/views/completion_rate/likes/.../recorded_at`。
- 媒体：接口只在 `storage` 下调用 FFmpeg/ASR，返回字幕文件；FFmpeg 或 ASR 未提供时诚实抛 `NotConfigured`，不能把上传或字幕草稿当作识别完成。

## Node 渲染器

执行：

```bash
node renderer/render.mjs --input /absolute/input.json --out /absolute/outputdir --variant 90s
```

input JSON 为 `{plan: ContentPlan, report: ResearchReport}`；输出 JSON stdout 为 `{files:[{kind,path,media_type,size}]}`，诊断写 stderr，且只在 `outputdir` 内写文件。渲染器生成 `presentation/landscape.pptx`、`presentation/portrait.pptx`、`assets/cover.png`，有可比真实数据时才生成图表；PptxGenJS/ECharts 不依赖浏览器执行外部网页。渲染器 `--variant` 接受 60s、90s、5min，默认 90s；导出器分别调用三版，90s 保留 canonical 路径，其他时长位于 `variants/{variant}/presentation/`。实际页面预览属于独立验收，不因 PPTX 文件存在而自动成立。

## REST 契约

前端同源 `/api/*` 由 Next rewrites 转发 `SIGNALDESK_API_URL`，默认 `http://127.0.0.1:8188`；浏览器不持有 API 或模型密钥。容器前端在构建时固定同一 loopback API 地址并运行于 3100，部署拓扑见 README。

- `GET /api/health`。
- `POST /api/auth/login` `{username,password}` → `{user:{id,username,role},csrf_token}` + HttpOnly cookie `signaldesk_session`；`GET /api/auth/me` 同结构；`POST /api/auth/logout`。所有登录后的写操作带 `X-CSRF-Token`。
- `GET /api/events?status=&q=&sort=score` → `{items:[event],total}`；event 为 ORM 字段另有 `article_count`。`GET /api/events/{id}` → `{event,articles,snapshots,report,project,plan,artifacts,jobs}`，report 为 research record 的 data JSON，plan 为当前 ContentPlan，project 含 `id/current_version`，artifacts 每项含 `id/kind/size/created_at/plan_version_id`。
- `POST /api/events/{id}/claim` → `{event_id,job_id,status}`；`POST /api/events/{id}/decision` `{action:'observe'|'ignore'}`；`POST /api/events/{id}/research` 明确重试研究。
- `GET /api/jobs` → `{items:[job]}`；`POST /api/jobs/{id}/retry`。
- `PATCH /api/projects/{id}/plan` `{expected_version:int, plan:ContentPlan}` → `{version,plan}`；冲突返回 409。
- `POST /api/projects/{id}/regenerate` `{expected_version,variant,scene_id,instruction}`；`POST /api/projects/{id}/render` `{expected_version}` → job。
- `GET /api/artifacts/{id}/download` 登录后下载。
- `GET /api/sources` → `{items:[source]}`；`POST /api/sources/{id}/collect` → job；`PATCH /api/sources/{id}` admin 更新 `enabled/interval_seconds`，只允许已配置来源，不能通过前端任意添加内网抓取 URL。
- `GET /api/settings` → 非秘密设置、providers 状态、预算用量和评分权重；`PATCH /api/settings/scoring` admin 更新权重，仅允许数值且总和为 1。
- `GET /api/publications` → `{items:[publication含metrics]}`；`POST /api/publications` `{event_id,platform,title,external_id?,published_at,duration_seconds,production_minutes}`。
- `POST /api/publications/{id}/metrics` `{window,views?,completion_rate?,likes?,comments?,shares?,followers?,recorded_at?}`；显式观测时间必须含时区，同时间相同内容幂等，同时间不同内容返回 409，新时间保留后续观测。。
- `GET /api/analytics` → summarize 结果，未知数据不伪造为零。
- `POST /api/events/{id}/media` multipart file；`POST /api/media/{id}/align` 创建 job。上传 id 由服务端生成，不接受任意路径。

接口错误统一 FastAPI `detail`：未配置显示具体缺失配置，未登录 401，权限不足 403，版本冲突 409，非法输入 422。所有时间为 ISO8601，分数缺失为 `null`，前端空态不使用演示数据。

## 数据库迁移约束

`alembic/versions/0002_gateway_usage.py` 只向 `model_calls` 添加 `billing_mode` 和 `requested_model` 两列。旧代码回退时可保留这两列；结构降级必须先备份并由管理员授权，不得通过删除数据卷或整库重建绕过兼容处理。

下一步：新增或修改后端调用方时，先对照本文件和 `backend/contracts.py`，再用不超过三个文件一批的低成本检查验证实际返回值。
