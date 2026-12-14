"""管理员只读部署快照；不执行采集、模型请求、迁移或文件遍历。"""
from importlib import metadata
import os
import shutil
from pathlib import Path
from datetime import datetime, timezone

from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError

from backend.db import db_session
from backend.models import Job
from backend.settings import get_settings


def installed_version():
    try:
        return metadata.version('signaldesk')
    except metadata.PackageNotFoundError:
        return None


RUNNING_VERSION = installed_version()


def maintenance_commands(mode):
    if mode == 'native':
        return {
            'health': 'curl --fail --silent --show-error http://127.0.0.1:8188/api/health',
            'status': 'systemctl is-active ami-api ami-frontend ami-worker ami-scheduler',
            'logs': 'journalctl -u ami-api -u ami-worker -u ami-scheduler -n 100 --no-pager',
        }
    if mode == 'compose':
        return {
            'doctor': 'python3 scripts/deploy.py doctor --instance-dir /absolute/instance',
            'logs': 'docker compose --env-file /absolute/instance/.env --profile app logs --tail 100 api worker scheduler',
            'backup': 'python3 scripts/deploy.py backup --instance-dir /absolute/instance --output /absolute/new-backup',
        }
    return {}


def snapshot():
    version = installed_version()
    database, migration, queue = 'unknown', None, None
    with_error = False
    try:
        with db_session() as session:
            session.execute(text('SELECT 1'))
            database = 'ok'
            migration = list(session.execute(text('SELECT version_num FROM alembic_version')).scalars())
            queue = dict(session.execute(select(Job.status, func.count()).group_by(Job.status)).all())
    except SQLAlchemyError:
        with_error = True  # 不把数据库 URL 或异常中的认证信息下发。
    storage = get_settings().storage_dir
    disk = None
    try:
        usage = shutil.disk_usage(storage)
        disk = {'free_bytes': usage.free, 'total_bytes': usage.total}
    except OSError:
        pass
    native = (Path(__file__).resolve().parents[1] / 'web' / 'server.js').is_file()
    mode = os.environ.get('SIGNALDESK_DEPLOYMENT_MODE', 'native' if native else 'native-or-unknown')
    return {
        'schema': 'signaldesk.deployment/1', 'observed_at': datetime.now(timezone.utc).isoformat(),
        'running_version': RUNNING_VERSION, 'installed_version': version,
        'mode': mode,
        'database': database, 'migration': migration, 'queue': queue,
        'checks_complete': not with_error, 'storage': {'exists': storage.is_dir(), 'disk': disk},
        'worker': {'status': 'unknown', 'reason': '尚无独立 heartbeat producer，队列状态不能证明 worker 存活'},
        'scheduler': {'status': 'unknown', 'reason': '尚无独立 heartbeat producer，API 健康不能证明 scheduler 存活'},
        'backup': {'status': 'unknown', 'reason': '不扫描备份目录；成功备份不等于已验证恢复'},
        'generation_verified': False,
        'commands': maintenance_commands(mode),
    }
