"""Live reminder calculations. Automatic reminders are never saved to the database."""

from django.urls import reverse
from django.utils import timezone

from announcements.models import Announcement
from documents.models import Document

from .models import Reminder

CLOSED_STATUSES = [Document.STATUS_COMPLETED, Document.STATUS_ARCHIVED]


def get_reminders_for(user):
    """
    Return the automatic reminders for one user as plain dictionaries.

    Three independent sources are checked live on every call:
      1. overdue documents the user is allowed to see,
      2. open documents assigned to the user,
      3. active announcements the user has not read.

    A document that is both overdue and assigned appears in both categories,
    because each category describes a different reason to follow it up.
    """
    if not user or not user.is_authenticated:
        return []

    today = timezone.localdate()
    reminders = []

    # 1. Overdue documents the user can access (never soft-deleted or closed).
    overdue = (
        Document.objects.visible_for_user(user)
        .active()
        .filter(is_approved=True)
        .filter(due_date__lt=today)
        .exclude(status__in=CLOSED_STATUSES)
        .select_related('assigned_to')
        .order_by('due_date', '-pk')
    )
    for document in overdue:
        reminders.append({
            'kind': 'overdue',
            'label': 'Overdue',
            'icon': '⚠️',
            'title': f'{document.reference_number}: {document.title}',
            'message': 'The due date has passed. Take action or update its status.',
            'url': reverse('documents:document_detail', args=[document.pk]),
            'due_on': document.due_date,
        })

    # 2. Documents assigned to the user that are still open.
    assigned = (
        Document.objects.visible_for_user(user)
        .active()
        .filter(is_approved=True)
        .filter(assigned_to=user)
        .exclude(status__in=CLOSED_STATUSES)
        .select_related('assigned_to')
    )
    for document in assigned:
        reminders.append({
            'kind': 'assigned',
            'label': 'Assigned to you',
            'icon': '📌',
            'title': f'{document.reference_number}: {document.title}',
            'message': 'This document is assigned to you and has not been closed.',
            'url': reverse('documents:document_detail', args=[document.pk]),
            'due_on': document.due_date,
        })

    # 3. Unread active announcements.
    unread = (
        Announcement.objects.active().filter(is_approved=True)
        .exclude(reads__user=user)
        .select_related('created_by')
    )
    for announcement in unread:
        reminders.append({
            'kind': 'unread',
            'label': 'Unread announcement',
            'icon': '📢',
            'title': announcement.title,
            'message': 'A new office announcement has not been read yet.',
            'url': reverse('announcements:announcement_detail', args=[announcement.pk]),
            'due_on': None,
        })

    return reminders


def get_due_personal_reminders(user):
    """Personal reminders due today or earlier that are not yet done."""
    if not user or not user.is_authenticated:
        return Reminder.objects.none()
    return Reminder.objects.filter(
        user=user,
        is_done=False,
        remind_on__lte=timezone.localdate(),
    )


def get_current_reminder_count(user):
    """Single source of truth for the page and the navbar badge."""
    if not user or not user.is_authenticated:
        return 0
    return len(get_reminders_for(user)) + get_due_personal_reminders(user).count()
