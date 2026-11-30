# 定制指南

本指南按“想改什么 → 文件 → 配置/代码 → 如何验证”组织。先看 [`docs/implementation-contract.md`](implementation-contract.md)；它是模块接口、数据返回和版本约束的唯一契约。修改模型或提示词不等于相关能力已经测量，验证结果必须写明实际条件。

## 不改代码的首选入口

管理员先用工作台的“工作流”配置来源/主题、两组 API、输出勾选和附加 prompt；“插件”可安装/卸载链尾视频能力。参考 [工作流指南](workflow.md)。需要替换口播/PPT实现时用 [插件与独立重放](plugins.md)，不必重跑采集或改 Worker。下面是更深入的源码入口。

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

### AI 大事筛选

默认雷达只推荐 AI 核心主题、有实质重大事件证据且编辑重要性至少 80 的内容；历史噪声不会被删除，可切换“全部历史”。实体或品牌命中、新鲜度满分、官方来源的“发布”字样都不能单独放行。确定性规则位于 `backend/scoring/selection.py`；这是可解释的初版编辑规则，不是已经测量准确率的通用语义分类器，模糊或证据不足内容宁缺毋滥。

`config/scoring.yaml` 的 `selection` 是门槛唯一配置：通常通知要求 90 分/50% 覆盖及可信来源；明确官方重大模型/能力发布另要求重要性至少 90，允许相关性、重要性、时效性三项的真实 45% 覆盖。互动量、信息差和传播热度缺失仍为 null。改规则或阈值时更新策略 version，迁移后先 dry-run 再重评；不通过重采集或重发通知刷新旧内容：

```bash
uv run alembic upgrade head
uv run python -m backend.cli selection-reassess --dry-run --limit 50
uv run python -m backend.cli selection-reassess --batch-size 100
```

该命令只更新 `events.selection`，保留原分数、状态、归属、修订号、业务时间戳、快照和内容版本，不联网、不调用模型、不创建任务。支持 `--after`、`--limit` 继续分批；同策略版本重复运行会跳过已重评项。失败时保留日志，从最后成功批次续跑。验证使用 `tests/unit/test_selection.py`、`test_scoring.py` 和隔离数据库 `tests/integration/test_selection.py`。上线前备份受影响代码/配置；回退恢复这些文件并仅重启对应服务，新增列可保留，不回滚业务数据、不轮换密钥。

## 凭指定密钥注册独立账号

推荐团队成员各自注册、各自登录，而不是共用一个身份点赞。注册默认关闭；开启后必须输入管理员指定的注册码才会创建有效账号，默认权限固定为 editor。注册码不用于登录；成员之后使用自己的用户名和密码，各成员的赞踩按不同 User.id 分别记录，不能替同事刷票。

**管理员启用（只在已授权的目标执行）：**

1. 若原团队密钥曾兼作管理员密码，先分离管理员登录密码，保留原账号 ID/角色/认领/投票：
   ```bash
   uv run python -m backend.cli user set-password --username owner
   ```
   这是隐藏交互输入，只应由有权管理员执行；会使该账号旧会话失效。源码实现不会自动轮换线上密码。
2. 把希望沿用的原密钥作为注册码，通过隐藏输入生成服务端哈希：
   ```bash
   uv run python -m backend.cli registration-key-hash
   ```
   工具只输出 Argon2 哈希，不打印明文，不自动写环境文件。将哈希安全填入受限环境文件，不粘贴到聊天或提交源码。
3. 在权限 0600 的部署环境文件中设置：
   ```dotenv
   SIGNALDESK_SHARED_KEY_ONLY=false
   SIGNALDESK_REGISTRATION_ENABLED=true
   SIGNALDESK_REGISTRATION_KEY_HASH='<隐藏输入工具生成的 Argon2 哈希>'
   ```
   开启注册却保留仅密钥模式会被配置校验拒绝；未提供哈希不会开放注册。如果注册码仍与任意 active 管理员密码相同，注册请求会明确阻塞，不能靠注册码登录管理员。
4. 发布前后端并在授权后重启对应服务。通知中心需要新版 `deploy/ntfy.caddy` 的固定登录适配路由；保留原只读 token、deny-all、Web Push 同源限制，验证候选 Caddy 配置后再 reload。不要重新运行仅用于首次安装的 `activate-key-only.py` 来升级账号模式，以免恢复旧登录配置。
5. 成员在登录页选择“凭密钥注册”，填小写用户名、独立密码、密码确认和指定注册码，成功即以自己的账号登录。工作台和通知中心都使用这个账号；通知页面会提供返回工作台注册的链接，不开放 ntfy 原生账号/token 管理。

注册密钥不能作为成员的新密码；错误/缺失注册码不会留下有效账号或会话；用户名重复不能覆盖已有账号。注册请求不能指定 admin、active 或他人的 ID，管理员权限仍由受控 CLI 分配。成功注册不代表新闻事实已核实或应绕过推送门槛。

关闭新成员加入只需把 `SIGNALDESK_REGISTRATION_ENABLED` 改为 false，保持账号登录模式；既有成员与历史反馈不删除。未启用注册的老部署仍可保持仅密钥入口。验证使用隔离 PostgreSQL 的 `tests/integration/test_registration.py` 与前端 `frontend/tests/registration-flow.spec.ts`，不使用生产注册码测试。

