from django import forms
from workspace.forms import StyledFormMixin
from .models import Office


class OfficeForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Office
        fields = ['code', 'name', 'contact_person', 'email', 'is_active']
