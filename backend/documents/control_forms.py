from django import forms
from django.contrib.auth import get_user_model
from workspace.forms import StyledFormMixin
from .models import Document, DocumentVersion, ChangeRequest
from .forms import validate_attachment


class VersionForm(StyledFormMixin, forms.Form):
    revision = forms.CharField(max_length=30)
    change_summary = forms.CharField(widget=forms.Textarea)
    file = forms.FileField()

    def clean_file(self):
        upload = self.cleaned_data['file']
        validate_attachment(upload)
        return upload


class VersionDecisionForm(StyledFormMixin, forms.Form):
    decision = forms.ChoiceField(choices=[('review', 'Submit for review'), ('approve', 'Approve revision'), ('return', 'Return to draft')])
    approved_on = forms.DateField(required=False)
    effective_on = forms.DateField(required=False)
    note = forms.CharField(widget=forms.Textarea)


class ChangeRequestForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = ChangeRequest
        fields = ['title', 'description', 'document', 'office', 'received_on', 'due_date']

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['document'].queryset = Document.objects.visible_for_user(user).active()
        self.fields['office'].queryset = self.fields['office'].queryset.filter(is_active=True)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('due_date') and cleaned.get('received_on') and cleaned['due_date'] < cleaned['received_on']:
            self.add_error('due_date', 'Target date cannot precede receipt.')
        return cleaned


class RequestTransitionForm(StyledFormMixin, forms.Form):
    status = forms.ChoiceField(choices=ChangeRequest.STATUS)
    controller = forms.ModelChoiceField(queryset=get_user_model().objects.none(), required=False)
    resulting_version = forms.ModelChoiceField(queryset=DocumentVersion.objects.none(), required=False)
    note = forms.CharField(widget=forms.Textarea)

    def __init__(self, *args, user, record, **kwargs):
        super().__init__(*args, **kwargs)
        transitions = {'received': ['assigned', 'cancelled'], 'assigned': ['in_progress', 'cancelled'],
                       'in_progress': ['review', 'cancelled'], 'returned': ['in_progress', 'review', 'cancelled'],
                       'review': ['completed', 'returned']}
        allowed = transitions.get(record.status, [])
        if not user.is_director:
            if user.pk != record.controller_id:
                allowed = []
            if record.status == 'review':
                allowed = ['completed'] if user.pk == record.controller_id else []
            allowed = [status for status in allowed if status not in ('assigned', 'cancelled')]
        self.fields['status'].choices = [(k, v) for k, v in ChangeRequest.STATUS if k in allowed]
        self.fields['controller'].queryset = get_user_model().objects.filter(is_active=True, role__in=['head', 'secretary', 'iso'])
        if not user.is_director:
            self.fields.pop('controller')
        versions = DocumentVersion.objects.filter(document__in=Document.objects.visible_for_user(user).active(), status__in=['approved', 'effective'])
        if record.document_id:
            versions = versions.filter(document_id=record.document_id)
        self.fields['resulting_version'].queryset = versions
