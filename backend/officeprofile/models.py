from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q


def logo_upload_path(instance, filename):
    return f'office-profile/logos/{uuid4().hex}{Path(filename).suffix.lower()}'


def photo_upload_path(instance, filename):
    return f'office-profile/photos/{uuid4().hex}{Path(filename).suffix.lower()}'


class OfficeProfile(models.Model):
    """Editable working copy and the last Director-approved public snapshot."""
    office_name = models.CharField(max_length=250)
    office_description = models.TextField(max_length=12000)
    logo_path = models.ImageField('Approved office logo', upload_to=logo_upload_path, blank=True)
    publication_status = models.CharField(max_length=12, choices=[('draft', 'Awaiting publication'), ('published', 'Published')], default='draft')
    revision = models.PositiveBigIntegerField(default=1)
    published_data = models.JSONField(default=dict, blank=True, editable=False)
    published_at = models.DateTimeField(null=True, blank=True, editable=False)
    published_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+', editable=False)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'office_profiles'
        constraints = [models.CheckConstraint(condition=Q(pk=1), name='single_pqarm_office_profile')]

    def __str__(self):
        return self.office_name


class OfficePersonnel(models.Model):
    full_name = models.CharField(max_length=180)
    designation = models.CharField(max_length=180)
    profile_photo_path = models.ImageField('Profile photograph', upload_to=photo_upload_path, blank=True)
    short_description = models.TextField(max_length=800, blank=True)
    reports_to = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='direct_reports', verbose_name='Immediate supervisor')
    display_order = models.PositiveIntegerField(default=0, validators=[MaxValueValidator(10000)])
    is_visible = models.BooleanField(default=True, verbose_name='Visible on the public profile')
    photo_approved = models.BooleanField(default=False, verbose_name='Photograph approved for public publication')
    photo_position_x = models.PositiveSmallIntegerField(default=50, validators=[MinValueValidator(0), MaxValueValidator(100)])
    photo_position_y = models.PositiveSmallIntegerField(default=35, validators=[MinValueValidator(0), MaxValueValidator(100)])
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        db_table = 'office_personnel'
        ordering = ['display_order', 'pk']
        constraints = [models.CheckConstraint(condition=~Q(pk=F('reports_to_id')), name='personnel_cannot_report_to_self')]

    def __str__(self):
        return f'{self.full_name} ({self.designation})'

    def clean(self):
        super().clean()
        seen = {self.pk} if self.pk else set()
        supervisor_id = self.reports_to_id
        while supervisor_id is not None:
            if supervisor_id in seen:
                raise ValidationError({'reports_to': 'A person cannot report to themselves or one of their descendants.'})
            seen.add(supervisor_id)
            supervisor = type(self).objects.filter(pk=supervisor_id).values('reports_to_id', 'deleted_at').first()
            if supervisor is None or supervisor['deleted_at'] is not None:
                raise ValidationError({'reports_to': 'Choose an active supervisor. Restore or reassign archived supervisors first.'})
            supervisor_id = supervisor['reports_to_id']
