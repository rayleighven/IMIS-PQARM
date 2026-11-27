"""A single configuration source for PQARM backups; no fallback database."""
from datetime import datetime
from pathlib import Path
import os
import shutil
import subprocess

from django.conf import settings


def create_backup():
    db = settings.DATABASES['default']
    if db['ENGINE'] != 'django.db.backends.postgresql' or db['NAME'] != 'pqarm_imis_db':
        raise ValueError('Backup is restricted to pqarm_imis_db.')
    directory = Path(settings.BACKUP_DIR).resolve()
    if not directory.is_relative_to(settings.BASE_DIR.parent.resolve()):
        raise ValueError('Backup path must belong to the IMIS project.')
    directory.mkdir(parents=True, exist_ok=True)
    pg_dump = shutil.which('pg_dump') or str(Path(os.environ.get('PROGRAMFILES', r'C:\Program Files')) / 'PostgreSQL/18/bin/pg_dump.exe')
    filename = directory / f'pqarm_imis_{datetime.now():%Y%m%d_%H%M%S_%f}.dump'
    subprocess.run([pg_dump, '--host', str(db['HOST']), '--port', str(db['PORT']),
                    '--username', db['USER'], '--dbname', db['NAME'], '--format=custom',
                    '--no-owner', '--no-privileges', '--file', str(filename)],
                   env={**os.environ, 'PGPASSWORD': db['PASSWORD']},
                   check=True, capture_output=True, timeout=300)
    return filename
