from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin
from django.utils.dateparse import parse_date
from django.views.generic import ListView

from accounts.permissions import RoleRequiredMixin

from .models import ActivityLog

User = get_user_model()


class ActivityLogListView(LoginRequiredMixin, RoleRequiredMixin, ListView):
    """Filterable, paginated, read-only audit trail (Head and Secretary only)."""

    model = ActivityLog
    template_name = 'auditlog/activity_log_list.html'
    context_object_name = 'logs'
    paginate_by = 25
    allowed_roles = [User.ROLE_HEAD, User.ROLE_SECRETARY]

    def get_queryset(self):
        qs = ActivityLog.objects.select_related('user')

        user_id = self.request.GET.get('user', '').strip()
        if user_id.isdigit():
            qs = qs.filter(user_id=int(user_id))
        elif user_id == 'anonymous':
            qs = qs.filter(user__isnull=True)

        action = self.request.GET.get('action', '').strip()
        if action:
            qs = qs.filter(action=action)

        date_from = parse_date(self.request.GET.get('date_from', '').strip())
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)

        date_to = parse_date(self.request.GET.get('date_to', '').strip())
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)

        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        params = self.request.GET.copy()
        params.pop('page', None)
        context['querystring'] = params.urlencode()

        context['action_choices'] = ActivityLog.ACTION_CHOICES
        context['users'] = User.objects.all().order_by('username')
        context['filter_user'] = self.request.GET.get('user', '').strip()
        context['filter_action'] = self.request.GET.get('action', '').strip()
        context['filter_date_from'] = self.request.GET.get('date_from', '').strip()
        context['filter_date_to'] = self.request.GET.get('date_to', '').strip()
        return context
