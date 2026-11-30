# 定制与 agent 修改指南

本指南是“我要改什么”之后的唯一源码入口。每张修改卡都说明路径、输入/输出、不变契约、最小验证和完成条件；先读对应卡，再改代码。跨模块字段和 REST 返回以 [`implementation-contract.md`](implementation-contract.md) 为准。

## 不改代码的首选入口

管理员先在“工作流”配置活动主题、来源范围、两组 API 和输出；“设置”维护来源与标签；“扩展插件”管理随项目附带的视频能力。需要替换 PPT、口播或 TTS 时，先用 [`plugins.md`](plugins.md) 的 `stage_fixture` 独立重放，不重跑采集，也不需要生产密钥。

## 四个可直接粘贴给 agent 的最小任务

下面的任务描述可以直接粘贴给 fresh agent。它们是最小边界，不是把整个仓库交给 agent 的授权。

### 1. 新增来源或 adapter

> **路径：** `backend/collectors/registry.py`、对应 `backend/collectors/` 实现、必要时 `config/sources.yaml` 和 `tests/unit/`。**输入：** 一个公开来源 kind、URL、查询能力和可选 cursor/options。**输出：** registry 中可发现的 `AdapterSpec`，经现有 `collect_source` 产出带原文 URL、标题/摘要和游标的标准采集结果，来源 ID 由入库宿主绑定，并在 `GET /api/pipeline/catalog` 的 `adapters` 中呈现元信息。**保持不变：** 只接受公开 HTTP(S) 来源，不放宽 SSRF、预算、周期/启停、去重或引用证据边界；不读浏览器传入的任意命令或凭据。**验证：** `uv run pytest -q tests/unit/test_collector_registry.py tests/unit/test_pipeline_catalog.py`（每批不超过三个文件），再做对应 YAML/静态检查。**完成：** kind 注册、别名、`supports_query`/`can_create` 与实际行为一致，测试覆盖成功和拒绝路径，未联网结果如实标注。

### 2. 修改主题策略或类别

> **路径：** `backend/pipeline/config.py`、`config/topic-presets.yaml`、主题采集/筛选调用方和 `tests/unit/test_topic_profiles.py`。**输入：** `selection_strategy`（`ai_major` 或 `keywords`）、`categories: string[]`、包含/排除词、查询表达式和来源范围。**输出：** `get_pipeline_config().topic` 的唯一运行态配置；预设通过 catalog 或工作流保存为该配置，事件 selection 记录策略、主题、类别、结果和理由。**保持不变：** AI 重大性规则不能被关键词冒充；`keywords` 不伪造热度或重要性；默认类别是空数组；切换主题不删除历史、认领或生产记录；采集周期、启停、预算和迁移契约不变。**验证：** `uv run pytest -q tests/unit/test_pipeline_config.py tests/unit/test_topic_profiles.py tests/unit/test_pipeline_catalog.py`（每批不超过三个文件）。**完成：** AI 默认和 climate 示例预设可解析，空类别有稳定默认值，API/前端类型与实际返回一致，测试证明主题只从 pipeline config 读取。

### 3. 修改前端品牌、列或区块

> **路径：** `frontend/src/config/site.ts`、`frontend/src/config/navigation.ts`、`frontend/src/features/{radar,production,workflow,settings,event-detail,content-factory}/` 和对应 E2E。**输入：** 品牌文案、导航目标或 feature 配置（雷达 `optionalColumns`/`showTags`/`showSelectionReason`，事件详情 `showScoreHistory`/`showInterestSummary`，内容工厂 `showAudioInput`）。**输出：** 薄 app 路由只负责装配 feature；品牌与导航各有一个配置源；页面按配置显示列/区块且不改变 API 数据契约。**保持不变：** 同源 API、会话/CSRF、空态/错误态、版本乐观锁、三条主导航和移动端无横向溢出；不在页面写演示事件或密钥。**验证：** `npm --prefix frontend run typecheck`，再按改动运行现有 mock E2E，单批最多三个 spec，`--workers=1`。**完成：** 改配置即可得到目标 UI，旧路由仍可访问，至少一个桌面/移动或错误态断言证明行为，未运行的真实 API/账号范围写明。

### 4. 修改 PPT/口播插件

