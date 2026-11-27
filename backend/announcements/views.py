from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Count, Exists, OuterRef, Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from accounts.permissions import RoleRequiredMixin
from auditlog.models import ActivityLog
from auditlog.services import log_action

from .forms import AnnouncementForm
from .models import Announcement, AnnouncementRead

User = get_user_model()


def can_manage(user):
    """Only the Head can archive or review announcements."""
    return user.is_authenticated and user.is_head


def can_edit(user, announcement):
    """All signed-in roles can update announcements; deletion stays Head-only."""
    return user.is_authenticated


class ManagerRequiredViewMixin(LoginRequiredMixin, RoleRequiredMixin):
    """RoleRequiredMixin configured for announcement management."""

    allowed_roles = [User.ROLE_HEAD]


class AnnouncementListView(LoginRequiredMixin, ListView):
    """Active announcements for every signed-in user, pinned/newest first."""

    model = Announcement
    template_name = 'announcements/announcement_list.html'
    context_object_name = 'announcements'
    paginate_by = 20

    def get_queryset(self):
        # Annotate this user's read state so the template can badge unread notices.
        user_reads = AnnouncementRead.objects.filter(
            announcement=OuterRef('pk'), user=self.request.user,
        )
        return Announcement.objects.active().filter(is_approved=True).annotate(is_read=Exists(user_reads))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        active = Announcement.objects.active().filter(is_approved=True)
        context['unread_count'] = active.exclude(reads__user=self.request.user).count()
        context['can_manage'] = can_manage(self.request.user)
        context['is_head'] = self.request.user.is_head
        if self.request.user.is_head:
            context['pending_announcements'] = Announcement.objects.filter(
                is_approved=False,
            ).select_related('created_by').order_by('created_at', 'pk')
        else:
            context['pending_announcements'] = Announcement.objects.filter(
                is_approved=False, created_by=self.request.user,
            ).order_by('-created_at', '-pk')
        return context


class AnnouncementDetailView(LoginRequiredMixin, DetailView):
    """Opening a notice creates the signed-in user's read receipt."""

    model = Announcement
    template_name = 'announcements/announcement_detail.html'
    context_object_name = 'announcement'

    def get_queryset(self):
        # The Head can review any notice; others see published notices and their own pending posts.
        if self.request.user.is_head:
            return Announcement.objects.all()
        return Announcement.objects.active().filter(
            Q(is_approved=True) | Q(is_approved=False, created_by=self.request.user),
        )

    def get(self, request, *args, **kwargs):
        response = super().get(request, *args, **kwargs)
        # The response is not rendered yet, so update its context with this read.
        if self.object.is_approved:
            response.context_data['user_read'] = self.object.mark_read_for(request.user)
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['can_manage'] = can_manage(self.request.user)
        context['can_edit'] = can_edit(self.request.user, self.object)
        context['is_head'] = self.request.user.is_head
        context['read_count'] = self.object.reads.count()
        context['user_read'] = self.object.reads.filter(user=self.request.user).first() if self.object.is_approved else None
        return context


class AnnouncementCreateView(LoginRequiredMixin, RoleRequiredMixin, CreateView):
    allowed_roles = [User.ROLE_HEAD, User.ROLE_SECRETARY]
    """Non-Head announcement posts wait for Head approval."""

    model = Announcement
    form_class = AnnouncementForm
    template_name = 'announcements/announcement_form.html'

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        form.instance.is_approved = self.request.user.is_head
        if self.request.user.is_head:
            form.instance.approved_by = self.request.user
            form.instance.approved_at = timezone.now()
        response = super().form_valid(form)
        state = 'Published' if self.object.is_approved else 'Submitted for Head approval'
        log_action(
            self.request, ActivityLog.ACTION_ANNOUNCEMENT_CREATE, self.object,
            f'{state}: "{self.object.title}".',
        )
        if self.object.is_approved:
            messages.success(self.request, f"Announcement '{form.instance.title}' published.")
        else:
            messages.success(self.request, f"Announcement '{form.instance.title}' was submitted for Head approval.")
        return response

    def get_success_url(self):
        return reverse('announcements:announcement_detail', kwargs={'pk': self.object.pk})

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['page_title'] = 'Create Announcement'
        context['button_label'] = 'Submit for Approval' if not self.request.user.is_head else 'Publish'
        return context


