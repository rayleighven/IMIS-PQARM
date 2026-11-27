from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from .service import create_backup


class BackupIsolationTests(SimpleTestCase):
    def configuration(self, root, name='pqarm_imis_db'):
        return SimpleNamespace(BASE_DIR=Path(root) / 'backend', BACKUP_DIR=Path(root) / '.runtime/backups',
            DATABASES={'default': {'ENGINE': 'django.db.backends.postgresql', 'NAME': name,
                'USER': 'pqarm_imis_app', 'PASSWORD': 'fake-test-credential', 'HOST': '127.0.0.1', 'PORT': '5544'}})

    def test_unrelated_database_is_rejected_before_starting_backup(self):
        with TemporaryDirectory() as folder, patch('backups.service.settings', self.configuration(folder, 'unrelated_database')), patch('backups.service.subprocess.run') as process:
            with self.assertRaises(ValueError):
                create_backup()
            process.assert_not_called()

    def test_backup_passes_explicit_database_port_and_keeps_password_off_command_line(self):
        with TemporaryDirectory() as folder, patch('backups.service.settings', self.configuration(folder)), patch('backups.service.shutil.which', return_value='pg_dump'), patch('backups.service.subprocess.run') as process:
            result = create_backup()
            args = process.call_args.args[0]
            self.assertEqual(args[args.index('--dbname') + 1], 'pqarm_imis_db')
            self.assertEqual(args[args.index('--port') + 1], '5544')
            self.assertNotIn('fake-test-credential', ' '.join(args))
            self.assertEqual(process.call_args.kwargs['env']['PGPASSWORD'], 'fake-test-credential')
            self.assertTrue(result.is_relative_to(Path(folder).resolve()))

    def test_backup_directory_cannot_escape_project(self):
        with TemporaryDirectory() as folder:
            config = self.configuration(folder)
            config.BACKUP_DIR = Path(folder).parent / 'other-project'
            with patch('backups.service.settings', config), patch('backups.service.subprocess.run') as process:
                with self.assertRaises(ValueError):
                    create_backup()
                process.assert_not_called()
