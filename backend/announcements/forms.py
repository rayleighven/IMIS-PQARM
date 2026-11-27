from django import forms

from .models import Announcement


class AnnouncementForm(forms.ModelForm):
    """Fields shared by announcement submission and editing."""

    class Meta:
        model = Announcement
        fields = ['title', 'body', 'pinned', 'expires_at', 'image']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control'}),
            'body': forms.Textarea(attrs={'class': 'form-control', 'rows': 6}),
            'pinned': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'expires_at': forms.DateTimeInput(
                attrs={'type': 'datetime-local', 'class': 'form-control'},
                format='%Y-%m-%dT%H:%M',
            ),
            'image': forms.ClearableFileInput(attrs={'class': 'form-control'}),
        }
        help_texts = {
            'expires_at': 'Optional. Leave blank to keep the notice active indefinitely.',
            'pinned': 'Pinned notices are shown before other announcements.',
            'image': 'Optional. Supported formats: PNG, JPG, JPEG, GIF, WebP. Maximum 5MB.',
        }
