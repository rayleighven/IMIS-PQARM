"""Privacy compliance views (UC-19 to UC-22)."""

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from accounts.permissions import RoleRequiredMixin
from auditlog.models import ActivityLog
from auditlog.services import log_action
from documents.models import Document

from .forms import (
    BreachIncidentForm,
    DataSubjectRequestCloseForm,
    DataSubjectRequestForm,
    RetentionPolicyForm,
)
from .models import BreachIncident, DataSubjectRequest, RetentionPolicy
from .services import dispose_document, request_is_overdue

User = get_user_model()


class ManagerRequiredViewMixin(LoginRequiredMixin, RoleRequiredMixin):
    """Head and Secretary only."""
    allowed_roles = [User.ROLE_HEAD, User.ROLE_SECRETARY]


class HeadRequiredViewMixin(LoginRequiredMixin, RoleRequiredMixin):
    """Head of Office only."""
    allowed_roles = [User.ROLE_HEAD]


# ---------------------------------------------------------------- requests -


class DataSubjectRequestListView(ManagerRequiredViewMixin, ListView):
    """List data subject requests with status/type/date filtering."""

    model = DataSubjectRequest
    template_name = 'compliance/request_list.html'
    context_object_name = 'requests'
    paginate_by = 25

    def get_queryset(self):
        qs = DataSubjectRequest.objects.select_related('handled_by').all()
        status = self.request.GET.get('status', '').strip()
        if status:
            qs = qs.filter(status=status)
        request_type = self.request.GET.get('type', '').strip()
        if request_type:
            qs = qs.filter(request_type=request_type)
        date_from = self.request.GET.get('date_from', '').strip()
        if date_from:
            qs = qs.filter(date_received__gte=date_from)
        date_to = self.request.GET.get('date_to', '').strip()
        if date_to:
            qs = qs.filter(date_received__lte=date_to)
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({
            'status_choices': DataSubjectRequest.STATUS_CHOICES,
            'type_choices': DataSubjectRequest.REQUEST_TYPE_CHOICES,
            'filter_status': self.request.GET.get('status', '').strip(),
            'filter_type': self.request.GET.get('type', '').strip(),
            'filter_date_from': self.request.GET.get('date_from', '').strip(),
            'filter_date_to': self.request.GET.get('date_to', '').strip(),
            'now': timezone.localdate(),
        })
        return context


class DataSubjectRequestCreateView(ManagerRequiredViewMixin, CreateView):
    model = DataSubjectRequest
    form_class = DataSubjectRequestForm
    template_name = 'compliance/request_form.html'

    def form_valid(self, form):
        response = super().form_valid(form)
        log_action(
            self.request, ActivityLog.ACTION_USER_CREATE, self.object,
            f'Data subject request ({self.object.get_request_type_display()}) '
            f'for {self.object.requester_name}.',
        )
        messages.success(
            self.request, f'Request from {self.object.requester_name} recorded.'
        )
        return response

    def get_success_url(self):
        return reverse('compliance:request_list')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['page_title'] = 'New Data Subject Request'
        context['button_label'] = 'Record Request'
        return context


class DataSubjectRequestUpdateView(ManagerRequiredViewMixin, UpdateView):
    model = DataSubjectRequest
    form_class = DataSubjectRequestForm
    template_name = 'compliance/request_form.html'

    def form_valid(self, form):
        was_closed = self.object.status == DataSubjectRequest.STATUS_CLOSED
        response = super().form_valid(form)
        now = timezone.now()
        if form.cleaned_data['status'] == DataSubjectRequest.STATUS_CLOSED and not was_closed:
            self.object.closed_at = now
            self.object.save(update_fields=['closed_at'])
        log_action(
            self.request, ActivityLog.ACTION_USER_EDIT, self.object,
            f'Data subject request updated: {self.object.get_request_type_display()}.',
        )
        messages.success(self.request, 'Request updated.')
        return response

    def get_success_url(self):
        return reverse('compliance:request_list')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['page_title'] = 'Edit Data Subject Request'
        context['button_label'] = 'Save Changes'
        return context


class DataSubjectRequestCloseView(ManagerRequiredViewMixin, View):
    """Post-only: close a data subject request."""

    def post(self, request, pk, *args, **kwargs):
        req = get_object_or_404(DataSubjectRequest, pk=pk)
        form = DataSubjectRequestCloseForm(request.POST, instance=req)
        if form.is_valid():
            req = form.save(commit=False)
            req.status = DataSubjectRequest.STATUS_CLOSED
            req.handled_by = request.user
            req.closed_at = timezone.now()
            req.save()
            log_action(
                request, ActivityLog.ACTION_USER_EDIT, req,
                f'Data subject request closed ({req.get_request_type_display()}).',
            )
            messages.success(request, 'Request closed.')
        else:
            messages.error(request, 'Could not close the request.')
        return redirect('compliance:request_list')


# ------------------------------------------------------------- retention -


class RetentionPolicyListView(HeadRequiredViewMixin, ListView):
    model = RetentionPolicy
    template_name = 'compliance/retention_list.html'
    context_object_name = 'policies'


