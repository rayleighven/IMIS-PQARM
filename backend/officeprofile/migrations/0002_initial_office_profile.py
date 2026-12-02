from django.db import migrations
from django.utils import timezone


def seed_office(apps, schema_editor):
    Profile = apps.get_model('officeprofile', 'OfficeProfile')
    Person = apps.get_model('officeprofile', 'OfficePersonnel')
    database = schema_editor.connection.alias
    director = Person.objects.using(database).create(full_name='Dr. Asuncion P. Pabalan', designation='PQARM Director', display_order=0)
    secretary = Person.objects.using(database).create(full_name='Nicole Lorenz Iyog', designation='PQARM Secretary', reports_to=director, display_order=0)
    iso = Person.objects.using(database).create(full_name='Evangeline Matildo', designation='ISO Staff', reports_to=secretary, display_order=0)
    paascu = Person.objects.using(database).create(full_name='Rachel', designation='PAASCU Staff', reports_to=secretary, display_order=1)
    name = 'Planning, Quality Assurance, and Risk Management Office'
    description = (
        "The Planning, Quality Assurance, and Risk Management (PQARM) Office of Holy Name University supports the University's commitment to institutional excellence through strategic planning, quality assurance, accreditation, risk management, and continuous improvement.\n\n"
        "The office works collaboratively with academic and administrative units to promote institutional effectiveness, monitor compliance with quality standards, and support the achievement of the University's vision, mission, and goals."
    )
    # Only the exact initial public content supplied for this feature is seeded.
    # No account information or photographs are imported into public records.
    Profile.objects.using(database).create(pk=1, office_name=name, office_description=description,
        publication_status='published', published_at=timezone.now(), published_data={
            'office_name': name, 'office_description': description, 'logo_path': '', 'revision': 1,
            'personnel': [{'id': p.pk, 'full_name': p.full_name, 'designation': p.designation,
                          'reports_to_id': p.reports_to_id, 'display_order': p.display_order,
                          'short_description': '', 'photo_path': '', 'photo_position_x': 50, 'photo_position_y': 35}
                         for p in [director, secretary, iso, paascu]]})


class Migration(migrations.Migration):
    dependencies = [('officeprofile', '0001_initial')]
    operations = [migrations.RunPython(seed_office, migrations.RunPython.noop)]
