# 部署与升级指南

一套 SignalDesk 实例服务一个独立团队，本地开发与服务器部署共用同一套数据库迁移、配置格式与产物目录结构。默认运行不需要域名、SearXNG、通知服务或 GPU。

## 场景与预检

| 场景 | 推荐方式 | 暴露边界 |
| --- | --- | --- |
| 本机快速使用 | Compose app profile | 仅 loopback 3100（可配置） |
| 无域名的 SSH 服务器 | 同一 Compose 栈 + SSH 隧道 | 不开放公网 HTTP |
| 有域名的团队服务器 | compose.server.yml + Caddy/TLS | 只公开80/443；数据库/API内网 |
| 无 systemd 的主机 | 既有 Docker Engine + Compose，或原生前台进程 | 不另装隐式服务；由既有 supervisor 持有 |
| 多团队并存 | 不同 project、实例目录、前端端口 | 独立卷、网络、账号配置 |

初始化沿用 `scripts/dev init`，不重复实现密钥生成、不覆盖既有凭据。新增只读预检：

```sh
python3 scripts/deploy.py doctor --instance-dir /absolute/instance
```

检查私有 `.env`、Compose 配置和 Docker daemon；不回显展开后的配置，不启停服务。成功只代表预检，不代表 API、worker、模型或产物验收。API 现在有数据库健康检查，frontend 等待 `service_healthy` 后启动；容器日志统一轮转（单文件10MiB、保留3份）。容器进程退出/active 不再作为 API ready 的替代。

管理员在“设置 → 部署与系统”查看版本、迁移、队列与磁盘。没有 heartbeat producer 时 Worker/Scheduler 明确显示未知，不能由队列非空或 API 正常推断存活。备份恢复也保持未验证，直到操作者在独立实例实际恢复并核对工件。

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

含 `web/server.js` 的原生发布包会显示 `native` 部署模式，维护面板提供原生健康检查、systemd 状态和日志命令，不会套用 Docker 命令。`scripts/deploy.py` 的预检和备份面向 Compose，不适用于该原生布局。升级现有原生实例时保留生产 env、数据库和 storage，构建新的 release 后切换 `current`；不要重跑首次账号、路由或通知初始化。

## 无域名、多实例与小内存主机

无域名时沿用默认 loopback frontend，不使用 server/https override：本地执行 `ssh -N -L 13100:127.0.0.1:3100 user@server`，访问 `http://127.0.0.1:13100/`。站点 URL/cookie 与实际访问方式必须一致；不要将携带登录态的明文 HTTP 暴露公网。

多实例需同时指定 Compose project 和实例目录，并设置不同 `SIGNALDESK_HTTP_PORT`：

```sh
python3 scripts/dev init --instance-dir /absolute/team-b
SIGNALDESK_INSTANCE_DIR=/absolute/team-b SIGNALDESK_HTTP_PORT=3200 \
  docker compose --env-file /absolute/team-b/.env -p team-b --profile app up --build -d
python3 scripts/deploy.py doctor --instance-dir /absolute/team-b --project team-b
```

project 会隔离数据库卷/网络；不共用实例配置或 storage。API/DB 不映射宿主端口。一个主机上的多个 HTTPS 项目不能都抢占80/443，需由既有统一反代显式分配域名；本项目不会接管防火墙或其他 Caddy。

小内存 VPS 首先测量 `free -m; uptime; df -h`。不要在业务进程承压时运行 Next/Python 镜像构建；先在有资源的机器构建同一版本镜像再传入已有部署流程。保持单个 Worker/Scheduler 实例，按配置降低并发/采集频率，避免多个 scheduler 重复触发。不凭空给出未测量的最小 RAM 或吞吐承诺。通知、向量模型和可选媒体工具不是基础启动必选项。

## 一致备份与独立恢复

备份前等待在途任务结束，停止所有应用写入者，保留 db；服务名和 project 必须与启动时一致。CLI 不会偷偷替你停止服务：

```sh
# 普通 app 栈；若启用了 feishu/Caddy，也应使用对应 profile 停止它们
# 环境和 -p 必须沿用本实例
SIGNALDESK_INSTANCE_DIR=/absolute/instance docker compose --env-file /absolute/instance/.env \
  --profile app stop api worker scheduler frontend
python3 scripts/deploy.py backup --instance-dir /absolute/instance --output /absolute/new-backup
```

多实例另加 `--project`。若仍有应用运行、dump失败或输出目录已存在则非零退出，不记作备份成功；partial 文件保留排障。输出目录0700、文件0600，包含数据库 custom dump 和配置/工件压缩包，**含凭据，不可分享/提交**。备份成功不等于已恢复验证。原生部署沿用自己的 PostgreSQL `pg_dump -Fc`，停止写入后备份同一配置/工件；此脚本只管理 Compose 备份，不猜原生数据库。

恢复必须在**新的空实例目录和新的 Compose project/卷**演练，不覆盖生产、不先跑 migrate：

1. 创建新空目录；用 Python 3.12+ 的 `tarfile.extractall(..., filter='data')` 安全提取 `instance.tar.gz`，不要使用不限制路径的 tar 提取，也不要执行包内脚本。核对恢复后的 `.env`、实例路径、端口和 public URL，保持0600。
2. 设 `SIGNALDESK_INSTANCE_DIR` 指向新目录，使用新的 `-p recovery-test`，仅 `up -d --wait db`。
3. 将 dump 经 stdin 导入空数据库：
   ```sh
   docker compose --env-file /absolute/restored/.env -p recovery-test \
     exec -T db pg_restore -U signaldesk -d signaldesk --no-owner --exit-on-error --single-transaction \
     < /absolute/new-backup/database.dump
   ```
   不使用 `--clean` 覆盖既有数据；失败整事务回滚。数据库连接、卷和 project 必须先核对。
4. 选择与备份兼容的代码/镜像版本，再启动 app，让唯一 migrate 服务执行必要迁移。检查 owner 登录、迁移、队列、代表性旧工件下载；不调用模型来冒充恢复验证。确认后结束演练，仅清理自己创建的容器；不要误删原卷。

代码回滚先停止应用，切换保留的旧镜像或干净源码 revision，再启动并复核；若数据库不兼容，不自动执行 `alembic downgrade`，在独立实例恢复备份并按正式迁移流程切换。升级迁移失败时保留日志/备份，不用删库重建解围。卸载用正确 project 的 `down`，**不加 -v**，保留数据卷和实例目录。

参考 [Docker Compose depends_on 与 healthcheck](https://docs.docker.com/reference/compose-file/services/#depends_on)；采用健康依赖和既有迁移 producer，不引入额外编排平台。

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