## 团队标签与兴趣反馈

**使用入口：** 管理员在“设置 → 标签与兴趣”维护标签、中英文别名、基础权重和屏蔽状态。团队成员在雷达或手机通知打开的事件详情中选择“喜欢 / 不感兴趣”，再次修改或撤销自己的票。整个团队共享一套兴趣，每人每事件一张有效票；观察、忽略和未点击不会自动当成点踩。

**初始化（只在已授权的目标数据库执行）：**

```bash
uv run alembic upgrade head
uv run python -m backend.cli tags-seed
uv run python -m backend.cli tags-backfill --dry-run --limit 50
uv run python -m backend.cli tags-backfill --batch-size 100
```

迁移包含 20 个中立主题与系统“待分类”；重复 seed 不覆盖人工设置。回填仅对已有标题/摘要分类，不联网、不推理、不改事件修订/状态/业务时间、不建通知。默认只补缺少标签的事件，支持 `--limit`、`--after`；明确使用 `--reclassify` 才重做已有分类（包括手工标签），这也会让既有投票重新归因。先 dry-run，再分批执行；生产迁移和回填不是本地测试的附带动作。

**学习规则：** 每票按事件标签份额分摊，标签权重为 `基础权重 × 2 × (2 + 赞贡献) / (4 + 赞贡献 + 踩贡献)`；默认基础权重为 1，没有反馈仍为 1。修改、撤销和重复提交不会重复累加。只有“待分类”的事件可以先存票，但要补上主题标签后才有学习效果，不会把所有未知领域一起加减权。初版使用可维护的文本短语分类，不是已测量准确率的通用语义分类器；误分类可在详情更正。

**实际影响：** 兴趣在候选入库及模型调用前检查，影响默认雷达排序，并在 Worker 真正发送通知前再次复核。RSS/API 必须先拿到标题/摘要才能判断，不能保证零无关网络请求，也不会根据几张踩票关闭整个来源。旧文章和已认领/生产中的项目不会被删除。兴趣不替代 AI 重大性、事实可信度、评分覆盖率、成员授权或通知幂等；高兴趣新闻也可能因证据不足不推送。

`config/scoring.yaml` 的 `preferences` 是策略配置来源，管理员也可在设置页修改：

```yaml
preferences:
  enabled: true
  threshold: 0.85
  exploration_rate: 0.1
```

低兴趣和待分类内容默认有 10% 的稳定 URL 探索机会，同一候选重采集不会反复随机抽签；探索仍要满足原通知硬门槛。命中任一显式屏蔽标签的内容不探索。要严格排除低兴趣/未知候选，把探索率设为 0。回退时将 `enabled` 改为 false，恢复原采集/雷达/通知策略；保留标签和投票历史，不需要删表。标签管理只限管理员，反馈与事件标签更正要求 editor/admin 且通过 CSRF；通知不提供匿名写操作。

**验证：** `tests/unit/test_preferences.py`、隔离 PostgreSQL 的 `tests/integration/test_preferences.py` 和 `frontend/tests/preferences-flow.spec.ts` 覆盖分类、三人共同反馈、撤销/并发、权限、采集到通知的实际消费。每批 pytest 不超过三个文件；数据库缺失导致的 skip 不能视为验收通过。不使用真实手机通知来代替隔离测试。

## 模型和任务路由

**想改什么：** Provider、模型名称、研究/内容计划/分镜重生成/Embedding/评分的任务路由，或预算策略。

**文件：**

- `backend/pipeline/config.py`：唯一有效配置、实例 `instance.json` 与全局→分组→任务路由；`config/models.yaml` 仅供旧实例兼容。
- `backend/settings.py`：`SIGNALDESK_` 环境变量、`gateway_plan`/`metered` 模式和非秘密默认值。
- `backend/llm/client.py`：OpenAI-compatible 请求、网关候选预检、预算预留、账单状态、JSON 解析和 Embedding 限制。

**配置/代码：** 现有客户端支持 OpenAI-compatible 接口和 `gateway_plan`/`metered` 两种模式。兼容接口可通过配置换模型；其他协议需要修改客户端适配、契约与测试，不是只改模型名。扩展新服务时应显式说明凭据、数据出口和费用，不能隐藏收费后备。可选 Presenton/TTS 是独立配置的服务或可信命令插件，不是默认依赖。`gateway_plan` 必须确认候选为 `plan/free` 后才发送推理；`metered` 必须有价格和正预算。密钥通过受限实例文件或旧部署环境变量传入，模型失败或账单未知不能登记为零费用。任务级环境变量格式为 `SIGNALDESK_<TASK>_MODEL`，例如 `SIGNALDESK_RESEARCH_MODEL`。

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

**配置/代码：** 口播必须使用已确认事实和引用来源；长版本扩展解释和限制，不重复悬挂短句。默认输出口播文本；部署者可以显式登记 TTS 命令插件产生真实音频，未配置时不能冒充配音。上传录音/视频后，只有配置 ASR 并明确执行对齐任务才可能生成识别结果；否则字幕始终是按分镜时长估算的草稿。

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
