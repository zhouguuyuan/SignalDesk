## 改动说明

<!-- 简述这次修改解决了什么问题、用户可观察到的行为变化，以及涉及的主要文件路径。 -->

- 影响模块：<!-- 来源/adapter、主题/catalog、雷达/事件、工作流/设置、生产/内容工厂、PPT/口播/插件、API/契约、文档/CI -->
- 主要路径：

## 契约与安全检查

- [ ] 如涉及跨模块字段或表结构变化，已同步更新 `docs/implementation-contract.md`、前端类型或 Alembic 迁移。
- [ ] 未破坏主题配置单一入口（`get_pipeline_config().topic`）、SSRF 防护、预算上限、事实引用或版本乐观锁校验。
- [ ] 未提交 `.env`、`admin-password`、`instance.json`、`storage/`、数据库文件或真实凭据。

## 测试与验证

<!-- 列出实际运行的命令与结果；未运行部分（如本地无 PostgreSQL / LibreOffice / 真实模型 Key）请简要说明。 -->

```text
命令：
结果：
```
