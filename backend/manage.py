#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
import sys


def main():
    """Run administrative tasks."""
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'records_system.settings')
    if sys.argv[1:2] == ['runserver']:
        if len(sys.argv) == 2 or sys.argv[2].startswith('-'):
            sys.argv.insert(2, '127.0.0.1:8081')
        if sys.argv[2].rsplit(':', 1)[-1] != '8081':
            raise SystemExit('PQARM IMIS uses port 8081 only. Use: python manage.py runserver 127.0.0.1:8081')
        if os.environ.get('RUN_MAIN') == 'true' or '--noreload' in sys.argv:
            import django
            django.setup()
            from documents.maintenance import start_maintenance
            start_maintenance()
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
