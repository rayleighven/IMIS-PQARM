from django.db import migrations


def preserve_admins(apps, schema_editor):
    apps.get_model('accounts', 'User').objects.filter(is_superuser=True, role__in=['iso', 'staff']).update(role='head')


class Migration(migrations.Migration):
    dependencies = [('accounts', '0003_preserve_existing_staff')]
    operations = [migrations.RunPython(preserve_admins, migrations.RunPython.noop)]
