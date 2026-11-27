from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone


class ActivityQuerySet(models.QuerySet):
    def visible_to(self, user):
        if not user.is_authenticated:
            return self.none()
        return self if user.is_director else self.filter(Q(created_by=user) | Q(assignees=user)).distinct()


class Activity(models.Model):
    STATUS = [('pending', 'Pending'), ('in_progress', 'In progress'), ('review', 'For verification'),
              ('completed', 'Completed'), ('returned', 'Returned'), ('cancelled', 'Cancelled')]
    title = models.CharField(max_length=220)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=20, choices=[('administrative', 'Administrative'), ('iso', 'ISO'), ('general', 'General')], default='general')
    office = models.ForeignKey('offices.Office', on_delete=models.PROTECT, null=True, blank=True)
    parent = models.ForeignKey('self', on_delete=models.PROTECT, null=True, blank=True, related_name='tasks', verbose_name='Parent project')
    assignees = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name='pqarm_activities')
    start_date = models.DateField(default=timezone.localdate)
    due_date = models.DateField()
    priority = models.CharField(max_length=12, choices=[('normal', 'Normal'), ('high', 'High'), ('urgent', 'Urgent')], default='normal')
    status = models.CharField(max_length=20, choices=STATUS, default='pending', db_index=True)
    accomplishment = models.TextField(blank=True)
    evidence_version = models.ForeignKey('documents.DocumentVersion', on_delete=models.PROTECT, null=True, blank=True)
    completed_on = models.DateField(null=True, blank=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name='verified_activities')
    verified_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='created_activities')
    created_at = models.DateTimeField(auto_now_add=True)
    objects = ActivityQuerySet.as_manager()

    class Meta:
        ordering = ['due_date', '-pk']

    def __str__(self):
        return self.title

    @property
    def is_overdue(self):
        return self.due_date < timezone.localdate() and self.status not in ('completed', 'cancelled')

    def clean(self):
        if self.start_date and self.due_date and self.due_date < self.start_date:
            raise ValidationError({'due_date': 'The due date cannot precede the start date.'})
        if self.parent_id and (self.parent_id == self.pk or self.parent.parent_id):
            raise ValidationError({'parent': 'Choose a top-level project. A task cannot contain itself.'})
        if self.evidence_version_id and self.evidence_version.status not in ('approved', 'effective', 'superseded'):
            raise ValidationError({'evidence_version': 'Choose an approved document version.'})


class ActivityUpdate(models.Model):
    activity = models.ForeignKey(Activity, on_delete=models.PROTECT, related_name='updates')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    old_status = models.CharField(max_length=20, blank=True)
    new_status = models.CharField(max_length=20)
    note = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']
