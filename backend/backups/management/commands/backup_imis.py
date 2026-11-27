from django.core.management.base import BaseCommand, CommandError
from backups.service import create_backup


class Command(BaseCommand):
    help = 'Create a backup of the dedicated PQARM database only.'

    def handle(self, *args, **options):
        try:
            result = create_backup()
        except Exception as exc:
            raise CommandError('PQARM backup failed; check PostgreSQL tool access.') from exc
        self.stdout.write(self.style.SUCCESS(f'Backup created: {result.name}'))
