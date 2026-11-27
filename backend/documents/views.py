import logging
import re
from pathlib import PurePath
from urllib.parse import urlencode

import mammoth
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import models, transaction
from django.db.models import Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from accounts.permissions import RoleRequiredMixin
from auditlog.models import ActivityLog
from auditlog.services import log_action

from .forms import AssignmentForm, AttachmentForm, DocumentForm, StatusUpdateForm
from .models import Document, DocumentAttachment, DocumentHistory, DocumentVersion

User = get_user_model()
logger = logging.getLogger(__name__)


class DocumentVisibilityMixin:
    """
    Restricts Document querysets according to user role:
    - All roles see approved documents; authors see their own pending submissions.
    - Deleted documents are strictly excluded.
    """

    def get_queryset(self):
        return Document.objects.visible_for_user(self.request.user).filter(is_deleted=False)


class DocumentListView(LoginRequiredMixin, DocumentVisibilityMixin, ListView):
    """
    Displays paginated list of active documents with searching and multi-parameter filtering.
    """
    model = Document
    template_name = 'documents/document_list.html'
    context_object_name = 'documents'
    paginate_by = 20

    def get_queryset(self):
        qs = super().get_queryset()

        if self.request.user.is_head and self.request.GET.get('approval') == 'pending':
            qs = qs.filter(is_approved=False)

        # Search parameter (q matches reference_number, title, or party)
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(reference_number__icontains=q) |
                Q(title__icontains=q) |
                Q(party__icontains=q)
            )

        # Filters
        status = self.request.GET.get('status', '').strip()
        if status:
            qs = qs.filter(status=status)

        direction = self.request.GET.get('direction', '').strip()
        if direction:
            qs = qs.filter(direction=direction)

        doc_type = self.request.GET.get('doc_type', '').strip()
        if doc_type:
            qs = qs.filter(doc_type=doc_type)

        assigned_to = self.request.GET.get('assigned_to', '').strip()
        if assigned_to:
            if assigned_to == 'unassigned':
                qs = qs.filter(assigned_to__isnull=True)
            elif assigned_to.isdigit():
                qs = qs.filter(assigned_to_id=int(assigned_to))

        date_from = self.request.GET.get('date_from', '').strip()
        if date_from:
            parsed_date = parse_date(date_from)
            if parsed_date:
                qs = qs.filter(date_received_sent__gte=parsed_date)

        date_to = self.request.GET.get('date_to', '').strip()
        if date_to:
            parsed_date = parse_date(date_to)
            if parsed_date:
                qs = qs.filter(date_received_sent__lte=parsed_date)

        # Overdue filter: due_date passed and status not Completed or Archived
        overdue_only = self.request.GET.get('overdue', '').strip()
        if overdue_only in ['1', 'true', 'yes']:
            today = timezone.localdate()
            qs = qs.filter(
                due_date__isnull=False,
                due_date__lt=today
            ).exclude(
                status__in=[Document.STATUS_COMPLETED, Document.STATUS_ARCHIVED]
            )

        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # Build clean querystring for pagination (excluding 'page')
        params = self.request.GET.copy()
        if 'page' in params:
            del params['page']
        context['querystring'] = params.urlencode()

        # Context helpers for filter dropdowns
        context['status_choices'] = Document.STATUS_CHOICES
        context['doc_type_choices'] = Document.DOC_TYPE_CHOICES
        context['direction_choices'] = Document.DIRECTION_CHOICES
        context['active_users'] = User.objects.filter(is_active=True).order_by('first_name', 'username')

        # Current filter values for input retention
        context['filter_q'] = self.request.GET.get('q', '').strip()
        context['filter_status'] = self.request.GET.get('status', '').strip()
        context['filter_direction'] = self.request.GET.get('direction', '').strip()
        context['filter_doc_type'] = self.request.GET.get('doc_type', '').strip()
        context['filter_assigned_to'] = self.request.GET.get('assigned_to', '').strip()
        context['filter_date_from'] = self.request.GET.get('date_from', '').strip()
        context['filter_date_to'] = self.request.GET.get('date_to', '').strip()
        context['filter_overdue'] = self.request.GET.get('overdue', '').strip()

        context['is_head'] = self.request.user.is_head
        if self.request.user.is_head:
            context['deleted_count'] = Document.objects.filter(is_deleted=True).count()
            context['pending_approval_count'] = Document.objects.active().filter(is_approved=False).count()

        return context


