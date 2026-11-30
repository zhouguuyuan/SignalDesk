# 部署与升级指南

一套 SignalDesk 实例服务一个独立团队，本地开发与服务器部署共用同一套数据库迁移、配置格式与产物目录结构。默认运行不需要域名、SearXNG、通知服务或 GPU。

## 关键状态文件

初始化后，实例目录（默认仓库根目录，或 `--instance-dir` 指定路径）下会生成以下核心文件，请勿提交到版本库：

| 文件 / 目录 | 说明 | 权限建议 |
| --- | --- | --- |
| `.env` | 数据库连接、站点 URL 与兼容配置 | `0600` |
| `admin-password` | 初始管理员 `owner` 密码 | `0600`，登录后建议修改 |
| `instance.json` | 流水线运行配置与服务端密钥 | `0600`，API 不向前端返回密钥 |
| `storage/` | 上传媒体、导出产物与中间缓存 | 随业务数据定期备份 |
| PostgreSQL 数据卷 | 用户、事件、研究报告、任务与内容版本 | 升级前做逻辑备份 |

## 本地运行与调试

### Docker Compose

适合快速拉起完整环境（含 PostgreSQL + pgvector、API、Worker、Scheduler 与 Next.js 前端）：

```bash
python3 scripts/dev init
docker compose --profile app up --build -d
```

如需仅在容器中启动数据库以配合本机调试，可以使用开发覆盖配置（将数据库映射至 `127.0.0.1:55432`）：

```bash
python3 scripts/dev init
docker compose -f docker-compose.yml -f compose.dev.yml up -d --wait db
```

### 原生进程调试

适用于需要直接调试前后端代码或已有本机 PostgreSQL（含 `pgvector`）的场景（Linux / macOS，Python 3.12 + `uv` + Node.js 22）：

```bash
uv sync --frozen
npm --prefix renderer ci
npm --prefix frontend ci

uv run python scripts/dev init --instance-dir ./instance
# 在 instance/.env 中填入 SIGNALDESK_DATABASE_URL
scripts/dev setup --native --instance-dir ./instance
scripts/dev doctor --instance-dir ./instance
scripts/dev start --instance-dir ./instance
```

`--only` 参数可拆分启动服务（例如 `--only api,worker --api-port 8288` 与 `--only frontend --api-port 8288 --port 3200`）。注意：生产构建模式下，Next.js 的 `/api/*` rewrites 目标 `SIGNALDESK_API_URL` 是在 `next build` 时固化的，更改后端地址需重新构建前端。

## 服务器 HTTPS 部署（Docker Compose + Caddy）

准备一台指向好域名 DNS 并开放 `80`/`443` 端口的服务器（Docker Compose v2.24+）：

1. 拉取代码并初始化：
   ```bash
   git clone https://github.com/zhouguuyuan/SignalDesk.git
   cd SignalDesk
   python3 scripts/dev init
   ```
2. 编辑新生成的 `.env`，填入你的站点配置：
   ```dotenv
   SIGNALDESK_DOMAIN=workbench.example.org
   SIGNALDESK_PUBLIC_URL=https://workbench.example.org
   SIGNALDESK_SECURE_COOKIES=true
   SIGNALDESK_HTTP_PROXY=direct
   ```
3. 启动应用栈与 Caddy HTTPS 反向代理：
   ```bash
   docker compose -f docker-compose.yml -f compose.server.yml \
     --profile app --profile https up --build -d
   ```

`compose.server.yml` 会关闭前端容器的本机端口映射，统一由 Caddy 终止 TLS 并反代到内网 `frontend:3100`；数据库与 API 仅在容器内网通信，不暴露到公网。首次启动时，一次性 `migrate` 服务会自动完成表结构迁移、初始数据源导入与 `owner` 账号创建（幂等执行，不会覆盖已有账号或数据）。

> 如需在已有 Ubuntu 主机上通过 systemd + 共用 Caddy 进行原生共机部署，可参考 [`deploy/README.md`](../deploy/README.md)。

## 通知渠道（可选）

不配置通知也能完整使用采集、研究、内容计划与导出功能。如需启用 **ntfy** 或 **飞书** 通知，请在 `.env` 与 **工作流** 中完成渠道配置与权限验证；使用 ntfy 私有订阅与 Web Push 代理时可参考 `config/ntfy/server.example.yml` 与 [`deploy/README.md`](../deploy/README.md)。

## 升级与备份

1. 升级前先备份 PostgreSQL 数据库、`.env`、`instance.json` 及 `storage/` 目录。
2. 更新代码或重建镜像：
   - **Compose 部署**：重新执行 `up --build -d`，`migrate` 服务会自动运行 `alembic upgrade head`。
   - **原生部署**：拉取代码后执行：
     ```bash
     SIGNALDESK_ENV_FILE=./instance/.env SIGNALDESK_INSTANCE_DIR=./instance \
       uv run alembic upgrade head
     ```
3. 升级完成后重启对应服务并验证登录、任务队列与导出下载（切勿使用 `docker compose down -v`，否则会清空数据卷）。
