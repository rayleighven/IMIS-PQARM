from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Audit(models.Model):
    reference = models.CharField(max_length=60, unique=True)
    title = models.CharField(max_length=220)
    office = models.ForeignKey('offices.Office', on_delete=models.PROTECT)
    audit_date = models.DateField(default=timezone.localdate)
    scope = models.TextField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        ordering = ['-audit_date', '-pk']

    def __str__(self):
        return f'{self.reference} · {self.title}'


class FindingQuerySet(models.QuerySet):
    def visible_to(self, user):
        return self if user.is_authenticated and (user.is_director or user.is_iso) else self.none()


class Finding(models.Model):
    STATUS = [('open', 'Open'), ('under_action', 'Under action'), ('verification', 'For verification'), ('closed', 'Closed'), ('reopened', 'Reopened')]
    audit = models.ForeignKey(Audit, on_delete=models.PROTECT, related_name='findings')
    title = models.CharField(max_length=220)
    description = models.TextField()
    classification = models.CharField(max_length=80, help_text='Use the audit classification approved by PQARM.')
    root_cause = models.TextField(blank=True)
    analysis_method = models.CharField(max_length=120, blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default='open', db_index=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='created_findings')
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name='closed_findings')
    closed_at = models.DateTimeField(null=True, blank=True)
    objects = FindingQuerySet.as_manager()

    class Meta:
        ordering = ['-pk']

    def __str__(self):
        return f'F-{self.pk or "NEW"} · {self.title}'


class CorrectiveActionQuerySet(models.QuerySet):
    def visible_to(self, user):
        if not user.is_authenticated:
            return self.none()
        return self if user.is_director or user.is_iso else self.filter(owner=user)


class CorrectiveAction(models.Model):
    STATUS = [('pending', 'Pending'), ('in_progress', 'In progress'), ('review', 'For verification'), ('verified', 'Verified'), ('returned', 'Returned')]
    finding = models.ForeignKey(Finding, on_delete=models.PROTECT, related_name='actions')
    plan = models.TextField()
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='corrective_actions')
    due_date = models.DateField()
    status = models.CharField(max_length=20, choices=STATUS, default='pending', db_index=True)
    implementation = models.TextField(blank=True)
    evidence_version = models.ForeignKey('documents.DocumentVersion', on_delete=models.PROTECT, null=True, blank=True)
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name='submitted_actions')
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name='verified_actions')
    verified_at = models.DateTimeField(null=True, blank=True)
    completed_on = models.DateField(null=True, blank=True)
    objects = CorrectiveActionQuerySet.as_manager()

    class Meta:
        ordering = ['due_date', '-pk']

    def __str__(self):
        return f'CA-{self.pk or "NEW"} · {self.plan[:80]}'

    @property
    def is_overdue(self):
        return self.due_date < timezone.localdate() and self.status != 'verified'


class AuditUpdate(models.Model):
    finding = models.ForeignKey(Finding, on_delete=models.PROTECT, related_name='updates')
    action = models.ForeignKey(CorrectiveAction, on_delete=models.PROTECT, null=True, blank=True, related_name='updates')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    note = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']
