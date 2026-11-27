from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import render
from django.views.generic import TemplateView

from .dashboard import build_dashboard_context


class HomeView(LoginRequiredMixin, TemplateView):
    """Role-aware dashboard shown as the home page after sign-in."""

    template_name = 'home.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            build_dashboard_context(
                self.request.user,
                self.request.GET.get('range', 'month'),
            )
        )
        context['title'] = 'Dashboard - Office Document Records Management System'
        return context


def csrf_failure(request, reason=''):
    """Custom 403 view rendered when a CSRF check fails."""
    return render(
        request,
        '403_csrf.html',
        {'reason': reason},
        status=403,
    )
