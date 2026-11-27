"""Privacy compliance helpers and the document disposal service."""

import os
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from auditlog.models import ActivityLog
from auditlog.services import log_action
from documents.models import Document

from .models import DataSubjectRequest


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

    # Delete attachment files from disk before the rows are removed.
    attachments = list(document.attachments.all())
    for attachment in attachments:
        file_field = attachment.file
        if file_field and os.path.isfile(file_field.path):
            try:
                os.remove(file_field.path)
            except OSError:
                # Best-effort: the file may already be gone.
                pass

    with transaction.atomic():
        document.delete()
        log_action(
            user,
            ActivityLog.ACTION_DOCUMENT_DELETE,
            'document',
            'Disposed (retention expired): '
            f'{reference_number} | type: {doc_type} | '
            f'disposed on: {timezone.localdate().isoformat()} | '
            f'received: {received_on.isoformat()}.',
        )


def request_is_overdue(request_obj):
    """Whether a data subject request is past its 30-day response window."""
    if request_obj.status == DataSubjectRequest.STATUS_CLOSED:
        return False
    return timezone.localdate() > (request_obj.date_received + timedelta(days=30))
