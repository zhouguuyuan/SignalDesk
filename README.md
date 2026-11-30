<div align="center">

<img src="docs/assets/signaldesk-cover.svg" alt="SignalDesk：从信息，到值得发布的作品" width="100%" />

# SignalDesk

**你选择信息，团队打磨观点，流水线负责重复劳动。**

开源情报与内容生产工作台 · 本机 / 服务器自托管 · 固定可视化链路 · 可替换的 PPT / 口播模块

[![CI](https://github.com/zhouguuyuan/SignalDesk/actions/workflows/ci.yml/badge.svg)](https://github.com/zhouguuyuan/SignalDesk/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-2e6558.svg)](LICENSE)

[快速开始](#快速开始) · [工作流](docs/workflow.md) · [插件开发](docs/plugins.md) · [服务器部署](docs/deployment.md) · [English](docs/quickstart.en.md)

</div>

---

## 从一条线索，到一份作品

SignalDesk 为小团队连接 **公开信息采集 → 主题与兴趣筛选 → 证据研究 → 内容计划 → PPT / 口播 → 可选视频**。默认关注 AI，也能换成气候、商业或自己团队的主题；成员数不固定为三人。

它不是任意编排的 n8n，也不是“一键自动发布”的黑盒。固定依赖让链路易读，模块协议让实现可以替换，事实引用、预算、认领和内容版本始终由宿主负责。

| 信息入口 | 团队决策 | 内容生产 | 自由扩展 |
| --- | --- | --- | --- |
| RSS / Atom / Sitemap / Page，以及已有 API adapter | 来源勾选、主题词、排除词、标签赞踩 | 研究报告、三时长计划、可编辑横竖版 PPTX | 独立阶段 CLI、附加 prompt、可信命令插件 |
| 去重、归并、原文与引用证据 | 个人账号、人工认领、版本冲突保护 | 口播文本、字幕草稿、预览与素材包 | 信息处理 / 内容生产分别使用 API |
| AI 重大事件规则或非 AI 文本主题路由 | 共享兴趣学习，不把缺失热度当零 | 可选真实配音与幻灯片视频合成 | 可选 Presenton，自有 FFmpeg 视频实现 |

### 工作台怎么用

- **趋势雷达**：搜索、筛选与反馈，进入事件后认领和研究；“更多筛选”中可调整标签与排序。
- **生产看板**：默认查看内容制作进度，切换“后台任务”查看执行状态；失败或配置阻塞有独立提醒，可修复后重试。
- **工作流**：配置模型、预算、主题和输出；低频提示词与阶段配置按需展开。来源启停与标签在辅助导航的“设置”中管理，插件在“扩展插件”中管理。

前端已移除需要重复手工登记的“效果分析”，旧地址自动返回雷达。后端发布记录、指标接口与历史数据保留兼容；导出完成不代表已发布。

### 一眼看到整条链路

![工作流页面：固定节点、配置与真实状态](docs/assets/workflow-localhost.png)

> 截图来自 localhost 浏览器回归，使用可控测试接口（mock）展示布局，不是真实新闻或生产运行记录。节点“已配置”不等于任务已完成；缺模型、音频或程序会显示待配置/阻塞。

## 我要改什么

先按目标选择唯一入口，不要复制一份配置或导航：

| 目标 | 先改哪里 | 输入 → 输出 | 最小验证 |
| --- | --- | --- | --- |
| 新增来源或 adapter | [`docs/customization.md`](docs/customization.md#1-新增来源或-adapter) → `backend/collectors/` | 公开 kind/URL/query → 标准采集结果与 catalog 元信息 | `uv run pytest -q tests/unit/test_collector_registry.py tests/unit/test_pipeline_catalog.py` |
| 改主题策略或类别 | [`docs/customization.md`](docs/customization.md#2-修改主题策略或类别) → `backend/pipeline/config.py`、`config/topic-presets.yaml` | `ai_major`/`keywords` + categories → `get_pipeline_config().topic` | `uv run pytest -q tests/unit/test_pipeline_config.py tests/unit/test_topic_profiles.py tests/unit/test_pipeline_catalog.py` |
| 改前端品牌、列或区块 | [`docs/customization.md`](docs/customization.md#3-修改前端品牌列或区块) → `frontend/src/config/`、`frontend/src/features/` | site/navigation/feature config → 薄路由装配的页面 | `npm --prefix frontend run typecheck` + 对应 mock E2E |
| 改 PPT、口播或音频插件 | [`docs/customization.md`](docs/customization.md#4-修改-ppt口播插件) → `backend/plugins/`、`renderer/` | stage fixture + variant → 经宿主校验的文件或 ContentPlan | `uv run python -m scripts.stage_fixture --out storage/stage-input.json` + 对应 stage 命令 |

每张卡都给出可直接粘贴给 fresh agent 的任务、保持不变的契约、准确验证和完成条件。提出新任务时使用 [GitHub 功能建议模板](https://github.com/zhouguuyuan/SignalDesk/issues/new?template=feature_request.yml)；先写模块、输入/输出和验收，再让 agent 改代码。安全问题不要公开提交，使用 `SECURITY.md` 的私密报告入口。

## 快速开始

### 路线 A：Docker Compose，自带数据库

需要 Git、Python 3、Docker Engine / Docker Desktop 与 Compose v2。无需手写数据库密码，也不需要 Redis、Celery、GPU、域名或通知服务。

```bash
git clone https://github.com/zhouguuyuan/SignalDesk.git
cd SignalDesk
python3 scripts/dev init
docker compose --profile app up --build -d
```

1. 打开 **http://localhost:3100**。
2. 用户名为 `owner`，初始密码保存在本机 `admin-password` 文件中；该文件与 `.env` 均不应分享或提交。
3. 在 **工作流** 中填写 LLM API key，确认日预算并保存。默认预设补齐地址、模型与价格，默认路线唯一必填的外部秘密是一份 LLM key。
4. 选择来源与输出，等待采集或从设置手动触发；在雷达认领事件，进入内容工厂。

首次构建会下载系统与包依赖。初始化可重复运行，不覆盖已有配置、账号或业务数据。默认仅映射 loopback 工作台端口，数据库和 API 位于容器内网。

**验证范围：** 本轮真实验收采用原生 localhost；Compose 做模板与配置展开检查，容器构建/启动未在本轮实跑。Docker socket 权限被拒时请按自己的系统授权流程处理，项目不会 sudo、修改用户组或绕过权限。

### 路线 B：原生 localhost，适合分别调试模块

需要 Python 3.12、uv、Node.js 22、npm、**已有可访问的 PostgreSQL + pgvector**。PPT 实际预览另需 LibreOffice / Poppler，视频另需 FFmpeg / ffprobe；只导出脚本不需要这些工具。

```bash
uv sync --frozen
npm --prefix renderer ci
npm --prefix frontend ci
uv run python scripts/dev init --instance-dir ./instance
```

在生成的 `instance/.env` 中设置自己的 `SIGNALDESK_DATABASE_URL`，然后：

```bash
scripts/dev setup --native --instance-dir ./instance
scripts/dev start --instance-dir ./instance
```

工作台仍在 **http://localhost:3100**；管理员密码在 `instance/admin-password`。`--native` 使用已安装依赖，**不访问 Docker，也不重复安装依赖**。没有 PostgreSQL 时不能宣称完整工作流可用。

只调一个模块或换端口：

```bash
scripts/dev start --instance-dir ./instance --only api,worker --api-port 8288
scripts/dev start --instance-dir ./instance --only frontend --api-port 8288 --port 3200
scripts/dev doctor --instance-dir ./instance
```

Ctrl+C 只停止本次启动的进程。Windows 建议 Docker Desktop 或 WSL；本轮未实测原生 Windows/macOS，不承诺未经验证的平台行为。完整部署、HTTPS 与已有实例升级见 [部署指南](docs/deployment.md)。

## 一份 key 起步，两组 API 分工

工作流配置采用一个优先级：

**全局默认 → 信息处理 / 内容生产 → 单任务覆盖。**

- RSS 抓取本身不要求 LLM key；评分、研究属于信息处理，计划、口播重写属于内容生产。
- 两组可使用不同 URL、模型与 key；未覆盖就继承默认。自定义供应商需要明确地址、模型和价格，未知费用不会伪装成零。
- 所有路由共享日预算，保留预算预留与未知账单状态；已有计划网关仍要确认 `plan/free`，不自动切收费后备。
- Embedding、TTS、ASR、Presenton、搜索、通知均是可选能力，各自额外服务/凭据如实配置，不让文本模型冒充音频或向量模型。
- key 只存服务端受限配置，API 仅返回是否已配置；保存后清空输入，不写入浏览器存储、任务 JSON 或素材包。

[配置与输出依赖 →](docs/workflow.md)

## 不是所有团队都做 AI

在工作流中设置主题 ID、名称、包含/排除词、搜索表达式、标签与来源范围。AI 预设保留重大事件筛选；其他主题不再受 AI 关键词门槛限制，也不会凭关键词编造重大性或热度。

成员的“喜欢 / 不感兴趣”共同影响标签权重、候选准入、列表排序与通知前复核；每位成员每个事件只有一张有效票，支持改票和撤销。先取到 RSS 标题才能判断兴趣，因此不承诺零无关网络请求。历史、人工标签与已认领工作不会因切换主题被删除。

账号默认独立登录。需要开放加入时，由管理员显式设置**指定注册码**；注册默认关闭，不开放匿名写操作。详见 [注册与兴趣定制](docs/customization.md)。

## 独立大改 PPT 或口播，不重跑整条链

```bash
# 明确标记的离线测试资料：不联网、不调用模型、不写数据库
uv run python -m scripts.stage_fixture --out storage/stage-input.json

# 只导出口播脚本和字幕草稿，不需要 PPT renderer
uv run python -m backend.cli stage run export \
  --input storage/stage-input.json --out storage/stage-scripts \
  --outputs scripts,subtitles

# 只重放 PPT
uv run python -m backend.cli stage run ppt \
  --input storage/stage-input.json --out storage/stage-ppt
```

口播可以追加 prompt、独立生成新版本；PPT 可以改内置 PptxGenJS renderer，也可以登记可信程序或可选 Presenton 适配器。宿主重新验证事实、数字、文件路径与内容版本，失败不会覆盖旧作品或静默回退。

**子进程协议不是安全沙箱。** 只运行部署者信任的插件，网页不能提交任意 shell；内置扩展不会远程下载执行陌生代码。

[插件协议、示例与调试命令 →](docs/plugins.md) · [按模块贡献 →](CONTRIBUTING.md)

## 内置扩展：PPT＋口播合成视频

在辅助导航的 **扩展插件** 中安装 `video-compose`，视频块自动追加到链尾；卸载只影响后续输出，不删历史产物。

使用实际 PPT 页面和上传音频，或由已配置 TTS 插件产生的声音，经 FFmpeg 合成 MP4。缺页面、声音或 FFmpeg 时明确待配置。基础视频针对 90s 变体，不是生成式视频大模型，不自动发布。

| 默认提供 | 可选扩展 | 后续方向，不是当前承诺 |
| --- | --- | --- |
| 固定链路与可信内置插件启停 | 命令式口播 / PPT / TTS、Presenton、通知和 ASR | 经过审核的远程插件分发 |
| PPTX、口播文本、字幕草稿 | 实际页面预览、幻灯片＋音频视频 | 更多制作工具适配与模板 |

字幕未经过 ASR 时始终是估算草稿；60s / 5min 可输出 PPT 和文本，但在线实际页面预览以 90s 为主。上传成功、文件存在与模型输出都不能替代真人核查、声音质量或发布验收。

## 技术与贡献

**模块化单体**：FastAPI + PostgreSQL/pgvector + Next.js + PptxGenJS；一套队列、一套计费边界、一套内容契约，不用微服务堆叠换取“插件式”的名字。

- [贡献指南与 GitHub 权限排障](CONTRIBUTING.md)
- [修改入口与定制](docs/customization.md)
- [接口、迁移与模块契约](docs/implementation-contract.md)
- [安全报告](SECURITY.md)

按改动运行定向测试，每批最多三个文件：

```bash
uv run pytest -q tests/unit/test_pipeline_config.py tests/unit/test_bootstrap.py tests/unit/test_topic_profiles.py
uv run pytest -q tests/unit/test_plugins.py tests/unit/test_optional_outputs.py tests/unit/test_video.py
npm --prefix frontend run typecheck
```

数据库、浏览器、模型和外部服务测试需要相应依赖；**skip 不等于通过，fixture 不等于真实模型质量**。不要使用生产 key 或提交 `.env`、会话、数据库、`storage/`、素材和私人验收记录。

## 许可证

源码采用 [MIT](LICENSE)。新闻、图片、声音、字体、模型服务和第三方工具仍受各自条款约束。Presenton 为可选独立 Apache-2.0 服务，FFmpeg 的分发义务取决于实际编译选项；不把 Remotion 等不同条款的工具当作无限免费依赖。选型依据见 [第三方声明](THIRD_PARTY_NOTICES.md)。
