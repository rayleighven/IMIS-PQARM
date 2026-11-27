from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.generic import ListView, CreateView, UpdateView, DetailView
from accounts.permissions import RoleRequiredMixin
from auditlog.services import log_action
from .models import Audit, Finding, CorrectiveAction, AuditUpdate
from .forms import AuditForm, FindingForm, ActionForm, ActionTransitionForm


class AuditAccess(LoginRequiredMixin, RoleRequiredMixin):
    allowed_roles = ['head', 'iso']


class AuditList(AuditAccess, ListView):
    model = Audit
    template_name = 'internalaudit/audits.html'
    paginate_by = 25

    def get_queryset(self):
        qs = super().get_queryset().select_related('office')
        q = self.request.GET.get('q', '').strip()
        return qs.filter(Q(title__icontains=q) | Q(reference__icontains=q) | Q(office__name__icontains=q)) if q else qs


class AuditCreate(AuditAccess, CreateView):
    model = Audit
    form_class = AuditForm
    template_name = 'workspace/form.html'
    success_url = reverse_lazy('internalaudit:audits')
    extra_context = {'page_title': 'Register an internal audit', 'page_description': 'Record the approved audit reference, office, date and scope.'}

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        response = super().form_valid(form)
        log_action(self.request, 'audit_updated', self.object, 'Internal audit registered.')
        return response


class FindingList(AuditAccess, ListView):
    template_name = 'internalaudit/findings.html'
    paginate_by = 25
    extra_context = {'statuses': Finding.STATUS}

    def get_queryset(self):
        qs = Finding.objects.visible_to(self.request.user).select_related('audit', 'audit__office')
        office = self.request.GET.get('office', '')
        if office.isdigit():
            qs = qs.filter(audit__office_id=office)
        if self.request.GET.get('status') in dict(Finding.STATUS):
            qs = qs.filter(status=self.request.GET['status'])
        if self.request.GET.get('open') == '1':
            qs = qs.exclude(status='closed')
        q = self.request.GET.get('q', '').strip()
        return qs.filter(Q(title__icontains=q) | Q(audit__office__name__icontains=q)) if q else qs


class FindingSave(AuditAccess):
    model = Finding
    form_class = FindingForm
    template_name = 'workspace/form.html'
    extra_context = {'page_title': 'Audit finding and root-cause analysis', 'page_description': 'Record the finding, approved classification, identified root cause and analysis method.'}

    def form_valid(self, form):
        with transaction.atomic():
            if form.instance.pk and form.instance.status == 'closed':
                raise PermissionDenied('Reopen a finding before changing its analysis.')
            if not form.instance.pk:
                form.instance.created_by = self.request.user
            response = super().form_valid(form)
            AuditUpdate.objects.create(finding=self.object, actor=self.request.user,
                note=f'Finding/analysis saved. Root cause: {self.object.root_cause or "Not yet recorded"}. Method: {self.object.analysis_method or "Not specified"}.')
            log_action(self.request, 'audit_updated', self.object, 'Finding and root-cause analysis saved.')
        return response

    def get_success_url(self):
        return reverse('internalaudit:finding_detail', args=[self.object.pk])


class FindingCreate(FindingSave, CreateView):
    def get_initial(self):
        initial = super().get_initial()
        if self.request.GET.get('audit', '').isdigit():
            initial['audit'] = self.request.GET['audit']
        return initial


class FindingEdit(FindingSave, UpdateView):
    pass


class FindingDetail(AuditAccess, DetailView):
    model = Finding
    template_name = 'internalaudit/finding_detail.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['actions'] = self.object.actions.select_related('owner', 'verified_by')
        context['updates'] = self.object.updates.select_related('actor')[:50]
        return context


class FindingDecision(AuditAccess, View):
    def post(self, request, pk):
        if not request.user.can_verify_findings:
            raise PermissionDenied('Only a designated verifier can close or reopen a finding.')
        note = request.POST.get('note', '').strip()
        decision = request.POST.get('decision')
        if not note:
            messages.error(request, 'A verification or reopening note is required.')
            return redirect('internalaudit:finding_detail', pk=pk)
        with transaction.atomic():
            finding = get_object_or_404(Finding.objects.select_for_update(), pk=pk)
            if decision == 'close' and finding.status != 'closed':
                actions = finding.actions.all()
                if not finding.root_cause.strip() or not actions.exists() or actions.exclude(status='verified').exists():
                    messages.error(request, 'Closure requires root-cause analysis and verification of every corrective action.')
                    return redirect('internalaudit:finding_detail', pk=pk)
                finding.status = 'closed'
                finding.closed_by = request.user
                finding.closed_at = timezone.now()
            elif decision == 'reopen' and finding.status == 'closed':
                finding.status = 'reopened'
                finding.closed_by = None
                finding.closed_at = None
            else:
                messages.error(request, 'That decision is not valid for the current finding status.')
                return redirect('internalaudit:finding_detail', pk=pk)
            finding.save()
            AuditUpdate.objects.create(finding=finding, actor=request.user, note=f'{decision}: {note}')
            log_action(request, 'audit_updated', finding, f'{decision}: {note}')
        messages.success(request, 'Finding decision recorded.')
        return redirect('internalaudit:finding_detail', pk=pk)


