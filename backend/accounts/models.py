from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """
    Custom user model for the Office Document Records Management System.
    Supports 3 discrete roles: head, secretary, staff.
    """
    ROLE_HEAD = 'head'
    ROLE_SECRETARY = 'secretary'
    ROLE_STAFF = 'staff'

    ROLE_CHOICES = [
        (ROLE_HEAD, 'Head of Office'),
        (ROLE_SECRETARY, 'Secretary'),
        (ROLE_STAFF, 'Staff Member'),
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
        return self.role == self.ROLE_STAFF
