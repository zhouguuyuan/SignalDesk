"""首次接入 AMI 站点；保留公共主站原文件内容，仅增加独立 import。"""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile


_HOST = re.compile(r"(?=.{1,253}\Z)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)*[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\Z")


def run(command):
    subprocess.run(command, check=True)


def host_env(name):
    value = os.environ.get(name, "")
    if not _HOST.fullmatch(value):
        raise RuntimeError(f"须通过 {name} 提供不含协议或路径的站点主机名")
    return value


def render(path, replacements):
    text = path.read_text()
    for token, value in replacements.items():
        text = text.replace(token, value)
    if "{$SIGNALDESK_" in text:
        raise RuntimeError(f"部署模板仍含未替换环境变量：{path}")
    return text.encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('release')
    args = parser.parse_args()
    if not re.fullmatch(r'\d{8}T\d{6}Z', args.release) or os.geteuid() != 0:
        raise RuntimeError('须以 root 执行并提供 YYYYMMDDTHHMMSSZ 发布标识')
    ami_host = host_env('SIGNALDESK_AMI_HOST')
    public_host = host_env('SIGNALDESK_PUBLIC_HOST')
    public_upstream = os.environ.get('SIGNALDESK_PUBLIC_UPSTREAM', '127.0.0.1:3001')
    if not re.fullmatch(r'[A-Za-z0-9_.:/-]+', public_upstream):
        raise RuntimeError('SIGNALDESK_PUBLIC_UPSTREAM 含有不安全字符')
    root = Path('/opt/ami/releases') / args.release
    target = Path('/etc/caddy/Caddyfile')
    before = target.read_bytes()
    upstream_marker = f'reverse_proxy {public_upstream}'.encode()
    if public_host.encode() not in before or upstream_marker not in before:
        raise RuntimeError('未确认公共主站的现有主机名和上游，拒绝覆盖共享配置')
    stat = target.stat()
    backup = Path('/root/ami-backups') / args.release
    backup.mkdir(mode=0o700, parents=True, exist_ok=True)
    candidate = backup / 'Caddyfile.ami-candidate'
    if candidate.exists():
        raise RuntimeError('本次已尝试激活，不自动重复上线')
    sites = Path('/etc/caddy/sites-enabled')
    sites.mkdir(exist_ok=True)
    own = sites / 'ami.caddy'
    if own.exists():
        raise RuntimeError('已有站点片段，不覆盖')
    ami_text = render(root / 'deploy/ami.caddy', {
        '{$SIGNALDESK_AMI_HOST}': ami_host,
    })
    with own.open('xb') as output:
        output.write(ami_text)
    os.chmod(own, 0o644)
    directive = b'import /etc/caddy/sites-enabled/*.caddy'
    marker = '\n\n# AMI 独立站点；公共主站保持原配置\n'.encode()
    after = before if directive in before else before.rstrip() + marker + directive + b'\n'
    candidate.write_bytes(after)
    os.chmod(candidate, 0o600)
    run(['/usr/bin/caddy', 'validate', '--config', str(candidate), '--adapter', 'caddyfile'])
    if target.read_bytes() != before:
        raise RuntimeError('共享配置已被其他操作改变，不覆盖')
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as output:
        staged = Path(output.name)
        output.write(after)
    os.chmod(staged, stat.st_mode & 0o777)
    os.chown(staged, stat.st_uid, stat.st_gid)
    os.replace(staged, target)
    run(['systemctl', 'reload', 'caddy'])
    print(f'AMI 独立入口 {ami_host} 已接入共享 Caddy；公共主站配置保留。')


if __name__ == '__main__':
    main()