class DocumentDetailView(LoginRequiredMixin, DocumentVisibilityMixin, DetailView):
    """Displays detailed metadata, status, and timeline of a document."""
    model = Document
    template_name = 'documents/document_detail.html'
    context_object_name = 'document'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        document = self.object
        context['history'] = document.history.select_related('changed_by')
        context['attachments'] = document.attachments.visible_for_user(self.request.user).select_related('uploaded_by')
        context['primary_attachment'] = document.attachments.visible_for_user(self.request.user).select_related('uploaded_by').first()
        context['status_form'] = StatusUpdateForm(initial={'status': document.status})
        context['attachment_form'] = AttachmentForm()
        context['is_head'] = self.request.user.is_head
        if self.request.user.is_head or self.request.user.is_secretary:
            context['assignment_form'] = AssignmentForm(initial={'assigned_to': document.assigned_to_id})
        return context


def save_document_attachment(request, document, upload):
    """Store a validated upload with its history and audit records."""
    attachment = DocumentAttachment(
        document=document,
        uploaded_by=request.user,
        original_name=upload.name[:255],
        file=upload,
    )
    attachment.save()
    if not document.versions.exists():
        released = request.user.is_director
        version = DocumentVersion.objects.create(document=document, attachment=attachment,
            revision='00', change_summary='Initial registered document.', created_by=request.user,
            status='effective' if released else 'review', approved_by=request.user if released else None,
            approved_on=timezone.localdate() if released else None,
            effective_on=timezone.localdate() if released else None)
        if released:
            document.current_version = version
            document.save(update_fields=['current_version'])
    DocumentHistory.objects.create(
        document=document, action=DocumentHistory.ACTION_ATTACHMENT_ADDED,
        new_value=attachment.original_name, changed_by=request.user,
    )
    log_action(
        request, ActivityLog.ACTION_DOCUMENT_ATTACHMENT, document,
        f'Uploaded attachment {attachment.original_name} for {document.reference_number}.',
    )


class DocumentCreateView(LoginRequiredMixin, RoleRequiredMixin, CreateView):
    allowed_roles = [User.ROLE_HEAD, User.ROLE_SECRETARY, User.ROLE_ISO]

    """
    Creates a new document record.
    Generates reference number safely inside transaction.atomic() to ensure uniqueness.
    """
    model = Document
    form_class = DocumentForm
    template_name = 'documents/document_form.html'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        with transaction.atomic():
            form.instance.created_by = self.request.user
            form.instance.is_approved = self.request.user.is_head
            if form.instance.status == Document.STATUS_ARCHIVED:
                form.instance.archived_at = timezone.now()
            if self.request.user.is_head:
                form.instance.approved_by = self.request.user
                form.instance.approved_at = timezone.now()
            # Use the year from the received/sent date (or current year)
            target_year = form.instance.date_received_sent.year if form.instance.date_received_sent else timezone.localdate().year
            form.instance.reference_number = Document.generate_reference_number(target_year)
            response = super().form_valid(form)
            DocumentHistory.objects.create(
                document=self.object, action=DocumentHistory.ACTION_CREATED,
                new_value=self.object.reference_number, changed_by=self.request.user,
            )
            creation_detail = (
                f'Submitted document {self.object.reference_number} for Head approval.'
                if not self.object.is_approved
                else f'Registered document {self.object.reference_number}.'
            )
            log_action(
                self.request, ActivityLog.ACTION_DOCUMENT_CREATE, self.object,
                creation_detail,
            )

            upload = form.cleaned_data.get('attachment')
            if upload:
                save_document_attachment(self.request, self.object, upload)

        if self.object.is_approved:
            messages.success(self.request, f"Document '{self.object.reference_number}' created successfully.")
        else:
            messages.success(
                self.request,
                f"Document '{self.object.reference_number}' was submitted and is awaiting Head approval.",
            )
        if form.cleaned_data.get('attachment'):
            messages.success(self.request, 'Attachment uploaded.')
        return response

    def get_success_url(self):
        return reverse('documents:document_detail', kwargs={'pk': self.object.pk})

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['page_title'] = "Register New Document"
        context['button_label'] = "Save Document"
        context['is_head'] = self.request.user.is_head
        return context


