import re

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.core.exceptions import ValidationError

User = get_user_model()

_USERNAME_RE = re.compile(r'^[\w.@+\-]{1,150}$')


def _validate_username_chars(value):
    """Reject usernames that contain characters outside the safe allowed set."""
    if not _USERNAME_RE.match(value):
        raise ValidationError(
            'Username may only contain letters, digits, and @/./+/-/_ characters.'
        )


class UserCreateForm(forms.ModelForm):
    """Directors provide identity and role; IMIS alone issues credentials."""

    email = forms.EmailField(
        label='Office email',
        widget=forms.EmailInput(attrs={'class': 'form-control', 'autocomplete': 'email'}),
        help_text='IMIS emails the username and temporary password directly to this address.',
    )

    class Meta:
        model = User
        fields = ['username', 'first_name', 'last_name', 'email', 'role']
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. jdelacruz'}),
            'first_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'First Name'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Last Name'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'office.email@example.gov'}),
            'role': forms.Select(attrs={'class': 'form-select'}),
        }

    def clean_username(self):
        username = self.cleaned_data.get('username', '')
        _validate_username_chars(username)
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("A user with this username already exists.")
        return username

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if email and User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("A user with this email address already exists.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        # A form save by itself never creates an account with a chosen password.
        # The credential-delivery service replaces this only when email succeeds.
        user.set_unusable_password()
        if commit:
            user.save()
        return user


class UserRoleEditForm(forms.ModelForm):
    """Form used by Head of Office to update a user's role and details."""

    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email', 'role', 'may_verify_findings']
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'role': forms.Select(attrs={'class': 'form-select'}),
        }

    def __init__(self, *args, current_user=None, **kwargs):
        self.current_user = current_user
        super().__init__(*args, **kwargs)
        self.fields['may_verify_findings'].help_text = 'Allows ISO Staff to verify actions and close findings. Users cannot verify their own corrective actions.'

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if email:
            qs = User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk)
            if qs.exists():
                raise forms.ValidationError("A user with this email address already exists.")
        return email

    def clean_role(self):
        role = self.cleaned_data.get('role')
        # Rule: A user cannot demote themselves from head
        if self.current_user and self.instance.pk == self.current_user.pk:
            if role != User.ROLE_HEAD:
                raise forms.ValidationError("You cannot demote yourself from the Head of Office role.")
        return role


class UserPasswordResetForm(forms.Form):
    """POST confirmation only; a Director never submits a replacement password."""


class AccountAuthenticationForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if user.temporary_password_is_expired:
            raise ValidationError(
                'Your temporary password has expired. Ask the PQARM Director to email a new one.',
                code='temporary_password_expired',
            )


class AccountPasswordChangeForm(PasswordChangeForm):
    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('new_password1')
        if password and self.user.check_password(password):
            self.add_error('new_password1', 'Choose a password different from your current or temporary password.')
        return cleaned_data
