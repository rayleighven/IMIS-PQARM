from django.conf import settings
from django.db import models


class ActivityLog(models.Model):
    """Append-only audit trail of important office actions."""

    ACTION_LOGIN = 'login'
    ACTION_LOGOUT = 'logout'
    ACTION_LOGIN_FAILED = 'login_failed'
    ACTION_USER_CREATE = 'user_create'
    ACTION_USER_EDIT = 'user_edit'
    ACTION_USER_DEACTIVATE = 'user_deactivate'
    ACTION_USER_ACTIVATE = 'user_activate'
    ACTION_PASSWORD_RESET = 'password_reset'
    ACTION_PASSWORD_CHANGE = 'password_change'
    ACTION_DOCUMENT_CREATE = 'document_create'
    ACTION_DOCUMENT_EDIT = 'document_edit'
    ACTION_DOCUMENT_DELETE = 'document_delete'
    ACTION_DOCUMENT_RESTORE = 'document_restore'
    ACTION_DOCUMENT_STATUS = 'document_status'
    ACTION_DOCUMENT_ASSIGN = 'document_assign'
    ACTION_DOCUMENT_ATTACHMENT = 'document_attachment'
    ACTION_DOCUMENT_APPROVE = 'document_approved'
    ACTION_ANNOUNCEMENT_CREATE = 'announcement_create'
    ACTION_ANNOUNCEMENT_EDIT = 'announcement_edit'
    ACTION_ANNOUNCEMENT_ARCHIVE = 'announcement_archive'
    ACTION_ANNOUNCEMENT_UNARCHIVE = 'announcement_unarchive'
    ACTION_ANNOUNCEMENT_APPROVE = 'announcement_approved'

    ACTION_CHOICES = [
        (ACTION_LOGIN, 'Sign in'),
        (ACTION_LOGOUT, 'Sign out'),
        (ACTION_LOGIN_FAILED, 'Failed sign in'),
        (ACTION_USER_CREATE, 'User created'),
        (ACTION_USER_EDIT, 'User edited'),
        (ACTION_USER_DEACTIVATE, 'User deactivated'),
        (ACTION_USER_ACTIVATE, 'User activated'),
        (ACTION_PASSWORD_RESET, 'Password reset'),
        (ACTION_PASSWORD_CHANGE, 'Password changed'),
        (ACTION_DOCUMENT_CREATE, 'Document created'),
        (ACTION_DOCUMENT_EDIT, 'Document edited'),
        (ACTION_DOCUMENT_DELETE, 'Document deleted'),
        (ACTION_DOCUMENT_RESTORE, 'Document restored'),
        (ACTION_DOCUMENT_STATUS, 'Document status changed'),
        (ACTION_DOCUMENT_ASSIGN, 'Document assigned'),
        (ACTION_DOCUMENT_ATTACHMENT, 'Attachment uploaded'),
        (ACTION_DOCUMENT_APPROVE, 'Document approved'),
        (ACTION_ANNOUNCEMENT_CREATE, 'Announcement created'),
        (ACTION_ANNOUNCEMENT_EDIT, 'Announcement edited'),
        (ACTION_ANNOUNCEMENT_ARCHIVE, 'Announcement archived'),
        (ACTION_ANNOUNCEMENT_UNARCHIVE, 'Announcement restored'),
        (ACTION_ANNOUNCEMENT_APPROVE, 'Announcement approved'),
    ]

    ACTION_CHOICES += [(key, label) for key, label in [
        ('office_updated', 'Office directory updated'), ('activity_updated', 'Activity updated'),
        ('request_updated', 'Document request updated'), ('version_updated', 'Document version updated'),
        ('audit_updated', 'Internal audit updated'),
        ('office_profile_updated', 'Office profile draft updated'),
        ('office_profile_published', 'Office profile published'),
        ('office_personnel_created', 'Office personnel created'),
        ('office_personnel_edited', 'Office personnel edited'),
        ('office_personnel_archived', 'Office personnel archived'),
        ('office_personnel_restored', 'Office personnel restored')]]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='activity_logs',
        help_text='Signed-in user responsible; empty for a failed anonymous sign-in.'
    )
    action = models.CharField(max_length=40, choices=ACTION_CHOICES, db_index=True)
    target_type = models.CharField(
        max_length=40, blank=True,
        help_text='Model or object type the action was performed on.'
    )
    target_repr = models.CharField(
        max_length=255, blank=True,
        help_text='Human-readable snapshot of the target at the time of the action.'
    )
    details = models.TextField(blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = 'Activity Log'
        verbose_name_plural = 'Activity Logs'
        ordering = ['-created_at', '-pk']

    def __str__(self):
        who = self.user.username if self.user else 'anonymous'
        return f'{self.created_at:%Y-%m-%d %H:%M} | {who} | {self.get_action_display()} | {self.target_repr}'
