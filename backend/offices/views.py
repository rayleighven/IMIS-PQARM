from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q
from django.urls import reverse_lazy
from django.views.generic import ListView, CreateView, UpdateView
from accounts.permissions import RoleRequiredMixin
from auditlog.services import log_action
from .models import Office
from .forms import OfficeForm


class OfficeList(LoginRequiredMixin, ListView):
    model = Office
    template_name = 'workspace/offices.html'
    paginate_by = 25

    def get_queryset(self):
        qs = super().get_queryset()
        q = self.request.GET.get('q', '').strip()
        return qs.filter(Q(name__icontains=q) | Q(code__icontains=q)) if q else qs


class OfficeSave(LoginRequiredMixin, RoleRequiredMixin):
    model = Office
    form_class = OfficeForm
    template_name = 'workspace/form.html'
    success_url = reverse_lazy('offices:list')
    allowed_roles = ['head', 'secretary']
    extra_context = {'page_title': 'Office directory', 'page_description': 'Maintain responsible and requesting offices. Deactivate offices to preserve historical links.'}

    def form_valid(self, form):
        response = super().form_valid(form)
        log_action(self.request, 'office_updated', self.object, 'Office directory record saved.')
        return response


class OfficeCreate(OfficeSave, CreateView):
    pass


class OfficeUpdate(OfficeSave, UpdateView):
    pass
