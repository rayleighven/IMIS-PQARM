"""Conservative recovery for files left behind by interrupted upload transactions."""
import re
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from auditlog.services import log_action
from officeprofile.models import OfficePersonnel, OfficeProfile
from officeprofile.services import referenced_paths


class Command(BaseCommand):
    help = 'List orphaned office images older than 24 hours; add --delete to remove them. Never scans document storage.'

    def add_arguments(self, parser):
        parser.add_argument('--delete', action='store_true')

    def handle(self, *args, **options):
        storage = OfficePersonnel._meta.get_field('profile_photo_path').storage
        cutoff = timezone.now() - timedelta(hours=24)
        count = 0
        with transaction.atomic():
            profile = OfficeProfile.objects.select_for_update().get(pk=1)
            protected = referenced_paths(profile.published_data) | {profile.logo_path.name}
            protected.update(OfficePersonnel.objects.values_list('profile_photo_path', flat=True))
            for directory in ('office-profile/photos', 'office-profile/logos'):
                try:
                    _, filenames = storage.listdir(directory)
                except FileNotFoundError:
                    continue
                for filename in filenames:
                    if not re.fullmatch(r'[0-9a-f]{32}\.(?:jpe?g|png|webp)', filename):
                        continue
                    path = directory + '/' + filename
                    if path in protected or storage.get_modified_time(path) >= cutoff:
                        continue
                    self.stdout.write(('Deleting ' if options['delete'] else 'Would delete ') + path)
                    if options['delete']:
                        storage.delete(path)
                    count += 1
            if options['delete'] and count:
                log_action(None, 'office_profile_updated', profile, f'System maintenance removed {count} unreferenced office images older than 24 hours.')
        self.stdout.write(f'{count} orphaned office images. ' + ('Cleanup complete.' if options['delete'] else 'Dry run; no files removed.'))
