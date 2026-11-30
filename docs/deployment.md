# 部署与升级

一套 SignalDesk 部署对应一个团队；不是共享数据库的 SaaS 多租户服务。本机与服务器使用相同模型、迁移、配置和工件格式。默认不需要域名、搜索服务、通知、TTS 或 GPU。

## 本机路线

[README](../README.md) 提供 Docker 和原生两条最短路径。`scripts/dev init` 只补缺文件，生成内部数据库密码与管理员初始密码；不要用示例覆盖已有 `.env`。API key 在登录后由工作流页面保存。

| 文件 | 用途 | 保护方式 |
| --- | --- | --- |
| `.env` 或 `INSTANCE_DIR/.env` | 内部连接、部署地址、兼容设置 | 0600，不提交 |
| `admin-password` | 本次实例创建 owner 的初始密码 | 0600，仅本机；已有 owner 不重置 |
| `instance.json` | 公开运行配置与服务端秘密引用 | 0600，原子保存，API 不返回秘密 |
| `storage/` | 工件、上传、运行数据 | 不进 Git；备份时按业务数据保护 |
| PostgreSQL 数据卷/数据库 | 用户、报告、任务和内容版本 | 不删除卷来解决升级问题 |

初始密码不是注册码。邀请码默认关闭；启用方法见 [定制指南](customization.md#凭指定密钥注册独立账号)。长期使用应由管理员显式修改初始密码，不自动轮换已有实例账号。

### 原生依赖与调试

Linux/macOS 需要 Python 3.12、uv、Node.js 22、npm、PostgreSQL 和 pgvector。LibreOffice/Poppler 用于实际页面预览；FFmpeg/ffprobe 用于视频与媒体。只导出脚本不需要 renderer 或媒体工具。

```bash
uv sync --frozen
npm --prefix renderer ci
npm --prefix frontend ci
uv run python scripts/dev init --instance-dir ./instance
# 配置生成的 instance/.env 中的已有数据库 URL
scripts/dev setup --native --instance-dir ./instance
scripts/dev doctor --instance-dir ./instance
scripts/dev start --instance-dir ./instance
```

`--native` 明确跳过 Docker 和依赖安装。已有本机 PostgreSQL 即使使用 55432 端口，也不会因为这个选项被强制替换成 Compose 数据库。迁移只对配置的目标执行，执行前确认该 URL 的授权与备份。

`start --only api,worker` / `--only frontend` 支持分开调试；`--api-port` 同时设置 Next 开发代理目标。生产 Next rewrites 是**构建时**值，不能靠运行时改环境变量切换上游。

### Compose 开发覆盖

```bash
python3 scripts/dev init
docker compose -f docker-compose.yml -f compose.dev.yml up -d --wait db
```

仅开发覆盖把数据库映射到 `127.0.0.1:55432`、API 映射到 loopback。基础 Compose 使用 bridge 服务 DNS，不假定宿主有代理、不采用 host network。需要自行代理时明确配置，不把本机代理地址复制到服务器。

## 服务器网站：HTTPS 与内网后端

准备域名 DNS 指向已授权服务器，开放 80/443，安装 Compose v2.24+。不要把现有本机开发实例或验收数据库当生产目标直接覆盖。

1. clone 仓库，运行 `python3 scripts/dev init`。
2. 在新生成的受限 `.env` 中设置：
   ```dotenv
   SIGNALDESK_DOMAIN=workbench.example.org
   SIGNALDESK_PUBLIC_URL=https://workbench.example.org
   SIGNALDESK_SECURE_COOKIES=true
   SIGNALDESK_HTTP_PROXY=direct
   ```
   域名是示例，需要换成自己的；不在代码里写私人地址。保留独立账号模式，注册保持关闭，除非管理员明确授权。
3. 启动同一套应用与 HTTPS 代理：
   ```bash
   docker compose -f docker-compose.yml -f compose.server.yml \
     --profile app --profile https up --build -d
   ```
4. 从自己的域名登录；核对 HTTPS、cookie、CSRF、上传大小和 worker 任务。Caddy 反代到 `frontend:3100`，前端构建代理到 `api:8188`；数据库/API 不直接映射公网。
5. 首次迁移/seed/owner 创建由一次性 migrate 服务执行；它只依赖数据库健康，不与 API 形成循环。已有 owner、配置和数据不覆盖。

Caddy 状态保存在独立数据卷；`compose.server.yml` 清除前端本机端口映射，只由代理对外提供入口。域名、证书签发、TLS、云防火墙和服务器运行需在自己的目标环境实测；本轮未上线任何现有服务器。

## 通知不是默认部署依赖

不开通知也能完成采集、认领、研究和内容导出。启用 ntfy / 飞书时，再配置目标、身份与实际手机测试。ntfy 的只读订阅、deny-all 与登录适配见 [`deploy/README.md`](../deploy/README.md)；不要把其历史专用部署脚本当本项目通用首启入口。

通知门槛仍包括主题、兴趣、分数覆盖和可信度；事件数量不等于应发推送数量。停用通知同时影响生产排队与发送前复核，不追发全部历史。

## 升级、回退和备份

1. 备份数据库、实例受限配置和所需工件；备份本身含秘密/业务内容，应加密并限制访问。不要把备份放进 PR。
2. 阅读迁移与兼容说明，再更新代码/镜像。Compose 重建时由 migrate 执行 `alembic upgrade head`；原生执行：
   ```bash
   SIGNALDESK_ENV_FILE=./instance/.env SIGNALDESK_INSTANCE_DIR=./instance \
     uv run alembic upgrade head
   ```
3. 仅重启相关服务，实际验证登录、队列与下载；不要因“进程在线”就宣称内容链路正常。
4. 回退代码可保留兼容新增列；结构 downgrade 需单独授权、备份和验证，不自动删标签、投票、内容版本或数据卷。`docker compose down -v` 会删除数据，不是日常排障命令。

旧实例没有 `instance.json` 时只做 env/`models.yaml` 兼容映射，不在读取时偷偷创建新配置。管理员保存工作流设置后，实例配置成为唯一真相。计费模式、预算、未知价格与网关预检不会因升级被取消。

## 本轮已测 / 未测

- 已使用隔离 schema、独立实例与真实原生 API/Worker/前端做 localhost 验收；模型/来源质量不由离线夹具代替。
- Compose 模板/变量与拓扑做静态检查。Docker daemon 权限不足，容器构建/启动未实跑，不通过 sudo、改用户组或其他会话绕过。
- 未部署生产网站、未轮换线上密码、未开放线上注册、未发手机测试通知。
- Presenton 实服务、外部模型推理、实际 TTS 质量与其他操作系统保持未验证。
