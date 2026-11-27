from django.apps import AppConfig


class AuditlogConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'auditlog'

    def ready(self):
        # Register the failed-login signal receiver.
        from . import signals  # noqa: F401
