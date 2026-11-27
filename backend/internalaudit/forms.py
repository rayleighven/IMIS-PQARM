from django import forms
from django.contrib.auth import get_user_model
from documents.models import Document, DocumentVersion
from workspace.forms import StyledFormMixin
from .models import Audit, Finding, CorrectiveAction


class AuditForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Audit
        fields = ['reference', 'title', 'office', 'audit_date', 'scope']


class FindingForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Finding
        fields = ['audit', 'title', 'description', 'classification', 'root_cause', 'analysis_method']


class ActionForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = CorrectiveAction
        fields = ['finding', 'plan', 'owner', 'due_date']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['finding'].queryset = Finding.objects.exclude(status='closed')
        self.fields['owner'].queryset = get_user_model().objects.filter(is_active=True, role__in=['head', 'secretary', 'iso'])


class ActionTransitionForm(StyledFormMixin, forms.Form):
    status = forms.ChoiceField(choices=CorrectiveAction.STATUS)
    implementation = forms.CharField(widget=forms.Textarea, required=False)
    evidence_version = forms.ModelChoiceField(queryset=DocumentVersion.objects.none(), required=False)
    note = forms.CharField(widget=forms.Textarea)

    def __init__(self, *args, user, action, **kwargs):
        super().__init__(*args, **kwargs)
        allowed = []
        if user.is_director or user.pk == action.owner_id:
            allowed = {'pending': ['in_progress'], 'in_progress': ['review'], 'returned': ['in_progress', 'review']}.get(action.status, [])
        if action.status == 'review' and user.can_verify_findings and user.pk not in (action.owner_id, action.submitted_by_id):
            allowed = ['verified', 'returned']
        self.fields['status'].choices = [(k, v) for k, v in CorrectiveAction.STATUS if k in allowed]
        self.fields['evidence_version'].queryset = DocumentVersion.objects.filter(
            document__in=Document.objects.visible_for_user(user).active(), status__in=['approved', 'effective', 'superseded'])
