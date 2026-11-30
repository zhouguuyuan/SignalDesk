# SignalDesk agent entry

## 先从这里开始

1. 先读 [`README.md`](README.md) 的“我要改什么”，定位用户可见模块；完成条件是你能写出输入、输出和验证命令。
2. 再读 [`docs/customization.md`](docs/customization.md) 对应的修改卡；它是唯一的改动入口，避免凭目录猜协议。
3. 涉及跨模块数据、API、主题或插件时，先对照 [`docs/implementation-contract.md`](docs/implementation-contract.md)；完成条件是契约、调用方和测试范围一致。
4. 提交前按 [`CONTRIBUTING.md`](CONTRIBUTING.md) 记录实际测试和未测范围；完成条件是 PR 能让另一位 agent 复现你的验证。

## 项目边界

- SignalDesk 是固定链路的模块化单体：公开信息采集 → 主题筛选 → 研究 → 内容计划 → PPT/口播 → 可选媒体输出。优先改现有模块协议，不另造第二条流水线。
- 活动主题的运行态唯一来源是 `get_pipeline_config().topic`；预设只是可选输入，不是第二套运行配置。
- 浏览器不保存模型/API 密钥；后端返回“是否已配置”即可。事实、来源 excerpt、预算、认领和内容版本由宿主负责，插件不能越界。
- 采集只使用经校验的公开来源；插件和命令是部署者信任的代码，不是安全沙箱，也不从网页输入任意 shell。
- 不提交 `.env`、`storage/`、数据库、会话、真实用户数据、凭据、私人地址或生产验收记录；安全问题走 `SECURITY.md` 的私密渠道。

## 目录导航

| 要改的东西 | 唯一入口 |
| --- | --- |
| 来源/adapter | `config/sources.yaml`、`backend/collectors/`、`docs/customization.md` 的来源卡 |
| 主题策略/类别 | `backend/pipeline/config.py`、`config/topic-presets.yaml`、主题测试 |
| 工作台品牌/列/区块 | `frontend/src/config/`、`frontend/src/features/`、对应 E2E |
| PPT/口播/音频插件 | `backend/plugins/`、`renderer/`、`scripts/stage_fixture.py`、插件测试 |
| API 或跨模块字段 | `docs/implementation-contract.md` 与对应类型/测试 |

不确定改哪里时，回到 `docs/customization.md`，不要复制一份配置、导航或契约。最后一个动作是运行该模块卡列出的最小验证，并把命令原样写进 PR。
