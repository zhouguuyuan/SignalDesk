"""Package the built standalone frontend and allowlisted backend source, excluding local secrets and test data."""
import argparse
from pathlib import Path
import shutil
import tarfile

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_SCRIPTS = (
    'access_key.py', 'create_deployment_credentials.py', 'bootstrap_ami.py', 'browser_deployed_ami.py', 'browser_smoke.py',
    'deployed_sample.py', 'package_ami_release.py', 'provision_ami_host.sh', 'render_fixture.py',
    'smoke_deployed_ami.py', 'smoke_pipeline.py', 'verify_ami_access.py', 'verify_key_sites.py',
    'verify_pptx.py', 'dev',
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
        raise SystemExit('standalone/server.js is missing; build the frontend with standalone output configured first')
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
            raise SystemExit(f'The public script allowlist omits or incorrectly includes a local file: {name}')
        shutil.copy2(source, stage / 'scripts' / name)
    # Copy only runtime dependencies traced by Next into the standalone frontend, never the full frontend node_modules.
    def ignore_web(directory, names):
        return [name for name in names if name.startswith('.env')]
    shutil.copytree(standalone, stage / 'web', symlinks=True, ignore=ignore_web)
    shutil.copytree(ROOT / 'frontend/.next/static', stage / 'web/.next/static')
    if (ROOT / 'frontend/public').is_dir():
        shutil.copytree(ROOT / 'frontend/public', stage / 'web/public')
    for path in stage.rglob('*'):
        if path.is_symlink() and not path.resolve().is_relative_to(stage):
            raise SystemExit('The release directory contains an external symlink and will not be packaged')
    archive = stage.with_suffix('.tar.gz')
    if archive.exists():
        raise SystemExit('A release archive with this name already exists and will not be overwritten')
    def metadata(info):
        info.uid = info.gid = 0
        info.uname = info.gname = ''
        return info
    with tarfile.open(archive, 'w:gz') as bundle:
        bundle.add(stage, arcname='.', filter=metadata)
    print(f'Allowlisted release archive: {archive}, {archive.stat().st_size} bytes; excludes local .env, private credential tools, and acceptance data')


if __name__ == '__main__':
    main()
