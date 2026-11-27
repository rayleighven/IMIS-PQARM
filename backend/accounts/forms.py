import re

from django import forms
from django.contrib.auth import get_user_model, password_validation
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
    """Form used by Head of Office to register new office staff."""

    temporary_password = forms.CharField(
        label="Temporary Password",
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Minimum 10 characters'}),
        min_length=10,
        help_text="Minimum 10 characters with uppercase, lowercase, digit and special character."
    )
    confirm_password = forms.CharField(
        label="Confirm Temporary Password",
        widget=forms.PasswordInput(attrs={'class': 'form-control'}),
        min_length=10,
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

    def clean(self):
        cleaned_data = super().clean()
        pw = cleaned_data.get('temporary_password')
        confirm = cleaned_data.get('confirm_password')

        if pw and confirm and pw != confirm:
            self.add_error('confirm_password', "Temporary passwords do not match.")

        # Run Django's full AUTH_PASSWORD_VALIDATORS pipeline
        if pw:
            try:
                password_validation.validate_password(pw)
            except ValidationError as e:
                self.add_error('temporary_password', e)

        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data['temporary_password'])
        if commit:
            user.save()
        return user


class UserRoleEditForm(forms.ModelForm):
    """Form used by Head of Office to update a user's role and details."""

    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email', 'role']
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'role': forms.Select(attrs={'class': 'form-select'}),
        }

    def __init__(self, *args, current_user=None, **kwargs):
        self.current_user = current_user
        super().__init__(*args, **kwargs)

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
    """Form used by Head of Office to reset a staff member's password."""

    new_password = forms.CharField(
        label="New Password",
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Minimum 10 characters'}),
        min_length=10,
        help_text="Minimum 10 characters with uppercase, lowercase, digit and special character.",
    )
    confirm_password = forms.CharField(
        label="Confirm Password",
        widget=forms.PasswordInput(attrs={'class': 'form-control'}),
        min_length=10,
    )

    def clean(self):
        cleaned_data = super().clean()
        pw = cleaned_data.get('new_password')
        confirm = cleaned_data.get('confirm_password')

        if pw and confirm and pw != confirm:
            self.add_error('confirm_password', "Passwords do not match.")

        # Run Django's full AUTH_PASSWORD_VALIDATORS pipeline
        if pw:
            try:
                password_validation.validate_password(pw)
            except ValidationError as e:
                self.add_error('new_password', e)

        return cleaned_data