class DocumentApproveView(LoginRequiredMixin, RoleRequiredMixin, View):
    """Only the Head can approve newly registered documents."""
    allowed_roles = [User.ROLE_HEAD]

    def post(self, request, pk, *args, **kwargs):
        document = get_object_or_404(Document.objects.active(), pk=pk, is_approved=False)
        if document.versions.exists():
            messages.info(request, 'Review the controlled revision and record its approval and effectivity dates.')
            return redirect('documents:versions', pk=pk)
        document.is_approved = True
        document.approved_by = request.user
        document.approved_at = timezone.now()
        document.save(update_fields=['is_approved', 'approved_by', 'approved_at', 'updated_at'])
        log_action(
            request, ActivityLog.ACTION_DOCUMENT_APPROVE, document,
            f"Approved document {document.reference_number}.",
        )
        messages.success(request, f"Document '{document.reference_number}' approved and added to the register.")
        return redirect('documents:document_detail', pk=document.pk)


class DocumentUpdateView(LoginRequiredMixin, RoleRequiredMixin, DocumentVisibilityMixin, UpdateView):
    allowed_roles = [User.ROLE_HEAD, User.ROLE_SECRETARY, User.ROLE_ISO]

    """Modifies an existing document record."""
    model = Document
    form_class = DocumentForm
    template_name = 'documents/document_form.html'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        if self.object.current_version_id and form.cleaned_data.get('attachment'):
            form.add_error('attachment', 'Prepare a new controlled revision instead of replacing an approved file.')
            return self.form_invalid(form)
        # Form validation already mutated self.object, so read the old value
        # from the database to keep the audit detail truthful.
        old_title = Document.objects.values_list('title', flat=True).get(pk=self.object.pk)
        old_status = Document.objects.values_list('status', flat=True).get(pk=self.object.pk)
        if old_status != form.instance.status:
            if form.instance.status == Document.STATUS_ARCHIVED:
                form.instance.archived_at = timezone.now()
            elif old_status == Document.STATUS_ARCHIVED:
                form.instance.archived_at = None
        response = super().form_valid(form)
        log_action(
            self.request, ActivityLog.ACTION_DOCUMENT_EDIT, self.object,
            f'Title: {old_title} -> {self.object.title}.',
        )
        messages.success(
            self.request,
            f"Document '{self.object.reference_number}' updated successfully."
        )
        if old_status != self.object.status:
            DocumentHistory.objects.create(
                document=self.object, action=DocumentHistory.ACTION_STATUS_CHANGED,
                old_value=old_status, new_value=self.object.status,
                changed_by=self.request.user,
            )
            log_action(
                self.request, ActivityLog.ACTION_DOCUMENT_STATUS, self.object,
                f'Status: {old_status} -> {self.object.status}.',
            )
        upload = form.cleaned_data.get('attachment')
        if upload:
            save_document_attachment(self.request, self.object, upload)
            messages.success(self.request, 'Attachment uploaded.')
        return response

    def get_success_url(self):
        return reverse('documents:document_detail', kwargs={'pk': self.object.pk})

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['page_title'] = f"Edit Document: {self.object.reference_number}"
        context['button_label'] = "Update Document"
        return context


class DocumentDeleteView(LoginRequiredMixin, RoleRequiredMixin, DocumentVisibilityMixin, View):
    """
    Soft-deletes a document record (Head only).
    Does not hard-delete from the database.
    """
    allowed_roles = [User.ROLE_HEAD]

    def get(self, request, pk, *args, **kwargs):
        document = get_object_or_404(Document.objects.active(), pk=pk)
        return render(request, 'documents/document_confirm_delete.html', {'document': document})

    def post(self, request, pk, *args, **kwargs):
        document = get_object_or_404(Document.objects.active(), pk=pk)
        document.soft_delete(request.user)
        log_action(
            request, ActivityLog.ACTION_DOCUMENT_DELETE, document,
            f'Soft-deleted document {document.reference_number}.',
        )
        messages.success(
            request,
            f"Document '{document.reference_number}' has been moved to Deleted Documents."
        )
        return redirect('documents:document_list')


class DeletedDocumentListView(LoginRequiredMixin, RoleRequiredMixin, ListView):
    """
    Displays list of soft-deleted documents (Head only).
    """
    model = Document
    template_name = 'documents/document_deleted_list.html'
    context_object_name = 'deleted_documents'
    paginate_by = 20
    allowed_roles = [User.ROLE_HEAD]

    def get_queryset(self):
        return Document.objects.deleted().select_related('deleted_by', 'created_by').order_by('-deleted_at')


