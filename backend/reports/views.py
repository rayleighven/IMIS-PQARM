from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import Http404, HttpResponseForbidden
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from documents.models import Document

from .export import export_pdf, export_xlsx
from .services import REPORT_ORDER, VALID_REPORT_TYPES, build_report, filters_text

User = get_user_model()


class ReportView(LoginRequiredMixin, TemplateView):
    """Reports page: filter form plus one table per report, all computed live."""

    template_name = 'reports/report_list.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        filters = {
            'date_from': self.request.GET.get('date_from', '').strip(),
            'date_to': self.request.GET.get('date_to', '').strip(),
            'status': self.request.GET.get('status', '').strip(),
            'direction': self.request.GET.get('direction', '').strip(),
            'assigned_to': self.request.GET.get('assigned_to', '').strip(),
            'overdue': self.request.GET.get('overdue', '').strip(),
        }
        is_manager = self.request.user.is_head or self.request.user.is_secretary
        report_types = list(REPORT_ORDER)
        # Staff never see the workload report.
        if not is_manager:
            report_types.remove('workload_per_staff')

        reports = []
        for report_type in report_types:
            title, headers, rows = build_report(report_type, self.request.user, filters)
            reports.append({
                'key': report_type,
                'title': title,
                'headers': headers,
                'rows': rows,
                'row_count': len(rows),
                'export_xlsx_url': reverse('reports:report_export', args=[report_type, 'xlsx']),
                'export_pdf_url': reverse('reports:report_export', args=[report_type, 'pdf']),
            })

        context.update({
            'title': 'Reports - Office Document Records Management System',
            'filters': filters,
            'filters_text': filters_text(filters),
            'querystring': self.request.GET.urlencode(),
            'reports': reports,
            'is_manager': is_manager,
            'status_choices': Document.STATUS_CHOICES,
            'direction_choices': Document.DIRECTION_CHOICES,
            'active_users': User.objects.filter(is_active=True).order_by('first_name', 'username'),
        })
        return context


class ReportExportView(LoginRequiredMixin, View):
    """Export one report as Excel or PDF."""

    def get(self, request, report_type, format):
        if report_type not in VALID_REPORT_TYPES:
            raise Http404(f'Unknown report type: {report_type}')
        if format not in ('xlsx', 'pdf'):
            raise Http404(f'Unknown export format: {format}')
        if report_type == 'workload_per_staff' and not (
            request.user.is_head or request.user.is_secretary
        ):
            return HttpResponseForbidden('Workload reports are for Head and Secretary only.')

        filters = {
            'date_from': request.GET.get('date_from', '').strip(),
            'date_to': request.GET.get('date_to', '').strip(),
            'status': request.GET.get('status', '').strip(),
            'direction': request.GET.get('direction', '').strip(),
            'assigned_to': request.GET.get('assigned_to', '').strip(),
            'overdue': request.GET.get('overdue', '').strip(),
        }
        title, headers, rows = build_report(report_type, request.user, filters)
        generated = timezone.now()
        filters_used = filters_text(filters)

        if format == 'xlsx':
            return export_xlsx(title, filters_used, generated, request.user, headers, rows)
        return export_pdf(title, filters_used, generated, request.user, headers, rows)
