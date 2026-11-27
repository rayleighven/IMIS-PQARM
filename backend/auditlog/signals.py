"""Django auth signals that need an audit row."""

from django.contrib.auth.signals import user_login_failed
from django.dispatch import receiver

from .models import ActivityLog
from .services import log_action


@receiver(user_login_failed)
def record_failed_login(sender, credentials, **kwargs):
    """django-axes and Django both fire this signal for rejected sign-ins."""
    username = (credentials or {}).get('username') or 'unknown'
    log_action(
        kwargs.get('request'),
        ActivityLog.ACTION_LOGIN_FAILED,
        username,
        f'Failed sign-in attempt for username "{username}".',
    )