class DocumentRestoreView(LoginRequiredMixin, RoleRequiredMixin, View):
    """
    Restores a soft-deleted document back to active status (Head only).
    """
    allowed_roles = [User.ROLE_HEAD]

    def post(self, request, pk, *args, **kwargs):
        document = get_object_or_404(Document.objects.deleted(), pk=pk)
        document.restore()
        log_action(
            request, ActivityLog.ACTION_DOCUMENT_RESTORE, document,
            f'Restored document {document.reference_number}.',
        )
        messages.success(
            request,
            f"Document '{document.reference_number}' has been restored to active records."
        )
        return redirect('documents:document_deleted_list')


class DocumentWorkflowView(LoginRequiredMixin, RoleRequiredMixin, DocumentVisibilityMixin, View):
    """Only the Head may change a document's status."""

    allowed_roles = [User.ROLE_HEAD]

    def post(self, request, pk, *args, **kwargs):
        document = get_object_or_404(self.get_queryset(), pk=pk)
        form = StatusUpdateForm(request.POST)
        if not form.is_valid():
            messages.error(request, 'Choose a valid document status.')
            return redirect('documents:document_detail', pk=pk)
        new_status = form.cleaned_data['status']
        if new_status != document.status:
            old_status = document.status
            document.status = new_status
            now = timezone.now()
            if new_status == Document.STATUS_ARCHIVED:
                document.archived_at = now
            elif old_status == Document.STATUS_ARCHIVED:
                document.archived_at = None
            with transaction.atomic():
                document.save(update_fields=['status', 'archived_at', 'updated_at'])
                DocumentHistory.objects.create(
                    document=document, action=DocumentHistory.ACTION_STATUS_CHANGED,
                    old_value=old_status, new_value=new_status,
                    note=form.cleaned_data['note'], changed_by=request.user,
                )
                log_action(
                    request, ActivityLog.ACTION_DOCUMENT_STATUS, document,
                    f'Status: {old_status} -> {new_status}.',
                )
        messages.success(request, 'Document status updated.')
        return redirect('documents:document_detail', pk=pk)


class DocumentAssignmentView(LoginRequiredMixin, RoleRequiredMixin, DocumentVisibilityMixin, View):
    allowed_roles = [User.ROLE_HEAD, User.ROLE_SECRETARY]

    def post(self, request, pk, *args, **kwargs):
        document = get_object_or_404(self.get_queryset(), pk=pk)
        form = AssignmentForm(request.POST)
        if form.is_valid():
            assigned_to = form.cleaned_data['assigned_to']
            if assigned_to != document.assigned_to:
                previous = document.assigned_to
                document.assigned_to = assigned_to
                with transaction.atomic():
                    document.save(update_fields=['assigned_to', 'updated_at'])
                    DocumentHistory.objects.create(
                        document=document, action=DocumentHistory.ACTION_ASSIGNED,
                        old_value=str(previous) if previous else '',
                        new_value=str(assigned_to) if assigned_to else 'Unassigned',
                        note=form.cleaned_data['note'], changed_by=request.user,
                    )
                    log_action(
                        request, ActivityLog.ACTION_DOCUMENT_ASSIGN, document,
                        f'Assignee: {previous or "Unassigned"} -> {assigned_to or "Unassigned"}.',
                    )
            messages.success(request, 'Document assignment updated.')
        else:
            messages.error(request, 'Choose an active staff member or leave the document unassigned.')
        return redirect('documents:document_detail', pk=pk)


class DocumentAttachmentUploadView(LoginRequiredMixin, RoleRequiredMixin, DocumentVisibilityMixin, View):
    """Only the Head may add attachments after a document has been submitted."""

    allowed_roles = [User.ROLE_HEAD]

    def post(self, request, pk, *args, **kwargs):
        document = get_object_or_404(self.get_queryset(), pk=pk)
        if document.current_version_id:
            messages.info(request, 'Use revision history to prepare a new version. The released file is retained.')
            return redirect('documents:versions', pk=pk)
        form = AttachmentForm(request.POST, request.FILES)
        if form.is_valid():
            attachment = form.save(commit=False)
            attachment.document = document
            attachment.uploaded_by = request.user
            attachment.original_name = form.cleaned_data['file'].name[:255]
            with transaction.atomic():
                attachment.save()
                DocumentHistory.objects.create(
                    document=document, action=DocumentHistory.ACTION_ATTACHMENT_ADDED,
                    new_value=attachment.original_name, changed_by=request.user,
                )
                log_action(
                    request, ActivityLog.ACTION_DOCUMENT_ATTACHMENT, document,
                    f'Uploaded attachment {attachment.original_name} for {document.reference_number}.',
                )
            messages.success(request, 'Attachment uploaded.')
        else:
            messages.error(request, 'Attachment rejected: ' + ' '.join(form.errors.get('file', [])))
        return redirect('documents:document_detail', pk=pk)


