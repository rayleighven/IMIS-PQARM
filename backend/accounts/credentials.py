"""Issue credentials without returning, logging or displaying their plaintext."""
import secrets
import string
from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage
from django.core.validators import validate_email
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.views.decorators.debug import sensitive_variables

from auditlog.models import ActivityLog
from auditlog.services import log_action


class CredentialDeliveryError(Exception):
    """Contains only a safe message for the Director, never an SMTP response."""


class AccountSetupTokenGenerator(PasswordResetTokenGenerator):
    key_salt = 'accounts.credentials.AccountSetupTokenGenerator'

    def check_token(self, user, token):
        return bool(
            user and user.is_active and user.needs_password_setup
            and not user.temporary_password_is_expired
            and super().check_token(user, token)
        )


account_setup_token = AccountSetupTokenGenerator()


@transaction.atomic
@sensitive_variables()
def issue_account_setup(user, request):
    creating = user.pk is None
    if not creating:
        user = get_user_model().objects.select_for_update().get(pk=user.pk)
        if not user.is_active or not user.needs_password_setup:
            raise CredentialDeliveryError('Setup links are available for active accounts awaiting their first password.')

    # A fresh unusable password hash invalidates any previously issued link.
    user.set_unusable_password()
    user.must_change_password = True
    user.temporary_password_expires_at = timezone.now() + timedelta(hours=settings.IMIS_TEMPORARY_PASSWORD_HOURS)
    user.save()
    log_action(
        request,
        ActivityLog.ACTION_USER_CREATE if creating else ActivityLog.ACTION_PASSWORD_RESET,
        user,
        f'Account created with role {user.get_role_display()}; setup link issued.'
        if creating else 'Replacement account setup link issued.',
    )
    path = reverse('accounts:password_setup', kwargs={
        'uidb64': urlsafe_base64_encode(force_bytes(user.pk)),
        'token': account_setup_token.make_token(user),
    })
    return user, request.build_absolute_uri(path)


def credential_email_issue():
    """Reject missing SMTP settings and backends that could expose passwords."""
    backend = settings.EMAIL_BACKEND
    # The isolated test settings use Django's in-memory outbox only.
    if backend == 'django.core.mail.backends.locmem.EmailBackend':
        return None
    if backend != 'django.core.mail.backends.smtp.EmailBackend':
        return 'Account emails require the SMTP email backend. Contact the IMIS administrator.'
    if not settings.EMAIL_HOST or not settings.DEFAULT_FROM_EMAIL:
        return 'Account email is not configured. Ask the IMIS administrator to set up the outgoing mailbox.'
    try:
        validate_email(settings.DEFAULT_FROM_EMAIL)
        public_url = urlsplit(settings.IMIS_PUBLIC_URL)
        if (
            public_url.scheme not in ('http', 'https')
            or not public_url.hostname
            or public_url.username or public_url.password
            or public_url.path not in ('', '/')
            or public_url.query or public_url.fragment
            or public_url.port != settings.PQARM_PORT
        ):
            raise ValueError
    except (ValidationError, ValueError):
        return 'Check the IMIS sender address and sign-in URL. The sign-in URL must use port 8081.'
    if settings.EMAIL_USE_TLS and settings.EMAIL_USE_SSL:
        return 'The outgoing mailbox must use either STARTTLS or SSL, not both.'
    if bool(settings.EMAIL_HOST_USER) != bool(settings.EMAIL_HOST_PASSWORD):
        return 'The outgoing mailbox username and password must both be configured.'
    return None


@sensitive_variables()
def generate_temporary_password(user):
    """Use OS-backed randomness and the same validators as user-chosen passwords."""
    groups = (string.ascii_uppercase, string.ascii_lowercase, string.digits, '!@#$%*-_+=?')
    alphabet = ''.join(groups)
    for _ in range(100):
        characters = [secrets.choice(group) for group in groups]
        characters.extend(secrets.choice(alphabet) for _ in range(16))
        secrets.SystemRandom().shuffle(characters)
        password = ''.join(characters)
        try:
            password_validation.validate_password(password, user=user)
        except ValidationError:
            continue
        return password
    raise CredentialDeliveryError('IMIS could not generate a valid temporary password. Contact the administrator.')


@sensitive_variables()
def issue_account_credentials(user, request):
    """Save the hash and send to the recipient atomically on creation or reset.

    SMTP acceptance is required before committing. On an email error the account
    creation/reset and its success audit entry are rolled back together. The raw
    password exists only in this call and the outgoing message, never in a model,
    form, flash message, HTTP response or persisted email queue.
    """
    issue = credential_email_issue()
    if issue:
        raise CredentialDeliveryError(issue)
    try:
        validate_email(user.email)
    except ValidationError:
        raise CredentialDeliveryError('Add a valid office email address before sending account credentials.') from None

    creating = user.pk is None
    with transaction.atomic():
        if not creating:
            # Serialize resets so two emails cannot race to overwrite each other.
            user = get_user_model().objects.select_for_update().get(pk=user.pk)
            if not user.is_active:
                raise CredentialDeliveryError('Activate this account before emailing a temporary password.')
            # Use the locked account's current address, not a stale submitted value.
            try:
                validate_email(user.email)
            except ValidationError:
                raise CredentialDeliveryError('Add a valid office email address before sending account credentials.') from None
        password = generate_temporary_password(user)
        user.set_password(password)
        user.must_change_password = True
        user.temporary_password_expires_at = timezone.now() + timedelta(hours=settings.IMIS_TEMPORARY_PASSWORD_HOURS)
        user.save()
        log_action(
            request,
            ActivityLog.ACTION_USER_CREATE if creating else ActivityLog.ACTION_PASSWORD_RESET,
            user,
            (
                f'Account created with role {user.get_role_display()}; temporary credentials emailed to the account owner.'
                if creating else 'System-generated temporary credentials emailed to the account owner at Director request.'
            ),
        )
        message = EmailMessage(
            subject='Your PQARM IMIS account' if creating else 'Your PQARM IMIS temporary password',
            body=render_to_string('accounts/email/temporary_credentials.txt', {
                'recipient_name': user.get_full_name() or user.username,
                'username': user.username,
                'role': user.get_role_display(),
                'temporary_password': password,
                'expires_at': timezone.localtime(user.temporary_password_expires_at),
                'login_url': settings.IMIS_PUBLIC_URL.rstrip('/') + reverse('accounts:login'),
                'creating': creating,
            }),
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[user.email],
        )
        try:
            sent = message.send(fail_silently=False)
        except Exception:
            # SMTP exceptions can contain credentials or server details. Do not
            # expose them in the Director's response or log the message body.
            raise CredentialDeliveryError('IMIS could not send the account email. Check the outgoing mailbox and try again.') from None
        if sent != 1:
            raise CredentialDeliveryError('The mail server did not accept the account email. Try again or contact the IMIS administrator.')
    return user
