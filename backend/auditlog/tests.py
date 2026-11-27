import tempfile

from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.core.files.uploadedfile import SimpleUploadedFile

from announcements.models import Announcement
from documents.models import Document

from .admin import ActivityLogAdmin
from .models import ActivityLog
from .services import log_action

User = get_user_model()


class ActivityLogServiceTests(TestCase):
    """The helper captures actor, target and IP consistently."""

    def setUp(self):
        self.user = User.objects.create_user(
            username='log_user', password='Password123!',
            role=User.ROLE_HEAD, privacy_accepted_at=timezone.now(),
        )

    def test_request_is_captured_with_user_ip_and_target_snapshot(self):
        request = RequestFactory().post('/somewhere/', REMOTE_ADDR='192.168.1.20')
        request.user = self.user
        document = Document(
            pk=7, reference_number='DOC-2026-9001', title='Sample',
            party='Office', date_received_sent=timezone.localdate(),
        )

        entry = log_action(request, ActivityLog.ACTION_DOCUMENT_EDIT, document, 'Changed title.')

        self.assertEqual(entry.user, self.user)
        self.assertEqual(entry.action, ActivityLog.ACTION_DOCUMENT_EDIT)
        self.assertEqual(entry.target_type, 'document')
        self.assertEqual(entry.target_repr, str(document))
        self.assertEqual(entry.details, 'Changed title.')
        self.assertEqual(entry.ip_address, '192.168.1.20')

    def test_user_instance_and_none_are_accepted(self):
        by_user = log_action(self.user, ActivityLog.ACTION_LOGIN, self.user, 'Direct call.')
        self.assertEqual(by_user.user, self.user)
        self.assertIsNone(by_user.ip_address)

        anonymous = log_action(None, ActivityLog.ACTION_LOGIN_FAILED, 'guest', 'Bad password.')
        self.assertIsNone(anonymous.user)
        self.assertEqual(anonymous.target_type, 'username')
        self.assertEqual(anonymous.target_repr, 'guest')

    def test_invalid_ip_is_not_stored(self):
        request = RequestFactory().post('/somewhere/', REMOTE_ADDR='not-an-ip')
        request.user = self.user
        entry = log_action(request, ActivityLog.ACTION_LOGIN, self.user)
        self.assertIsNone(entry.ip_address)


