"""End-to-end credential delivery and the first-sign-in access boundary."""
from datetime import timedelta
from email import message_from_bytes
from smtplib import SMTPException
from unittest.mock import ANY, patch
from urllib.parse import urlsplit

from django.contrib.auth import password_validation
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from auditlog.models import ActivityLog
from .forms import AccountPasswordChangeForm
from .models import User


class CredentialFlowTests(TestCase):
    def setUp(self):
        self.director = User.objects.create_user(
            username='director', email='director@example.test',
            password='DirectorOriginal42!', role=User.ROLE_HEAD,
            privacy_accepted_at=timezone.now(), is_staff=True, is_superuser=True,
        )
        self.staff = User.objects.create_user(
            username='iso', email='iso@example.test', password='OriginalStaff42!',
            role=User.ROLE_ISO, privacy_accepted_at=timezone.now(),
        )
        self.client.force_login(self.director)
        self.create_url = reverse('accounts:user_create')
        self.reset_url = reverse('accounts:user_reset_password', args=[self.staff.pk])
        self.payload = {
            'username': 'newsecretary', 'first_name': 'Maria', 'last_name': 'Cruz',
            'email': 'maria@example.test', 'role': User.ROLE_SECRETARY,
        }

    def emailed_password(self):
        return mail.outbox[-1].body.split('Temporary password: ', 1)[1].splitlines()[0]

    def assert_credential_not_disclosed(self, password, response):
        self.assertNotContains(response, password)
        self.assertFalse(ActivityLog.objects.filter(details__contains=password).exists())
        self.assertFalse(ActivityLog.objects.filter(target_repr__contains=password).exists())

    def create_account(self):
        response = self.client.post(self.create_url, self.payload, follow=True)
        self.assertEqual(response.status_code, 200)
        return User.objects.get(username=self.payload['username']), self.emailed_password(), response

    def test_director_forms_have_no_password_fields(self):
        for url in (self.create_url, self.reset_url):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'type="password"')
                self.assertNotContains(response, 'name="temporary_password"')
                self.assertNotContains(response, 'name="new_password"')

    def test_creation_emails_valid_random_credentials_to_recipient_only(self):
        before = timezone.now()
        user, password, response = self.create_account()
        message = mail.outbox[0]
        self.assertEqual(message.to, ['maria@example.test'])
        self.assertEqual(message.cc, [])
        self.assertEqual(message.bcc, [])
        self.assertEqual(message.from_email, 'imis@example.test')
        self.assertIn('Username: newsecretary', message.body)
        self.assertIn('http://127.0.0.1:8081/accounts/login/', message.body)
        self.assertTrue(user.check_password(password))
        self.assertGreaterEqual(len(password), 20)
        password_validation.validate_password(password, user=user)
        self.assertTrue(user.must_change_password)
        self.assertGreaterEqual(user.temporary_password_expires_at, before + timedelta(hours=24))
        self.assertLessEqual(user.temporary_password_expires_at, timezone.now() + timedelta(hours=24))
        self.assert_credential_not_disclosed(password, response)
        self.director.refresh_from_db()
        self.assertTrue(self.director.check_password('DirectorOriginal42!'))
        self.assertFalse(self.director.must_change_password)

    def test_extra_submitted_password_fields_cannot_choose_the_credentials(self):
        chosen = 'DirectorChosen42!'
        self.payload.update(temporary_password=chosen, confirm_password=chosen, password=chosen)
        user, generated, response = self.create_account()
        self.assertNotEqual(chosen, generated)
        self.assertFalse(user.check_password(chosen))
        self.assert_credential_not_disclosed(generated, response)

    def test_creation_requires_a_valid_unique_email(self):
        for email in ('', 'invalid-address', 'ISO@EXAMPLE.TEST'):
            with self.subTest(email=email):
                self.payload['email'] = email
                response = self.client.post(self.create_url, self.payload)
                self.assertFormError(response.context['form'], 'email', response.context['form'].errors['email'])
                self.assertFalse(User.objects.filter(username='newsecretary').exists())
        self.assertEqual(len(mail.outbox), 0)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend', EMAIL_HOST='')
    def test_unavailable_email_action_offers_setup_link_without_saving(self):
        response = self.client.post(self.create_url, self.payload)
        self.assertContains(response, 'Account email is not configured')
        self.assertContains(response, 'Create account &amp; get setup link')
        self.assertFalse(User.objects.filter(username='newsecretary').exists())

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend', EMAIL_HOST='')
    def test_head_can_create_an_account_without_smtp_using_a_one_time_setup_link(self):
        response = self.client.post(self.create_url, dict(self.payload, delivery='setup_link'))
        self.assertContains(response, 'One-time setup link')
        self.assertIn('no-store', response['Cache-Control'])
        link = urlsplit(response.context['setup_url']).path
        user = User.objects.get(username=self.payload['username'])
        self.assertTrue(user.needs_password_setup)
        self.assertFalse(user.has_usable_password())
        self.assertFalse(ActivityLog.objects.filter(details__contains=link).exists())

        recipient = Client()
        response = recipient.get(link, follow=True)
        self.assertContains(response, 'Save password')
        confirm_path = response.redirect_chain[-1][0]
        self.assertTrue(confirm_path.endswith('/set-password/'))
        new_password = 'RecipientOwnPassword42!'
        response = recipient.post(confirm_path, {
            'new_password1': new_password, 'new_password2': new_password,
        })
        self.assertRedirects(response, reverse('accounts:login'))
        user.refresh_from_db()
        self.assertFalse(user.must_change_password)
        self.assertIsNone(user.temporary_password_expires_at)
        self.assertTrue(user.check_password(new_password))
        response = recipient.post(reverse('accounts:login'), {'username': user.username, 'password': new_password})
        self.assertRedirects(response, reverse('home'), fetch_redirect_response=False)
        self.assertEqual(recipient.session['_auth_user_id'], str(user.pk))
        self.assertContains(Client().get(link), 'invalid, expired, or already used')

    def test_expired_setup_link_can_be_replaced_only_for_pending_accounts(self):
        response = self.client.post(self.create_url, dict(self.payload, delivery='setup_link'))
        link = urlsplit(response.context['setup_url']).path
        user = User.objects.get(username=self.payload['username'])
        User.objects.filter(pk=user.pk).update(temporary_password_expires_at=timezone.now())
        self.assertContains(Client().get(link), 'invalid, expired, or already used')

        reset_url = reverse('accounts:user_reset_password', args=[user.pk])
        response = self.client.post(reset_url, {'delivery': 'setup_link'})
        replacement = urlsplit(response.context['setup_url']).path
        self.assertNotEqual(link, replacement)
        self.assertContains(Client().get(link), 'invalid, expired, or already used')
        self.assertContains(Client().get(replacement, follow=True), 'Save password')
        response = self.client.post(self.reset_url, {'delivery': 'setup_link'})
        self.assertContains(response, 'awaiting their first password')
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.check_password('OriginalStaff42!'))

    def test_password_logging_backends_are_rejected(self):
        for backend in ('console', 'filebased', 'dummy'):
            with self.subTest(backend=backend), self.settings(EMAIL_BACKEND=f'django.core.mail.backends.{backend}.EmailBackend'):
                response = self.client.post(self.create_url, self.payload)
                self.assertContains(response, 'require the SMTP email backend')
                self.assertFalse(User.objects.filter(username='newsecretary').exists())

    @override_settings(
        EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend',
        EMAIL_HOST='smtp.example.test', EMAIL_PORT=587,
        EMAIL_HOST_USER='imis@example.test', EMAIL_HOST_PASSWORD='test-smtp-credential',
        EMAIL_USE_TLS=True, EMAIL_USE_SSL=False,
    )
    @patch('django.core.mail.backends.smtp.smtplib.SMTP')
    def test_smtp_backend_uses_configured_mailbox_tls_and_single_recipient(self, smtp):
        smtp.return_value.sendmail.return_value = {}
        response = self.client.post(self.create_url, self.payload, follow=True)
        self.assertEqual(response.status_code, 200)
        smtp.assert_called_once_with('smtp.example.test', 587, local_hostname=ANY, timeout=15)
        smtp.return_value.starttls.assert_called_once()
        smtp.return_value.login.assert_called_once_with('imis@example.test', 'test-smtp-credential')
        sender, recipients, raw_message = smtp.return_value.sendmail.call_args.args
        self.assertEqual(sender, 'imis@example.test')
        self.assertEqual(recipients, ['maria@example.test'])
        decoded = message_from_bytes(raw_message).get_payload(decode=True).decode('utf-8')
        password = decoded.split('Temporary password: ', 1)[1].splitlines()[0]
        self.assertTrue(User.objects.get(username='newsecretary').check_password(password))
        self.assert_credential_not_disclosed(password, response)

    @override_settings(
        EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend', EMAIL_HOST='smtp.example.test',
        EMAIL_HOST_USER='', EMAIL_HOST_PASSWORD='', EMAIL_USE_TLS=True, EMAIL_USE_SSL=False,
    )
    def test_invalid_mail_or_application_settings_block_sending(self):
        invalid_configs = (
            {'DEFAULT_FROM_EMAIL': 'invalid-sender'},
            {'EMAIL_USE_SSL': True},
            {'EMAIL_HOST_USER': 'missing-password@example.test'},
            {'IMIS_PUBLIC_URL': 'http://127.0.0.1:8080'},
            {'IMIS_PUBLIC_URL': 'http://127.0.0.1:8000'},
            {'IMIS_PUBLIC_URL': 'javascript:alert(1)'},
        )
        for config in invalid_configs:
            with self.subTest(config=config), self.settings(**config), patch('accounts.credentials.EmailMessage.send') as send:
                response = self.client.post(self.create_url, self.payload)
                self.assertEqual(response.status_code, 200)
                self.assertFalse(User.objects.filter(username='newsecretary').exists())
                send.assert_not_called()

    @patch('accounts.credentials.EmailMessage.send', side_effect=SMTPException('server response must stay private'))
    def test_email_failure_rolls_back_new_user_and_success_log(self, send):
        response = self.client.post(self.create_url, self.payload)
        self.assertContains(response, 'The account was not created')
        self.assertNotContains(response, 'server response must stay private')
        self.assertFalse(User.objects.filter(username='newsecretary').exists())
        self.assertFalse(ActivityLog.objects.filter(action=ActivityLog.ACTION_USER_CREATE).exists())

    @patch('accounts.credentials.EmailMessage.send', return_value=0)
    def test_unaccepted_email_is_not_reported_as_success(self, send):
        response = self.client.post(self.create_url, self.payload)
        self.assertContains(response, 'mail server did not accept')
        self.assertFalse(User.objects.filter(username='newsecretary').exists())

    def test_reset_emails_generated_password_and_ignores_director_input(self):
        response = self.client.post(self.reset_url, {
            'new_password': 'DirectorChosen42!', 'confirm_password': 'DirectorChosen42!',
        }, follow=True)
        password = self.emailed_password()
        self.staff.refresh_from_db()
        self.assertEqual(mail.outbox[-1].to, ['iso@example.test'])
        self.assertTrue(self.staff.check_password(password))
        self.assertFalse(self.staff.check_password('DirectorChosen42!'))
        self.assertFalse(self.staff.check_password('OriginalStaff42!'))
        self.assertTrue(self.staff.must_change_password)
        self.assert_credential_not_disclosed(password, response)

    def test_reset_get_does_not_change_password_or_send_email(self):
        self.client.get(self.reset_url)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.check_password('OriginalStaff42!'))
        self.assertEqual(len(mail.outbox), 0)

    @patch('accounts.credentials.EmailMessage.send', side_effect=SMTPException('private failure'))
    def test_failed_reset_preserves_existing_password_flags_and_sessions(self, send):
        staff_client = Client()
        staff_client.force_login(self.staff)
        response = self.client.post(self.reset_url)
        self.assertContains(response, 'The existing password was not changed')
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.check_password('OriginalStaff42!'))
        self.assertFalse(self.staff.must_change_password)
        self.assertIsNone(self.staff.temporary_password_expires_at)
        self.assertEqual(staff_client.get(reverse('home')).status_code, 200)
        self.assertFalse(ActivityLog.objects.filter(action=ActivityLog.ACTION_PASSWORD_RESET).exists())

    def test_reset_invalidates_previous_sessions(self):
        staff_client = Client()
        staff_client.force_login(self.staff)
        self.client.post(self.reset_url)
        response = staff_client.get(reverse('home'))
        self.assertRedirects(response, reverse('accounts:login') + '?next=/')

    def test_reset_without_email_or_for_inactive_account_is_blocked(self):
        self.staff.email = ''
        self.staff.save()
        response = self.client.post(self.reset_url)
        self.assertContains(response, 'Add a valid office email')
        self.staff.email = 'iso@example.test'
        self.staff.is_active = False
        self.staff.save()
        response = self.client.post(self.reset_url)
        self.assertContains(response, 'Activate this account')
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.check_password('OriginalStaff42!'))
        self.assertEqual(len(mail.outbox), 0)

    def test_non_directors_cannot_create_or_reset_accounts(self):
        for role in (User.ROLE_SECRETARY, User.ROLE_ISO, User.ROLE_PAASCU):
            with self.subTest(role=role):
                self.staff.role = role
                self.staff.save()
                self.client.force_login(self.staff)
                self.assertEqual(self.client.post(self.create_url, self.payload).status_code, 403)
                self.assertEqual(self.client.post(self.reset_url).status_code, 403)
        self.assertEqual(len(mail.outbox), 0)

    def test_anonymous_creation_requires_login(self):
        self.client.logout()
        response = self.client.post(self.create_url, self.payload)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(User.objects.filter(username='newsecretary').exists())

    def test_creation_and_reset_remain_csrf_protected(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.director)
        self.assertEqual(csrf_client.post(self.create_url, self.payload).status_code, 403)
        self.assertEqual(csrf_client.post(self.reset_url).status_code, 403)
        self.assertEqual(len(mail.outbox), 0)

    def test_first_login_requires_change_before_privacy_and_protected_pages(self):
        user, password, _ = self.create_account()
        user_client = Client()
        response = user_client.post(reverse('accounts:login') + '?next=/documents/', {
            'username': user.username, 'password': password,
        })
        self.assertRedirects(response, reverse('accounts:password_change'))
        for route in ('home', 'documents:document_list', 'accounts:user_list', 'workspace:reports', 'admin:index'):
            with self.subTest(route=route):
                self.assertRedirects(user_client.get(reverse(route)), reverse('accounts:password_change'))
        response = user_client.get(reverse('accounts:password_change'))
        self.assertContains(response, 'Set your personal password')
        self.assertNotContains(response, 'id="pqarm-sidebar"')
        self.assertEqual(user_client.get(reverse('accounts:privacy_notice')).status_code, 200)

    def test_personal_password_unlocks_privacy_flow_and_invalidates_temporary_password(self):
        user, temporary, _ = self.create_account()
        user_client = Client()
        user_client.post(reverse('accounts:login'), {'username': user.username, 'password': temporary})
        response = user_client.post(reverse('accounts:password_change'), {
            'old_password': temporary,
            'new_password1': 'PersonalOnlySecret42!', 'new_password2': 'PersonalOnlySecret42!',
        }, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.redirect_chain[-1][0], reverse('accounts:privacy_notice'))
        user.refresh_from_db()
        self.assertFalse(user.must_change_password)
        self.assertIsNone(user.temporary_password_expires_at)
        self.assertTrue(user.check_password('PersonalOnlySecret42!'))
        self.assertFalse(user.check_password(temporary))
        user_client.post(reverse('accounts:privacy_accept'))
        self.assertEqual(user_client.get(reverse('home')).status_code, 200)
        self.assertEqual(len(mail.outbox), 1)  # Personal passwords are never emailed.

    def test_temporary_password_cannot_be_reused_as_personal_password(self):
        user, temporary, _ = self.create_account()
        user_client = Client()
        user_client.force_login(user)
        response = user_client.post(reverse('accounts:password_change'), {
            'old_password': temporary, 'new_password1': temporary, 'new_password2': temporary,
        })
        self.assertContains(response, 'Choose a password different')
        user.refresh_from_db()
        self.assertTrue(user.must_change_password)

    def test_wrong_old_password_cannot_clear_first_login_requirement(self):
        user, temporary, _ = self.create_account()
        user_client = Client()
        user_client.force_login(user)
        response = user_client.post(reverse('accounts:password_change'), {
            'old_password': 'WrongPassword42!',
            'new_password1': 'PersonalOnlySecret42!', 'new_password2': 'PersonalOnlySecret42!',
        })
        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        self.assertTrue(user.must_change_password)
        self.assertTrue(user.check_password(temporary))

    def test_expired_temporary_password_cannot_sign_in(self):
        user, temporary, _ = self.create_account()
        user.temporary_password_expires_at = timezone.now() - timedelta(seconds=1)
        user.save()
        user_client = Client()
        response = user_client.post(reverse('accounts:login'), {'username': user.username, 'password': temporary})
        self.assertContains(response, 'Your temporary password has expired')
        self.assertNotIn('_auth_user_id', user_client.session)

    def test_existing_temporary_session_is_logged_out_when_password_expires(self):
        user, temporary, _ = self.create_account()
        user_client = Client()
        user_client.force_login(user)
        user.temporary_password_expires_at = timezone.now() - timedelta(seconds=1)
        user.save()
        response = user_client.get(reverse('accounts:password_change'), follow=True)
        self.assertContains(response, 'Your temporary password has expired')
        self.assertNotIn('_auth_user_id', user_client.session)

    def test_temporary_password_without_expiry_cannot_sign_in(self):
        user, temporary, _ = self.create_account()
        user.temporary_password_expires_at = None
        user.save()
        response = Client().post(reverse('accounts:login'), {'username': user.username, 'password': temporary})
        self.assertContains(response, 'Your temporary password has expired')

    def test_password_change_cannot_overwrite_a_reset_that_occurs_during_validation(self):
        self.client.force_login(self.staff)
        original_clean = AccountPasswordChangeForm.clean

        def reset_during_validation(form):
            result = original_clean(form)
            # Simulate the Director's reset committing after old-password
            # validation, before this in-flight change acquires the row lock.
            replacement = User.objects.get(pk=form.user.pk)
            replacement.set_password('NewResetDuringRequest42!')
            replacement.must_change_password = True
            replacement.temporary_password_expires_at = timezone.now() + timedelta(hours=24)
            replacement.save()
            return result

        with patch.object(AccountPasswordChangeForm, 'clean', reset_during_validation):
            response = self.client.post(reverse('accounts:password_change'), {
                'old_password': 'OriginalStaff42!',
                'new_password1': 'OldSessionChosen42!', 'new_password2': 'OldSessionChosen42!',
            })
        self.assertContains(response, 'Your credentials changed during this request')
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.must_change_password)
        self.assertTrue(self.staff.check_password('NewResetDuringRequest42!'))

    def test_expired_credentials_can_be_replaced_by_another_email(self):
        user, previous, _ = self.create_account()
        user.temporary_password_expires_at = timezone.now() - timedelta(hours=1)
        user.save()
        self.client.post(reverse('accounts:user_reset_password', args=[user.pk]))
        current = self.emailed_password()
        user.refresh_from_db()
        self.assertNotEqual(previous, current)
        self.assertTrue(user.check_password(current))
        self.assertFalse(user.check_password(previous))
        self.assertFalse(user.temporary_password_is_expired)

    def test_temporary_user_can_sign_out_without_password_change(self):
        user, temporary, _ = self.create_account()
        self.client.force_login(user)
        self.assertRedirects(self.client.post(reverse('accounts:logout')), reverse('accounts:login'))

    def test_admin_add_and_password_routes_cannot_bypass_generation(self):
        self.assertRedirects(self.client.get(reverse('admin:accounts_user_add')), self.create_url)
        response = self.client.post(reverse('admin:accounts_user_add'), {
            'username': 'adminbypass', 'password1': 'ChosenByAdmin42!', 'password2': 'ChosenByAdmin42!',
        })
        self.assertRedirects(response, self.create_url)
        self.assertFalse(User.objects.filter(username='adminbypass').exists())
        response = self.client.post(reverse('admin:auth_user_password_change', args=[self.staff.pk]), {
            'password1': 'ChosenByAdmin42!', 'password2': 'ChosenByAdmin42!',
        })
        self.assertRedirects(response, self.reset_url)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.check_password('OriginalStaff42!'))

    def test_admin_profile_post_cannot_override_password_or_first_login_flags(self):
        response = self.client.post(reverse('admin:accounts_user_change', args=[self.staff.pk]), {
            'username': self.staff.username, 'password': 'ChosenByAdmin42!', 'must_change_password': '',
        })
        self.assertRedirects(response, reverse('accounts:user_role_edit', args=[self.staff.pk]))
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.check_password('OriginalStaff42!'))