class AnnouncementUpdateView(LoginRequiredMixin, RoleRequiredMixin, UpdateView):
    allowed_roles = [User.ROLE_HEAD, User.ROLE_SECRETARY]
    """All roles can update published announcements; only the Head edits any pending post."""

    model = Announcement
    form_class = AnnouncementForm
    template_name = 'announcements/announcement_form.html'

    def get_queryset(self):
        if self.request.user.is_head:
            return Announcement.objects.all()
        return Announcement.objects.filter(
            Q(is_approved=True) | Q(created_by=self.request.user),
        )

    def form_valid(self, form):
        needs_approval = not self.request.user.is_head
        if needs_approval:
            form.instance.is_approved = False
            form.instance.approved_by = None
            form.instance.approved_at = None
        response = super().form_valid(form)
        log_action(
            self.request, ActivityLog.ACTION_ANNOUNCEMENT_EDIT, self.object,
            (
                f'Edited announcement "{self.object.title}" and submitted the changes for Head approval.'
                if needs_approval else f'Edited announcement "{self.object.title}".'
            ),
        )
        if needs_approval:
            messages.success(self.request, f"Changes to '{self.object.title}' were submitted for Head approval.")
        else:
            messages.success(self.request, f"Announcement '{self.object.title}' updated.")
        return response

    def get_success_url(self):
        return reverse('announcements:announcement_detail', kwargs={'pk': self.object.pk})

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['page_title'] = 'Edit Announcement'
        context['button_label'] = 'Submit Changes for Approval' if not self.request.user.is_head else 'Save Changes'
        return context


class AnnouncementArchiveView(ManagerRequiredViewMixin, View):
    """Post-only action: hide a notice from the active list."""

    def post(self, request, pk, *args, **kwargs):
        announcement = get_object_or_404(Announcement, pk=pk)
        announcement.is_archived = True
        announcement.save(update_fields=['is_archived', 'updated_at'])
        log_action(
            request, ActivityLog.ACTION_ANNOUNCEMENT_ARCHIVE, announcement,
            f'Archived announcement "{announcement.title}".',
        )
        messages.success(request, f"Announcement '{announcement.title}' archived.")
        return redirect('announcements:announcement_list')


class AnnouncementUnarchiveView(ManagerRequiredViewMixin, View):
    """Post-only action: return an archived notice to the active list."""

    def post(self, request, pk, *args, **kwargs):
        announcement = get_object_or_404(Announcement.objects.archived(), pk=pk)
        announcement.is_archived = False
        announcement.save(update_fields=['is_archived', 'updated_at'])
        log_action(
            request, ActivityLog.ACTION_ANNOUNCEMENT_UNARCHIVE, announcement,
            f'Restored announcement "{announcement.title}".',
        )
        messages.success(request, f"Announcement '{announcement.title}' restored.")
        return redirect('announcements:announcement_archived_list')


class AnnouncementApproveView(ManagerRequiredViewMixin, View):
    """Publish a pending announcement after Head review."""

    def post(self, request, pk, *args, **kwargs):
        announcement = get_object_or_404(Announcement, pk=pk, is_approved=False)
        announcement.is_approved = True
        announcement.approved_by = request.user
        announcement.approved_at = timezone.now()
        announcement.save(update_fields=['is_approved', 'approved_by', 'approved_at', 'updated_at'])
        log_action(
            request, ActivityLog.ACTION_ANNOUNCEMENT_APPROVE, announcement,
            f'Approved announcement "{announcement.title}".',
        )
        messages.success(request, f"Announcement '{announcement.title}' is now published.")
        return redirect('announcements:announcement_detail', pk=announcement.pk)


class AnnouncementArchivedListView(ManagerRequiredViewMixin, ListView):
    """Archived notices are only visible to the Head."""

    model = Announcement
    template_name = 'announcements/announcement_archived_list.html'
    context_object_name = 'announcements'
    paginate_by = 20

    def get_queryset(self):
        # Explicit order: annotate(Count) clears the model's default ordering.
        return Announcement.objects.archived().annotate(read_count=Count('reads')).order_by(
            '-pinned', '-created_at', '-pk'
        )


class AnnouncementReadersView(ManagerRequiredViewMixin, DetailView):
    """The Head can see who read a notice and when."""

    model = Announcement
    template_name = 'announcements/announcement_readers.html'
    context_object_name = 'announcement'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['readers'] = self.object.reads.select_related('user').order_by('-read_at')
        context['total_users'] = User.objects.count()
        return context
