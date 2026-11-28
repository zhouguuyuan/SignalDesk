#!/usr/bin/env bash
# 首次安装 AMI 专属服务与新数据库，不开放公网、不改原站服务。
set -euo pipefail
release="${1:?请提供发布标识}"
[[ "$release" =~ ^[0-9]{8}T[0-9]{6}Z$ ]] || exit 1
root="/opt/ami/releases/$release"
[[ $(id -u) == 0 && -x "$root/.venv/bin/python" && -f "/root/ami-backups/$release/bootstrap.json" ]] || exit 1
[[ ! -e /opt/ami/current ]] || { printf '已有 current，不自动覆盖在线版本\n' >&2; exit 1; }
[[ ! -e /etc/postgresql/18/main/conf.d/ami.conf ]] || exit 1
[[ ! -e /etc/systemd/system/postgresql@18-main.service.d/ami.conf ]] || exit 1
for file in ami.slice ami-api.service ami-worker.service ami-scheduler.service ami-frontend.service ami-ntfy.service; do
    [[ ! -e "/etc/systemd/system/$file" ]] || { printf '已有同名 unit，不覆盖：%s\n' "$file" >&2; exit 1; }
done
# 当前新装实例仅为 AMI 服务；不修改原站任何数据和 unit。
python3 -I - <<'PY'
from pathlib import Path
p = Path('/etc/postgresql/18/main/conf.d/ami.conf')
with p.open('x') as output:
    output.write("listen_addresses = '127.0.0.1'\nshared_buffers = '32MB'\nwork_mem = '2MB'\nmaintenance_work_mem = '32MB'\nmax_connections = 30\nautovacuum_max_workers = 1\n")
PY
install -d -m 0755 /etc/systemd/system/postgresql@18-main.service.d
install -m 0644 "$root/deploy/postgresql-ami.conf" /etc/systemd/system/postgresql@18-main.service.d/ami.conf
for file in ami.slice ami-api.service ami-worker.service ami-scheduler.service ami-frontend.service ami-ntfy.service; do
    install -m 0644 "$root/deploy/$file" "/etc/systemd/system/$file"
done
ln -s "$root" /opt/ami/current
systemctl daemon-reload
systemd-analyze verify /etc/systemd/system/ami-api.service /etc/systemd/system/ami-worker.service /etc/systemd/system/ami-scheduler.service /etc/systemd/system/ami-frontend.service /etc/systemd/system/ami-ntfy.service
systemctl restart postgresql@18-main.service
cd "$root"
"$root/.venv/bin/python" -m scripts.bootstrap_ami --credentials "/root/ami-backups/$release/bootstrap.json"
systemctl enable ami.slice ami-api.service ami-frontend.service ami-ntfy.service
systemctl start ami-api.service ami-frontend.service ami-ntfy.service
# Worker 与 Scheduler 在接通模型、验证权限后单独启动，避免未验收即产生批量任务。
printf 'AMI 初始服务已启动；Worker/Scheduler 尚未启动，公网入口尚未激活。\n'
free -m; uptime
systemctl is-active caddy ami-api ami-frontend ami-ntfy postgresql@18-main
if [[ -n "${SIGNALDESK_PUBLIC_SERVICE:-}" ]]; then
    systemctl is-active --quiet -- "$SIGNALDESK_PUBLIC_SERVICE"
fi
