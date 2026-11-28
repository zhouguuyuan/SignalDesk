# SignalDesk

SignalDesk 是一个面向小型 AI 科技内容团队的开源情报与内容生产工作台。它把公开信息采集、事件归并与评分、人工认领、证据化研究、内容计划、口播文本、横竖版 PPT 和发布反馈串成一条可编辑流程。

项目由 Python 后端、PostgreSQL/pgvector、Next.js 前端和 Node.js 渲染器组成。不需要 Redis、Celery、GPU 或业务级多 Agent。完整模块边界见 [`docs/implementation-contract.md`](docs/implementation-contract.md)。

## 能做什么

- 从 RSS 及其他已配置来源采集文章，按实体归并事件并计算可解释评分。
- 保留来源、获取时间、原文片段和事实状态；未知数据不会被当作零值或确定事实。
- 在模型接入后生成 ResearchReport、ContentPlan 和三种时长的内容变体。
- 在内容工厂编辑分镜标题和口播，通过源码定制版式，导出 16:9/9:16 PPTX、脚本、字幕草稿、来源清单和素材包。
- 使用人工认领、人工核查和人工发布；项目版本使用乐观锁，旧版本不会静默覆盖同事的新编辑。
- 通过 Next.js 工作台查看雷达、生产任务、来源、发布记录和反馈指标。

当前口播产物是文本，不是 TTS 音频。未配置 ASR 时，字幕是按分镜时长生成的草稿，不能冒充真人语音的精确时间轴。三种时长均可导出 PPTX；在线实际页面预览目前仅提供 90s，60s 和 5min 在线展示结构草稿。PPTX 文件存在不等于页面预览或真实发布验收已经完成。

## 本地开发

公开开发不需要生产服务器、生产密钥或公网地址。完整后端需要一套本地 PostgreSQL/pgvector；没有数据库时可以阅读和修改源码、配置、提示词及前端，但不能完成 API、迁移和端到端工作流。

### 环境

- Linux 或 macOS
- Python 3.12，`uv`
- Node.js 22，`npm`
- PostgreSQL 和 pgvector
- 可选：Docker Compose（仅用于 `scripts/dev setup` 启动本地数据库）
- 可选：LibreOffice、Poppler、FFmpeg；分别用于页面预览和媒体处理

先获取源码并创建功能分支：

```bash
git clone https://github.com/zhouguuyuan/SignalDesk.git
cd SignalDesk
git switch -c feature/my-improvement
```

新 clone 中准备本地环境文件。`.env` 只放在本机，权限建议为 `0600`，不要提交；已有配置不得用示例覆盖：

```bash
if [ ! -e .env ]; then cp .env.example .env; fi
chmod 600 .env
```

`.env.example` 用 `SIGNALDESK_HTTP_PROXY=direct` 表示直连；需要代理时填自己的地址，留空不会禁用默认代理。

编辑 `SIGNALDESK_DATABASE_URL` 为已授权的本地数据库。然后安装锁定依赖、迁移和来源：

```bash
uv sync --frozen
npm --prefix renderer ci
npm --prefix frontend ci
uv run alembic upgrade head
uv run python -m backend.cli seed
uv run python -m backend.cli user create --username owner --role admin
```

上面的 `owner` 是与 `SIGNALDESK_SHARED_KEY_USERNAME` 对应的内部账号；CLI 隐藏输入的密码就是本地网页访问密钥。网页只输入该密钥，不要求用户名。不要使用或索取生产密钥。

已有可用 Docker 的本机也可以使用一站式入口；它只操作本地 Compose 数据库，不会自动上线：

```bash
scripts/dev setup
uv run python -m backend.cli user create --username owner --role admin
```

启动本地 API、Worker、Scheduler 和前端：

```bash
scripts/dev start
```

默认前端是 `http://localhost:3100`，API 是 `http://127.0.0.1:8188`。`start` 使用已有数据库；需要它启动本地数据库时才显式使用 `scripts/dev start --start-db`。按 Ctrl+C 停止本次启动的进程。没有本地数据库时，`setup`、迁移和完整启动会如实失败，不会伪造演示数据。

### 模型配置

模型客户端只接受 OpenAI-compatible 接口。现有路由包括 `gateway_plan` 和显式计费的 `metered`，不新增服务，也不默认启用收费后备。

