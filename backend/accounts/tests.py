from datetime import timedelta
from django.core.management import call_command
from django.core.management.base import CommandError
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from axes.models import AccessAttempt
from .models import User


class UserModelTests(TestCase):
    """Basic tests for custom User model attributes and role helpers."""

    def test_default_role_is_staff(self):
        user = User.objects.create_user(username='staff1', password='Password123!')
        self.assertEqual(user.role, User.ROLE_STAFF)
        self.assertTrue(user.is_staff_member)
        self.assertFalse(user.is_head)
        self.assertFalse(user.is_secretary)
        self.assertIsNone(user.privacy_accepted_at)

    def test_role_properties(self):
        head = User.objects.create_user(username='head1', password='Password123!', role=User.ROLE_HEAD)
        secretary = User.objects.create_user(username='sec1', password='Password123!', role=User.ROLE_SECRETARY)

        self.assertTrue(head.is_head)
        self.assertFalse(head.is_secretary)
        self.assertTrue(secretary.is_secretary)
        self.assertFalse(secretary.is_staff_member)


class UserManagementPermissionTests(TestCase):
    """
    Verify role-based access to User Management:
    Staff gets 403, Secretary gets 403, Head gets 200.
    """

    def setUp(self):
        now = timezone.now()
        self.head_user = User.objects.create_user(
            username='headofficer',
            password='Password123!',
            role=User.ROLE_HEAD,
            privacy_accepted_at=now
        )
        self.secretary_user = User.objects.create_user(
            username='secretary1',
            password='Password123!',
            role=User.ROLE_SECRETARY,
            privacy_accepted_at=now
        )
        self.staff_user = User.objects.create_user(
            username='staffworker',
            email='staffworker@example.test',
            password='Password123!',
            role=User.ROLE_STAFF,
            privacy_accepted_at=now
        )

    def test_staff_gets_403_on_user_list(self):
        self.client.force_login(self.staff_user)
        response = self.client.get(reverse('accounts:user_list'))
        self.assertEqual(response.status_code, 403)

    def test_staff_gets_403_on_user_create(self):
        self.client.force_login(self.staff_user)
        response = self.client.get(reverse('accounts:user_create'))
        self.assertEqual(response.status_code, 403)

    def test_secretary_gets_403_on_user_list(self):
        self.client.force_login(self.secretary_user)
        response = self.client.get(reverse('accounts:user_list'))
        self.assertEqual(response.status_code, 403)

    def test_head_gets_200_on_user_list(self):
        self.client.force_login(self.head_user)
        response = self.client.get(reverse('accounts:user_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'User Management')
        self.assertContains(response, 'headofficer')
        self.assertContains(response, 'staffworker')

    def test_head_can_create_user(self):
        self.client.force_login(self.head_user)
        data = {
            'username': 'newstaff',
            'first_name': 'Juan',
            'last_name': 'Luna',
            'email': 'juan.luna@records.local',
            'role': User.ROLE_STAFF,
            'temporary_password': 'TempPassword123!',
            'confirm_password': 'TempPassword123!',
        }
        response = self.client.post(reverse('accounts:user_create'), data, follow=True)
        self.assertEqual(response.status_code, 200)
        new_u = User.objects.get(username='newstaff')
        self.assertEqual(new_u.role, User.ROLE_STAFF)
        emailed_password = mail.outbox[0].body.split('Temporary password: ', 1)[1].splitlines()[0]
        self.assertTrue(new_u.check_password(emailed_password))
        self.assertFalse(new_u.check_password('TempPassword123!'))
        self.assertTrue(new_u.must_change_password)

    def test_head_cannot_demote_themselves(self):
        self.client.force_login(self.head_user)
        data = {
            'first_name': self.head_user.first_name,
            'last_name': self.head_user.last_name,
            'email': 'head@records.local',
            'role': User.ROLE_STAFF,  # Attempt self-demotion
        }
        response = self.client.post(reverse('accounts:user_role_edit', args=[self.head_user.pk]), data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "You cannot demote yourself from the Head of Office role.")
        self.head_user.refresh_from_db()
        self.assertEqual(self.head_user.role, User.ROLE_HEAD)

    def test_head_cannot_deactivate_themselves(self):
        self.client.force_login(self.head_user)
        response = self.client.post(
            reverse('accounts:user_toggle_active', args=[self.head_user.pk]),
            follow=True
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "You cannot deactivate your own account.")
        self.head_user.refresh_from_db()
        self.assertTrue(self.head_user.is_active)

    def test_head_can_deactivate_other_user(self):
        self.client.force_login(self.head_user)
        response = self.client.post(
            reverse('accounts:user_toggle_active', args=[self.staff_user.pk]),
            follow=True
        )
        self.assertEqual(response.status_code, 200)
        self.staff_user.refresh_from_db()
        self.assertFalse(self.staff_user.is_active)

    def test_head_can_reset_user_password(self):
        self.client.force_login(self.head_user)
        data = {
            'new_password': 'NewPassword123!',
            'confirm_password': 'NewPassword123!',
        }
        response = self.client.post(
            reverse('accounts:user_reset_password', args=[self.staff_user.pk]),
            data,
            follow=True
        )
        self.assertEqual(response.status_code, 200)
        self.staff_user.refresh_from_db()
        emailed_password = mail.outbox[0].body.split('Temporary password: ', 1)[1].splitlines()[0]
        self.assertTrue(self.staff_user.check_password(emailed_password))
        self.assertFalse(self.staff_user.check_password('NewPassword123!'))
        self.assertTrue(self.staff_user.must_change_password)


class PrivacyNoticeFlowTests(TestCase):
    """
    Verify privacy compliance notice flow:
    A first login with privacy_accepted_at=None is redirected to the privacy notice,
    and must accept before accessing protected resources.
    """

    def setUp(self):
        self.user_pending = User.objects.create_user(
            username='pendinguser',
            password='Password123!',
            privacy_accepted_at=None
        )

    def test_unaccepted_user_redirected_to_privacy_notice(self):
        self.client.force_login(self.user_pending)
        response = self.client.get(reverse('home'))
        self.assertRedirects(response, reverse('accounts:privacy_notice'))

    def test_unaccepted_user_can_view_notice_and_accept(self):
        self.client.force_login(self.user_pending)
        # View notice
        response = self.client.get(reverse('accounts:privacy_notice'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Mandatory Privacy Compliance Acknowledgment")

        # Accept policy
        accept_resp = self.client.post(reverse('accounts:privacy_accept'), follow=True)
        self.assertEqual(accept_resp.status_code, 200)
        self.user_pending.refresh_from_db()
        self.assertIsNotNone(self.user_pending.privacy_accepted_at)

        # Subsequent visit to home is permitted
        home_resp = self.client.get(reverse('home'))
        self.assertEqual(home_resp.status_code, 200)


class LockoutTests(TestCase):
    """
    Verify brute force protection:
    Lock an account out after 5 failed attempts for 15 minutes.
    """

    def setUp(self):
        self.user = User.objects.create_user(
            username='lockouttarget',
            password='CorrectPassword123!',
            privacy_accepted_at=timezone.now()
        )
        AccessAttempt.objects.all().delete()

    def test_lockout_after_five_failed_attempts(self):
        login_url = reverse('accounts:login')

        # 5 failed login attempts with wrong password
        for attempt in range(1, 6):
            resp = self.client.post(login_url, {
                'username': 'lockouttarget',
                'password': f'WrongPassword{attempt}'
            })

        # The 6th attempt should trigger lockout (lockout template or HTTP 403)
        resp6 = self.client.post(login_url, {
            'username': 'lockouttarget',
            'password': 'CorrectPassword123!'
        })

        # django-axes renders lockout template or returns 403
        self.assertTrue(
            resp6.status_code == 403 or
            'Account Lockout Active' in resp6.content.decode('utf-8') or
            'Access Temporarily Suspended' in resp6.content.decode('utf-8')
        )


class CreateHeadCommandTests(TestCase):
    """Verify create_head management command."""

    def test_create_head_command(self):
        call_command(
            'create_head',
            username='bossuser',
            email='boss@records.local',
            password='SuperSecretPassword123!',
            first_name='Office',
            last_name='Chief'
        )
        head = User.objects.get(username='bossuser')
        self.assertEqual(head.role, User.ROLE_HEAD)
        self.assertTrue(head.is_head)
        self.assertTrue(head.is_staff)
        self.assertTrue(head.is_superuser)
        self.assertTrue(head.check_password('SuperSecretPassword123!'))

    def test_create_head_duplicate_username_fails(self):
        User.objects.create_user(username='existinghead', password='pw')
        with self.assertRaises(CommandError):
            call_command(
                'create_head',
                username='existinghead',
                email='head@test.com',
                password='Password123!'
            )