> **路径：** `backend/plugins/`、`renderer/` 或插件 manifest、`scripts/stage_fixture.py` 和对应插件/导出测试。**输入：** `stage_fixture` 生成的 `{plan, report}`、variant、可信插件选项或口播 instruction。**输出：** 在指定输出目录内生成经宿主校验的文件项或新 `ContentPlan`；脚本、字幕、PPT 和可选音频可独立重放。**保持不变：** `fact_ids`/`source_ids`、三时长、scene id/时长、路径边界、内容版本和旧工件保护不变；命令插件是部署者信任代码，不是安全沙箱，不自动下载陌生代码。**验证：** `uv run python -m scripts.stage_fixture --out storage/stage-input.json`，再运行 `uv run python -m backend.cli stage run export ...` 或对应 `stage run ppt`，并运行最多三个相关测试文件。**完成：** fixture 离线重放成功，输出在目标目录且契约校验通过；缺少 LibreOffice/FFmpeg/TTS 时显示未配置而不是假成功。

## 来源与 adapter

**想改什么：** RSS/Atom、Sitemap、Page 或现有 API adapter 的类型、别名、查询能力、来源默认值和创建入口。

- `backend/collectors/registry.py`：`AdapterSpec`、`get_adapter(kind_or_alias)` 和 catalog 元信息；这是 adapter 能力的唯一注册入口。
- `backend/collectors/`：标准化采集实现；调用方仍使用 `collect_source(kind, url, options, cursor)`。
- `config/sources.yaml`：公开 seed 来源、kind、URL、区域、官方标记、周期和启停。
- `tests/unit/test_collector_registry.py`、`tests/unit/test_pipeline_catalog.py`：registry/catalog 的最小回归。

新增 adapter 先注册，再决定是否允许管理员通过 `POST /api/sources` 创建。`supports_query` 只声明能力，不能绕过 URL 校验；`can_create` 只表示 API 可创建，不代表来源可信或默认启用。

**只添加一个 RSS，不需要写新 adapter：**

1. 将下列条目加入 `config/sources.yaml` 的 `sources` 数组，替换 URL 和名称；先保持禁用，避免导入配置时直接开始采集。
   ```yaml
   - id: team-feed
     name: 团队订阅
     kind: rss
     url: https://example.org/feed.xml
     region: overseas
     official: false
     enabled: false
     interval_seconds: 900
     options:
       limit: 20
   ```
2. 在本地实例执行 `uv run python -m backend.cli seed`，然后到设置确认名称、URL 与禁用状态。导入会更新元数据，但保留已有来源的 `enabled` 和 `interval_seconds`，不会覆盖管理员调整。
3. 到工作流把来源加入范围并保存。确认测试 URL 替换为实际公开 feed 后再显式启用，手动采集并检查原文链接；没有联网时只报告导入验证，不能称采集成功。隔离 seed 回归为 `uv run pytest -q tests/integration/test_topic_profiles.py`。

## 主题策略、类别和预设

`TopicConfig.selection_strategy` 只能是 `ai_major` 或 `keywords`，`categories` 是字符串数组，默认 `[]`。`config/topic-presets.yaml` 提供 AI 默认和 climate 示例两个模板；模板不是运行态，保存后唯一运行态是 `get_pipeline_config().topic`。catalog 的 `strategies` 返回策略 ID、名称、说明和类别；`topic_presets` 返回 ID、名称、说明和完整 topic。

- `ai_major` 继续使用可解释的 AI 重大事件规则和证据门槛。
- `keywords` 使用主题包含/排除词与类别做可解释准入，不根据关键词编造热度、重要性或传播动量。
- 主题切换不删除历史事件、人工标签、认领或生产中的项目；来源仍需先取得标题/摘要才能做筛选。

验证主题修改时先跑 pipeline config 与 topic profile 单测，再跑 catalog 单测；数据库或外部来源未配置时不要把 skip 写成通过。

## 来源评分与 AI 重大事件

来源实体、评分权重和阈值仍分别位于 `config/entities.yaml`、`config/scoring.yaml`、`backend/events/` 与 `backend/scoring/`。缺失互动量、信息差或传播热度保持 `null`，不能用模型补造；AI 重大事件规则是可解释的编辑规则，不是已测量准确率的通用分类器。改变选择阈值或规则版本时先 dry-run，再按 `selection-reassess` 分批重评；该过程不联网、不调用模型、不创建任务，也不删除历史事件、归属或内容版本。

## 注册、标签与兴趣反馈

