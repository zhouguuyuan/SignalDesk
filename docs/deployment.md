# Deployment and Upgrade Guide

Each SignalDesk instance serves one independent team. Local development and server deployments share the same database migrations, configuration format, and artifact directory layout. The default runtime does not need a domain, SearXNG, a notification service, or a GPU.

## Scenarios and preflight

| Scenario | Recommended approach | Exposure boundary |
| --- | --- | --- |
| Quick local use | Compose app profile | Loopback port 3100 only (configurable) |
| SSH server without a domain | The same Compose stack + an SSH tunnel | No public HTTP |
| Team server with a domain | compose.server.yml + Caddy/TLS | Only 80/443 public; database/API on the internal network |
| Host without systemd | Existing Docker Engine + Compose, or native foreground processes | No implicit services installed; owned by the existing supervisor |
| Several teams on one host | Separate projects, instance directories, and frontend ports | Separate volumes, networks, and account configuration |

Initialization still uses `scripts/dev init`; it does not reimplement key generation or overwrite existing credentials. A read-only preflight is also available:

```sh
python3 scripts/deploy.py doctor --instance-dir /absolute/instance
```

It checks the private `.env`, the Compose configuration, and the Docker daemon. It does not print the expanded configuration and does not start or stop services. Success only means the preflight passed; it is not acceptance of the API, worker, models, or artifacts. The API now has a database health check and the frontend starts only after `service_healthy`; container logs are rotated uniformly (10 MiB per file, 3 files kept). A container process that exited or is merely active is no longer treated as a substitute for API readiness.

Administrators can view the version, migrations, queue, and disk under "Settings → Deployment and system". Without a heartbeat producer, the worker and scheduler are explicitly shown as unknown; liveness cannot be inferred from a non-empty queue or a healthy API. Backup recovery likewise stays unverified until an operator actually restores it on a separate instance and checks the artifacts.

## Key state files

After initialization, the following core files are created in the instance directory (the repository root by default, or the path given with `--instance-dir`). Do not commit them:

| File / directory | Description | Recommended permissions |
| --- | --- | --- |
| `.env` | Database connection, site URL, and compatibility settings | `0600` |
| `admin-password` | Password for the initial administrator `owner` | `0600`; change it after signing in |
| `instance.json` | Pipeline runtime configuration and server-side secrets | `0600`; the API never returns secrets to the frontend |
| `storage/` | Uploaded media, exported artifacts, and intermediate caches | Back up regularly with the business data |
| PostgreSQL data volume | Users, events, research reports, jobs, and content versions | Take a logical backup before upgrading |

## Local running and debugging

### Docker Compose

Use this to bring up the full environment quickly (PostgreSQL + pgvector, API, worker, scheduler, and the Next.js frontend):

```bash
python3 scripts/dev init
docker compose --profile app up --build -d
```

To start only the database in a container for local debugging, use the development override (which maps the database to `127.0.0.1:55432`):

```bash
python3 scripts/dev init
docker compose -f docker-compose.yml -f compose.dev.yml up -d --wait db
```

### Native process debugging

For debugging frontend and backend code directly, or when you already have a local PostgreSQL with `pgvector` (Linux / macOS, Python 3.12 + `uv` + Node.js 22):

```bash
uv sync --frozen
npm --prefix renderer ci
npm --prefix frontend ci

uv run python scripts/dev init --instance-dir ./instance
# Set SIGNALDESK_DATABASE_URL in instance/.env
scripts/dev setup --native --instance-dir ./instance
scripts/dev doctor --instance-dir ./instance
scripts/dev start --instance-dir ./instance
```

`--only` starts a subset of services (for example `--only api,worker --api-port 8288` and `--only frontend --api-port 8288 --port 3200`). Note: in production build mode, the `SIGNALDESK_API_URL` target of the Next.js `/api/*` rewrites is fixed at `next build` time; changing the backend address requires rebuilding the frontend.

## Server HTTPS deployment (Docker Compose + Caddy)

Prepare a server whose domain DNS already points to it and that has ports `80`/`443` open (Docker Compose v2.24+):

1. Fetch the code and initialize:
   ```bash
   git clone https://github.com/zhouguuyuan/SignalDesk.git
   cd SignalDesk
   python3 scripts/dev init
   ```
2. Edit the newly generated `.env` and fill in your site settings:
   ```dotenv
   SIGNALDESK_DOMAIN=workbench.example.org
   SIGNALDESK_PUBLIC_URL=https://workbench.example.org
   SIGNALDESK_SECURE_COOKIES=true
   SIGNALDESK_HTTP_PROXY=direct
   ```
3. Start the application stack and the Caddy HTTPS reverse proxy:
   ```bash
   docker compose -f docker-compose.yml -f compose.server.yml \
     --profile app --profile https up --build -d
   ```

`compose.server.yml` removes the frontend container's local port mapping; Caddy terminates TLS and proxies to the internal `frontend:3100`. The database and API communicate only on the container network and are not exposed publicly. On first start, the one-off `migrate` service applies schema migrations, imports the initial sources, and creates the `owner` account (idempotent; it does not overwrite existing accounts or data).

> For a native shared-host deployment on an existing Ubuntu host with systemd and a shared Caddy, see [`deploy/README.md`](../deploy/README.md).

## No domain, multiple instances, and low-memory hosts

Without a domain, keep the default loopback frontend and do not use the server/HTTPS override: run `ssh -N -L 13100:127.0.0.1:3100 user@server` locally and open `http://127.0.0.1:13100/`. The site URL/cookie settings must match how the site is actually accessed; never expose plaintext HTTP carrying sign-in state to the public internet.

