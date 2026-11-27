"""Privacy compliance helpers and the document disposal service."""

import os
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from auditlog.models import ActivityLog
from auditlog.services import log_action
from documents.models import Document

from .models import DataSubjectRequest, RetentionPolicy


def dispose_document(document, user):
    """
    Permanently dispose of an archived document past its retention period.

    Deletes every attachment file from disk, then hard-deletes the document
    record. Writes an activity-log entry that retains only the reference
    number, document type, and disposal date (the record itself is gone).
    """
    reference_number = document.reference_number
    doc_type = document.get_doc_type_display()
    received_on = document.date_received_sent

    with transaction.atomic():
        document = Document.objects.select_for_update().get(pk=document.pk)
        policy = RetentionPolicy.objects.filter(doc_type=document.doc_type).first()
        if not user.is_director or document.status != Document.STATUS_ARCHIVED or not policy or policy.expiry_date_for(received_on) > timezone.localdate():
            raise ValidationError('This record is not authorized or eligible for permanent disposal.')
        if document.versions.exists():
            raise ValidationError('Controlled document versions must be retained. Archive this record until an approved controlled-record disposal procedure is configured.')
        attachments = [(item.file.storage, item.file.name) for item in document.attachments.all() if item.file]
        document.delete()
        log_action(
            user,
            ActivityLog.ACTION_DOCUMENT_DELETE,
            Document(reference_number=reference_number, title=''),
            'Disposed (retention expired): '
            f'{reference_number} | type: {doc_type} | '
            f'disposed on: {timezone.localdate().isoformat()} | '
            f'received: {received_on.isoformat()}.',
        )
        def delete_files_after_commit():
            for storage, name in attachments:
                storage.delete(name)
        transaction.on_commit(delete_files_after_commit)


def request_is_overdue(request_obj):
    """Whether a data subject request is past its 30-day response window."""
    if request_obj.status == DataSubjectRequest.STATUS_CLOSED:
        return False
    return timezone.localdate() > (request_obj.date_received + timedelta(days=30))