注册默认关闭；开启时由管理员在受限环境中配置指定注册码，成员用自己的账号登录，注册码不能直接作为管理员密码。标签管理只限管理员；成员每人每事件一张有效反馈，可修改或撤销，未点击不自动算作点踩。兴趣只影响候选准入、排序和通知前复核，不替代 AI 重大性、事实可信度、评分覆盖率、权限或通知幂等；RSS/API 仍需先取得标题/摘要。

管理员在已授权目标上运行迁移、`tags-seed` 或 `tags-backfill` 前先 dry-run；验证使用 `tests/unit/test_preferences.py`、隔离数据库集成测试和 `frontend/tests/preferences-flow.spec.ts`，数据库缺失导致的 skip 不算通过。关闭注册或兴趣筛选保留既有账号、标签和投票历史，不删除业务数据。

## 模型、预算和任务路由

唯一运行配置在 `backend/pipeline/config.py` 和实例配置；`config/models.yaml` 只服务旧实例兼容。全局默认 → 信息处理/内容生产 → 单任务覆盖的路由顺序不变。浏览器只看到是否配置，不接收真实 key；新增供应商必须明确地址、模型、价格、数据出口和账单模式。`gateway_plan` 仍需确认 `plan/free`，`metered` 仍需正预算和价格。

先检查缺配置、预算不足、非 HTTP(S) 地址和非 JSON 响应的失败路径，再跑涉及 `backend/llm/` 的定向测试。模型未配置时不能用 fixture 宣称推理质量。

## PPT、口播和可选媒体

`backend/contracts.py` 定义 `ResearchReport`、`Fact`、`Scene`、`ContentPlan`；`backend/content/planner.py` 负责事实边界与三种时长；`backend/content/exporter.py` 负责脚本、字幕、来源、权利清单、预览状态和素材包；`renderer/render.mjs` 接收 `{plan, report}` 并只写入目标目录。

每个场景必须带 `fact_ids` 和对应 `source_ids`，已确认事实必须能在 excerpt 中定位；`scene.narration` 是口播文本，不是 TTS。没有 ASR/TTS/FFmpeg 时返回明确的未配置状态。PPTX 文件存在不等于在线预览或发布验收。

## 前端模块与 API

前端使用薄 app 路由：`frontend/src/features/{radar,production,workflow,settings,event-detail,content-factory}/page.tsx`；每个 feature 的 `config.ts` 与 `feature.module.css` 保持域内配置和样式。品牌唯一入口是 `frontend/src/config/site.ts`，统一导航解析是 `frontend/src/config/navigation.ts`。修改后端字段时同步 `frontend/src/lib/types.ts`、调用方和空态/错误态。

可调显示项：雷达 `optionalColumns` 默认支持 `interest`、`score`、`status`、`feedback`，以及 `showTags`、`showSelectionReason`；事件详情支持 `showScoreHistory`、`showInterestSummary`；内容工厂支持 `showAudioInput`。这些是展示配置，不改变服务端权限、事实、预算或版本契约。

**例如把雷达简化为“事件 + 状态 + 操作”：**

1. 在 `frontend/src/features/radar/config.ts` 将 `optionalColumns` 改为 `['status']`，将 `showTags`、`showSelectionReason` 改为 `false`，按需要修改 `title`。事件与操作列始终保留。
2. 启动本地前端（`npm --prefix frontend run dev`），打开 `/radar`。确认兴趣、分数、反馈列与标签/入选理由消失，事件链接、状态、查看操作仍可用；同时看窄屏和 `/production`，后者不应随雷达配置改变。
3. 运行 typecheck、`frontend/tests/feature-config.spec.ts` 与对应浏览器回归，把实际断言写进 PR；恢复默认只需还原该配置，不需要改路由、数据库或 API。

写操作继续使用会话 cookie 和 `X-CSRF-Token`；`PATCH /api/projects/{id}/plan` 继续要求 `expected_version`，409 不能静默覆盖。先跑 `npm --prefix frontend run typecheck`，再按改动每批最多三个文件运行 mock E2E。

## 部署边界

数据库迁移、生产回填、远端部署和真实通知都必须在有授权的目标执行；本仓库文档不记录私人主机、凭据或本地用户路径。

下一步：从上面四张卡选择一张，先复制其“路径/输入/输出/保持不变”到 issue 或 PR，再运行该卡的第一条验证命令。
