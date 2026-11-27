from django.conf import settings
from django.db import models


class Reminder(models.Model):
    """A user's own note to themselves, optionally linked to a document."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='personal_reminders',
        editable=False
    )
    document = models.ForeignKey(
        'documents.Document',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='personal_reminders'
    )
    message = models.CharField(max_length=255, help_text='What do you need to remember?')
    remind_on = models.DateField(help_text='Show this reminder from this date onwards (YYYY-MM-DD)')
    is_done = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Reminder'
        verbose_name_plural = 'Reminders'
        ordering = ['remind_on', '-pk']

    def __str__(self):
        return f'{self.message} ({self.remind_on:%Y-%m-%d})'
