# 贡献指南

感谢参与 SignalDesk。项目面向可自行部署的小团队，不限制三人、固定行业或角色。成员邀请和 GitHub 仓库权限由维护者另行处理；GitHub 协作者权限与工作台账号是两回事。

## 开始前

1. Fork 或 clone 公开仓库，并在本地创建功能分支。
2. 按 [`README.md`](README.md) 准备 Python、Node.js、本地 PostgreSQL/pgvector 和实例环境；不要为了开发申请生产密钥。
3. 读 [`AGENTS.md`](AGENTS.md)，再按 [`docs/customization.md`](docs/customization.md) 选择唯一修改入口；跨模块字段以 [`docs/implementation-contract.md`](docs/implementation-contract.md) 为准。
4. 只使用本地或明确授权的测试数据，不提交 `.env`、`storage/`、真实日志、数据库、素材、会话或私人地址。

完成这四步后，你应能在 issue/PR 中写出改动的输入、输出、不变契约和验证命令；不能写出时先不要扩展范围。

## 四个可直接粘贴的最小 agent 任务

把下面任一条连同对应定制指南卡片粘贴给 fresh agent。完整路径、输入/输出、保持不变、验证和完成条件在 [`docs/customization.md`](docs/customization.md) 的同名卡片中，那里是唯一详细版本。

1. **来源/adapter：** “按定制指南‘新增来源或 adapter’修改 `backend/collectors/registry.py` 及必要测试；注册 `AdapterSpec`，让标准采集结果和 `GET /api/pipeline/catalog` 一致；保持公开 URL 校验、SSRF、预算、周期/启停和证据边界；运行 `tests/unit/test_collector_registry.py` 与 `test_pipeline_catalog.py`，报告未联网范围。”
2. **主题策略/类别：** “按定制指南‘修改主题策略或类别’修改 `TopicConfig` 与 `config/topic-presets.yaml`；只允许 `ai_major|keywords`，`categories` 默认 `[]`，运行态只读 `get_pipeline_config().topic`；保持历史、认领、生产记录和 AI 重大性规则；运行 pipeline/topic/catalog 定向测试。”
3. **前端品牌/列/区块：** “按定制指南‘修改前端品牌、列或区块’修改 `frontend/src/config/` 和对应 `frontend/src/features/`；保持薄 app 路由、同源 API、CSRF、空态、乐观锁和移动端布局；运行 typecheck 及不超过三份一批的 mock E2E，写明未测真实 API 范围。”
4. **PPT/口播插件：** “按定制指南‘修改 PPT/口播插件’复用 `scripts/stage_fixture.py`，修改 `backend/plugins/` 或 `renderer/`；保持事实来源、scene id/时长、输出路径、版本和旧工件保护；运行 stage fixture/重放及最多三个相关测试，不把缺依赖写成成功。”

四个任务是并行协作建议，不是角色门禁；开始前在 issue/PR 写明你实际占用的文件，避免同一文件互相覆盖。

## 按模块协作

- 来源、实体、评分或采集：先检查 `config/`，再检查 `backend/events/`、`backend/scoring/`、`backend/collectors/` 和对应测试。
- 主题、catalog 或 pipeline：对照 `backend/pipeline/config.py`、`config/topic-presets.yaml`、`backend/collectors/registry.py` 及 API/前端类型；不要创建第二套运行配置。
- 内容计划、口播、PPT 或素材包：同步检查 `backend/contracts.py`、`backend/content/`、`renderer/` 和 stage fixture。
- 工作台：优先改 `frontend/src/config/`、`frontend/src/features/` 的 feature 配置；同步检查 API 返回类型、空态/错误态和对应 mock E2E。
- 共享契约或迁移：在 PR 说明兼容性、版本锁、迁移和回滚方式；未经需要不要新增迁移或改安全边界。

## 本地验证

根据实际改动选择检查，每批 pytest 或 Playwright spec 最多三个文件；Playwright 使用 `--workers=1`，测试应使用公开 fixture/mock，不需要真实 API、账号或模型密钥：

```bash
# 后端入口/契约示例
uv run pytest -q tests/unit/test_collector_registry.py tests/unit/test_pipeline_catalog.py
uv run pytest -q tests/unit/test_pipeline_config.py tests/unit/test_topic_profiles.py

# 前端配置（E2E 启动 production server，因此先构建）
npm --prefix frontend run typecheck
npm --prefix frontend run build
(cd frontend && npx playwright install chromium && npx playwright test tests/navigation-flow.spec.ts --workers=1)

# PPT/口播离线重放
uv run python -m scripts.stage_fixture --out storage/stage-input.json
uv run python -m backend.cli stage run export --input storage/stage-input.json --out storage/stage-scripts --outputs scripts,subtitles
```

只运行与你改动直接相关的命令。数据库、浏览器、模型、ASR、LibreOffice、外部来源或部署检查若没有依赖，写“未运行”及原因；skip 不等于通过，fixture 不等于真实模型质量。

## 提交与 PR

1. 一个提交解决一个可描述的问题；提交信息说明用户可观察的行为变化。
2. 使用 [PR 模板](.github/pull_request_template.md)，填模块影响、实际命令和结果、未验证范围、数据/契约/安全影响。
3. 不提交 `.env`、token、密码、cookie、真实用户数据、私人地址、依赖目录、构建产物或 `storage/`。
4. 先处理与自己改动直接相关的 review 意见；不要为无关作者增加门禁。
5. 合并前确认文档、错误状态和回滚/兼容说明与实现一致。

PR 不要求生产密钥、生产数据库、线上部署或自动发布。CI 只使用公开夹具和 `contents: read` 最小权限；不要把本地模板或 CI 绿灯称为已在 GitHub 生效的部署。

## GitHub 权限排障

1. 接受仓库邀请后，再用 `gh auth status` 和 `git remote -v` 核对目标账号与仓库；不要公开 token 或私有 remote。
2. 有 write 权限时推送自己的功能分支并开 PR；没有 write 时 fork 后开 PR，不默认直接写 `main`。
3. SSH/HTTPS 凭据可能与浏览器账号不同。修改凭据前确认目标账号，不使用共享 token。
4. 仍失败时，只提供已脱敏的 Git 错误、操作和分支。`file://` 截图路径只在本机有效，不能当公共链接。

## 冲突与安全

修改同一文件前先同步远端并协调另一位作者。优先保留最新契约和已验证行为，不用删除数据、重建数据库或覆盖同事版本解决冲突。安全问题不要开公开 issue，请按 [`SECURITY.md`](SECURITY.md) 使用 GitHub 私密漏洞报告；issue、PR、日志和截图都不得包含密码、token、cookie、访问 key、真实用户数据或未公开地址。

下一步：打开 [GitHub 功能建议模板](https://github.com/zhouguuyuan/SignalDesk/issues/new?template=feature_request.yml)，填入一个模块、输入/输出和可复现验收，再开始对应最小任务。
