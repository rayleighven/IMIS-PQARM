from django.db import migrations


def forward(apps, schema_editor):
    apps.get_model('accounts', 'User').objects.filter(role='staff').update(role='iso')


def backward(apps, schema_editor):
    apps.get_model('accounts', 'User').objects.filter(role='iso').update(role='staff')


class Migration(migrations.Migration):
    dependencies = [('accounts', '0002_user_may_verify_findings_alter_user_role')]
    operations = [migrations.RunPython(forward, backward)]