class RetentionPolicyCreateView(HeadRequiredViewMixin, CreateView):
    model = RetentionPolicy
    form_class = RetentionPolicyForm
    template_name = 'compliance/retention_form.html'

    def form_valid(self, form):
        response = super().form_valid(form)
        log_action(
            self.request, ActivityLog.ACTION_USER_CREATE, self.object,
            f'Retention policy set: {self.object.get_doc_type_display()} '
            f'= {self.object.retention_years} year(s).',
        )
        messages.success(self.request, 'Retention policy saved.')
        return response

    def get_success_url(self):
        return reverse('compliance:retention_list')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['page_title'] = 'New Retention Policy'
        context['button_label'] = 'Save Policy'
        return context


class RetentionPolicyUpdateView(HeadRequiredViewMixin, UpdateView):
    model = RetentionPolicy
    form_class = RetentionPolicyForm
    template_name = 'compliance/retention_form.html'

    def form_valid(self, form):
        response = super().form_valid(form)
        log_action(
            self.request, ActivityLog.ACTION_USER_EDIT, self.object,
            f'Retention policy updated: {self.object.get_doc_type_display()} '
            f'= {self.object.retention_years} year(s).',
        )
        messages.success(self.request, 'Retention policy updated.')
        return response

    def get_success_url(self):
        return reverse('compliance:retention_list')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['page_title'] = 'Edit Retention Policy'
        context['button_label'] = 'Save Changes'
        return context


class RetentionPolicyDeleteView(HeadRequiredViewMixin, DeleteView):
    model = RetentionPolicy
    template_name = 'compliance/retention_confirm_delete.html'
    success_url = reverse_lazy('compliance:retention_list')

    def delete(self, request, *args, **kwargs):
        obj = self.get_object()
        log_action(
            request, ActivityLog.ACTION_USER_EDIT, obj,
            f'Retention policy deleted: {obj.get_doc_type_display()}.',
        )
        messages.success(request, 'Retention policy deleted.')
        return super().delete(request, *args, **kwargs)


class RetentionDisposalListView(HeadRequiredViewMixin, ListView):
    """Archived documents whose retention period has passed."""

    template_name = 'compliance/disposal_list.html'
    context_object_name = 'due_for_disposal'

    def get_queryset(self):
        today = timezone.localdate()
        policies = {
            p.doc_type: p for p in RetentionPolicy.objects.all()
        }
        due = []
        for doc in (
            Document.objects.filter(status=Document.STATUS_ARCHIVED, versions__isnull=True)
            .select_related('assigned_to')
            .order_by('date_received_sent', '-pk')
        ):
            policy = policies.get(doc.doc_type)
            if policy is None:
                continue
            expiry = policy.expiry_date_for(doc.date_received_sent)
            if expiry <= today:
                doc.retention_expiry = expiry
                due.append(doc)
        return due

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['today'] = timezone.localdate()
        return context


class RetentionDisposeView(HeadRequiredViewMixin, View):
    """Post-only: permanently dispose of an archived document past retention."""

    def post(self, request, pk, *args, **kwargs):
        document = get_object_or_404(
            Document.objects.filter(status=Document.STATUS_ARCHIVED), pk=pk
        )
        from django.core.exceptions import ValidationError
        from django.db.models.deletion import ProtectedError
        try:
            dispose_document(document, request.user)
        except (ValidationError, ProtectedError):
            messages.error(request, 'This record cannot be disposed of. Controlled versions and linked workflow records must be retained.')
            return redirect('compliance:retention_disposal')
        messages.success(
            request,
            f'Document {document.reference_number} disposed of (retention expired).',
        )
        return redirect('compliance:retention_disposal')


# ----------------------------------------------------------------- breaches -


class BreachIncidentListView(HeadRequiredViewMixin, ListView):
    model = BreachIncident
    template_name = 'compliance/breach_list.html'
    context_object_name = 'breaches'
    paginate_by = 25

    def get_queryset(self):
        qs = BreachIncident.objects.select_related('reported_by').all()
        status = self.request.GET.get('status', '').strip()
        if status:
            qs = qs.filter(status=status)
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({
            'status_choices': BreachIncident.STATUS_CHOICES,
            'filter_status': self.request.GET.get('status', '').strip(),
            'now': timezone.now(),
        })
        return context


class BreachIncidentCreateView(HeadRequiredViewMixin, CreateView):
    model = BreachIncident
    form_class = BreachIncidentForm
    template_name = 'compliance/breach_form.html'

    def form_valid(self, form):
        form.instance.reported_by = self.request.user
        response = super().form_valid(form)
        log_action(
            self.request, ActivityLog.ACTION_USER_CREATE, self.object,
            f'Breach incident recorded: {self.object.persons_affected_count} '
            f'person(s) affected, discovered {self.object.date_discovered}.',
        )
        messages.success(self.request, 'Breach incident recorded.')
        return response

    def get_success_url(self):
        return reverse('compliance:breach_list')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['page_title'] = 'New Breach Incident'
        context['button_label'] = 'Record Incident'
        return context


class BreachIncidentUpdateView(HeadRequiredViewMixin, UpdateView):
    model = BreachIncident
    form_class = BreachIncidentForm
    template_name = 'compliance/breach_form.html'

    def form_valid(self, form):
        response = super().form_valid(form)
        log_action(
            self.request, ActivityLog.ACTION_USER_EDIT, self.object,
            f'Breach incident {self.object.pk} updated.',
        )
        messages.success(self.request, 'Breach incident updated.')
        return response

    def get_success_url(self):
        return reverse('compliance:breach_list')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['page_title'] = 'Edit Breach Incident'
        context['button_label'] = 'Save Changes'
        return context
