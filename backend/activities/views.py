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
from .models import Activity, ActivityUpdate
from .forms import ActivityForm, ActivityTransitionForm
from workspace.dates import parse_date


class ActivityScope(LoginRequiredMixin):
    model = Activity

    def get_queryset(self):
        return Activity.objects.visible_to(self.request.user).select_related('office', 'created_by', 'verified_by').prefetch_related('assignees')


class ActivityList(ActivityScope, ListView):
    template_name = 'activities/list.html'
    paginate_by = 25

    def get_queryset(self):
        qs = super().get_queryset()
        office = self.request.GET.get('office', '')
        if office.isdigit():
            qs = qs.filter(office_id=office)
        if self.request.GET.get('root') == '1':
            qs = qs.filter(parent__isnull=True)
        if self.request.GET.get('status') == 'completed':
            qs = qs.filter(verified_at__isnull=False)
            start, end = parse_date(self.request.GET.get('from')), parse_date(self.request.GET.get('to'))
            if start:
                qs = qs.filter(completed_on__gte=start)
            if end:
                qs = qs.filter(completed_on__lte=end)
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(Q(title__icontains=q) | Q(office__name__icontains=q))
        if self.request.GET.get('status') in dict(Activity.STATUS):
            qs = qs.filter(status=self.request.GET['status'])
        if self.request.GET.get('overdue') == '1':
            qs = qs.filter(due_date__lt=timezone.localdate()).exclude(status__in=['completed', 'cancelled'])
        return qs

    extra_context = {'statuses': Activity.STATUS}


class ActivitySave(ActivityScope, RoleRequiredMixin):
    form_class = ActivityForm
    template_name = 'workspace/form.html'
    allowed_roles = ['head', 'secretary', 'iso']
    extra_context = {'page_title': 'Plan an activity', 'page_description': 'Assign work, set a target date and track verified accomplishments.'}

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), 'user': self.request.user}

    def form_valid(self, form):
        with transaction.atomic():
            if not form.instance.pk:
                form.instance.created_by = self.request.user
            elif not self.request.user.is_director and form.instance.created_by_id != self.request.user.pk:
                raise PermissionDenied('Only the Director or the activity creator may change the plan.')
            if form.instance.status in ('completed', 'review', 'cancelled'):
                form.add_error(None, 'Reviewed or completed plans cannot be edited. Return the activity first.')
                return self.form_invalid(form)
            previous = None
            if form.instance.pk:
                previous = Activity.objects.get(pk=form.instance.pk).due_date
            response = super().form_valid(form)
            note = 'Activity plan saved.'
            if previous and previous != self.object.due_date:
                note = f'Target changed from {previous} to {self.object.due_date}. Activity plan saved.'
            ActivityUpdate.objects.create(activity=self.object, actor=self.request.user,
                                          old_status=self.object.status, new_status=self.object.status, note=note)
            log_action(self.request, 'activity_updated', self.object, note)
        return response

    def get_success_url(self):
        return reverse('activities:detail', args=[self.object.pk])


class ActivityCreate(ActivitySave, CreateView):
    pass


class ActivityEdit(ActivitySave, UpdateView):
    pass


class ActivityDetail(ActivityScope, DetailView):
    template_name = 'activities/detail.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        activity = self.object
        context['transition_form'] = ActivityTransitionForm(user=self.request.user, activity=activity,
            initial={'accomplishment': activity.accomplishment, 'evidence_version': activity.evidence_version_id})
        context['updates'] = activity.updates.select_related('actor')[:50]
        tasks = activity.tasks.visible_to(self.request.user)
        context['tasks'] = tasks
        total = tasks.count()
        context['verified_progress'] = round(tasks.filter(status='completed', verified_at__isnull=False).count() / total * 100) if total else None
        context['can_edit'] = activity.status not in ('completed', 'review', 'cancelled') and (self.request.user.is_director or activity.created_by_id == self.request.user.pk)
        from documents.models import Document
        context['can_view_evidence'] = bool(activity.evidence_version_id and Document.objects.visible_for_user(self.request.user).active().filter(pk=activity.evidence_version.document_id).exists())
        return context


class ActivityTransition(LoginRequiredMixin, View):
    def post(self, request, pk):
        with transaction.atomic():
            activity = get_object_or_404(Activity.objects.visible_to(request.user).select_for_update(), pk=pk)
            form = ActivityTransitionForm(request.POST, user=request.user, activity=activity)
            if not form.is_valid():
                messages.error(request, 'Update rejected. Choose a permitted transition and provide a note.')
                return redirect('activities:detail', pk=pk)
            status = form.cleaned_data['status']
            if status == 'review' and not form.cleaned_data['accomplishment'].strip():
                messages.error(request, 'Describe the accomplishment before submitting it for verification.')
                return redirect('activities:detail', pk=pk)
            if status == 'completed' and activity.tasks.exclude(status__in=['completed', 'cancelled']).exists():
                messages.error(request, 'Verify the outstanding child tasks before completing this project.')
                return redirect('activities:detail', pk=pk)
            previous = activity.status
            activity.status = status
            if status in ('review', 'in_progress'):
                activity.accomplishment = form.cleaned_data['accomplishment']
                activity.evidence_version = form.cleaned_data['evidence_version']
            if status == 'completed':
                activity.verified_by = request.user
                activity.verified_at = timezone.now()
                activity.completed_on = timezone.localdate()
            activity.save()
            history_note = form.cleaned_data['note']
            if status == 'review':
                history_note += f'\nAccomplishment: {activity.accomplishment}\nEvidence revision: {activity.evidence_version or "Not linked"}'
            ActivityUpdate.objects.create(activity=activity, actor=request.user, old_status=previous,
                                          new_status=status, note=history_note)
            log_action(request, 'activity_updated', activity, f'{previous} to {status}: {form.cleaned_data["note"]}')
        messages.success(request, 'Activity updated.')
        return redirect('activities:detail', pk=pk)
