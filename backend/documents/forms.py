from zipfile import BadZipFile, ZipFile

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import Document, DocumentAttachment

User = get_user_model()
MAX_ATTACHMENT_SIZE = 10 * 1024 * 1024


class DocumentForm(forms.ModelForm):
    """Focused registration form; only the Head may change status after submission."""

    class Meta:
        model = Document
        fields = ['title', 'controlled_code', 'office', 'doc_type', 'date_received_sent', 'due_date', 'access_scope', 'authorized_personnel', 'status', 'remarks']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control'}),
            'doc_type': forms.Select(attrs={'class': 'form-select'}),
            'date_received_sent': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
            'remarks': forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}),
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        from offices.models import Office
        self.fields['office'].queryset = Office.objects.filter(is_active=True)
        for name in ('controlled_code', 'office', 'due_date', 'access_scope'):
            self.fields[name].widget.attrs['class'] = 'form-select' if name in ('office', 'access_scope') else 'form-control'
        self.fields['due_date'].widget = forms.DateInput(attrs={'type': 'date', 'class': 'form-control'})
        self.fields['access_scope'].required = False
        self.fields['status'].required = False
        self.fields['title'].label = 'Document Title / Subject'
        self.fields['date_received_sent'].label = 'Date Registered'
        self.fields['remarks'].label = 'Description / Remarks'

        is_head = bool(user and getattr(user, 'is_head', False))
        if not is_head:
            self.fields.pop('authorized_personnel')
            if self.instance.pk:
                self.fields.pop('access_scope')
        else:
            self.fields['authorized_personnel'].queryset = User.objects.filter(is_active=True)
            self.fields['authorized_personnel'].widget.attrs['class'] = 'form-select'
            self.fields['authorized_personnel'].help_text = 'Grant additional personnel access without changing the primary assignee.'
        if not is_head:
            self.fields.pop('status')

        if not self.instance.pk or is_head:
            self.fields['attachment'] = forms.FileField(
                required=False,
                label='Attachment File',
                widget=forms.FileInput(attrs={
                    'class': 'form-control',
                    'accept': '.pdf,.doc,.docx,.xls,.xlsx,.csv,.txt,.jpg,.png,.gif',
                }),
            )
        if not self.instance.pk and not self.initial.get('date_received_sent'):
            self.initial['date_received_sent'] = timezone.localdate().strftime('%Y-%m-%d')
        if not self.instance.pk and not self.initial.get('status'):
            self.initial['status'] = Document.STATUS_PENDING

    def clean_access_scope(self):
        return self.cleaned_data.get('access_scope') or self.instance.access_scope or 'registry'

    def clean_status(self):
        return self.cleaned_data.get('status') or self.instance.status or Document.STATUS_PENDING

    def clean_attachment(self):
        upload = self.cleaned_data.get('attachment')
        if upload:
            validate_attachment(upload)
        return upload

    def clean(self):
        cleaned_data = super().clean()
        return cleaned_data


class AssignmentForm(forms.Form):
    assigned_to = forms.ModelChoiceField(
        queryset=User.objects.none(), required=False, label='Assign to',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    note = forms.CharField(required=False, widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['assigned_to'].queryset = User.objects.filter(
            is_active=True, role=User.ROLE_STAFF,
        ).order_by('first_name', 'username')


class StatusUpdateForm(forms.Form):
    status = forms.ChoiceField(choices=Document.STATUS_CHOICES, widget=forms.Select(attrs={'class': 'form-select'}))
    note = forms.CharField(required=False, widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2}))


OLE_MAGIC = b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'
EXTENSION_LABELS = {
    'pdf': 'PDF',
    'doc': 'DOC',
    'docx': 'DOCX',
    'xls': 'XLS',
    'xlsx': 'XLSX',
    'csv': 'CSV',
    'txt': 'TXT',
    'jpg': 'JPG',
    'png': 'PNG',
    'gif': 'GIF',
}


def _looks_like_text(chunk):
    """Reject binary payloads masquerading as a text file."""
    if b'\x00' in chunk:
        return False
    for encoding in ('utf-8', 'cp1252'):
        try:
            text = chunk.decode(encoding)
        except UnicodeDecodeError:
            continue
        if not text:
            return True
        printable = sum(1 for char in text if char.isprintable() or char in '\r\n\t')
        return printable / len(text) > 0.9
    return False


def validate_attachment(upload):
    """Safety check applied to every attachment: size, file type, and file content."""
    if upload.size > MAX_ATTACHMENT_SIZE:
        raise ValidationError('Each attachment must be 10 MB or smaller.')
    suffix = upload.name.rsplit('.', 1)[-1].lower() if '.' in upload.name else ''
    if suffix not in EXTENSION_LABELS:
        raise ValidationError(
            'Allowed file types are %s. Executable files are never accepted.'
            % ', '.join(dict.fromkeys(EXTENSION_LABELS.values()))
        )
    head = upload.read(16)
    upload.seek(0)
    valid = (
        suffix == 'pdf' and head.startswith(b'%PDF-') or
        suffix in {'jpg', 'jpeg'} and head.startswith(b'\xff\xd8\xff') or
        suffix == 'png' and head.startswith(b'\x89PNG\r\n\x1a\n') or
        suffix == 'gif' and head.startswith((b'GIF87a', b'GIF89a')) or
        suffix in {'doc', 'xls'} and head.startswith(OLE_MAGIC)
    )
    if suffix in {'docx', 'xlsx'}:
        marker = 'word/document.xml' if suffix == 'docx' else 'xl/workbook.xml'
        try:
            with ZipFile(upload) as archive:
                valid = marker in archive.namelist()
        except (BadZipFile, OSError):
            valid = False
        finally:
            upload.seek(0)
    if suffix in {'txt', 'csv'}:
        chunk = upload.read(2048)
        upload.seek(0)
        valid = _looks_like_text(chunk)
    if not valid:
        raise ValidationError('The file contents do not match the selected file type, so it was not accepted.')


class AttachmentForm(forms.ModelForm):
    class Meta:
        model = DocumentAttachment
        fields = ['file']
        widgets = {
            'file': forms.ClearableFileInput(attrs={
                'class': 'form-control',
                'accept': '.pdf,.doc,.docx,.xls,.xlsx,.csv,.txt,.jpg,.png,.gif',
            }),
        }

    def clean_file(self):
        upload = self.cleaned_data['file']
        validate_attachment(upload)
        return upload
