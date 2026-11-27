from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from .forms import ReminderForm
from .models import Reminder
from .services import get_due_personal_reminders, get_reminders_for


class ReminderFeedView(LoginRequiredMixin, View):
    """Small JSON feed used by the dashboard panel to refresh every 60 seconds."""

    def get(self, request, *args, **kwargs):
        reminders = get_reminders_for(request.user)
        items = []
        for reminder in reminders:
            item = dict(reminder)
            if item.get('due_on') is not None:
                item['due_on'] = item['due_on'].isoformat()
            items.append(item)
        return JsonResponse({'count': len(items), 'items': items})


class OwnReminderMixin(LoginRequiredMixin):
    """Every personal-reminder action is scoped to the signed-in user."""

    def get_queryset(self):
        return Reminder.objects.filter(user=self.request.user)


class ReminderListView(LoginRequiredMixin, ListView):
    """Automatic reminders plus the user's personal reminders due today or earlier."""

    model = Reminder
    template_name = 'reminders/reminder_list.html'
    context_object_name = 'personal_reminders'

    def get_queryset(self):
        return get_due_personal_reminders(self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['automatic_reminders'] = get_reminders_for(self.request.user)
        context['completed_reminders'] = Reminder.objects.filter(
            user=self.request.user,
            is_done=True,
            remind_on__lte=timezone.localdate(),
        )
        return context


class ReminderCreateView(LoginRequiredMixin, CreateView):
    """Users create only their own reminders."""

    model = Reminder
    form_class = ReminderForm
    template_name = 'reminders/reminder_form.html'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        form.instance.user = self.request.user
        response = super().form_valid(form)
        if form.instance.remind_on > timezone.localdate():
            messages.success(self.request, 'Reminder saved. It will appear when it is due.')
        else:
            messages.success(self.request, 'Reminder added.')
        return response

    def get_success_url(self):
        return reverse('reminders:reminder_list')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['page_title'] = 'Add Personal Reminder'
        context['button_label'] = 'Save Reminder'
        return context


class ReminderUpdateView(OwnReminderMixin, UpdateView):
    """Edit a personal reminder; another user's row is simply not found."""

    model = Reminder
    form_class = ReminderForm
    template_name = 'reminders/reminder_form.html'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        messages.success(self.request, 'Reminder updated.')
        return super().form_valid(form)

    def get_success_url(self):
        return reverse('reminders:reminder_list')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['page_title'] = 'Edit Personal Reminder'
        context['button_label'] = 'Save Changes'
        return context


class ReminderDoneView(OwnReminderMixin, View):
    """Post-only toggle for marking a reminder done or not done."""

    def post(self, request, pk, *args, **kwargs):
        reminder = get_object_or_404(self.get_queryset(), pk=pk)
        reminder.is_done = not reminder.is_done
        reminder.save(update_fields=['is_done'])
        if reminder.is_done:
            messages.success(request, 'Reminder marked as done.')
        else:
            messages.success(request, 'Reminder returned to your active list.')
        return redirect('reminders:reminder_list')


class ReminderDeleteView(OwnReminderMixin, DeleteView):
    """Delete only the signed-in user's own reminder."""

    model = Reminder
    template_name = 'reminders/reminder_confirm_delete.html'
    success_url = reverse_lazy('reminders:reminder_list')

    def delete(self, request, *args, **kwargs):
        messages.success(request, 'Reminder deleted.')
        return super().delete(request, *args, **kwargs)
