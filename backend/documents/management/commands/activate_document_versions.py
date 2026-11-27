from django.core.management.base import BaseCommand
from django.utils import timezone
from documents.models import DocumentVersion
from documents.control_views import activate_version


class Command(BaseCommand):
    help = 'Activate approved PQARM revisions whose recorded effectivity date has arrived.'

    def handle(self, *args, **options):
        count = 0
        for version in DocumentVersion.objects.filter(status='approved', effective_on__lte=timezone.localdate()).order_by('effective_on', 'created_at'):
            count += int(activate_version(version))
        self.stdout.write(f'Activated {count} approved revisions.')
