# 定制指南

本指南按“想改什么 → 文件 → 配置/代码 → 如何验证”组织。先看 [`docs/implementation-contract.md`](implementation-contract.md)；它是模块接口、数据返回和版本约束的唯一契约。修改模型或提示词不等于相关能力已经测量，验证结果必须写明实际条件。

## 来源、实体、筛选和热点

**想改什么：** 来源列表、来源类型、实体别名、筛选范围、评分因子、阈值或热点未知态。

**文件：**

- `config/sources.yaml`：来源 ID、名称、RSS/API URL、区域、是否官方、采集周期和来源选项。
- `config/entities.yaml`：归并和标注使用的实体及别名。
- `config/scoring.yaml`：relevance、importance、momentum、information_gap、timeliness、virality、producibility 权重与阈值。
- `backend/events/`：采集、事件归并、来源数据进入事件的流程。
- `backend/scoring/`：因子计算、评分覆盖率、未知值和通知阈值。

**配置/代码：** 只加入有权访问的公开来源；不要把密钥写入 YAML。热点没有历史校准时保持 `null`，国内未采集到内容不等于热度为零。变更来源 ID 或评分字段时检查 seed、数据库字段和前端类型；不要让模型补造互动量、信息差或传播动量。

**如何验证：** 对修改涉及的采集、归并、评分测试做最多三个文件一批的定向检查；无数据库或外部来源时做静态/YAML 检查并明确未验证运行采集。

## 模型和任务路由

**想改什么：** Provider、模型名称、研究/内容计划/分镜重生成/Embedding/评分的任务路由，或预算策略。

**文件：**

- `config/models.yaml`：默认 provider、默认模型和各任务模型。
- `backend/settings.py`：`SIGNALDESK_` 环境变量、`gateway_plan`/`metered` 模式和非秘密默认值。
- `backend/llm/client.py`：OpenAI-compatible 请求、网关候选预检、预算预留、账单状态、JSON 解析和 Embedding 限制。

**配置/代码：** 现有客户端支持 OpenAI-compatible 接口和 `gateway_plan`/`metered` 两种模式。兼容接口可通过配置换模型；其他协议需要修改客户端适配、契约与测试，不是只改模型名。扩展新服务时应显式说明凭据、数据出口和费用，不能隐藏收费后备；本次开源整理没有新增服务。`gateway_plan` 必须确认候选为 `plan/free` 后才发送推理；`metered` 必须有价格和正预算。密钥只通过环境变量传入，模型失败或账单未知不能登记为零费用。任务级环境变量格式为 `SIGNALDESK_<TASK>_MODEL`，例如 `SIGNALDESK_RESEARCH_MODEL`。

**如何验证：** 先检查缺配置、预算不足、非 HTTP(S) 地址和非 JSON 响应的失败路径，再对 `backend/llm/` 相关测试做定向运行。不要用生产 key 或把模型调用当作离线 fixture；没有真实模型时应报告未验证。

## PPT 内容、版式和导出

**想改什么：** 研究报告到内容计划的结构、事实边界、标题和口播，分镜数据契约，字幕/脚本/来源清单/素材包，或 PPTX 的横竖版版式与图表。

**文件：**

- `backend/contracts.py`：`ResearchReport`、`Fact`、`Scene`、`ContentVariant`、`ContentPlan` 等 Pydantic 契约。
- `backend/content/planner.py`：计划提示词、`scene.narration`、三种时长、事实/来源校验和单段重生成。
- `backend/content/exporter.py`：调用渲染器，生成脚本、字幕草稿、来源、权利清单、预览状态和 ZIP。
- `renderer/render.mjs`：PptxGenJS 的 16:9/9:16 幻灯片和 ECharts 比较图；CLI 输入为 `{plan, report}`。

**配置/代码：** `scene.narration` 是口播文本，不是 TTS；提示词必须明确研究报告和来源是唯一事实边界。每个场景必须有 `fact_ids`、对应 `source_ids`，已确认事实必须能在来源 excerpt 中定位；不要新增报告之外的数字。三种变体必须保持 60s、90s、5min 的时长契约。比较图只在有至少两条同指标、带模型/基准版本、条件和来源的数据时生成，否则保留未知态。导出目录为空且渲染器不得越界写文件。

**如何验证：** 先运行契约/计划/导出相关单元测试，再使用 `uv run python scripts/render_fixture.py` 检查离线 PPT、预览状态和素材包。该 fixture 不调用模型、不抓取网页；90s 才有在线实际预览，其余变体是结构草稿。PPTX 文件存在不自动证明页面预览正确。

## 口播和字幕

**想改什么：** 口播结构、语气、时长扩展、分镜提示词或字幕草稿格式。

**文件：** `backend/content/planner.py` 的 `build_plan`/`regenerate_scene` 提示词和 `scene.narration`；`backend/contracts.py` 的 `Scene`/`ContentVariant`；`backend/content/exporter.py` 的脚本与 SRT 生成。

**配置/代码：** 口播必须使用已确认事实和引用来源；长版本扩展解释和限制，不重复悬挂短句。当前系统输出文本，不接 TTS。上传录音/视频后，只有配置 ASR 并明确执行对齐任务才可能生成识别结果；否则字幕始终是按分镜时长估算的草稿。

**如何验证：** 检查事实引用、数字白名单、场景总时长和 SRT 时间连续性。没有 ASR 服务时只验证阻塞/未配置状态，不宣称音频识别完成。

## AMI 前端和 API

**想改什么：** 雷达、事件详情、内容工厂、设置、分析、登录、错误态或 API 调用。

**文件：**

- `frontend/src/app/`：Next.js 页面、布局、空态和交互。
- `frontend/src/lib/api.ts`：同源 `/api/*` 请求、会话 cookie、CSRF token、错误归一化和请求方法。
- `frontend/src/lib/types.ts`：前端数据类型和内容契约镜像。
- `backend/api/main.py`：FastAPI 路由、认证依赖、权限、错误状态和数据库查询。

**配置/代码：** 浏览器不持有模型或 API 密钥；写操作沿用会话和 `X-CSRF-Token`。修改后端返回字段时同步 `types.ts`、调用方和空态。`PATCH /api/projects/{id}/plan` 使用 `expected_version`，冲突返回 409；不要移除乐观锁或静默覆盖同事版本。通知只引导查看，认领、研究、渲染和发布边界不能由前端绕过。不要在界面塞演示事件来掩盖空数据库。

**如何验证：** 修改前端先运行 `npm --prefix frontend run typecheck`；改 API 契约再做对应后端定向测试。浏览器端到端测试需要本地 API、数据库和测试账号；缺少这些依赖时记录未运行，不访问公网生产。

## 脚本、部署和外部目标

需要调用部署或远端验证脚本时，使用显式 URL（如 `SIGNALDESK_E2E_BASE_URL`）和环境变量中的访问密钥（如 `SIGNALDESK_ACCESS_KEY`）。不要在 README、脚本、测试或配置中写入私人域名、SSH 目标、本机用户名、代理地址或生产验收记录；不要假定仓库外的私人脚本存在。没有目标、凭据或数据库时，脚本必须安全跳过或给出可行动的未配置错误。
