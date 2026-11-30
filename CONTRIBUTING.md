# 贡献指南

感谢关注并参与 SignalDesk！项目主要面向可自行部署的内容与研究小团队，欢迎提交 Bug 修复、文档改进、新采集器或渲染插件。

## 本地开发环境

1. Fork 或 clone 仓库并新建分支：
   ```bash
   git clone https://github.com/zhouguuyuan/SignalDesk.git
   cd SignalDesk
   git checkout -b feat/your-change
   ```
2. 按照 [`README.md`](README.md) 准备好 Python 3.12（`uv`）、Node.js 22 与本地 PostgreSQL/pgvector 实例。开发与测试使用测试夹具或 mock 即可，不需要生产密钥。
3. 修改前可以先对照 [`docs/customization.md`](docs/customization.md) 找到对应模块的唯一配置/注册入口；跨前后端字段变更请同步查阅 [`docs/implementation-contract.md`](docs/implementation-contract.md)。

## 模块索引

- **信源、实体、评分与采集**：`config/`、`backend/collectors/`、`backend/events/`、`backend/scoring/`
- **主题策略与流水线配置**：`backend/pipeline/config.py`、`config/topic-presets.yaml`
- **内容计划、导出与 PPT 渲染**：`backend/contracts.py`、`backend/content/`、`renderer/`、`backend/plugins/`
- **前端工作台**：`frontend/src/config/` 与 `frontend/src/features/`
- **数据库迁移**：`alembic/versions/`（涉及表结构改动时需附上迁移与兼容性说明）

## 常用检查命令

按改动范围运行对应测试即可：

```bash
# Python 代码检查与单元测试
uv run ruff check backend tests scripts
uv run pytest -q tests/unit

# PPT 渲染器测试
node --test renderer/tests/layouts.test.mjs renderer/tests/export.test.mjs

# 口播与 PPT 离线阶段重放
uv run python -m scripts.stage_fixture --out storage/stage-input.json
uv run python -m backend.cli stage run export \
  --input storage/stage-input.json --out storage/stage-scripts \
  --outputs scripts,subtitles

# 前端类型检查、构建与 Playwright E2E
npm --prefix frontend run typecheck
npm --prefix frontend run build
(cd frontend && npx playwright install chromium && npx playwright test --workers=1)
```

如果本地未安装 PostgreSQL、LibreOffice 或 FFmpeg 导致相关检查未运行，在 PR 中说明即可。

## 提交与 Pull Request

- 保持每个提交聚焦单一问题，提交信息简明描述改动目的。
- 请勿提交 `.env`、`admin-password`、`instance.json`、`storage/`、数据库文件、真实日志或任何凭据。
- 提交 PR 时请按 [PR 模板](.github/pull_request_template.md) 说明受影响的模块、验证命令及需要同步的文档或契约变化。
- 如发现安全漏洞，请勿在公开 Issue 披露，请通过 [`SECURITY.md`](SECURITY.md) 私密上报。
