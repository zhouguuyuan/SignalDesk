#!/usr/bin/env bash
# 仅安装本次 AMI 所需的运行依赖；不激活站点、不修改原站或数据库内容。
set -euo pipefail
[[ $(id -u) == 0 ]] || { printf '需要已授权的服务器 root 用户\n' >&2; exit 1; }
[[ $(uname -m) == x86_64 ]] || { printf '尚未支持此架构\n' >&2; exit 1; }
[[ -f /etc/os-release ]] || exit 1
. /etc/os-release
[[ "$ID" == ubuntu && "$VERSION_ID" == 26.04 ]] || { printf '系统版本与已核实目标不同，停止\n' >&2; exit 1; }
release="${1:?请提供本次部署标识}"
[[ "$release" =~ ^[0-9]{8}T[0-9]{6}Z$ ]] || exit 1
backup_root="${AMI_BACKUP_ROOT:?请设置本次部署的备份根目录}"
backup="$backup_root/$release"
[[ ! -e "$backup" ]] || { printf '本次备份目录已存在；请先检查，不覆盖\n' >&2; exit 1; }
for target in /opt/ami /etc/ami /var/lib/ami /var/lib/ami-swap; do
    [[ ! -e "$target" ]] || { printf '目标 %s 已存在，先核实归属再继续\n' "$target" >&2; exit 1; }
done
if getent passwd ami >/dev/null; then
    printf 'ami 用户已存在，先核实归属\n' >&2; exit 1
fi
printf '== 安装前资源 ==\n'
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
    raise SystemExit('当前资源不足，不增加安装负载')
if shutil.disk_usage('/var/lib').free < 6 * 1024**3:
    raise SystemExit('磁盘余量不足，不创建 Swap 或安装依赖')
PY
if [[ -n "${SIGNALDESK_PUBLIC_SERVICE:-}" ]]; then
    systemctl is-active --quiet -- "$SIGNALDESK_PUBLIC_SERVICE"
fi
systemctl is-active --quiet caddy
install -d -m 0700 "$backup"
cp -a /etc/caddy/Caddyfile "$backup/Caddyfile.before"
cp -a /etc/fstab "$backup/fstab.before"
# 仅创建新的专属 Swap；不覆盖已有文件或关闭其他 Swap。
if [[ $(swapon --show --noheadings | wc -l) != 0 ]]; then
    printf '已有 Swap 与规划不同；停止以免重复分配\n' >&2; exit 1
fi
install -d -m 0700 /var/lib/ami-swap
fallocate -l 2G /var/lib/ami-swap/swapfile
chmod 0600 /var/lib/ami-swap/swapfile
mkswap /var/lib/ami-swap/swapfile
swapon /var/lib/ami-swap/swapfile
printf '\n# AMI 专属 Swap；回退应用时保留，避免低内存 swapoff\n/var/lib/ami-swap/swapfile none swap sw 0 0\n' >> /etc/fstab
useradd --system --home-dir /var/lib/ami --shell /usr/sbin/nologin ami
install -d -o root -g ami -m 0750 /etc/ami
install -d -o root -g root -m 0755 /opt/ami /opt/ami/releases /opt/ami/runtime /opt/ami/runtime/bin
install -d -o ami -g ami -m 0700 /var/lib/ami /var/lib/ami/storage /var/lib/ami/ntfy
# 远端直接联网；不引入本机代理、不自动重启其他服务、不执行系统升级。
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy
nice -n 10 apt-get update
nice -n 10 apt-get install -y --no-install-recommends postgresql-18 postgresql-18-pgvector ffmpeg libreoffice-impress poppler-utils fonts-noto-cjk fontconfig ca-certificates curl rsync
printf '== 安装后资源与原站 ==\n'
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
printf 'AMI 运行依赖安装完成；未激活站点，未执行数据库迁移。\n'