class AuthLoggingTests(TestCase):
    """Sign-in, sign-out, failed sign-in and user management are logged."""

    def setUp(self):
        self.head = User.objects.create_user(
            username='auth_head', password='Password123!',
            role=User.ROLE_HEAD, privacy_accepted_at=timezone.now(),
        )
        self.staff = User.objects.create_user(
            username='auth_staff', password='Password123!',
            role=User.ROLE_STAFF, privacy_accepted_at=timezone.now(),
        )

    def test_successful_login_and_logout_are_logged(self):
        login = self.client.post(reverse('accounts:login'), {
            'username': 'auth_head', 'password': 'Password123!',
        })
        self.assertEqual(login.status_code, 302)
        login_log = ActivityLog.objects.get(action=ActivityLog.ACTION_LOGIN)
        self.assertEqual(login_log.user, self.head)
        self.assertEqual(login_log.ip_address, '127.0.0.1')

        logout = self.client.post(reverse('accounts:logout'))
        self.assertEqual(logout.status_code, 302)
        logout_log = ActivityLog.objects.get(action=ActivityLog.ACTION_LOGOUT)
        self.assertEqual(logout_log.user, self.head)

    def test_failed_login_logs_username_only(self):
        response = self.client.post(reverse('accounts:login'), {
            'username': 'auth_head', 'password': 'WrongPass123!',
        })
        self.assertEqual(response.status_code, 200)
        failed = ActivityLog.objects.get(action=ActivityLog.ACTION_LOGIN_FAILED)
        self.assertIsNone(failed.user)
        self.assertEqual(failed.target_type, 'username')
        self.assertEqual(failed.target_repr, 'auth_head')
        self.assertEqual(failed.ip_address, '127.0.0.1')
        self.assertNotIn('WrongPass123!', failed.details)

    def test_user_create_edit_deactivate_and_password_reset_are_logged(self):
        self.client.force_login(self.head)

        create_response = self.client.post(reverse('accounts:user_create'), {
            'username': 'new_staff', 'first_name': 'New', 'last_name': 'Staff',
            'email': 'new.staff@example.com', 'role': User.ROLE_STAFF,
        })
        self.assertEqual(create_response.status_code, 302)
        created = User.objects.get(username='new_staff')
        self.assertTrue(ActivityLog.objects.filter(
            action=ActivityLog.ACTION_USER_CREATE, user=self.head, target_repr=str(created),
        ).exists())

        edit_response = self.client.post(
            reverse('accounts:user_role_edit', args=[self.staff.pk]),
            {'first_name': 'Edited', 'last_name': 'Staff',
             'email': 'edited.staff@example.com', 'role': User.ROLE_SECRETARY},
        )
        self.assertEqual(edit_response.status_code, 302)
        self.assertTrue(ActivityLog.objects.filter(
            action=ActivityLog.ACTION_USER_EDIT, user=self.head,
        ).exists())

        reset_response = self.client.post(
            reverse('accounts:user_reset_password', args=[self.staff.pk]),
        )
        self.assertEqual(reset_response.status_code, 302)
        reset_log = ActivityLog.objects.get(action=ActivityLog.ACTION_PASSWORD_RESET)
        self.assertEqual(reset_log.user, self.head)
        self.staff.refresh_from_db()
        self.assertEqual(reset_log.target_repr, str(self.staff))

        deactivate_response = self.client.post(
            reverse('accounts:user_toggle_active', args=[self.staff.pk]),
        )
        self.assertEqual(deactivate_response.status_code, 302)
        self.assertTrue(ActivityLog.objects.filter(
            action=ActivityLog.ACTION_USER_DEACTIVATE, user=self.head,
        ).exists())

    def test_self_service_password_change_is_logged(self):
        self.client.force_login(self.staff)
        response = self.client.post(reverse('accounts:password_change'), {
            'old_password': 'Password123!',
            'new_password1': 'AnotherPass123!',
            'new_password2': 'AnotherPass123!',
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(ActivityLog.objects.filter(
            action=ActivityLog.ACTION_PASSWORD_CHANGE, user=self.staff,
        ).exists())


@override_settings(MEDIA_ROOT=tempfile.gettempdir())
class DocumentLoggingTests(TestCase):
    """Every document workflow action writes one log row."""

    def setUp(self):
        self.head = User.objects.create_user(
            username='doc_head', password='Password123!',
            role=User.ROLE_HEAD, privacy_accepted_at=timezone.now(),
        )
        self.staff = User.objects.create_user(
            username='doc_staff', password='Password123!',
            role=User.ROLE_STAFF, privacy_accepted_at=timezone.now(),
        )
        self.document = Document.objects.create(
            reference_number='DOC-2026-8001', title='Original Title',
            party='Supplier', date_received_sent=timezone.localdate(),
            created_by=self.head,
        )
        self.client.force_login(self.head)

    def document_payload(self, **overrides):
        payload = {
            'title': 'Original Title', 'doc_type': Document.TYPE_LETTER,
            'direction': Document.DIR_INCOMING, 'party': 'Supplier',
            'date_received_sent': timezone.localdate().isoformat(), 'remarks': '',
        }
        payload.update(overrides)
        return payload

    def test_create_and_edit_are_logged(self):
        created = self.client.post(reverse('documents:document_create'), self.document_payload(
            title='Newly Created',
        ))
        self.assertEqual(created.status_code, 302)
        new_doc = Document.objects.get(title='Newly Created')
        self.assertTrue(ActivityLog.objects.filter(
            action=ActivityLog.ACTION_DOCUMENT_CREATE, user=self.head,
            target_repr=str(new_doc),
        ).exists())

        edited = self.client.post(
            reverse('documents:document_edit', args=[self.document.pk]),
            self.document_payload(title='Edited Title'),
        )
        self.assertEqual(edited.status_code, 302)
        edit_log = ActivityLog.objects.get(action=ActivityLog.ACTION_DOCUMENT_EDIT)
        self.assertIn('Original Title', edit_log.details)
        self.assertIn('Edited Title', edit_log.details)

    def test_delete_and_restore_are_logged(self):
        self.client.post(reverse('documents:document_delete', args=[self.document.pk]))
        self.assertTrue(ActivityLog.objects.filter(
            action=ActivityLog.ACTION_DOCUMENT_DELETE, user=self.head,
        ).exists())

        self.client.post(reverse('documents:document_restore', args=[self.document.pk]))
        self.assertTrue(ActivityLog.objects.filter(
            action=ActivityLog.ACTION_DOCUMENT_RESTORE, user=self.head,
        ).exists())

    def test_status_change_assignment_and_attachment_upload_are_logged(self):
        status_response = self.client.post(
            reverse('documents:document_status', args=[self.document.pk]),
            {'status': Document.STATUS_COMPLETED, 'note': 'Finished'},
        )
        self.assertEqual(status_response.status_code, 302)
        status_log = ActivityLog.objects.get(action=ActivityLog.ACTION_DOCUMENT_STATUS)
        self.assertIn(Document.STATUS_RECEIVED, status_log.details)
        self.assertIn(Document.STATUS_COMPLETED, status_log.details)

        assign_response = self.client.post(
            reverse('documents:document_assign', args=[self.document.pk]),
            {'assigned_to': self.staff.pk, 'note': 'Please review'},
        )
        self.assertEqual(assign_response.status_code, 302)
        self.assertTrue(ActivityLog.objects.filter(
            action=ActivityLog.ACTION_DOCUMENT_ASSIGN, user=self.head,
        ).exists())

        upload_response = self.client.post(
            reverse('documents:document_attachment_upload', args=[self.document.pk]),
            {'file': SimpleUploadedFile('note.pdf', b'%PDF-1.4 test', content_type='application/pdf')},
        )
        self.assertEqual(upload_response.status_code, 302)
        attachment_log = ActivityLog.objects.get(action=ActivityLog.ACTION_DOCUMENT_ATTACHMENT)
        self.assertIn('note.pdf', attachment_log.details)
        self.assertEqual(attachment_log.target_repr, str(self.document))


class AnnouncementLoggingTests(TestCase):
    """Publishing, editing and archiving announcements are logged."""

    def setUp(self):
        self.secretary = User.objects.create_user(
            username='log_secretary', password='Password123!',
            role=User.ROLE_SECRETARY, privacy_accepted_at=timezone.now(),
        )
        self.announcement = Announcement.objects.create(
            title='Original Notice', body='Body', created_by=self.secretary,
        )
        self.client.force_login(self.secretary)

    def test_create_edit_and_archive_are_logged(self):
        created = self.client.post(reverse('announcements:announcement_create'), {
            'title': 'New Notice', 'body': 'Details',
        })
        self.assertEqual(created.status_code, 302)
        self.assertTrue(ActivityLog.objects.filter(
            action=ActivityLog.ACTION_ANNOUNCEMENT_CREATE, user=self.secretary,
        ).exists())

        edited = self.client.post(
            reverse('announcements:announcement_edit', args=[self.announcement.pk]),
            {'title': 'Edited Notice', 'body': 'Updated details'},
        )
        self.assertEqual(edited.status_code, 302)
        self.assertTrue(ActivityLog.objects.filter(
            action=ActivityLog.ACTION_ANNOUNCEMENT_EDIT, user=self.secretary,
        ).exists())

        self.head = User.objects.create_user('log_director', password='ValidPassword123!', role=User.ROLE_HEAD, privacy_accepted_at=timezone.now())
        self.client.force_login(self.head)
        archived = self.client.post(
            reverse('announcements:announcement_archive', args=[self.announcement.pk]),
        )
        self.assertEqual(archived.status_code, 302)
        archive_log = ActivityLog.objects.get(action=ActivityLog.ACTION_ANNOUNCEMENT_ARCHIVE)
        self.assertEqual(archive_log.user, self.head)
        self.assertIn('Edited Notice', archive_log.target_repr)


class ActivityLogPageTests(TestCase):
    """Access, filters, pagination and admin read-only rules."""

    def setUp(self):
        self.head = User.objects.create_user(
            username='page_head', password='Password123!',
            role=User.ROLE_HEAD, privacy_accepted_at=timezone.now(),
        )
        self.secretary = User.objects.create_user(
            username='page_secretary', password='Password123!',
            role=User.ROLE_SECRETARY, privacy_accepted_at=timezone.now(),
        )
        self.staff = User.objects.create_user(
            username='page_staff', password='Password123!',
            role=User.ROLE_STAFF, privacy_accepted_at=timezone.now(),
        )
        self.head_log = log_action(self.head, ActivityLog.ACTION_USER_CREATE, self.staff, 'Created staff.')
        self.staff_log = log_action(self.staff, ActivityLog.ACTION_LOGIN, self.staff, 'Signed in.')

    def test_only_head_and_secretary_can_open_the_page(self):
        self.client.force_login(self.staff)
        self.assertEqual(
            self.client.get(reverse('auditlog:activity_log_list')).status_code, 403,
        )

        self.client.force_login(self.secretary)
        self.assertEqual(self.client.get(reverse('auditlog:activity_log_list')).status_code, 403)
        self.client.logout()
        anonymous = self.client.get(reverse('auditlog:activity_log_list'))
        self.assertEqual(anonymous.status_code, 302)
        self.assertIn('/accounts/login/', anonymous.url)

        for manager in [self.head]:
            self.client.force_login(manager)
            response = self.client.get(reverse('auditlog:activity_log_list'))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(len(response.context['logs']), 2)

    def test_filters_by_user_action_and_date_range(self):
        self.client.force_login(self.head)
        url = reverse('auditlog:activity_log_list')

        by_user = self.client.get(url, {'user': self.staff.pk})
        self.assertEqual([log.pk for log in by_user.context['logs']], [self.staff_log.pk])

        by_action = self.client.get(url, {'action': ActivityLog.ACTION_USER_CREATE})
        self.assertEqual([log.pk for log in by_action.context['logs']], [self.head_log.pk])

        # Push one row into the past to exercise the date filters.
        ActivityLog.objects.filter(pk=self.head_log.pk).update(
            created_at=timezone.now() - timezone.timedelta(days=10),
        )
        old_only = self.client.get(url, {
            'date_to': (timezone.localdate() - timezone.timedelta(days=5)).isoformat(),
        })
        self.assertEqual([log.pk for log in old_only.context['logs']], [self.head_log.pk])

        recent_only = self.client.get(url, {
            'date_from': (timezone.localdate() - timezone.timedelta(days=1)).isoformat(),
        })
        self.assertEqual([log.pk for log in recent_only.context['logs']], [self.staff_log.pk])

    def test_pagination_keeps_filter_querystring(self):
        for _ in range(30):
            log_action(self.head, ActivityLog.ACTION_LOGIN, self.head, 'Extra entry.')
        self.client.force_login(self.head)
        url = reverse('auditlog:activity_log_list')

        first = self.client.get(url, {'action': ActivityLog.ACTION_LOGIN})
        self.assertTrue(first.context['is_paginated'])
        self.assertEqual(len(first.context['logs']), 25)
        self.assertIn('action=login', first.context['querystring'])

        second = self.client.get(url, {'action': ActivityLog.ACTION_LOGIN, 'page': 2})
        self.assertEqual(second.context['page_obj'].number, 2)
        self.assertEqual(len(second.context['logs']), 6)

    def test_no_edit_or_delete_controls_on_page(self):
        self.client.force_login(self.head)
        response = self.client.get(reverse('auditlog:activity_log_list'))
        self.assertNotContains(response, 'Delete Log')
        self.assertNotContains(response, 'Edit Log')
        self.assertNotContains(response, '/admin/auditlog/activitylog/')

    def test_admin_has_no_add_change_or_delete_permissions(self):
        model_admin = ActivityLogAdmin(ActivityLog, AdminSite())
        request = RequestFactory().get('/admin/')
        request.user = self.head

        self.assertFalse(model_admin.has_add_permission(request))
        self.assertFalse(model_admin.has_change_permission(request, self.head_log))
        self.assertFalse(model_admin.has_delete_permission(request, self.head_log))
        for field in [f.name for f in ActivityLog._meta.fields]:
            self.assertIn(field, model_admin.readonly_fields)
