#!/usr/bin/env bash
# 在已准备的 AMI 专属目录中安装运行依赖；不切换 current、不开放站点。
set -euo pipefail
release="${1:?请提供已上传的发布标识}"
[[ "$release" =~ ^[0-9]{8}T[0-9]{6}Z$ ]] || exit 1
root="/opt/ami/releases/$release"
[[ $(id -u) == 0 && -f "$root/uv.lock" && -x /opt/ami/runtime/bin/uv ]] || exit 1
[[ ! -e "$root/.venv" ]] || { printf '虚拟环境已存在，先检查续接状态\n' >&2; exit 1; }
printf '== 运行时安装前资源 ==\n'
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
# 私有数据目录始终属于 ami，发布代码不可由服务写入。
runuser -u ami -- "$root/.venv/bin/python" -c 'import sys, sqlalchemy, pgvector; print("独立应用运行时：",sys.version.split()[0])'
printf '== 运行时安装后资源与原站 ==\n'
free -m; uptime; df -h /
ps -eo pid,comm,rss,pcpu --sort=-rss | python3 -I -c 'import sys; print("".join(sys.stdin.readlines()[:8]))'
systemctl is-active caddy
if [[ -n "${SIGNALDESK_PUBLIC_SERVICE:-}" ]]; then
    systemctl is-active --quiet -- "$SIGNALDESK_PUBLIC_SERVICE"
fi
if [[ -n "${SIGNALDESK_PUBLIC_HEALTH_URL:-}" ]]; then
    curl -4 --noproxy '*' --fail --silent --show-error --max-time 5 --url "$SIGNALDESK_PUBLIC_HEALTH_URL" -o /dev/null
fi
