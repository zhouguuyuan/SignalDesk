# 二次开发与模块定制指南

常见配置调整（活动主题、包含/排除词、来源范围、模型分组路由与输出开关）可以直接在工作台的 **工作流**、**设置** 与 **扩展插件** 页面完成，无需改代码。需要扩展采集器、主题策略、前端视图或渲染插件时，按下方对应模块入口修改即可。跨模块数据结构与 REST 返回格式以 [`implementation-contract.md`](implementation-contract.md) 为准。

## 1. 新增来源或 adapter

### 只添加一个 RSS / Atom / Sitemap

1. 在 [`config/sources.yaml`](../config/sources.yaml) 的 `sources` 列表中添加条目（先保持 `enabled: false`）：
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
2. 执行 `uv run python -m backend.cli seed` 导入元数据（不会覆盖管理员在后台已经调整过的 `enabled` 与 `interval_seconds`）。
3. 在 **设置** 启用来源，并在 **工作流** 将其勾选进当前主题的来源范围即可。

### 新增自定义采集 adapter

- **入口文件**：`backend/collectors/registry.py`、`backend/collectors/`、`tests/unit/test_collector_registry.py`、`tests/unit/test_pipeline_catalog.py`。
- **做法**：在 `registry.py` 注册 `AdapterSpec`（声明 `kind`、`aliases`、`supports_query`、`can_create`），实现标准化 `collect_source(kind, url, options, cursor)` 返回带原文 URL、标题/摘要和游标的 `CollectionResult`，使之与 `GET /api/pipeline/catalog` 元信息保持一致。
- **边界**：仅接受公开 HTTP(S) 来源，沿用 SSRF 校验、去重与预算边界。
- **验证**：
  ```bash
  uv run pytest -q tests/unit/test_collector_registry.py tests/unit/test_pipeline_catalog.py
  ```

## 2. 修改主题策略或类别

- **入口文件**：`backend/pipeline/config.py`、`config/topic-presets.yaml`、`backend/scoring/`、`tests/unit/test_topic_profiles.py`。
- **说明**：`TopicConfig.selection_strategy` 支持 `ai_major`（AI 重大事件规则）与 `keywords`（按包含/排除词和类别匹配），`categories` 默认 `[]`。运行态统一读取 `get_pipeline_config().topic`，不要另起第二套主题配置。
- **注意**：切换主题不会删除历史事件、人工标签、认领状态或已制作的内容版本。
- **验证**：
  ```bash
  uv run pytest -q tests/unit/test_pipeline_config.py tests/unit/test_topic_profiles.py tests/unit/test_pipeline_catalog.py
  ```

## 3. 修改前端品牌、列或区块

- **品牌与导航**：唯一入口分别为 `frontend/src/config/site.ts` 与 `frontend/src/config/navigation.ts`。
- **页面与特征开关**：Next.js `frontend/src/app/**/page.tsx` 只负责路由装配，逻辑与展示配置集中在 `frontend/src/features/{radar,production,workflow,settings,event-detail,content-factory}/`。
  - 雷达（`radar/config.ts`）：支持配置 `title`、`optionalColumns`（`interest`、`score`、`status`、`feedback`）、`showTags`、`showSelectionReason`。
  - 事件详情（`event-detail/config.ts`）：支持配置 `showScoreHistory`、`showInterestSummary`。
  - 内容工厂（`content-factory/config.ts`）：支持配置 `showAudioInput`。
- **例如把雷达精简为「事件 + 状态 + 操作」**：将 `frontend/src/features/radar/config.ts` 中的 `optionalColumns` 设为 `['status']`，`showTags` 与 `showSelectionReason` 设为 `false`，运行 `npm --prefix frontend run dev` 即可实时预览。
- **验证**：
  ```bash
  npm --prefix frontend run typecheck
  cd frontend && npx playwright test tests/feature-config.spec.ts tests/radar-flow.spec.ts --workers=1
  ```

## 4. 修改 PPT、口播或音频插件

- **入口文件**：`backend/plugins/`、`renderer/`、`backend/content/`、`scripts/stage_fixture.py`。
- **说明**：`backend/contracts.py` 定义 `ResearchReport`、`Fact`、`Scene`、`ContentPlan`；每个场景须保留 `fact_ids` 与 `source_ids`，且维持 `60s`、`90s`、`5min` 三种变体。`renderer/render.mjs` 负责生成横竖版可编辑 PPTX。
- **验证**：使用离线夹具重放调试，无需启动数据库或调用真实模型：
  ```bash
  uv run python -m scripts.stage_fixture --out storage/stage-input.json
  uv run python -m backend.cli stage run ppt --input storage/stage-input.json --out storage/stage-ppt
  uv run pytest -q tests/unit/test_plugins.py tests/unit/test_optional_outputs.py tests/unit/test_video.py
  ```

## 注册、标签与兴趣反馈

- **账号与邀请注册**：注册默认关闭。需要开启时，可通过 `uv run python -m backend.cli registration-key-hash` 生成 Argon2 注册码哈希并配置服务端 `SIGNALDESK_REGISTRATION_ENABLED=true` 与 `SIGNALDESK_REGISTRATION_KEY_HASH`。
- **标签与兴趣**：管理员在 **设置** 中维护标签与探索率参数；成员每人每事件保留一票（赞 / 踩 / 撤销），共同影响排序与筛选，不影响历史数据与权限边界。相关单测见 `tests/unit/test_preferences.py` 与 `frontend/tests/preferences-flow.spec.ts`。

## 模型路由与评分规则

- **模型路由**：由 `backend/pipeline/config.py` 与实例 `instance.json` 统一管理（`default → intelligence/production → task`）。`config/models.yaml` 仅保留旧实例兼容回退。
- **实体与评分权重**：定义在 `config/entities.yaml`、`config/scoring.yaml` 与 `backend/scoring/`；调整规则后可通过 `uv run python -m backend.cli selection-reassess --dry-run` 预演重评影响。
