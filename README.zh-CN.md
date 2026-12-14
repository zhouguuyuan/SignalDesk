<div align="center">

<img src="docs/assets/signaldesk-cover.svg" alt="SignalDesk" width="100%" />

# SignalDesk

**从纷繁信源中找到线索，把有据可查的故事交给团队。**

可自托管的情报筛选与内容生产工作台：连接公开采集、证据研究、可编辑演示与口播制作。

[![CI](https://github.com/zhouguuyuan/SignalDesk/actions/workflows/ci.yml/badge.svg)](https://github.com/zhouguuyuan/SignalDesk/actions/workflows/ci.yml)
[![MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[快速开始](#快速开始) · [工作台](#工作台怎么用) · [扩展指南](#自定义与扩展) · [参与贡献](CONTRIBUTING.md) · [English](README.md)

</div>

SignalDesk 面向小型内容团队、研究者与独立创作者，将日常选题的前半段工作串在一起：采集公开信息，筛选值得关注的事件，研究原始证据，再把内容整理为可编辑的幻灯片与口播稿。信源、判断与作品留在同一条工作流中。

## 为什么选择 SignalDesk

- **从信源走向选题。** RSS、Atom、Sitemap、网页与扩展 adapter 接入同一采集和研究流程。
- **证据跟随内容。** 研究报告保留出处，内容计划支持 60 秒、90 秒与 5 分钟三种时长。
- **团队共用一张编辑台。** 反馈帮助校准选题排序，认领与版本锁协调分工。
- **交付仍可继续编辑。** 导出横竖版 PPTX、口播稿和字幕草稿；视频、语音、搜索与通知按需接入。
- **主干清晰，模块可替换。** 主应用统一维护引用、预算、选题与版本，采集和输出模块各自扩展。

## 工作台怎么用

![SignalDesk 工作流配置与生产环节](docs/assets/workflow-localhost.png)

| 入口 | 你可以做什么 |
| --- | --- |
| 趋势雷达 | 浏览与搜索事件，反馈兴趣，查看原文，认领选题并开展研究 |
| 生产看板 | 跟进制作进度，在后台任务中检查队列与失败原因 |
| 工作流 | 配置模型、预算、活动主题与输出选项，查看整条链路状态 |
| 设置与扩展 | 维护来源与标签，按需启用内容输出能力 |

## 快速开始

### 使用 Docker Compose

准备 **Git、Python 3 与 Docker Compose v2**。部署栈包含 PostgreSQL 和 pgvector。

```bash
git clone https://github.com/zhouguuyuan/SignalDesk.git
cd SignalDesk
python3 scripts/dev init
docker compose --profile app up --build -d
```

打开 **http://localhost:3100**：

1. 使用 `owner` 登录，初始密码见生成的 `admin-password` 文件。
2. 在 **工作流** 中选择模型预设、填写 LLM API Key，并确认日预算。
3. 选择关注主题与来源。采集后，在趋势雷达打开事件、认领选题，开始研究与内容制作。

模型研究与写作需要配置 provider，可能产生费用；可选媒体输出还有额外依赖。密钥保存在服务端，请勿提交生成的实例文件。原生安装、远程部署与 HTTPS 见[部署指南](docs/deployment.md)；本地开发另有[英文安装示例](docs/quickstart.en.md)。

### 先离线体验一个制作环节

准备 Python 3.12 和 [uv](https://docs.astral.sh/uv/)。在已检出的源码目录运行以下示例，无需数据库或模型账号：

```bash
uv sync --frozen
uv run python -m scripts.stage_fixture --out storage/stage-input.json
uv run python -m backend.cli stage run export \
  --input storage/stage-input.json --out storage/stage-scripts \
  --outputs scripts,subtitles
```

在 `storage/stage-scripts` 查看口播稿与字幕文件。PPT 渲染、版式重放与可选视频制作见[阶段与插件指南](docs/plugins.md)。

## 自定义与扩展

```text
公开信源 → 主题筛选 → 证据研究 → 内容计划
                                  ↓
                         可编辑 PPT + 口播稿
                                  ↓
                            可选媒体输出
```

SignalDesk 采用 FastAPI、PostgreSQL/pgvector、Next.js 与 PptxGenJS 组成的模块化单体。你可以围绕自己的关注主题配置来源与筛选规则，再选择需要替换的模块。

| 你想调整什么 | 文档 |
| --- | --- |
| 信源、主题、标签或前端区块 | [定制指南](docs/customization.md) |
| PPT、口播、音频与独立阶段重放 | [插件指南](docs/plugins.md) |
| API、字段与跨模块数据契约 | [实现契约](docs/implementation-contract.md) |
| 开发安装与针对性测试 | [贡献指南](CONTRIBUTING.md) |

## 一起把内容工作流做好

欢迎带来一个真实信源、一种更清楚的入门方式，或一份可复现的渲染示例。[共建建议](docs/community.md)列出了小范围贡献方向和适合分享实际成果的社区。

[报告问题或提出建议](https://github.com/zhouguuyuan/SignalDesk/issues/new/choose)时，请附版本、复现步骤与脱敏错误；安全问题通过 [SECURITY.md](SECURITY.md) 私密反馈。

## 许可证

自有源码采用 [MIT](LICENSE)。可选工具、字体与素材遵循各自许可，详见[第三方声明](THIRD_PARTY_NOTICES.md)。
