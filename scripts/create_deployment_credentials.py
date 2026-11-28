"""从显式输入生成首次部署材料，不读取会话、不联网、不修改服务。"""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import subprocess

from argon2 import PasswordHasher

try:
    from scripts.access_key import read_access_key
except ModuleNotFoundError:
    from access_key import read_access_key


def build_material(key: str, ntfy: Path, home: Path) -> dict:
    if len(key) < 12 or any(c.isspace() for c in key):
        raise ValueError('访问密钥至少 12 位且不能含空白')
    environment = {'PATH': os.defpath, 'HOME': str(home)}

    def ntfy_hash(password):
        result = subprocess.run(
            [str(ntfy), 'user', 'hash'], input=password + '\n' + password + '\n',
            env={**environment, 'NTFY_PASSWORD': password}, text=True,
            capture_output=True, timeout=20,
        )
        hashes = re.findall(r'\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}', result.stdout)
        if result.returncode or len(hashes) != 1 or password in result.stdout or password in result.stderr:
            raise RuntimeError('ntfy 哈希生成失败；工具输出已抑制，未保存材料')
        return hashes[0]

    hasher = PasswordHasher()
    users, ntfy_users = [], []
    for name, role in [('owner', 'admin'), ('editor1', 'editor'), ('editor2', 'editor')]:
        users.append({'username': name, 'role': role, 'password_hash': hasher.hash(key)})
        ntfy_users.append(f'{name}:{ntfy_hash(key)}:user')
    ntfy_users.append(f'ami-publisher:{ntfy_hash(secrets.token_urlsafe(32))}:user')
    result = subprocess.run(
        [str(ntfy), 'token', 'generate'], env=environment, text=True,
        capture_output=True, timeout=10,
    )
    tokens = re.findall(r'tk_[A-Za-z0-9]{20,80}', result.stdout)
    if result.returncode or len(tokens) != 1:
        raise RuntimeError('ntfy 令牌生成失败；工具输出已抑制，未保存材料')
    return {'app_users': users, 'ntfy_auth_users': ntfy_users, 'publish_token': tokens[0]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ntfy', type=Path, required=True, help='已验证的 ntfy 可执行文件')
    parser.add_argument('--output', type=Path, required=True, help='新建的 0600 私密 JSON，不得提交')
    args = parser.parse_args()
    ntfy = args.ntfy.resolve()
    output = args.output.resolve()
    if not ntfy.is_file() or not os.access(ntfy, os.X_OK):
        parser.error('--ntfy 必须指向已安装且可执行的 ntfy')
    if output.exists():
        parser.error('输出文件已存在，不覆盖')
    key = read_access_key()
    output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    material = build_material(key, ntfy, output.parent)
    fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump(material, stream)
    print('首次部署材料已写入 0600 文件；仅包含哈希和内部令牌，不含访问密钥原文。')


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, ValueError) as error:
        raise SystemExit(f'材料生成失败：{type(error).__name__}；未输出密钥或工具原文。') from None