class DocumentAttachmentDownloadView(LoginRequiredMixin, View):
    def get(self, request, pk, *args, **kwargs):
        attachment = get_object_or_404(
            DocumentAttachment.objects.visible_for_user(request.user).select_related('document'), pk=pk,
        )
        if not Document.objects.visible_for_user(request.user).filter(
            pk=attachment.document_id, is_deleted=False,
        ).exists():
            raise PermissionDenied
        attachment.file.open('rb')
        return FileResponse(
            attachment.file,
            as_attachment=True,
            filename=attachment.original_name,
        )


@method_decorator(xframe_options_sameorigin, name='dispatch')
class DocumentAttachmentContentView(LoginRequiredMixin, View):
    """Serve attachment inline for in-browser preview inside frames or tabs."""
    def get(self, request, pk, *args, **kwargs):
        attachment = get_object_or_404(
            DocumentAttachment.objects.visible_for_user(request.user).select_related('document'), pk=pk,
        )
        if not Document.objects.visible_for_user(request.user).filter(
            pk=attachment.document_id, is_deleted=False,
        ).exists():
            raise PermissionDenied

        ext = PurePath(attachment.original_name).suffix.lower()
        content_type_map = {
            '.pdf': 'application/pdf',
            '.png': 'image/png',
            '.jpg': 'image/jpeg',
            '.jpeg': 'image/jpeg',
            '.gif': 'image/gif',
            '.webp': 'image/webp',
            '.txt': 'text/plain; charset=utf-8',
            '.csv': 'text/plain; charset=utf-8',
            '.doc': 'application/msword',
            '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        }
        content_type = content_type_map.get(ext, 'application/octet-stream')

        attachment.file.open('rb')
        response = FileResponse(
            attachment.file,
            as_attachment=False,
            filename=attachment.original_name,
            content_type=content_type,
        )
        response['Content-Disposition'] = f'inline; filename="{attachment.original_name}"'
        return response


_UNSAFE_DOCX_URL = re.compile(
    r'(href|src)\s*=\s*(["\'])\s*(?:javascript|vbscript|data:text/html)\s*:',
    re.IGNORECASE,
)


def render_docx_preview(attachment):
    """
    Convert a .docx attachment into HTML for an inline, printable preview.

    Conversion happens locally with Mammoth, so no internet connection or
    external office suite is required. Mammoth only emits a small, known set
    of tags; the only values taken from the uploaded file are hyperlink and
    image targets, which are checked for script-bearing URL schemes.
    """
    attachment.file.open('rb')
    try:
        result = mammoth.convert_to_html(attachment.file)
    finally:
        attachment.file.close()
    return _UNSAFE_DOCX_URL.sub(r'\1=\2#', result.value)


@method_decorator(xframe_options_sameorigin, name='dispatch')
class DocumentAttachmentPreviewView(LoginRequiredMixin, View):
    """
    Dedicated view to preview an uploaded official document file before printing it.
    Displays the file preview and a print button to print the uploaded document.
    """
    def get(self, request, pk, *args, **kwargs):
        attachment = get_object_or_404(
            DocumentAttachment.objects.visible_for_user(request.user).select_related('document'), pk=pk,
        )
        if not Document.objects.visible_for_user(request.user).filter(
            pk=attachment.document_id, is_deleted=False,
        ).exists():
            raise PermissionDenied

        is_embed = request.GET.get('embed') == '1'
        context = {
            'attachment': attachment,
            'document': attachment.document,
            'auto_print': request.GET.get('print') == '1',
            'is_head': request.user.is_head,
            'is_embed': is_embed,
        }

        if attachment.is_docx:
            try:
                context['docx_html'] = render_docx_preview(attachment)
            except Exception:
                logger.exception(
                    'Unable to render DOCX preview for attachment %s', attachment.pk,
                )
                context['docx_error'] = (
                    'This Word document could not be converted for preview. '
                    'Download the file and open it in Microsoft Word instead.'
                )

        template = (
            'documents/attachment_preview_embed.html'
            if is_embed
            else 'documents/attachment_preview.html'
        )
        return render(request, template, context)
