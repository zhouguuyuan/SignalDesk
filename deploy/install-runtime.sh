#!/usr/bin/env bash
# Install runtime dependencies in the prepared SignalDesk directory without switching current or exposing the site.
set -euo pipefail
release="${1:?Provide the uploaded release identifier}"
[[ "$release" =~ ^[0-9]{8}T[0-9]{6}Z$ ]] || exit 1
root="/opt/ami/releases/$release"
[[ $(id -u) == 0 && -f "$root/uv.lock" && -x /opt/ami/runtime/bin/uv ]] || exit 1
[[ ! -e "$root/.venv" ]] || { printf 'The virtual environment already exists; inspect resume state first\n' >&2; exit 1; }
printf '== Resources before runtime installation ==\n'
free -m; uptime; df -h /
ps -eo pid,comm,rss,pcpu --sort=-rss | python3 -I -c 'import sys; print("".join(sys.stdin.readlines()[:8]))'
export PATH=/opt/ami/runtime/node/bin:/opt/ami/runtime/bin:/usr/sbin:/usr/bin:/sbin:/bin
export UV_PYTHON_INSTALL_DIR=/opt/ami/runtime/python UV_CACHE_DIR=/opt/ami/runtime/cache/uv UV_HTTP_TIMEOUT=90
export npm_config_jobs=1 npm_config_audit=false npm_config_fund=false
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy
uv python install 3.12.15 --no-progress
python_path=$(uv python find 3.12.15 --managed-python)
cd "$root"
nice -n 10 uv sync --frozen --no-dev --python "$python_path" --no-progress
NODE_OPTIONS=--max-old-space-size=128 nice -n 10 npm --prefix renderer ci --omit=dev --no-audit --no-fund
# Private data directories remain owned by ami; the service must not write release code.
runuser -u ami -- "$root/.venv/bin/python" -c 'import sys, sqlalchemy, pgvector; print("Independent application runtime:",sys.version.split()[0])'
printf '== Resources and existing site after runtime installation ==\n'
free -m; uptime; df -h /
ps -eo pid,comm,rss,pcpu --sort=-rss | python3 -I -c 'import sys; print("".join(sys.stdin.readlines()[:8]))'
systemctl is-active caddy
if [[ -n "${SIGNALDESK_PUBLIC_SERVICE:-}" ]]; then
    systemctl is-active --quiet -- "$SIGNALDESK_PUBLIC_SERVICE"
fi
if [[ -n "${SIGNALDESK_PUBLIC_HEALTH_URL:-}" ]]; then
    curl -4 --noproxy '*' --fail --silent --show-error --max-time 5 --url "$SIGNALDESK_PUBLIC_HEALTH_URL" -o /dev/null
fi