class ActionList(LoginRequiredMixin, ListView):
    template_name = 'internalaudit/actions.html'
    paginate_by = 25

    def get_queryset(self):
        qs = CorrectiveAction.objects.visible_to(self.request.user).select_related('finding', 'owner')
        if self.request.GET.get('active') == '1':
            qs = qs.exclude(status='verified')
        office = self.request.GET.get('office', '')
        if office.isdigit():
            qs = qs.filter(finding__audit__office_id=office)
        if self.request.GET.get('overdue') == '1':
            qs = qs.filter(due_date__lt=timezone.localdate()).exclude(status='verified')
        return qs


class ActionCreate(AuditAccess, CreateView):
    model = CorrectiveAction
    form_class = ActionForm
    template_name = 'workspace/form.html'
    extra_context = {'page_title': 'Assign a corrective action', 'page_description': 'One finding may require several actions. Each action needs an owner, a target date and independent verification.'}

    def get_initial(self):
        initial = super().get_initial()
        if self.request.GET.get('finding', '').isdigit():
            initial['finding'] = self.request.GET['finding']
        return initial

    def form_valid(self, form):
        with transaction.atomic():
            finding = Finding.objects.select_for_update().get(pk=form.cleaned_data['finding'].pk)
            if finding.status == 'closed':
                form.add_error('finding', 'Reopen the finding before adding actions.')
                return self.form_invalid(form)
            response = super().form_valid(form)
            finding.status = 'under_action'
            finding.save(update_fields=['status'])
            AuditUpdate.objects.create(finding=finding, action=self.object, actor=self.request.user,
                note=f'Action assigned to {self.object.owner}; due {self.object.due_date}.')
            log_action(self.request, 'audit_updated', self.object, 'Corrective action assigned.')
        return response

    def get_success_url(self):
        return reverse('internalaudit:action_detail', args=[self.object.pk])


class ActionDetail(LoginRequiredMixin, DetailView):
    template_name = 'internalaudit/action_detail.html'

    def get_queryset(self):
        return CorrectiveAction.objects.visible_to(self.request.user).select_related('finding', 'owner', 'verified_by')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['transition_form'] = ActionTransitionForm(user=self.request.user, action=self.object,
            initial={'implementation': self.object.implementation, 'evidence_version': self.object.evidence_version_id})
        context['updates'] = self.object.updates.select_related('actor')[:50]
        from documents.models import Document
        context['can_view_evidence'] = bool(self.object.evidence_version_id and Document.objects.visible_for_user(self.request.user).active().filter(pk=self.object.evidence_version.document_id).exists())
        return context


class ActionTransition(LoginRequiredMixin, View):
    def post(self, request, pk):
        with transaction.atomic():
            action = get_object_or_404(CorrectiveAction.objects.visible_to(request.user).select_for_update(), pk=pk)
            finding = Finding.objects.select_for_update().get(pk=action.finding_id)
            form = ActionTransitionForm(request.POST, user=request.user, action=action)
            if not form.is_valid() or finding.status == 'closed':
                messages.error(request, 'Update rejected. Use an authorized transition and provide a note.')
                return redirect('internalaudit:action_detail', pk=pk)
            status = form.cleaned_data['status']
            if status == 'review':
                if not form.cleaned_data['implementation'].strip() or not form.cleaned_data['evidence_version']:
                    messages.error(request, 'Provide implementation details and an approved evidence version before verification.')
                    return redirect('internalaudit:action_detail', pk=pk)
                action.implementation = form.cleaned_data['implementation']
                action.evidence_version = form.cleaned_data['evidence_version']
                action.submitted_by = request.user
                action.completed_on = timezone.localdate()
            if status == 'verified':
                action.verified_by = request.user
                action.verified_at = timezone.now()
            previous = action.status
            action.status = status
            action.save()
            finding.status = 'verification' if not finding.actions.exclude(status__in=['review', 'verified']).exists() else 'under_action'
            finding.save(update_fields=['status'])
            note = f'{previous} to {status}: {form.cleaned_data["note"]}'
            if status == 'review':
                note += f'\nImplementation: {action.implementation}\nEvidence revision: {action.evidence_version}'
            AuditUpdate.objects.create(finding=finding, action=action, actor=request.user, note=note)
            log_action(request, 'audit_updated', action, note)
        messages.success(request, 'Corrective action updated.')
        return redirect('internalaudit:action_detail', pk=pk)
