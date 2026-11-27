from django import forms
from django.utils import timezone

from documents.models import Document

from .models import Reminder


class ReminderForm(forms.ModelForm):
    """Only documents the signed-in user can access may be linked."""

    class Meta:
        model = Reminder
        fields = ['message', 'document', 'remind_on']
        widgets = {
            'message': forms.TextInput(attrs={'class': 'form-control'}),
            'document': forms.Select(attrs={'class': 'form-select'}),
            'remind_on': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None and user.is_authenticated:
            self.fields['document'].queryset = Document.objects.visible_for_user(user).active().filter(is_approved=True)
        else:
            self.fields['document'].queryset = Document.objects.none()
        if not self.instance.pk and not self.initial.get('remind_on'):
            self.initial['remind_on'] = timezone.localdate()
