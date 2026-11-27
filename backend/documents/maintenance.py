"""Apply approved effectivity dates in this app's own server process."""
import logging
from threading import Event, Thread

from django.db import close_old_connections
from django.utils import timezone

logger = logging.getLogger(__name__)
_started = False


def start_maintenance():
    global _started
    if _started:
        return
    _started = True

    def maintain():
        from .models import DocumentVersion
        from .control_views import activate_version
        from auditlog.services import log_action
        while True:
            close_old_connections()
            try:
                versions = DocumentVersion.objects.filter(status='approved', effective_on__lte=timezone.localdate()).order_by('effective_on', 'created_at', 'pk')
                for version in versions:
                    if activate_version(version):
                        log_action(None, 'version_updated', version, 'Approved revision became effective on its recorded date.')
            except Exception:
                logger.exception('PQARM document effectivity check failed.')
            finally:
                close_old_connections()
            Event().wait(60)

    Thread(target=maintain, daemon=True, name='pqarm-document-effectivity').start()
