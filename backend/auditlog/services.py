"""Single entry point for writing activity log rows."""

from django.core.exceptions import ValidationError
from django.core.validators import validate_ipv46_address
from django.http import HttpRequest

from .models import ActivityLog


def _client_ip(request):
    """Use the direct peer address; X-Forwarded-For is easy to spoof."""
    candidate = request.META.get('REMOTE_ADDR') or ''
    try:
        validate_ipv46_address(candidate)
        return candidate
    except ValidationError:
        return None


def _target_fields(target):
    if target is None:
        return '', ''
    if isinstance(target, str):
        # Used for failed logins: the attempted username is the target.
        return 'username', target[:255]
    meta = getattr(target, '_meta', None)
    target_type = meta.model_name if meta is not None else type(target).__name__.lower()
    return target_type, str(target)[:255]


def log_action(request_or_user, action, target, details=''):
    """
    Record one action.

    `request_or_user` is normally the request (so the actor and IP are captured),
    but a user instance is accepted for calls made outside a request.
    Pass None for anonymous events such as a failed sign-in.
    """
    request = None
    user = None
    if isinstance(request_or_user, HttpRequest):
        request = request_or_user
        request_user = getattr(request, 'user', None)
        if request_user is not None and request_user.is_authenticated:
            user = request_user
    elif request_or_user is not None and getattr(request_or_user, 'is_authenticated', False):
        user = request_or_user

    target_type, target_repr = _target_fields(target)
    return ActivityLog.objects.create(
        user=user,
        action=action,
        target_type=target_type,
        target_repr=target_repr,
        details=str(details or ''),
        ip_address=_client_ip(request) if request is not None else None,
    )
