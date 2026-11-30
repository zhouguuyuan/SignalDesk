# AMI 共机原生部署

本目录用于在已有网站服务器上运行独立 AMI，不替换其他站点，不依赖 Docker。模板不包含真实域名、公网主机、密钥或私有验收记录；部署者必须显式提供自己的环境值。

这些原生脚本针对 x86_64 / Ubuntu 26.04 / PostgreSQL 18 的既有共机布局，不是任意服务器的一键安装器。开源整理只验证源码、模板与离线测试，没有执行新主机部署；正式操作前必须阅读脚本和本机前置条件。日常开发优先使用根目录 README 的本地路线。

## 入口和访问范围

- `SIGNALDESK_AMI_HOST`：私有工作台主机名。
- `SIGNALDESK_NTFY_HOST`：私有通知主机名。
- `SIGNALDESK_PUBLIC_HOST`：共享 Caddy 中原有公共站点主机名，仅用于激活前的保留配置检查。
- `SIGNALDESK_PUBLIC_UPSTREAM`：可选的共享 Caddy 公共上游，默认 `127.0.0.1:3001`，仅用于激活前的字节检查。
- `SIGNALDESK_GATEWAY_HOST`：模型网关 SSH 主机名，写入 root-only `/etc/ami/gateway.env`，不提交到仓库。
- `SIGNALDESK_PUBLIC_SERVICE`、`SIGNALDESK_PUBLIC_HEALTH_URL`：可选的原站服务名和健康地址，用于安装前后核对；不假定原站的服务名或业务 API。

