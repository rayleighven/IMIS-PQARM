from django.db import migrations


def preserve_versions(apps, schema_editor):
    Document = apps.get_model('documents', 'Document')
    Attachment = apps.get_model('documents', 'DocumentAttachment')
    Version = apps.get_model('documents', 'DocumentVersion')
    Office = apps.get_model('offices', 'Office')
    Office.objects.get_or_create(code='PQARM', defaults={'name': 'PQARM Office'})
    for document in Document.objects.filter(current_version__isnull=True).iterator():
        attachment = Attachment.objects.filter(document_id=document.pk).order_by('-uploaded_at', '-pk').first()
        if attachment is None:
            continue
        version = Version.objects.create(document_id=document.pk, attachment_id=attachment.pk,
            revision='Legacy', status='effective' if document.is_approved else 'draft',
            change_summary='Preserved original registered file. Historical approval and effectivity dates remain as recorded; missing dates have not been invented.',
            approved_on=document.approved_at.date() if document.approved_at else None,
            approved_by_id=document.approved_by_id, created_by_id=document.created_by_id)
        if document.is_approved:
            Document.objects.filter(pk=document.pk).update(current_version_id=version.pk)


class Migration(migrations.Migration):
    dependencies = [('documents', '0006_document_access_scope_document_controlled_code_and_more'),
                    ('accounts', '0003_preserve_existing_staff')]
    operations = [migrations.RunPython(preserve_versions, migrations.RunPython.noop)]
