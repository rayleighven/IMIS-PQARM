"""
Custom password validators for the Office Records Management System.
Enforces complexity rules beyond Django's built-ins.
"""
import re
from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _


class PasswordComplexityValidator:
    """
    Requires the password to contain at least:
    - One uppercase letter  (A–Z)
    - One lowercase letter  (a–z)
    - One digit             (0–9)
    - One special character (!@#$%^&*…)

    This validator is registered via AUTH_PASSWORD_VALIDATORS in settings.py.
    """

    SPECIAL = r'[!@#$%^&*()\-_=+\[\]{};:\'",.<>?/\\|`~]'

    def validate(self, password, user=None):
        errors = []
        if not re.search(r'[A-Z]', password):
            errors.append(_('Password must contain at least one uppercase letter.'))
        if not re.search(r'[a-z]', password):
            errors.append(_('Password must contain at least one lowercase letter.'))
        if not re.search(r'\d', password):
            errors.append(_('Password must contain at least one digit.'))
        if not re.search(self.SPECIAL, password):
            errors.append(_('Password must contain at least one special character.'))
        if errors:
            raise ValidationError(errors)

    def get_help_text(self):
        return _(
            'Your password must contain at least one uppercase letter, one lowercase '
            'letter, one digit, and one special character.'
        )
