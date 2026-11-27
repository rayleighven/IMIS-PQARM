from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q
from documents.models import DocumentVersion, Document
from offices.models import Office
from workspace.forms import StyledFormMixin
from .models import Activity


class ActivityForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Activity
        fields = ['title', 'description', 'category', 'office', 'parent', 'start_date', 'due_date', 'priority', 'assignees']

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['office'].queryset = Office.objects.filter(is_active=True)
        people = get_user_model().objects.filter(is_active=True, role__in=['head', 'secretary', 'iso'])
        self.fields['assignees'].queryset = people if user.is_director else people.filter(pk=user.pk)
        if not user.is_director and self.instance.pk:
            self.fields['due_date'].disabled = True
            self.fields['due_date'].help_text = 'Deadline changes require the Director. Every change is recorded in the progress history.'
            self.fields['assignees'].queryset = get_user_model().objects.filter(Q(pk=user.pk) | Q(pqarm_activities=self.instance)).distinct()
            self.fields['assignees'].disabled = True
        self.fields['parent'].queryset = Activity.objects.visible_to(user).filter(parent__isnull=True).exclude(pk=self.instance.pk)
        self.fields['assignees'].help_text = 'The Director may assign personnel. Other users can create work assigned to themselves.'


class ActivityTransitionForm(StyledFormMixin, forms.Form):
    status = forms.ChoiceField(choices=Activity.STATUS)
    note = forms.CharField(widget=forms.Textarea)
    accomplishment = forms.CharField(widget=forms.Textarea, required=False)
    evidence_version = forms.ModelChoiceField(queryset=DocumentVersion.objects.none(), required=False)

    def __init__(self, *args, user, activity, **kwargs):
        super().__init__(*args, **kwargs)
        transitions = {'pending': ['in_progress', 'cancelled'], 'in_progress': ['review', 'cancelled'],
                       'returned': ['in_progress', 'review', 'cancelled'], 'review': ['completed', 'returned']}
        allowed = transitions.get(activity.status, [])
        if activity.status == 'review' and not user.is_director:
            allowed = []
        self.fields['status'].choices = [(k, v) for k, v in Activity.STATUS if k in allowed]
        self.fields['evidence_version'].queryset = DocumentVersion.objects.filter(
            document__in=Document.objects.visible_for_user(user).active(), status__in=['approved', 'effective', 'superseded'])
