"""Privacy compliance models supporting the Data Privacy Act (RA 10173)."""

from datetime import time

from datetime import time

from django.conf import settings
from django.db import models
from django.utils import timezone

from documents.models import Document

User = settings.AUTH_USER_MODEL


class DataSubjectRequest(models.Model):
    """A data subject's request under the Data Privacy Act (access, correction,
    blocking, or deletion of personal data)."""

    REQUEST_ACCESS = 'access'
    REQUEST_CORRECTION = 'correction'
    REQUEST_BLOCKING = 'blocking'
    REQUEST_DELETION = 'deletion'

    REQUEST_TYPE_CHOICES = [
        (REQUEST_ACCESS, 'Access'),
        (REQUEST_CORRECTION, 'Correction'),
        (REQUEST_BLOCKING, 'Blocking / Suspension'),
        (REQUEST_DELETION, 'Deletion / Destruction'),
    ]

    STATUS_OPEN = 'open'
    STATUS_IN_PROGRESS = 'in_progress'
    STATUS_CLOSED = 'closed'

    STATUS_CHOICES = [
        (STATUS_OPEN, 'Open'),
        (STATUS_IN_PROGRESS, 'In Progress'),
        (STATUS_CLOSED, 'Closed'),
    ]

    requester_name = models.CharField(max_length=255)
    contact = models.CharField(
        max_length=255,
        help_text='Email address or phone number of the requester.',
    )
    request_type = models.CharField(max_length=20, choices=REQUEST_TYPE_CHOICES)
    details = models.TextField(help_text='Description of the data subject request.')
    date_received = models.DateField(default=timezone.localdate)
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN, db_index=True
    )
    handled_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='handled_data_requests',
        help_text='Head or Secretary assigned to handle the request.',
    )
    outcome_notes = models.TextField(blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Data Subject Request'
        verbose_name_plural = 'Data Subject Requests'
        ordering = ['-date_received', '-pk']

    def __str__(self):
        return f'{self.get_request_type_display()} - {self.requester_name} ({self.get_status_display()})'

    @property
    def is_overdue(self):
        """A request is overdue if still open/in-progress past 30 days."""
        if self.status == self.STATUS_CLOSED:
            return False
        deadline = self.date_received + timezone.timedelta(days=30)
        return timezone.localdate() > deadline


class RetentionPolicy(models.Model):
    """How long each document type must be retained before lawful disposal."""

    doc_type = models.CharField(
        max_length=20, choices=Document.DOC_TYPE_CHOICES, unique=True
    )
    retention_years = models.PositiveIntegerField(
        help_text='Number of years to retain documents of this type after receipt.'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Retention Policy'
        verbose_name_plural = 'Retention Policies'
        ordering = ['doc_type']

    def __str__(self):
        return f'{self.get_doc_type_display()}: {self.retention_years} year(s)'

    def expiry_date_for(self, received_on):
        """The date on which documents of this type received on `received_on` pass retention."""
        from datetime import timedelta
        return received_on + timedelta(days=365 * self.retention_years)


class BreachIncident(models.Model):
    """A personal data breach incident requiring NPC notification within 72 hours."""

    STATUS_OPEN = 'open'
    STATUS_IN_PROGRESS = 'in_progress'
    STATUS_CLOSED = 'closed'

    STATUS_CHOICES = [
        (STATUS_OPEN, 'Open'),
        (STATUS_IN_PROGRESS, 'In Progress'),
        (STATUS_CLOSED, 'Closed'),
    ]

    YES = 'yes'
    NO = 'no'

    NOTIFY_CHOICES = [
        (YES, 'Yes'),
        (NO, 'No'),
    ]

    date_discovered = models.DateField()
    description = models.TextField(help_text='What happened and how it was discovered.')
    data_affected = models.TextField(help_text='Categories of personal data affected.')
    persons_affected_count = models.PositiveIntegerField(default=0)
    cause = models.TextField(help_text='Root cause of the breach.')
    actions_taken = models.TextField(help_text='Containment and remediation actions taken.')
    npc_notified = models.CharField(max_length=3, choices=NOTIFY_CHOICES, default=NO)
    npc_notified_date = models.DateField(null=True, blank=True)
    persons_notified = models.CharField(max_length=3, choices=NOTIFY_CHOICES, default=NO)
    persons_notified_date = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN, db_index=True
    )
    reported_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        related_name='reported_breaches',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Breach Incident'
        verbose_name_plural = 'Breach Incidents'
        ordering = ['-date_discovered', '-pk']

    def __str__(self):
        return f'Breach {self.pk} - {self.date_discovered} ({self.get_status_display()})'

    @property
    def notification_deadline(self):
        """72 hours after the breach was discovered (timezone-aware)."""
        from datetime import timedelta
        naive = timezone.datetime.combine(self.date_discovered, time.min)
        aware = timezone.make_aware(naive)
        return aware + timedelta(hours=72)

    @property
    def deadline_passed(self):
        return timezone.now() > self.notification_deadline

    @property
    def npc_notification_overdue(self):
        """Deadline passed and the NPC has not been notified."""
        return self.deadline_passed and self.npc_notified == self.NO
