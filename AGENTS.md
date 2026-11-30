# SignalDesk Agent Entry

## 开始前

1. 根据目标模块阅读 [`docs/customization.md`](docs/customization.md) 中对应的定制说明，复用唯一配置或注册入口，避免复制配置或旁路逻辑。
2. 涉及跨模块字段、API 返回或数据迁移时，对照 [`docs/implementation-contract.md`](docs/implementation-contract.md) 与 `backend/contracts.py`。
3. 改动后按 [`CONTRIBUTING.md`](CONTRIBUTING.md) 运行相关检查与测试，并在说明中标注实际跑过的命令与结果。

## 核心架构约束

- SignalDesk 是固定链路的模块化单体：`公开采集 → 主题筛选 → 证据研究 → 内容计划 → PPT/口播 → 可选媒体输出`。优先扩展既有协议，不另起并行流水线。
- 活动主题的唯一运行态入口是 `get_pipeline_config().topic`；`config/topic-presets.yaml` 仅作为预设输入。
- 浏览器不持有模型或服务密钥；服务端通过 `instance.json`（`0600`）或环境变量管理秘密，接口仅返回是否已配置。
- 采集只允许经 SSRF 校验的公开 HTTP(S) 来源；命令插件视为受部署者信任的本地代码，不从网页接收任意 shell 或远程下载执行。
- 禁止提交 `.env`、`admin-password`、`instance.json`、`storage/`、数据库、真实日志或凭据；安全问题走 [`SECURITY.md`](SECURITY.md)。

## 目录速查

| 修改目标 | 唯一入口 |
| --- | --- |
| 来源 / adapter | `config/sources.yaml`、`backend/collectors/` |
| 主题策略 / 类别 | `backend/pipeline/config.py`、`config/topic-presets.yaml` |
| 前端品牌 / 列 / 区块 | `frontend/src/config/`、`frontend/src/features/` |
| PPT / 口播 / 音频插件 | `backend/plugins/`、`renderer/`、`scripts/stage_fixture.py` |
| API / 跨模块契约 | `docs/implementation-contract.md`、`backend/contracts.py` |
