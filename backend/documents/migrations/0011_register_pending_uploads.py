from django.db import migrations
from django.db.models import Q
from django.utils import timezone


def register_pending_uploads(apps, schema_editor):
    Document = apps.get_model('documents', 'Document')
    Version = apps.get_model('documents', 'DocumentVersion')
    database = schema_editor.connection.alias
    pending = Document.objects.using(database).filter(is_approved=False)
    initial_upload = Q(revision='00', status='review', change_summary='Initial registered document.')
    legacy_upload = Q(revision='Legacy', status='draft', change_summary__startswith='Preserved original registered file.')
    uploads = Version.objects.using(database).filter(
        initial_upload | legacy_upload,
        document__in=pending.filter(current_version__isnull=True),
        reviews__isnull=True,
    ).order_by('created_at', 'pk')

    effective_on = timezone.localdate()
    for version in uploads.iterator():
        updated = pending.filter(pk=version.document_id, current_version__isnull=True).update(current_version_id=version.pk)
        if updated:
            Version.objects.using(database).filter(pk=version.pk).update(status='effective', effective_on=effective_on)
    pending.update(is_approved=True)


class Migration(migrations.Migration):
    dependencies = [('documents', '0010_document_authorized_personnel')]

    operations = [migrations.RunPython(register_pending_uploads, migrations.RunPython.noop)]
