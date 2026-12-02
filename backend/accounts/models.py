from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone
from .managers import PQARMUserManager


class User(AbstractUser):
    """
    Custom user model for the Office Document Records Management System.
    PQARM roles. The existing head identifier is retained for account continuity.
    """
    ROLE_HEAD = 'head'
    ROLE_DIRECTOR = ROLE_HEAD
    ROLE_SECRETARY = 'secretary'
    ROLE_ISO = 'iso'
    ROLE_PAASCU = 'paascu'
    ROLE_STAFF = ROLE_ISO
    objects = PQARMUserManager()

    ROLE_CHOICES = [
        (ROLE_HEAD, 'PQARM Director'),
        (ROLE_SECRETARY, 'PQARM Secretary'),
        (ROLE_ISO, 'ISO Staff'),
        (ROLE_PAASCU, 'PAASCU Staff'),
    ]

    role = models.CharField(
        max_length=20,
        choices=ROLE_CHOICES,
        default=ROLE_STAFF,
        help_text='Designated system role determining access and permissions.'
    )
    privacy_accepted_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text='Timestamp when the user accepted the privacy compliance policy.'
    )

    class Meta:
        verbose_name = 'User'
        verbose_name_plural = 'Users'
        ordering = ['username']

    may_verify_findings = models.BooleanField(default=False, verbose_name='Designated audit verifier')
    must_change_password = models.BooleanField(
        default=False,
        help_text='Requires the user to replace an emailed temporary password before using IMIS.',
    )
    temporary_password_expires_at = models.DateTimeField(null=True, blank=True)

    @property
    def temporary_password_is_expired(self):
        return self.must_change_password and (
            self.temporary_password_expires_at is None
            or self.temporary_password_expires_at <= timezone.now()
        )

    @property
    def needs_password_setup(self):
        return self.must_change_password and not self.has_usable_password()

    def __str__(self):
        full_name = self.get_full_name()
        if full_name:
            return f"{full_name} ({self.get_role_display()})"
        return f"{self.username} ({self.get_role_display()})"

    @property
    def is_head(self):
        return self.role == self.ROLE_HEAD

    @property
    def is_secretary(self):
        return self.role == self.ROLE_SECRETARY

    @property
    def is_staff_member(self):
        return self.role in (self.ROLE_ISO, self.ROLE_PAASCU, 'staff')

    @property
    def is_director(self):
        return self.is_head

    @property
    def is_iso(self):
        return self.role in (self.ROLE_ISO, 'staff')

    @property
    def is_paascu(self):
        return self.role == self.ROLE_PAASCU

    @property
    def can_verify_findings(self):
        return self.is_director or (self.is_iso and self.may_verify_findings)
