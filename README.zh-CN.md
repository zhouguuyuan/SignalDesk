<div align="center">

<img src="docs/assets/signaldesk-cover.svg" alt="SignalDesk" width="100%" />

# SignalDesk

**开源情报筛选与内容生产工作台——你定选题，团队打磨观点，流水线处理重复工作。**

[![CI](https://github.com/zhouguuyuan/SignalDesk/actions/workflows/ci.yml/badge.svg)](https://github.com/zhouguuyuan/SignalDesk/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-2e6558.svg)](LICENSE)

[快速开始](#快速开始) · [工作台功能](#工作台怎么用) · [二次开发](#自定义与扩展) · [参与共建](docs/community.md) · [服务器部署](docs/deployment.md) · [English](README.md)

</div>

---

SignalDesk 把内容团队日常最耗时的前半段链路串成一条清晰、可自托管的工作流：

**信源采集 → 主题与兴趣筛选 → 证据研究 → 内容计划 → 横竖版 PPT / 口播稿 → 可选视频合成**

相比自由连线的通用自动化工具，SignalDesk 采用**固定链路 + 可替换模块**的设计：主干依赖清楚，事实引用、预算控制、选题认领和内容版本统一由主应用托管，你可以放心把精力放在替换 PPT 渲染器、口播风格或扩展新信源上。

| 环节 | 核心能力 |
| --- | --- |
| **信息采集** | 支持 RSS / Atom / Sitemap / 网页抓取及扩展 API adapter；自动去重、聚类并保留原文引用片段。 |
| **团队筛选** | 按主题词、排除词与来源范围过滤；成员可对事件点赞/点踩，共同校准排序；认领与版本锁避免多人撞车。 |
| **研究与计划** | 生成带事实出处的 `ResearchReport` 与 `60s / 90s / 5min` 三时长 `ContentPlan`，支持单分镜重写。 |
| **交付与扩展** | 内置 PptxGenJS 导出可编辑 `16:9` / `9:16` PPTX、口播稿与字幕草稿；可按需启用 FFmpeg 视频合成、TTS/ASR、Presenton 与通知。 |

## 工作台怎么用

- **趋势雷达**：浏览筛选后的事件、搜索与反馈（喜欢 / 不感兴趣），点进事件即可查看原文证据、认领选题并触发研究。
- **生产看板**：跟进内容制作进度，切换到「后台任务」查看队列执行、阻塞原因并一键重试。
- **工作流**：可视化查看整条链路状态，集中配置模型预设、API Key、日预算、活动主题与输出选项。
- **设置 / 扩展插件**：管理员维护订阅源、标签体系与内置扩展（如 `video-compose`）。

![SignalDesk 工作流页面](docs/assets/workflow-localhost.png)

## 快速开始

### 方式一：Docker Compose（推荐）

只需准备 Git、Python 3 和 Docker Compose v2，自带 PostgreSQL + pgvector，无需额外配置 Redis 或队列服务。

```bash
git clone https://github.com/zhouguuyuan/SignalDesk.git
cd SignalDesk
python3 scripts/dev init
docker compose --profile app up --build -d
```

启动后访问 **http://localhost:3100**：

1. 使用用户名 `owner` 登录，初始密码在项目根目录新生成的 `admin-password` 文件中。
2. 进入 **工作流** 页面，选择模型预设、填入 LLM API Key、确认日预算并保存。
3. 选择关注主题与信源，等待自动采集或在 **设置** 手动触发采集，之后即可在趋势雷达认领选题并开始制作。

### 方式二：原生本地运行（适合开发调试）

需要 Python 3.12、[uv](https://docs.astral.sh/uv/)、Node.js 22 和可用的 PostgreSQL（含 `pgvector` 扩展）。如需在线 PPT 页面预览或视频合成，另需本机安装 LibreOffice / Poppler 或 FFmpeg。

```bash
uv sync --frozen
npm --prefix renderer ci
npm --prefix frontend ci

uv run python scripts/dev init --instance-dir ./instance
# 编辑 instance/.env，填入你的 SIGNALDESK_DATABASE_URL
scripts/dev setup --native --instance-dir ./instance
scripts/dev start --instance-dir ./instance
```

浏览器打开 **http://localhost:3100**（管理员密码见 `instance/admin-password`）。前后端单独调试或检查环境状态：

```bash
scripts/dev start --instance-dir ./instance --only api,worker --api-port 8288
scripts/dev start --instance-dir ./instance --only frontend --api-port 8288 --port 3200
scripts/dev doctor --instance-dir ./instance
```

生产环境 HTTPS 与独立部署请参阅 [部署指南](docs/deployment.md)。

## 核心特性

### 一份 Key 起步，分级模型路由

模型配置遵循 **全局默认 → 信息处理 / 内容生产分组 → 单任务覆盖** 的优先级：

- **默认只需要一份 LLM Key**；需要降本或拆分模型时，可为信息处理（评分、研究）和内容生产（计划、口播重写）指定不同接口、模型与价格，共享同一个日预算上限。
- 兼容按量计费接口与本地计划网关；API Key 仅保存在服务端受限配置文件（`0600`）中，不下发到浏览器。
- Embedding、TTS、ASR、搜索（SearXNG）与通知（ntfy / 飞书）均为可选项，按需启用即可。

### 围绕你关心的主题工作

默认内置 AI 重大事件预设，同时支持在 **工作流** 中自定义任意主题（如气候、商业、开源生态等）：可配置包含词、排除词、搜索表达式、标签及限定来源范围。切换主题或调整反馈权重时，既有历史事件、认领状态与作品版本都会保留。

### 离线重放 PPT 与口播，无需重跑全链路

改动版式、提示词或插件时，可以直接用测试夹具离线重放单个阶段，不需要连接数据库或消耗模型额度：

```bash
# 生成测试输入 JSON
uv run python -m scripts.stage_fixture --out storage/stage-input.json

# 仅导出口播脚本与字幕草稿
uv run python -m backend.cli stage run export \
  --input storage/stage-input.json --out storage/stage-scripts \
  --outputs scripts,subtitles

# 仅重放横竖版 PPT 渲染
uv run python -m backend.cli stage run ppt \
  --input storage/stage-input.json --out storage/stage-ppt
```

在 **扩展插件** 中安装内置的 `video-compose` 后，还可以在链尾启用基于实际幻灯片页面和配音（上传音频或外部 TTS 插件）的 FFmpeg MP4 合成。更多插件协议详见 [插件与独立调试](docs/plugins.md)。

## 自定义与扩展

SignalDesk 采用模块化单体架构（FastAPI + PostgreSQL/pgvector + Next.js + PptxGenJS），各方向入口集中且清晰：

| 你想改什么 | 主要入口 | 参考文档 |
| --- | --- | --- |
| 新增信源或采集 adapter | `config/sources.yaml`、`backend/collectors/` | [定制指南 · 来源](docs/customization.md#1-新增来源或-adapter) |
| 调整主题策略与类别 | `backend/pipeline/config.py`、`config/topic-presets.yaml` | [定制指南 · 主题](docs/customization.md#2-修改主题策略或类别) |
| 定制前端品牌、列或区块 | `frontend/src/config/`、`frontend/src/features/` | [定制指南 · 前端](docs/customization.md#3-修改前端品牌列或区块) |
| 定制 PPT / 口播 / 音频插件 | `backend/plugins/`、`renderer/` | [插件与独立调试](docs/plugins.md) |
| 核对 REST 接口与数据模型 | `backend/contracts.py`、`backend/models/` | [模块契约](docs/implementation-contract.md) |

## 本地测试

```bash
uv run ruff check backend tests scripts
# 按改动选择用例，每批最多三个文件；完整说明见 CONTRIBUTING.md
uv run pytest -q tests/unit/test_pipeline_config.py tests/unit/test_optional_outputs.py
node --test renderer/tests/layouts.test.mjs renderer/tests/export.test.mjs
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

Playwright 端到端回归见 [CONTRIBUTING.md](CONTRIBUTING.md)。安全漏洞请勿提交公开 Issue，请通过 [SECURITY.md](SECURITY.md) 私密上报。

## 许可证

源码基于 [MIT](LICENSE) 协议开源。内置视频与渲染能力涉及的可选外部工具（如 Presenton、FFmpeg）及第三方字体/素材均遵循各自原始许可，详情见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