- `gateway_plan`：设置 `SIGNALDESK_LLM_BASE_URL`、`SIGNALDESK_LLM_MODEL`，并让受控的本地网关提供可确认的 `plan/free` 路由；本地开发不需要生产 key。
- `metered`：必须显式提供 `SIGNALDESK_LLM_API_KEY`、价格和每日预算；费用未知或超过预算时调用会被阻止。
- 任务级模型可在 `config/models.yaml` 或对应环境变量中配置。密钥永远不要放进 YAML、浏览器变量、提交记录或 issue。

改动模型后要重启 API/Worker；秘密配置不会热加载。模型输出仍须经过 JSON、Pydantic、事实引用和预算校验，模型名称本身不代表能力已经测量。

## 最短工作流

1. 配置来源并运行 seed；Scheduler 按来源配置的周期采集，手动触发是额外操作。
2. 在雷达查看真实事件和评分。没有足够数据时，热度或比较结果保持未知。
3. 成员登录并在工作台认领事件；通知只负责引导查看，不能绕过登录、CSRF 或认领。
4. Worker 根据已采正文、来源和事实生成研究报告及内容计划；配置缺失会进入阻塞状态。
5. 在内容工厂编辑 60s、90s 或 5min 分镜与口播，再渲染导出。
6. 真人核查来源和素材权利，必要时上传录音/视频并明确提交对齐；ASR 未配置时只保留字幕草稿。
7. 在外部平台人工发布，再记录发布和实际观测指标。本项目不自动替团队发布视频。

离线 PPT/素材夹具使用：

```bash
uv run python scripts/render_fixture.py
```

该脚本只使用仓库内明确标注的固定测试资料，不抓取网页、不调用模型、不代表真实新闻或真实性能。

## 修改入口

按“想改什么 → 文件 → 如何验证”查阅 [`docs/customization.md`](docs/customization.md)。三人协作流程见 [`CONTRIBUTING.md`](CONTRIBUTING.md)。

常用入口：

- 来源、实体和评分：`config/sources.yaml`、`config/entities.yaml`、`config/scoring.yaml`、`backend/events/`、`backend/scoring/`
- 模型与任务路由：`config/models.yaml`、`backend/settings.py`、`backend/llm/client.py`
- 内容计划、口播和导出：`backend/content/planner.py`、`backend/contracts.py`、`backend/content/exporter.py`
- PPTX 与图表：`renderer/render.mjs`（PptxGenJS、ECharts）
- 工作台页面与 API 客户端：`frontend/src/app/`、`frontend/src/lib/`、`backend/api/main.py`

## 公共脚本约定

需要访问外部部署或远端环境的脚本必须使用显式目标 URL（例如 `SIGNALDESK_E2E_BASE_URL`）和环境变量中的访问凭据（例如 `SIGNALDESK_ACCESS_KEY`），不把目标、密钥、SSH 主机或本机路径写入源码。公开开发不依赖私人脚本；缺少目标、数据库或凭据的步骤应安全跳过或明确报错，而不是猜测目标或访问公网生产。

## 数据与安全边界

- `.env`、数据库、`storage/` 运行数据、会话、验收记录、素材和个人日志不属于源码发布内容。
- 浏览器不持有 API 或模型密钥；写操作需要会话和 CSRF 校验。
- 报告中的确认事实必须有来源和可定位引用；不确认的声明不能直接进入已确认口播。
- 第三方新闻、图片、字体和模型服务各自拥有权利和条款；项目许可证不授予素材再发布权。
- 安全问题请按 [`SECURITY.md`](SECURITY.md) 的 GitHub 私密漏洞报告流程提交，不要在公开 issue 粘贴凭据或私人数据。

## 测试与限制

按改动选择最小范围检查，不要求生产密钥：

```bash
uv run ruff check backend/contracts.py tests/unit/test_visual_contract.py tests/unit/test_key_access.py
uv run pytest -q tests/unit/test_key_access.py tests/unit/test_visual_contract.py tests/unit/test_deployed_resume.py
npm --prefix renderer test
npm --prefix frontend run typecheck
```

需要数据库、模型、ASR、LibreOffice、浏览器或外部来源的测试，必须先配置对应的本地依赖；跳过不等于通过。完整契约和返回值见 [`docs/implementation-contract.md`](docs/implementation-contract.md)。

## 许可证

本项目采用 [MIT License](LICENSE)。MIT 只覆盖本项目有权授权的代码；依赖、外部内容、图片、字体、模型和服务仍受各自许可证或使用条款约束。详见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。
