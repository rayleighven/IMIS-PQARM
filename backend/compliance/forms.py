"""Forms for privacy compliance features."""

from django import forms
from django.utils import timezone

from .models import BreachIncident, DataSubjectRequest, RetentionPolicy


class DataSubjectRequestForm(forms.ModelForm):
    class Meta:
        model = DataSubjectRequest
        fields = [
            'requester_name', 'contact', 'request_type', 'details',
            'date_received', 'status', 'handled_by', 'outcome_notes',
        ]
        widgets = {
            'requester_name': forms.TextInput(attrs={'class': 'form-control'}),
            'contact': forms.TextInput(attrs={'class': 'form-control'}),
            'request_type': forms.Select(attrs={'class': 'form-select'}),
            'details': forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}),
            'date_received': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
            'handled_by': forms.Select(attrs={'class': 'form-select'}),
            'outcome_notes': forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['handled_by'].queryset = (
            self.fields['handled_by'].queryset.filter(role__in=['head', 'secretary'])
        )
        if not self.instance.pk and not self.initial.get('date_received'):
            self.initial['date_received'] = timezone.localdate()


class DataSubjectRequestCloseForm(forms.ModelForm):
    """Post-only close action: sets status, handler, and closed timestamp."""

    class Meta:
        model = DataSubjectRequest
        fields = ['status', 'handled_by', 'outcome_notes']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['status'].initial = DataSubjectRequest.STATUS_CLOSED
        self.fields['status'].widget = forms.HiddenInput()
        self.fields['handled_by'].queryset = (
            self.fields['handled_by'].queryset.filter(role__in=['head', 'secretary'])
        )


class RetentionPolicyForm(forms.ModelForm):
    class Meta:
        model = RetentionPolicy
        fields = ['doc_type', 'retention_years']
        widgets = {
            'doc_type': forms.Select(attrs={'class': 'form-select'}),
            'retention_years': forms.NumberInput(
                attrs={'class': 'form-control', 'min': '1'}
            ),
        }


class BreachIncidentForm(forms.ModelForm):
    class Meta:
        model = BreachIncident
        fields = [
            'date_discovered', 'description', 'data_affected',
            'persons_affected_count', 'cause', 'actions_taken',
            'npc_notified', 'npc_notified_date', 'persons_notified',
            'persons_notified_date', 'status',
        ]
        widgets = {
            'date_discovered': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'description': forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}),
            'data_affected': forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}),
            'persons_affected_count': forms.NumberInput(
                attrs={'class': 'form-control', 'min': '0'}
            ),
            'cause': forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}),
            'actions_taken': forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}),
            'npc_notified': forms.Select(attrs={'class': 'form-select'}),
            'npc_notified_date': forms.DateInput(
                attrs={'type': 'date', 'class': 'form-control'}
            ),
            'persons_notified': forms.Select(attrs={'class': 'form-select'}),
            'persons_notified_date': forms.DateInput(
                attrs={'type': 'date', 'class': 'form-control'}
            ),
            'status': forms.Select(attrs={'class': 'form-select'}),
        }
