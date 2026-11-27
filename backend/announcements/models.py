from django.conf import settings
from django.db import models
from django.utils import timezone


class AnnouncementQuerySet(models.QuerySet):
    """Helpers for the active/archived announcement lists."""

    def active(self):
        """Not archived and not expired. An empty expires_at means no expiry."""
        return self.filter(is_archived=False).filter(
            models.Q(expires_at__isnull=True) |
            models.Q(expires_at__gt=timezone.now())
        )

    def archived(self):
        return self.filter(is_archived=True)


class Announcement(models.Model):
    """Office-wide notice, published immediately by Head or after approval for others."""

    title = models.CharField(max_length=255, help_text='Short subject of the announcement')
    body = models.TextField(help_text='Full announcement text')
    pinned = models.BooleanField(
        default=False,
        help_text='Pinned announcements appear first in the active list'
    )
    expires_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name='Expires At',
        help_text='Optional date and time after which the announcement is hidden'
    )
    is_archived = models.BooleanField(default=False, help_text='Archived notices are hidden from all users')
    # Existing announcements stay published; new non-Head posts need approval.
    is_approved = models.BooleanField(default=True, db_index=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_announcements',
        editable=False,
    )
    approved_at = models.DateTimeField(null=True, blank=True, editable=False)
    image = models.ImageField(
        upload_to='announcements/images/%Y/%m/',
        null=True,
        blank=True,
        help_text='Optional image to display with the announcement (PNG, JPG, JPEG, GIF, WebP up to 5MB)'
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_announcements',
        editable=False
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = AnnouncementQuerySet.as_manager()

    class Meta:
        verbose_name = 'Announcement'
        verbose_name_plural = 'Announcements'
        # Pinned first, then newest first.
        ordering = ['-pinned', '-created_at', '-pk']

    def __str__(self):
        return self.title

    @property
    def is_expired(self):
        return self.expires_at is not None and self.expires_at <= timezone.now()

    def mark_read_for(self, user):
        """Record a read once per user; repeat views keep the first read_at."""
        read, _created = AnnouncementRead.objects.get_or_create(
            announcement=self, user=user,
        )
        return read


class AnnouncementRead(models.Model):
    """Read receipt for one user and one announcement (one row per pair)."""

    announcement = models.ForeignKey(
        Announcement,
        on_delete=models.CASCADE,
        related_name='reads'
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='announcement_reads'
    )
    read_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Announcement Read'
        verbose_name_plural = 'Announcement Reads'
        unique_together = ('announcement', 'user')
        ordering = ['-read_at', '-pk']

    def __str__(self):
        return f'{self.user} read {self.announcement}'
