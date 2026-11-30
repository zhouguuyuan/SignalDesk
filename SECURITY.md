# 安全策略

如果你发现了 SignalDesk 的安全漏洞，请通过 GitHub 的 [Private vulnerability reporting](https://github.com/zhouguuyuan/SignalDesk/security/advisories/new) 私密提交，切勿在公开 Issue、PR 或讨论中披露未修复的漏洞细节或敏感凭据。

## 报告建议包含的信息

- 受影响的版本、提交或文件路径；
- 最小复现步骤与前置条件；
- 实际行为、预期影响范围及可行的修复建议；
- 脱敏后的日志或请求示例（请使用占位符替换任何 token、密码、cookie、数据库连接串或私人地址）。

如漏洞报告涉及已泄露的密钥，请先立即在对应上游服务吊销或轮换该密钥。

## 安全设计基线

- **凭据隔离**：`.env`、`admin-password`、`instance.json` 与 `storage/` 均属于本地敏感运行数据；浏览器不持有模型或数据库密钥，所有写操作均需经过会话 Cookie 与 `X-CSRF-Token` 校验。
- **采集边界**：仅允许经 DNS/协议/重定向校验的公开 HTTP(S) 信源，防止 SSRF 访问内网地址。
- **外部输入与插件**：外部文章、模型返回与上传文件均按不可信数据处理，导出前会重新校验事实引用与路径边界；命令行插件被视为部署者受信任的本机代码，不开放网页上传或远程下载执行。