AMI 支持旧团队密钥登录和凭指定密钥邀请注册两种模式；注册默认关闭。需要独立计票时，按[邀请注册启用步骤](../docs/customization.md#凭指定密钥注册独立账号)配置服务端 Argon2 注册码哈希，并关闭仅密钥模式。注册用户固定为 editor，之后工作台和通知中心均使用各自用户名/密码；注册码不能兼作管理员登录密码。新版 `ntfy.caddy` 的 `/_key/login` 转向固定模式适配器，升级须同步发布并验证 Caddy 配置后再授权 reload，不能只更新工作台。

内部 ntfy 保持 deny-all，不开放匿名通知资源；程序和网页代理使用不同的最小权限令牌。Web Push 只允许已登录同源 Session、精确 Origin、`Sec-Fetch-Site: same-origin` 和原生 JSON/text/plain 请求；ntfy 原生账号/token API 和其他写接口继续拒绝。首次安装脚本仍初始化旧仅密钥模式，不要用 `activate-key-only.py` 重跑已有账号模式的升级。

共享密钥模式不能识别团队成员或区分操作归属。任何密钥均不保存在本文件、源码、命令参数或日志中。旧密钥模式验收由运维者在本地工具的标准输入中提供密钥，并通过 `SIGNALDESK_ACCESS_KEY` 显式传给测试；邀请注册测试仅用隔离数据库及测试注册码，不使用生产秘密。不要从会话、聊天记录或脚本输出中提取密钥。

## 首次安装顺序

1. 确认目标主机、资源和授权。运行 `scripts/provision_ami_host.sh` 前，先阅读其前置条件；它只创建 AMI 专属目录、运行时和资源限制，不覆盖同名用户工作。
2. 本机构建并打包：
   ```bash
   NEXT_TELEMETRY_DISABLED=1 NODE_OPTIONS=--max-old-space-size=2048 SIGNALDESK_API_URL=http://127.0.0.1:8188 npm --prefix frontend run build
   .venv/bin/python scripts/package_ami_release.py storage/releases/本次发布标识
   ```
   打包工具只复制允许的源码、锁定依赖和 Next standalone 运行文件，不传 `.env`、测试数据或完整开发环境。
3. 通过授权 SSH 上传到 `/opt/ami/releases/<release>`。远端安装独立 Node、uv、固定版本 ntfy 和应用运行时；外部二进制应在独立空目录下载，并按其官方完整性信息核验。
4. `deploy/install-runtime.sh <release>` 安装锁定的 Python 依赖，不替换系统 Python。脚本不读取本机代理配置，远端联网必须由运维者单独授权。
5. 在本机用已验证的 ntfy 可执行文件生成首次部署材料：
   ```bash
   .venv/bin/python scripts/create_deployment_credentials.py --ntfy /path/to/ntfy --output storage/private/bootstrap.json
   ```
   工具通过隐藏交互输入或 `SIGNALDESK_ACCESS_KEY` 读取访问密钥，不读取会话，不打印原文，只排他新建 0600 JSON。它不联网、不配置服务。将该私密文件通过已授权通道放到目标主机 `/root/ami-backups/<release>/bootstrap.json`，不要放入源码发布包；设置 `SIGNALDESK_PUBLIC_URL=https://ami.example.com` 和 `SIGNALDESK_NTFY_PUBLIC_URL=https://ntfy.example.com/signaldesk` 供初始化读取；后者是浏览器地址，不能用内部发布地址替代。初始化 JSON、env 和备份均应为 root-only。
6. `deploy/install-services.sh <release>` 安装专属数据库、资源 slice 和内部服务。初始化脚本不会删除已有用户、数据库或产物；失败后只修复已受影响步骤，不盲目整套重跑。
7. 创建 `/etc/ami/gateway.env`（权限 0600），至少包含 `SIGNALDESK_GATEWAY_HOST=...`，并确认 SSH known_hosts 已由管理员核验。启用 `ami-gateway-tunnel.service` 后，模型请求仍须通过应用的计划/权限预检。
8. 激活共享 Caddy 前设置域名环境变量：
   ```bash
   export SIGNALDESK_AMI_HOST=ami.example.com
   export SIGNALDESK_NTFY_HOST=ntfy.example.com
   export SIGNALDESK_PUBLIC_HOST=www.example.com
   # 如公共站点不是默认 loopback 上游，再显式设置其 Caddy upstream。
   export SIGNALDESK_PUBLIC_UPSTREAM=127.0.0.1:3001
   .venv/bin/python deploy/activate-first.py <release>
   ```
   激活工具将 AMI 片段渲染到专属目录，先校验候选共享配置，再 reload；不会覆盖公共站点。通知片段由仅密钥收尾工具以同样的 `SIGNALDESK_NTFY_HOST` 渲染。
9. DNS/TLS 前置条件满足后，在发布目录执行 `.venv/bin/python deploy/activate-key-only.py`，设置私有通知代理并关闭原生账号入口。当前源码的 `web` 已是仅密钥界面，不需要额外 `web-key` 目录；该目录仅供历史迁移使用。工具只用于首次收尾，不要对已有在线环境整套重跑。不要把示例域名当作真实配置，也不要反复为未解析的站点申请证书。
10. 模型、权限、单事件和资源检查通过后，才单独启动 Worker/Scheduler。目录健康或进程 active 不代表推理、通知或手机送达已验收。

## 维护与验证

- `/opt/ami/current`：当前版本；`/opt/ami/releases/`：发布代码。
- `/var/lib/ami/storage`：素材和录制；`/var/lib/ami/ntfy`：通知缓存和账号库。
- `/etc/ami/ami.env`：应用运行配置，root 0600，不输出其内容。
- `/etc/caddy/sites-enabled/`：AMI 自有站点片段；共享主站配置只通过 import 保留。
- `/root/ami-backups/<release>`：配置和初始化材料的受限备份。

常规检查：

```bash
systemctl is-active caddy ami-api ami-frontend ami-ntfy
systemctl show ami.slice -p MemoryCurrent -p MemoryPeak -p MemorySwapCurrent -p CPUUsageNSec
journalctl -u ami-worker --since '10 minutes ago' --no-pager
```

应用依赖本机 SSH 网关；隧道中断时任务应保持失败或等待，不转付费接口、不删除已生成内容。资源预算是限制而非容量证明，OOM、通知未送达和缺少模型能力都必须保持为未验收状态。

## Web Push

管理员在目标主机执行 `.venv/bin/python deploy/configure-webpush.py --backup-dir <受限备份目录>`，通过 stdin JSON 提供已授权的 `contact_email`。设置 `SIGNALDESK_NTFY_PUBLIC_URL=https://ntfy.example.com` 或带 `/signaldesk` 的网页链接；脚本提取 HTTPS origin 后检查 ntfy 的现有 deny-all、仅密钥和只读 ACL，站点必须精确匹配。已有完整 VAPID 密钥只复用，部分缺失时停止，不自动轮换。私钥、联系邮箱和程序令牌不进入前端。

原生 ntfy 的 manifest 需要带 Session 才能加载；Caddy 只对少数已授权文档路径调用适配，清单、图标、消息和 Web Push 写请求仍全部经过会话及 Origin 检查。后台通知开关只有设备已授予通知权限后才出现；自动化浏览器没有权限时不得声称真机锁屏送达成功。

## 回退

只撤销本次 AMI 自有路由、服务或 current 链接；重新校验 Caddy 后 reload，不重启或覆盖其他站点。保留数据库、storage 和故障日志，不删除数据目录、不 drop 库、不自动 swapoff，也不重复轮换 VAPID。
