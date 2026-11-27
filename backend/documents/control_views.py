from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import ListView, DetailView, CreateView
from accounts.permissions import RoleRequiredMixin
from auditlog.services import log_action
from .models import Document, DocumentAttachment, DocumentVersion, DocumentReview, ChangeRequest, ChangeRequestUpdate
from .control_forms import VersionForm, VersionDecisionForm, ChangeRequestForm, RequestTransitionForm


class Masterlist(LoginRequiredMixin, ListView):
    template_name = 'documents/masterlist.html'
    paginate_by = 25

    def get_queryset(self):
        qs = Document.objects.visible_for_user(self.request.user).active().select_related('office', 'current_version')
        if self.request.GET.get('active') == '1':
            qs = qs.exclude(status=Document.STATUS_ARCHIVED)
        office = self.request.GET.get('office', '')
        if office.isdigit():
            qs = qs.filter(office_id=office)
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(Q(title__icontains=q) | Q(controlled_code__icontains=q) | Q(reference_number__icontains=q) | Q(office__name__icontains=q))
        return qs


class VersionList(LoginRequiredMixin, View):
    def get(self, request, pk):
        document = get_object_or_404(Document.objects.visible_for_user(request.user).active(), pk=pk)
        versions = document.versions.select_related('attachment', 'created_by', 'approved_by').prefetch_related('reviews__reviewer')
        if not request.user.is_director:
            versions = versions.filter(Q(status__in=['approved', 'effective', 'superseded']) | Q(created_by=request.user))
        return render(request, 'documents/versions.html', {'document': document, 'versions': versions,
            'version_form': VersionForm(), 'decision_form': VersionDecisionForm(initial={'approved_on': timezone.localdate(), 'effective_on': timezone.localdate()}),
            'can_prepare': request.user.is_director or request.user.is_secretary or request.user.is_iso})


class VersionCreate(LoginRequiredMixin, RoleRequiredMixin, View):
    allowed_roles = ['head', 'secretary', 'iso']

    def post(self, request, pk):
        document = get_object_or_404(Document.objects.visible_for_user(request.user).active(), pk=pk)
        form = VersionForm(request.POST, request.FILES)
        if not form.is_valid():
            messages.error(request, 'Revision rejected: ' + ' '.join(str(error) for errors in form.errors.values() for error in errors))
            return redirect('documents:versions', pk=pk)
        with transaction.atomic():
            Document.objects.select_for_update().get(pk=pk)
            if document.versions.filter(revision=form.cleaned_data['revision']).exists():
                messages.error(request, 'That revision label already exists. Choose a new label.')
                return redirect('documents:versions', pk=pk)
            upload = form.cleaned_data['file']
            attachment = DocumentAttachment.objects.create(document=document, file=upload,
                original_name=upload.name[:255], uploaded_by=request.user)
            version = DocumentVersion.objects.create(document=document, attachment=attachment,
                revision=form.cleaned_data['revision'], change_summary=form.cleaned_data['change_summary'], created_by=request.user)
            log_action(request, 'version_updated', version, 'Draft revision prepared; approved version preserved.')
        messages.success(request, 'Draft revision created. Submit it for review when ready.')
        return redirect('documents:versions', pk=pk)


@transaction.atomic
def activate_version(version):
    document = Document.objects.select_for_update().get(pk=version.document_id)
    version = DocumentVersion.objects.select_for_update().get(pk=version.pk)
    if version.status != 'approved' or not version.effective_on or version.effective_on > timezone.localdate():
        return False
    if document.current_version_id:
        current = document.current_version
        if current.effective_on and (current.effective_on, current.created_at, current.pk) > (version.effective_on, version.created_at, version.pk):
            version.status = 'superseded'
            version.save(update_fields=['status'])
            return False
        DocumentVersion.objects.filter(pk=document.current_version_id, status='effective').update(status='superseded')
    version.status = 'effective'
    version.save(update_fields=['status'])
    document.current_version = version
    document.is_approved = True
    document.approved_by = version.approved_by
    document.approved_at = timezone.now()
    document.save(update_fields=['current_version', 'is_approved', 'approved_by', 'approved_at', 'updated_at'])
    return True


