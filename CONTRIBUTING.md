# 贡献指南

感谢参与 SignalDesk。项目当前按三人小团队协作设计，但不把姓名、账号或固定角色写进仓库；成员邀请和 GitHub 权限由仓库维护者另行处理。

## 开始前

1. Fork 或 clone 公开仓库，并在本地创建功能分支。
2. 按 [`README.md`](README.md) 准备 Python、Node.js、本地 PostgreSQL/pgvector 和 `.env`。
3. 只使用本地或明确授权的测试数据。不要为了开发申请生产密钥，也不要把真实日志、数据库、素材或会话文件放入提交。
4. 先读 [`docs/implementation-contract.md`](docs/implementation-contract.md) 和 [`docs/customization.md`](docs/customization.md)，确认跨模块契约和修改入口。

建议的分支名：

```text
feature/source-ranking
feature/scene-editor
fix/export-contract
```

## 三人协作方式

可以按数据与模型、渲染与前端、集成与质量三个方向分工；这只是减少冲突的建议，不是新的角色门禁。开始工作前在 issue 或 PR 中写清楚要改的文件和契约影响，尽量让一项改动有一个明确的主要负责人。

- 改来源、实体、评分或采集：先更新 `config/`，再检查 `backend/events/`、`backend/scoring/` 和对应测试。
- 改内容计划、口播、PPT 或素材包：同步检查 `backend/contracts.py`、`backend/content/`、`renderer/` 和 fixture。
- 改工作台：同步检查 `frontend/src/app/`、`frontend/src/lib/`、API 返回类型和空态/错误态。
- 改共享契约或迁移：在 PR 中说明兼容性、版本锁和回滚方式，避免与其他人的并行编辑互相覆盖。

## 本地验证

根据实际改动选择检查，不需要生产服务或生产 key：

```bash
# 根据本次修改选择静态检查范围，以下是契约/入口改动的示例
uv run ruff check backend/contracts.py tests/unit/test_visual_contract.py tests/unit/test_key_access.py

# 后端单元测试：每批不超过三个文件
uv run pytest -q tests/unit/test_key_access.py tests/unit/test_visual_contract.py tests/unit/test_deployed_resume.py

# 渲染器与前端
npm --prefix renderer test
npm --prefix frontend run typecheck
```

修改导出协议或版式时，可复用 `uv run python scripts/render_fixture.py` 做离线检查；它使用固定夹具，不调用模型。需要数据库、ASR、LibreOffice、浏览器或外部来源的检查，要在 PR 中写出依赖和实际结果。没有配置时明确标注未运行，不能把跳过写成通过。

## 提交与 PR

1. 让一个提交解决一个可描述的问题；不要提交 `.env`、`storage/`、依赖目录、构建产物或私人记录。
2. 提交信息说明行为变化，而不是只写“update”。
3. 推送分支并创建 PR；PR 描述使用模板，写明改动、验证命令、未验证范围、数据/契约/安全影响。
4. 先处理与自己改动直接相关的 review 意见。不要强制无关作者等待，也不要在没有必要时增加新的门禁。
5. 合并前确认文档、错误状态和回滚/兼容说明与实现一致。

PR 不要求生产密钥、生产数据库、线上部署或自动发布。CI（如已启用）只应使用公开夹具和最小权限；任何外部服务测试都必须使用专门的测试目标。

## 冲突与安全

修改同一文件前先同步远端并与另一位作者协调。优先保留最新契约和已验证行为，不用删除数据、重建数据库或覆盖同事版本解决冲突。

安全问题不要开公开 issue，请按 [`SECURITY.md`](SECURITY.md) 使用 GitHub 私密漏洞报告。任何 issue、PR、日志和截图都不得包含密码、token、cookie、访问 key、真实用户数据或未公开地址。
