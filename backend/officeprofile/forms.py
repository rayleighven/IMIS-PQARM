from django import forms

from .images import validate_image
from .models import OfficePersonnel, OfficeProfile


class RevisionForm(forms.ModelForm):
    expected_revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)

    def __init__(self, *args, revision, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['expected_revision'].initial = revision
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-check-input' if isinstance(field.widget, forms.CheckboxInput) else 'form-control')


class OfficeInformationForm(RevisionForm):
    class Meta:
        model = OfficeProfile
        fields = ['office_name', 'office_description', 'logo_path']
        widgets = {'office_description': forms.Textarea(attrs={'rows': 9}), 'logo_path': forms.FileInput(attrs={'accept': '.jpg,.jpeg,.png,.webp', 'data-image-input': 'logo'})}
        help_texts = {'logo_path': 'Replace only with an approved institutional logo. JPG, PNG or WebP, up to 5 MB. The uploaded file is preserved unchanged.'}

    def clean_logo_path(self):
        value = self.cleaned_data['logo_path']
        return validate_image(value) if getattr(value, '_committed', True) is False or 'logo_path' in self.files else value


class PersonnelForm(RevisionForm):
    remove_photo = forms.BooleanField(required=False, label='Remove the existing photograph')

    class Meta:
        model = OfficePersonnel
        fields = ['full_name', 'designation', 'short_description', 'reports_to', 'display_order', 'is_visible', 'profile_photo_path', 'photo_position_x', 'photo_position_y', 'photo_approved']
        widgets = {
            'short_description': forms.Textarea(attrs={'rows': 3}),
            'profile_photo_path': forms.FileInput(attrs={'accept': '.jpg,.jpeg,.png,.webp', 'data-image-input': 'portrait'}),
            'photo_position_x': forms.NumberInput(attrs={'type': 'range', 'min': 0, 'max': 100, 'data-photo-position': 'x'}),
            'photo_position_y': forms.NumberInput(attrs={'type': 'range', 'min': 0, 'max': 100, 'data-photo-position': 'y'}),
        }
        labels = {'photo_position_x': 'Horizontal photograph position', 'photo_position_y': 'Vertical photograph position'}
        help_texts = {'profile_photo_path': 'JPG, JPEG, PNG or WebP; maximum 5 MB. Photographs remain private until approved and published by the Director.',
                      'is_visible': 'Changes take effect after Director publication.',
                      'photo_approved': 'Director approval applies to this photograph. Unapproved photographs use the default avatar.'}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['reports_to'].queryset = OfficePersonnel.objects.filter(deleted_at__isnull=True).exclude(pk=self.instance.pk)
        if not user.is_director:
            self.fields.pop('photo_approved')

    def clean_profile_photo_path(self):
        value = self.cleaned_data['profile_photo_path']
        return validate_image(value) if 'profile_photo_path' in self.files else value

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('remove_photo') and 'profile_photo_path' in self.files:
            self.add_error('remove_photo', 'Choose either a replacement photograph or removal.')
        return cleaned