For multiple instances, set both the Compose project and the instance directory, and use a different `SIGNALDESK_HTTP_PORT` for each:

```sh
python3 scripts/dev init --instance-dir /absolute/team-b
SIGNALDESK_INSTANCE_DIR=/absolute/team-b SIGNALDESK_HTTP_PORT=3200 \
  docker compose --env-file /absolute/team-b/.env -p team-b --profile app up --build -d
python3 scripts/deploy.py doctor --instance-dir /absolute/team-b --project team-b
```

The project isolates database volumes and networks; instance configuration and storage are not shared. The API and database do not map host ports. Several HTTPS projects on one host cannot all claim 80/443; an existing shared reverse proxy must assign domains explicitly. This project does not take over the firewall or any other Caddy.

On a low-memory VPS, measure `free -m; uptime; df -h` first. Do not build Next/Python images while application processes are under pressure; build the same version on a machine with spare resources and feed it into the existing deployment process. Keep a single worker/scheduler instance and lower concurrency/collection frequency through configuration so that several schedulers do not trigger duplicates. No unmeasured minimum RAM or throughput promise is made. Notifications, embedding models, and optional media tools are not required for a basic start.

## Consistent backups and separate recovery

Before a backup, wait for in-flight jobs to finish and stop all application writers while keeping `db` running. Service names and the project must match those used at startup. The CLI does not stop services behind your back:

```sh
# Regular app stack; if feishu/Caddy are enabled, stop them with the matching profile too
# The environment and -p must match this instance
SIGNALDESK_INSTANCE_DIR=/absolute/instance docker compose --env-file /absolute/instance/.env \
  --profile app stop api worker scheduler frontend
python3 scripts/deploy.py backup --instance-dir /absolute/instance --output /absolute/new-backup
```

Add `--project` for multiple instances. The command exits non-zero, and nothing is recorded as a successful backup, if an application is still running, the dump fails, or the output directory already exists; partial files are kept for troubleshooting. The output directory is 0700 and files are 0600. It contains a custom-format database dump and an archive of configuration/artifacts, **includes credentials, and must not be shared or committed**. A successful backup is not a verified restore. Native deployments keep using their own PostgreSQL `pg_dump -Fc` and back up the same configuration/artifacts after stopping writes; this script manages Compose backups only and does not guess at native databases.

Practice recovery in a **new empty instance directory with a new Compose project and volumes**. Do not overwrite production and do not run migrate first:

1. Create a new empty directory and extract `instance.tar.gz` safely with Python 3.12+ `tarfile.extractall(..., filter='data')`. Do not use tar extraction without path restrictions and do not run scripts from the archive. Check the restored `.env`, instance paths, ports, and public URL, and keep permissions at 0600.
2. Point `SIGNALDESK_INSTANCE_DIR` at the new directory, use a new `-p recovery-test`, and run only `up -d --wait db`.
3. Import the dump into the empty database through stdin:
   ```sh
   docker compose --env-file /absolute/restored/.env -p recovery-test \
     exec -T db pg_restore -U signaldesk -d signaldesk --no-owner --exit-on-error --single-transaction \
     < /absolute/new-backup/database.dump
   ```
   Do not use `--clean` to overwrite existing data; on failure the whole transaction rolls back. Check the database connection, volumes, and project first.
4. Choose a code/image version compatible with the backup, then start the app and let the single migrate service apply required migrations. Check owner sign-in, migrations, the queue, and downloads of representative old artifacts; do not call models to pass off as restore verification. After confirming, end the drill and clean up only the containers you created; do not delete the original volumes by mistake.

To roll back code, stop the application first, switch to the retained old image or a clean source revision, then start and recheck. If the database is incompatible, do not run `alembic downgrade` automatically; restore the backup on a separate instance and switch over through the formal migration process. If an upgrade migration fails, keep the logs and backups; do not work around it by dropping and rebuilding the database. Uninstall with `down` for the correct project, **without -v**, keeping the data volumes and instance directory.

See [Docker Compose depends_on and healthcheck](https://docs.docker.com/reference/compose-file/services/#depends_on). The deployment uses health dependencies and the existing migration producer without introducing another orchestration platform.

## Notification channels (optional)

Collection, research, content planning, and export all work without notifications. To enable **ntfy** or **Feishu** notifications, configure the channel and verify permissions in `.env` and **Workflow**. For private ntfy subscriptions and the Web Push proxy, see `config/ntfy/server.example.yml` and [`deploy/README.md`](../deploy/README.md).

## Upgrades and backups

1. Before upgrading, back up the PostgreSQL database, `.env`, `instance.json`, and the `storage/` directory.
2. Update the code or rebuild the images:
   - **Compose deployment**: run `up --build -d` again; the `migrate` service runs `alembic upgrade head` automatically.
   - **Native deployment**: after pulling the code, run:
     ```bash
     SIGNALDESK_ENV_FILE=./instance/.env SIGNALDESK_INSTANCE_DIR=./instance \
       uv run alembic upgrade head
     ```
3. After the upgrade, restart the affected services and verify sign-in, the job queue, and export downloads (never use `docker compose down -v`, which wipes the data volumes).

The English-copy migration updates only unchanged names and descriptions on the original built-in tag IDs. Administrator edits, custom tag identities, multilingual matching aliases, weights, blocks, and feedback are preserved. Its downgrade likewise reverses only still-default copy; follow the rollback precautions above rather than downgrading a live database automatically.
