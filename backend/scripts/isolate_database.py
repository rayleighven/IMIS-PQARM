"""Copy this IMIS database to a dedicated database without changing source data.

Run once with the existing backend .env and PostgreSQL administrator credentials.
Passwords stay in memory and in the ignored .env; they are never printed.
"""
from datetime import datetime
from pathlib import Path
import os
import secrets
import subprocess
import sys

import environ
import psycopg
from psycopg import sql

BASE = Path(__file__).resolve().parent.parent
ROOT = BASE.parent
TARGET_DB = 'pqarm_imis_db'
TARGET_USER = 'pqarm_imis_app'


def main():
    env_path = BASE / '.env'
    env = environ.Env()
    environ.Env.read_env(env_path)
    if env('DB_NAME') == TARGET_DB:
        print('IMIS already targets its dedicated database; no provisioning performed.')
        return
    connection = dict(dbname=env('DB_NAME'), user=env('DB_USER'),
                      password=env('DB_PASSWORD'), host=env('DB_HOST', default='127.0.0.1'),
                      port=env('DB_PORT', default='5432'), connect_timeout=10)
    pg_bin = Path(os.environ.get('PROGRAMFILES', r'C:\Program Files')) / 'PostgreSQL' / '18' / 'bin'
    if not (pg_bin / 'pg_dump.exe').is_file():
        raise RuntimeError('PostgreSQL 18 backup tools were not found.')
    with psycopg.connect(**connection, autocommit=True) as admin:
        with admin.cursor() as cursor:
            cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")
            tables = sorted(row[0] for row in cursor.fetchall())
            if not {'accounts_user', 'documents_document', 'django_migrations'}.issubset(tables):
                raise RuntimeError('Source does not match the IMIS schema; stopped.')
            cursor.execute('SELECT 1 FROM pg_database WHERE datname=%s', [TARGET_DB])
            if cursor.fetchone():
                raise RuntimeError('Destination already exists; refusing to overwrite it.')
            cursor.execute('SELECT 1 FROM pg_roles WHERE rolname=%s', [TARGET_USER])
            if cursor.fetchone():
                raise RuntimeError('Destination role already exists; refusing to change it.')
            source_counts = {}
            for table in tables:
                cursor.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(table)))
                source_counts[table] = cursor.fetchone()[0]
            backup_dir = ROOT / '.runtime' / 'backups'
            backup_dir.mkdir(parents=True, exist_ok=True)
            snapshot = backup_dir / f'imis_before_enhancement_{datetime.now():%Y%m%d_%H%M%S}.dump'
            child_env = {**os.environ, 'PGPASSWORD': connection['password']}
            common = ['--host', connection['host'], '--port', str(connection['port'])]
            subprocess.run([str(pg_bin / 'pg_dump.exe'), *common, '--username', connection['user'],
                            '--dbname', connection['dbname'], '--format=custom', '--no-owner',
                            '--no-privileges', '--file', str(snapshot)], env=child_env, check=True,
                           capture_output=True)
            password = secrets.token_urlsafe(36)
            cursor.execute(sql.SQL('CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB '
                                   'NOCREATEROLE NOREPLICATION NOBYPASSRLS').format(
                                       sql.Identifier(TARGET_USER), sql.Literal(password)))
            cursor.execute(sql.SQL('CREATE DATABASE {} OWNER {}').format(
                sql.Identifier(TARGET_DB), sql.Identifier(TARGET_USER)))
    subprocess.run([str(pg_bin / 'pg_restore.exe'), *common, '--username', TARGET_USER,
                    '--dbname', TARGET_DB, '--no-owner', '--no-privileges', '--exit-on-error',
                    str(snapshot)], env={**os.environ, 'PGPASSWORD': password}, check=True,
                   capture_output=True)
    destination = {**connection, 'dbname': TARGET_DB, 'user': TARGET_USER, 'password': password}
    with psycopg.connect(**destination, options='-c default_transaction_read_only=on') as conn:
        with conn.cursor() as cursor:
            for table, count in source_counts.items():
                cursor.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(table)))
                if cursor.fetchone()[0] != count:
                    raise RuntimeError('Copy verification failed; original configuration preserved.')
    changes = {'DB_NAME': TARGET_DB, 'DB_USER': TARGET_USER, 'DB_PASSWORD': password,
               'BACKUP_DIR': str(backup_dir), 'PORT': '8081'}
    lines = env_path.read_text(encoding='utf-8-sig').splitlines()
    output = []
    for line in lines:
        key = line.split('=', 1)[0].strip() if '=' in line and not line.lstrip().startswith('#') else ''
        output.append(f'{key}={changes.pop(key)}' if key in changes else line)
    output.extend(f'{key}={value}' for key, value in changes.items())
    env_path.write_text('\n'.join(output) + '\n', encoding='utf-8')
    print(f'Verified {len(tables)} copied IMIS tables. Now configured for {TARGET_DB} as {TARGET_USER}.')
    print('Source database data, existing roles, other projects and services were unchanged.')


if __name__ == '__main__':
    try:
        main()
    except subprocess.CalledProcessError:
        print('Database copy failed; inspect PostgreSQL service/tool access. No credentials were printed.', file=sys.stderr)
        sys.exit(1)