class VersionDecision(LoginRequiredMixin, View):
    def post(self, request, pk):
        with transaction.atomic():
            version = get_object_or_404(DocumentVersion.objects.select_related('document'), pk=pk,
                document__in=Document.objects.visible_for_user(request.user).active())
            Document.objects.select_for_update().get(pk=version.document_id)
            version = DocumentVersion.objects.select_for_update().get(pk=pk)
            form = VersionDecisionForm(request.POST)
            if not form.is_valid():
                messages.error(request, 'Provide a valid decision, dates and a review note.')
                return redirect('documents:versions', pk=version.document_id)
            decision = form.cleaned_data['decision']
            if decision == 'review':
                if version.status != 'draft' or not (request.user.is_director or version.created_by_id == request.user.pk):
                    raise PermissionDenied('Only the author or Director can submit a draft.')
                version.status = 'review'
            else:
                if not request.user.is_director:
                    raise PermissionDenied('Only the Director may decide on a revision.')
                if version.status != 'review':
                    messages.error(request, 'Only revisions awaiting review can receive a decision.')
                    return redirect('documents:versions', pk=version.document_id)
                if decision == 'return':
                    version.status = 'draft'
                else:
                    approved = form.cleaned_data['approved_on']
                    effective = form.cleaned_data['effective_on']
                    if not approved or not effective or effective < approved or approved > timezone.localdate():
                        messages.error(request, 'Provide an approval date no later than today and an effectivity date on or after approval.')
                        return redirect('documents:versions', pk=version.document_id)
                    version.status = 'approved'
                    version.approved_on = approved
                    version.effective_on = effective
                    version.approved_by = request.user
            version.save()
            activate_version(version)
            DocumentReview.objects.create(version=version, reviewer=request.user, decision=decision, note=form.cleaned_data['note'])
            log_action(request, 'version_updated', version, f'{decision}: {form.cleaned_data["note"]}')
        messages.success(request, 'Revision decision recorded.')
        return redirect('documents:versions', pk=version.document_id)


class RequestList(LoginRequiredMixin, ListView):
    template_name = 'documents/request_list.html'
    paginate_by = 25
    extra_context = {'statuses': ChangeRequest.STATUS}

    def get_queryset(self):
        qs = ChangeRequest.objects.visible_to(self.request.user).select_related('office', 'controller', 'document')
        office = self.request.GET.get('office', '')
        if office.isdigit():
            qs = qs.filter(office_id=office)
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(Q(title__icontains=q) | Q(office__name__icontains=q))
        status = self.request.GET.get('status')
        if status in dict(ChangeRequest.STATUS):
            qs = qs.filter(status=status)
        if self.request.GET.get('active') == '1':
            qs = qs.exclude(status__in=['completed', 'cancelled'])
        return qs


class RequestCreate(LoginRequiredMixin, RoleRequiredMixin, CreateView):
    model = ChangeRequest
    form_class = ChangeRequestForm
    template_name = 'workspace/form.html'
    allowed_roles = ['head', 'secretary', 'iso']
    extra_context = {'page_title': 'Log a document change request', 'page_description': 'Capture intake details. The Director assigns the document controller.'}

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), 'user': self.request.user}

    def form_valid(self, form):
        with transaction.atomic():
            form.instance.created_by = self.request.user
            response = super().form_valid(form)
            ChangeRequestUpdate.objects.create(request=self.object, actor=self.request.user,
                new_status='received', note='Request received and logged.')
            log_action(self.request, 'request_updated', self.object, 'Request received.')
        return response

    def get_success_url(self):
        return reverse('documents:request_detail', args=[self.object.pk])


class RequestDetail(LoginRequiredMixin, DetailView):
    template_name = 'documents/request_detail.html'

    def get_queryset(self):
        return ChangeRequest.objects.visible_to(self.request.user).select_related('office', 'controller', 'document', 'resulting_version')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['transition_form'] = RequestTransitionForm(user=self.request.user, record=self.object, initial={'controller': self.object.controller_id})
        context['updates'] = self.object.updates.select_related('actor')[:50]
        return context


class RequestTransition(LoginRequiredMixin, View):
    def post(self, request, pk):
        with transaction.atomic():
            record = get_object_or_404(ChangeRequest.objects.visible_to(request.user).select_for_update(), pk=pk)
            form = RequestTransitionForm(request.POST, user=request.user, record=record)
            if not form.is_valid():
                messages.error(request, 'Update rejected. Select an allowed transition, controller or approved revision, and provide a note.')
                return redirect('documents:request_detail', pk=pk)
            status = form.cleaned_data['status']
            if status == 'assigned':
                controller = form.cleaned_data.get('controller')
                if not controller:
                    messages.error(request, 'Choose an active document controller.')
                    return redirect('documents:request_detail', pk=pk)
                record.controller = controller
                if record.document_id:
                    record.document.authorized_personnel.add(controller)
                    log_action(request, 'request_updated', record, f'Director granted linked-document access to assigned controller {controller}.')
            if status == 'completed':
                version = form.cleaned_data['resulting_version']
                if not version:
                    messages.error(request, 'Completion requires an approved resulting document revision.')
                    return redirect('documents:request_detail', pk=pk)
                record.resulting_version = version
                record.document = version.document
                record.completed_at = timezone.now()
            previous = record.status
            record.status = status
            record.save()
            ChangeRequestUpdate.objects.create(request=record, actor=request.user, old_status=previous,
                new_status=status, note=form.cleaned_data['note'])
            log_action(request, 'request_updated', record, f'{previous} to {status}: {form.cleaned_data["note"]}')
        messages.success(request, 'Request history updated.')
        return redirect('documents:request_detail', pk=pk)
