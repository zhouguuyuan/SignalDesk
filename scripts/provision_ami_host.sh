#!/usr/bin/env bash
# Install only runtime dependencies required for this SignalDesk instance; do not activate the site or modify existing sites or database contents.
set -euo pipefail
[[ $(id -u) == 0 ]] || { printf 'An authorized server root user is required\n' >&2; exit 1; }
[[ $(uname -m) == x86_64 ]] || { printf 'This architecture is not supported yet\n' >&2; exit 1; }
[[ -f /etc/os-release ]] || exit 1
. /etc/os-release
[[ "$ID" == ubuntu && "$VERSION_ID" == 26.04 ]] || { printf 'System version differs from the verified target; stopping\n' >&2; exit 1; }
release="${1:?Provide the current deployment identifier}"
[[ "$release" =~ ^[0-9]{8}T[0-9]{6}Z$ ]] || exit 1
backup_root="${AMI_BACKUP_ROOT:?Set the backup root directory for this deployment}"
backup="$backup_root/$release"
[[ ! -e "$backup" ]] || { printf 'This deployment backup directory already exists; inspect it first without overwriting\n' >&2; exit 1; }
for target in /opt/ami /etc/ami /var/lib/ami /var/lib/ami-swap; do
    [[ ! -e "$target" ]] || { printf 'Target %s already exists; verify ownership before continuing\n' "$target" >&2; exit 1; }
done
if getent passwd ami >/dev/null; then
    printf 'The ami user already exists; verify ownership first\n' >&2; exit 1
fi
printf '== Resources before installation ==\n'
uname -sm
nproc
free -m
uptime
df -h / /var/lib
ps -eo pid,comm,rss,pcpu --sort=-rss | python3 -I -c 'import sys; print("".join(sys.stdin.readlines()[:9]))'
python3 -I - <<'PY'
from pathlib import Path
import os, shutil
memory = {l.split(':')[0]: int(l.split()[1]) for l in Path('/proc/meminfo').read_text().splitlines()}
if memory['MemAvailable'] < 350 * 1024 or os.getloadavg()[0] > 1.5:
    raise SystemExit('Insufficient current resources; no installation load will be added')
if shutil.disk_usage('/var/lib').free < 6 * 1024**3:
    raise SystemExit('Insufficient free disk; no swap will be created and no dependencies installed')
PY
if [[ -n "${SIGNALDESK_PUBLIC_SERVICE:-}" ]]; then
    systemctl is-active --quiet -- "$SIGNALDESK_PUBLIC_SERVICE"
fi
systemctl is-active --quiet caddy
install -d -m 0700 "$backup"
cp -a /etc/caddy/Caddyfile "$backup/Caddyfile.before"
cp -a /etc/fstab "$backup/fstab.before"
# Create only new dedicated swap; never overwrite existing files or disable other swap.
if [[ $(swapon --show --noheadings | wc -l) != 0 ]]; then
    printf 'Existing swap differs from the plan; stop to avoid duplicate allocation\n' >&2; exit 1
fi
install -d -m 0700 /var/lib/ami-swap
fallocate -l 2G /var/lib/ami-swap/swapfile
chmod 0600 /var/lib/ami-swap/swapfile
mkswap /var/lib/ami-swap/swapfile
swapon /var/lib/ami-swap/swapfile
printf '\n# Dedicated SignalDesk swap; retain during application rollback to avoid swapoff under low memory\n/var/lib/ami-swap/swapfile none swap sw 0 0\n' >> /etc/fstab
useradd --system --home-dir /var/lib/ami --shell /usr/sbin/nologin ami
install -d -o root -g ami -m 0750 /etc/ami
install -d -o root -g root -m 0755 /opt/ami /opt/ami/releases /opt/ami/runtime /opt/ami/runtime/bin
install -d -o ami -g ami -m 0700 /var/lib/ami /var/lib/ami/storage /var/lib/ami/ntfy
# Remote hosts connect directly, without local proxies, automatic restarts of other services, or system upgrades.
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy
nice -n 10 apt-get update
nice -n 10 apt-get install -y --no-install-recommends postgresql-18 postgresql-18-pgvector ffmpeg libreoffice-impress poppler-utils fonts-noto-cjk fontconfig ca-certificates curl rsync
printf '== Resources and existing site after installation ==\n'
free -m
uptime
df -h / /var/lib
ps -eo pid,comm,rss,pcpu --sort=-rss | python3 -I -c 'import sys; print("".join(sys.stdin.readlines()[:9]))'
systemctl is-active caddy
if [[ -n "${SIGNALDESK_PUBLIC_SERVICE:-}" ]]; then
    systemctl is-active --quiet -- "$SIGNALDESK_PUBLIC_SERVICE"
fi
if [[ -n "${SIGNALDESK_PUBLIC_HEALTH_URL:-}" ]]; then
    curl -4 --noproxy '*' --fail --silent --show-error --max-time 5 --url "$SIGNALDESK_PUBLIC_HEALTH_URL" -o /dev/null
fi
printf 'SignalDesk runtime dependencies installed; the site was not activated and database migrations were not run.\n'
