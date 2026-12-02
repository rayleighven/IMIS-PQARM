from io import BytesIO
from tempfile import TemporaryDirectory
import os

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from auditlog.models import ActivityLog
from .forms import PersonnelForm
from .models import OfficePersonnel, OfficeProfile
from .services import asset_token, image_url, presentation, snapshot

User = get_user_model()


def uploaded_image(name='portrait.png', format='PNG'):
    output = BytesIO()
    Image.new('RGB', (120, 160), '#123d25').save(output, format)
    return SimpleUploadedFile(name, output.getvalue(), content_type='image/' + format.lower())


class OfficeProfileTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.director = User.objects.create_user(username='profile-director', role='head', privacy_accepted_at=timezone.now())
        cls.secretary = User.objects.create_user(username='profile-secretary', role='secretary', privacy_accepted_at=timezone.now())
        cls.iso = User.objects.create_user(username='profile-iso', role='iso', privacy_accepted_at=timezone.now())
        cls.paascu = User.objects.create_user(username='profile-paascu', role='paascu', privacy_accepted_at=timezone.now())

    def setUp(self):
        self.files = TemporaryDirectory()
        self.addCleanup(self.files.cleanup)
        self.override = override_settings(MEDIA_ROOT=self.files.name)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.profile = OfficeProfile.objects.get(pk=1)
        self.person = OfficePersonnel.objects.get(full_name='Rachel')
        self.manager = OfficePersonnel.objects.get(full_name='Nicole Lorenz Iyog')

    def sign_in(self, user):
        self.client.force_login(user, backend='django.contrib.auth.backends.ModelBackend')

    def revision(self):
        return OfficeProfile.objects.get(pk=1).revision

    def post_person(self, person=None, **overrides):
        data = {'full_name': 'New Office Colleague', 'designation': 'Quality Staff', 'short_description': '',
                'reports_to': self.manager.pk, 'display_order': 4, 'is_visible': 'on',
                'photo_position_x': 50, 'photo_position_y': 35, 'expected_revision': self.revision()}
        if person:
            data.update(full_name=person.full_name, designation=person.designation,
                        reports_to=person.reports_to_id or '', display_order=person.display_order)
        data.update(overrides)
        return self.client.post(reverse('officeprofile:personnel_edit', args=[person.pk]) if person else reverse('officeprofile:personnel_create'), data)

    def publish(self):
        return self.client.post(reverse('officeprofile:publish'), {'expected_revision': self.revision()})

    def test_seeded_public_profile_is_accessible_without_an_account(self):
        response = self.client.get('/pqarm')
        self.assertEqual(response.status_code, 200)
        for text in ['Dr. Asuncion P. Pabalan', 'Nicole Lorenz Iyog', 'Evangeline Matildo', 'Rachel', 'About PQARM']:
            self.assertContains(response, text)
        self.assertContains(response, 'alt="Default profile avatar"', count=4)
        self.assertNotContains(response, 'pqarm-sidebar')
        self.assertEqual(self.person.reports_to_id, self.manager.pk)

    def test_public_data_is_database_driven_and_escaped(self):
        self.sign_in(self.director)
        self.client.post(reverse('officeprofile:information'), {'office_name': 'Office <script>alert(1)</script>',
            'office_description': 'Updated university description.', 'expected_revision': self.revision(), 'action': 'publish'})
        self.client.logout()
        response = self.client.get('/pqarm')
        self.assertContains(response, 'Updated university description.')
        self.assertContains(response, '&lt;script&gt;')
        self.assertNotContains(response, '<script>alert(1)</script>')

    def test_anonymous_management_requests_require_authentication(self):
        for name in ['manage', 'information', 'personnel_create', 'preview', 'publish']:
            response = self.client.post(reverse('officeprofile:' + name), {})
            self.assertEqual(response.status_code, 302, name)
            self.assertIn('/accounts/login/', response.url)

    def test_iso_and_paascu_have_read_access_without_mutation(self):
        for user in [self.iso, self.paascu]:
            self.sign_in(user)
            for name in ['manage', 'information', 'preview']:
                self.assertEqual(self.client.get(reverse('officeprofile:' + name)).status_code, 200, name)
            self.assertEqual(self.client.post(reverse('officeprofile:information'), {}).status_code, 403)
            self.assertEqual(self.client.get(reverse('officeprofile:personnel_create')).status_code, 403)
            self.assertEqual(self.post_person(self.person).status_code, 403)
            self.assertEqual(self.client.post(reverse('officeprofile:personnel_archive', args=[self.person.pk])).status_code, 403)
            self.assertEqual(self.publish().status_code, 403)

    def test_secretary_drafts_never_replace_published_content(self):
        self.sign_in(self.secretary)
        self.assertEqual(self.post_person(self.person, full_name='Draft Rachel').status_code, 302)
        self.assertContains(self.client.get('/pqarm'), '>Rachel<')
        self.assertNotContains(self.client.get('/pqarm'), 'Draft Rachel')
        self.assertContains(self.client.get(reverse('officeprofile:preview')), 'Draft Rachel')
        self.assertEqual(self.publish().status_code, 403)
        self.sign_in(self.director)
        self.assertEqual(self.publish().status_code, 302)
        self.assertContains(self.client.get('/pqarm'), 'Draft Rachel')

    def test_secretary_information_is_a_draft_and_cannot_publish_by_action(self):
        self.sign_in(self.secretary)
        data = {'office_name': 'Edited office', 'office_description': 'Draft text', 'expected_revision': self.revision()}
        self.assertEqual(self.client.post(reverse('officeprofile:information'), data).status_code, 302)
        self.assertNotContains(self.client.get('/pqarm'), 'Draft text')
        data.update(action='publish', expected_revision=self.revision())
        self.assertEqual(self.client.post(reverse('officeprofile:information'), data).status_code, 403)

    def test_create_edit_archive_restore_and_publish(self):
        self.sign_in(self.director)
        self.assertEqual(self.post_person().status_code, 302)
        person = OfficePersonnel.objects.get(full_name='New Office Colleague')
        self.assertEqual(self.post_person(person, designation='Updated designation').status_code, 302)
        self.publish()
        self.assertContains(self.client.get('/pqarm'), 'Updated designation')
        for operation in ['archive', 'restore']:
            self.assertEqual(self.client.post(reverse('officeprofile:personnel_' + operation, args=[person.pk]),
                {'expected_revision': self.revision()}).status_code, 302)
            person.refresh_from_db()
            self.assertEqual(person.deleted_at is None, operation == 'restore')
            self.publish()
            response = self.client.get('/pqarm')
            if operation == 'restore': self.assertContains(response, person.full_name)
            else: self.assertNotContains(response, person.full_name)
        self.assertTrue(ActivityLog.objects.filter(action='office_personnel_created', user=self.director).exists())
        self.assertTrue(ActivityLog.objects.filter(action='office_personnel_archived', user=self.director).exists())
        self.assertTrue(ActivityLog.objects.filter(action='office_personnel_restored', user=self.director).exists())

    def test_archiving_supervisor_with_active_reports_is_blocked(self):
        self.sign_in(self.secretary)
        response = self.client.post(reverse('officeprofile:personnel_archive', args=[self.manager.pk]), {'expected_revision': self.revision()}, follow=True)
        self.assertContains(response, 'Reassign or archive')
        self.manager.refresh_from_db()
        self.assertIsNone(self.manager.deleted_at)

    def test_restoring_under_archived_supervisor_is_blocked(self):
        OfficePersonnel.objects.filter(pk__in=[self.person.pk, self.manager.pk]).update(deleted_at=timezone.now())
        self.sign_in(self.director)
        response = self.client.post(reverse('officeprofile:personnel_restore', args=[self.person.pk]), {'expected_revision': self.revision()}, follow=True)
        self.assertContains(response, 'Choose an active supervisor')
        self.person.refresh_from_db()
        self.assertIsNotNone(self.person.deleted_at)

    def test_self_and_descendant_reporting_are_rejected(self):
        self.sign_in(self.director)
        for person, supervisor in [(self.person, self.person), (self.manager, self.person)]:
            response = self.post_person(person, reports_to=supervisor.pk)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context['form'].errors)
            person.refresh_from_db()
            self.assertNotEqual(person.reports_to_id, supervisor.pk)

    def test_database_constraint_blocks_self_reporting(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            OfficePersonnel.objects.filter(pk=self.person.pk).update(reports_to_id=self.person.pk)

    def test_hidden_supervisor_hides_branch_and_relationships_remain_configurable(self):
        self.sign_in(self.director)
        self.post_person(self.manager, is_visible='')
        self.publish()
        response = self.client.get('/pqarm')
        self.assertNotContains(response, 'Nicole Lorenz Iyog')
        self.assertNotContains(response, 'Rachel')
        director = OfficePersonnel.objects.get(designation='PQARM Director')
        self.post_person(self.person, reports_to=director.pk)
        self.publish()
        self.assertContains(self.client.get('/pqarm'), 'Rachel')

    def test_stale_edit_and_stale_publish_are_rejected(self):
        self.sign_in(self.director)
        before = self.revision()
        self.post_person(self.person, short_description='First edit')
        response = self.post_person(self.person, short_description='Stale edit', expected_revision=before)
        self.assertContains(response, 'Someone changed the office profile')
        self.person.refresh_from_db()
        self.assertEqual(self.person.short_description, 'First edit')
        self.client.post(reverse('officeprofile:publish'), {'expected_revision': before})
        self.assertNotContains(self.client.get('/pqarm'), 'First edit')

    def test_photographs_need_director_approval_and_publication(self):
        self.sign_in(self.secretary)
        self.assertEqual(self.post_person(self.person, profile_photo_path=uploaded_image(), photo_approved='on').status_code, 302)
        self.person.refresh_from_db()
        self.assertFalse(self.person.photo_approved)
        path = self.person.profile_photo_path.name
        self.assertTrue(path.endswith('.webp'))
        self.assertNotContains(self.client.get('/pqarm'), asset_token(path))
        draft_url = image_url('personnel', self.person.pk, path, preview=True)
        self.client.logout()
        self.assertEqual(self.client.get(draft_url).status_code, 302)
        public_url = image_url('personnel', self.person.pk, path)
        self.assertEqual(self.client.get(public_url).status_code, 404)
        self.sign_in(self.director)
        self.publish()
        self.assertEqual(self.client.get(public_url).status_code, 404)
        self.post_person(self.person, photo_approved='on')
        self.publish()
        response = self.client.get(public_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/webp')
        response.close()

    def test_photo_replacement_and_removal_keep_old_public_image_until_publication(self):
        self.sign_in(self.director)
        self.post_person(self.person, profile_photo_path=uploaded_image(), photo_approved='on')
        self.person.refresh_from_db()
        old = self.person.profile_photo_path.name
        storage = self.person.profile_photo_path.storage
        self.publish()
        old_url = image_url('personnel', self.person.pk, old)
        self.sign_in(self.secretary)
        with self.captureOnCommitCallbacks(execute=True):
            self.post_person(self.person, profile_photo_path=uploaded_image())
        self.assertTrue(storage.exists(old))
        response = self.client.get(old_url)
        self.assertEqual(response.status_code, 200)
        response.close()
        self.person.refresh_from_db()
        self.assertNotEqual(self.person.profile_photo_path.name, old)
        self.assertFalse(self.person.photo_approved)
        self.sign_in(self.director)
        with self.captureOnCommitCallbacks(execute=True): self.publish()
        self.assertFalse(storage.exists(old))
        self.assertEqual(self.client.get(old_url).status_code, 404)
        current = self.person.profile_photo_path.name
        with self.captureOnCommitCallbacks(execute=True): self.post_person(self.person, remove_photo='on')
        self.assertFalse(storage.exists(current))
        self.person.refresh_from_db()
        self.assertFalse(self.person.profile_photo_path)

    def test_original_uploaded_logo_is_preserved_byte_for_byte(self):
        self.sign_in(self.director)
        upload = uploaded_image('logo.png')
        original = upload.read(); upload.seek(0)
        response = self.client.post(reverse('officeprofile:information'), {'office_name': self.profile.office_name,
            'office_description': self.profile.office_description, 'logo_path': upload,
            'expected_revision': self.revision(), 'action': 'publish'})
        self.assertEqual(response.status_code, 302)
        self.profile.refresh_from_db()
        with self.profile.logo_path.open('rb') as saved: self.assertEqual(saved.read(), original)
        public_url = image_url('logo', 1, self.profile.logo_path.name)
        self.client.logout()
        response = self.client.get(public_url)
        self.assertEqual(response.status_code, 200)
        response.close()

    def test_spoofed_oversized_and_unsupported_images_are_rejected(self):
        self.sign_in(self.director)
        files = [SimpleUploadedFile('photo.png', b'<svg onload="bad()"/>', content_type='image/png'),
                 uploaded_image('photo.jpg', 'PNG'), uploaded_image('photo.gif', 'GIF'),
                 SimpleUploadedFile('photo.png', b'x' * (5 * 1024 * 1024 + 1), content_type='image/png')]
        for file in files:
            response = self.post_person(self.person, profile_photo_path=file)
            self.assertEqual(response.status_code, 200)
            self.assertIn('profile_photo_path', response.context['form'].errors)

    def test_public_methods_are_read_only_and_csrf_is_required_for_edits(self):
        self.assertEqual(self.client.post('/pqarm', {}).status_code, 405)
        self.assertEqual(self.client.post('/pqarm/scan', {}).status_code, 405)
        protected = Client(enforce_csrf_checks=True)
        protected.force_login(self.director, backend='django.contrib.auth.backends.ModelBackend')
        self.assertEqual(protected.post(reverse('officeprofile:personnel_create'), {}).status_code, 403)
        self.sign_in(self.director)
        self.assertEqual(self.client.get(reverse('officeprofile:publish')).status_code, 405)
        self.assertEqual(self.client.get(reverse('officeprofile:personnel_archive', args=[self.person.pk])).status_code, 405)

    def test_only_scanner_can_request_camera_and_public_routes_bypass_onboarding(self):
        scanner = self.client.get('/pqarm/scan')
        self.assertEqual(scanner.status_code, 200)
        self.assertIn('camera=(self)', scanner['Permissions-Policy'])
        self.assertIn('worker-src', scanner['Content-Security-Policy'])
        self.assertIn('camera=()', self.client.get('/pqarm')['Permissions-Policy'])
        User.objects.filter(pk=self.iso.pk).update(must_change_password=True,
            temporary_password_expires_at=timezone.now() + timezone.timedelta(hours=1), privacy_accepted_at=None)
        self.sign_in(User.objects.get(pk=self.iso.pk))
        self.assertEqual(self.client.get('/pqarm').status_code, 200)
        self.assertEqual(self.client.get('/pqarm/scan').status_code, 200)
        self.assertEqual(self.client.get(reverse('officeprofile:manage')).status_code, 302)

    def test_search_and_archive_filters_and_private_storage(self):
        self.sign_in(self.secretary)
        response = self.client.get(reverse('officeprofile:manage'), {'q': 'Rachel'})
        self.assertContains(response, 'Rachel')
        self.assertNotContains(response, 'Evangeline Matildo')
        self.assertEqual(self.client.get('/media/office-profile/photos/example.png').status_code, 404)
        self.assertEqual(self.client.get('/pqarm/assets/personnel/1/../../documents/').status_code, 404)

    def test_public_snapshot_has_only_allowlisted_office_fields(self):
        data = snapshot(self.profile)
        self.assertNotIn('created_by', data['personnel'][0])
        self.assertNotIn('email', data['personnel'][0])
        self.assertNotIn('password', str(data))
        tree = presentation(data)['tree']
        self.assertEqual(len(tree), 1)
        self.assertEqual(len(tree[0]['children'][0]['children']), 2)

    def test_publishing_rejects_corrupted_cycles_without_partial_office_changes(self):
        OfficePersonnel.objects.filter(pk=self.manager.pk).update(reports_to_id=self.person.pk)
        self.sign_in(self.director)
        response = self.client.post(reverse('officeprofile:information'), {'office_name': 'Must not be saved',
            'office_description': 'Invalid hierarchy', 'expected_revision': self.revision(), 'action': 'publish'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'cannot report to themselves')
        self.profile.refresh_from_db()
        self.assertNotEqual(self.profile.office_name, 'Must not be saved')
        self.assertEqual(self.profile.revision, 1)

    def test_orphan_cleanup_keeps_recent_archived_and_published_images(self):
        self.sign_in(self.director)
        self.post_person(self.person, profile_photo_path=uploaded_image(), photo_approved='on')
        self.publish()
        self.person.refresh_from_db()
        protected_path = self.person.profile_photo_path.name
        storage = self.person.profile_photo_path.storage
        orphan = storage.save('office-profile/photos/' + 'a' * 32 + '.png', uploaded_image())
        recent = storage.save('office-profile/photos/' + 'b' * 32 + '.png', uploaded_image())
        other = storage.save('documents/' + 'c' * 32 + '.png', uploaded_image())
        old_time = (timezone.now() - timezone.timedelta(days=2)).timestamp()
        for path in [orphan, protected_path, other]: os.utime(storage.path(path), (old_time, old_time))
        self.client.post(reverse('officeprofile:personnel_archive', args=[self.person.pk]), {'expected_revision': self.revision()})
        call_command('cleanup_office_profile_images', stdout=BytesIOText())
        self.assertTrue(storage.exists(orphan))
        call_command('cleanup_office_profile_images', delete=True, stdout=BytesIOText())
        self.assertFalse(storage.exists(orphan))
        for path in [recent, protected_path, other]: self.assertTrue(storage.exists(path), path)


class BytesIOText:
    def write(self, value):
        pass
