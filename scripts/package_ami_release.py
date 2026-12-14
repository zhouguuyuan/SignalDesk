"""打包已构建的独立前端与明确允许的后端源码，不包含本机秘密或测试数据。"""
import argparse
from pathlib import Path
import shutil
import tarfile

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_SCRIPTS = (
    'access_key.py', 'create_deployment_credentials.py', 'bootstrap_ami.py', 'browser_deployed_ami.py', 'browser_smoke.py',
    'deployed_sample.py', 'package_ami_release.py', 'provision_ami_host.sh', 'render_fixture.py',
    'smoke_deployed_ami.py', 'smoke_pipeline.py', 'verify_ami_access.py', 'verify_key_sites.py',
    'verify_pptx.py', 'dev', 'deploy.py',
)


def ignore_private(directory, names):
    return [name for name in names if name.startswith('.env') or name in {
        '__pycache__', '.pytest_cache', '.ruff_cache', '.venv', '.claude', 'node_modules',
    }]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    stage = args.output.resolve()
    stage.mkdir(parents=True, exist_ok=False)
    standalone = ROOT / 'frontend/.next/standalone'
    if not (standalone / 'server.js').is_file():
        raise SystemExit('缺少 standalone/server.js，请先运行已配置 standalone 的前端构建')
    for name in ('backend', 'alembic', 'config', 'renderer', 'deploy'):
        shutil.copytree(ROOT / name, stage / name, ignore=ignore_private)
    for name in ('pyproject.toml', 'uv.lock', 'alembic.ini', 'README.md'):
        shutil.copy2(ROOT / name, stage / name)
    for name in ('LICENSE', 'NOTICE', 'THIRD_PARTY_NOTICES', 'THIRD_PARTY_NOTICES.md'):
        if (ROOT / name).is_file():
            shutil.copy2(ROOT / name, stage / name)
    (stage / 'scripts').mkdir()
    for name in PUBLIC_SCRIPTS:
        source = ROOT / 'scripts' / name
        if not source.is_file() or source.name.startswith('local_'):
            raise SystemExit(f'公开脚本清单缺少或误列本地文件：{name}')
        shutil.copy2(source, stage / 'scripts' / name)
    # 独立前端只复制 Next 追踪出的运行依赖，不复制前端完整 node_modules。
    def ignore_web(directory, names):
        return [name for name in names if name.startswith('.env')]
    shutil.copytree(standalone, stage / 'web', symlinks=True, ignore=ignore_web)
    shutil.copytree(ROOT / 'frontend/.next/static', stage / 'web/.next/static')
    if (ROOT / 'frontend/public').is_dir():
        shutil.copytree(ROOT / 'frontend/public', stage / 'web/public')
    for path in stage.rglob('*'):
        if path.is_symlink() and not path.resolve().is_relative_to(stage):
            raise SystemExit('发布目录存在指向外部的链接，拒绝打包')
    archive = stage.with_suffix('.tar.gz')
    if archive.exists():
        raise SystemExit('已有同名发布包，不覆盖')
    def metadata(info):
        info.uid = info.gid = 0
        info.uname = info.gname = ''
        return info
    with tarfile.open(archive, 'w:gz') as bundle:
        bundle.add(stage, arcname='.', filter=metadata)
    print(f'允许清单发布包：{archive}，{archive.stat().st_size} bytes；不含本机 .env、私有凭据工具或验收数据')


if __name__ == '__main__':
    main()
