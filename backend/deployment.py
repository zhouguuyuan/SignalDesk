"""Read-only administrator deployment snapshot without collection, model requests, migrations, or filesystem traversal."""
from importlib import metadata
import os
import shutil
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
        with_error = True  # Do not expose database URLs or credentials from exceptions.
    storage = get_settings().storage_dir
    disk = None
    try:
        usage = shutil.disk_usage(storage)
        disk = {'free_bytes': usage.free, 'total_bytes': usage.total}
    except OSError:
        pass
    return {
        'schema': 'signaldesk.deployment/1', 'observed_at': datetime.now(timezone.utc).isoformat(),
        'running_version': RUNNING_VERSION, 'installed_version': version,
        'mode': os.environ.get('SIGNALDESK_DEPLOYMENT_MODE', 'native-or-unknown'),
        'database': database, 'migration': migration, 'queue': queue,
        'checks_complete': not with_error, 'storage': {'exists': storage.is_dir(), 'disk': disk},
        'worker': {'status': 'unknown', 'reason': 'No independent heartbeat producer exists; queue state does not prove worker liveness'},
        'scheduler': {'status': 'unknown', 'reason': 'No independent heartbeat producer exists; API health does not prove scheduler liveness'},
        'backup': {'status': 'unknown', 'reason': 'Backup directories are not scanned; successful backup does not establish verified recovery'},
        'generation_verified': False,
        'commands': {
            'doctor': 'python3 scripts/deploy.py doctor --instance-dir /absolute/instance',
            'logs': 'docker compose --env-file /absolute/instance/.env --profile app logs --tail 100 api worker scheduler',
            'backup': 'python3 scripts/deploy.py backup --instance-dir /absolute/instance --output /absolute/new-backup',
        },
    }
