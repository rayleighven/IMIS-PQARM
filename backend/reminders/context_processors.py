from .services import get_current_reminder_count


def reminder_count(request):
    """Makes the live reminder total available to the navbar on every page."""
    return {'reminder_count': get_current_reminder_count(getattr(request, 'user', None))}
