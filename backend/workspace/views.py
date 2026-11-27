from datetime import timedelta
from io import BytesIO
from urllib.parse import urlencode
from xml.sax.saxutils import escape

from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import HttpResponse, Http404
from django.urls import reverse
from django.utils import timezone
from .dates import parse_date
from django.views.generic import TemplateView

from activities.models import Activity
from auditlog.models import ActivityLog
from documents.models import Document, DocumentVersion, ChangeRequest
from internalaudit.models import Audit, Finding, CorrectiveAction
from offices.models import Office


def work_items(user, notifications=False):
    rows = []
    def add(kind, title, url, due=None, status='Assigned'):
        rows.append({'kind': kind, 'title': title, 'url': url, 'due': due, 'status': status,
                     'overdue': bool(due and due < timezone.localdate())})
    tasks = Activity.objects.visible_to(user).filter(assignees=user).exclude(status__in=['completed', 'cancelled'])
    for task in tasks[:30]:
        add('Activity', task.title, reverse('activities:detail', args=[task.pk]), task.due_date, task.get_status_display())
    requests = ChangeRequest.objects.visible_to(user).filter(controller=user).exclude(status__in=['completed', 'cancelled'])
    for record in requests[:30]:
        add('Change request', record.title, reverse('documents:request_detail', args=[record.pk]), record.due_date, record.get_status_display())
    for action in CorrectiveAction.objects.visible_to(user).filter(owner=user).exclude(status='verified')[:30]:
        add('Corrective action', action.plan[:120], reverse('internalaudit:action_detail', args=[action.pk]), action.due_date, action.get_status_display())
    if user.is_director:
        for document in Document.objects.active().filter(is_approved=False, versions__isnull=True)[:20]:
            add('Document review', document.title, reverse('documents:document_detail', args=[document.pk]), status='Decision needed')
        for record in ChangeRequest.objects.filter(status__in=['received', 'review']).select_related('office')[:20]:
            add('Change request', record.title, reverse('documents:request_detail', args=[record.pk]), record.due_date,
                'Assignment needed' if record.status == 'received' else 'Decision needed')
        for version in DocumentVersion.objects.filter(status='review', document__is_deleted=False).select_related('document')[:20]:
            add('Revision review', f'{version.document.title} · Revision {version.revision}', reverse('documents:versions', args=[version.document_id]), status='Decision needed')
        for activity in Activity.objects.filter(status='review')[:20]:
            add('Accomplishment review', activity.title, reverse('activities:detail', args=[activity.pk]), activity.due_date, 'Verification needed')
    if user.can_verify_findings:
        for action in CorrectiveAction.objects.filter(status='review').exclude(Q(owner=user) | Q(submitted_by=user))[:20]:
            add('Action verification', action.plan[:120], reverse('internalaudit:action_detail', args=[action.pk]), action.due_date, 'Verification needed')
    if notifications:
        rows = [row for row in rows if row['overdue'] or 'needed' in row['status'].lower() or row['status'] in ('Assigned', 'Pending') or (row['due'] and row['due'] <= timezone.localdate() + timedelta(days=7))]
    return sorted(rows, key=lambda row: (not row['overdue'], row['due'] or timezone.localdate(), row['kind']))


class Dashboard(LoginRequiredMixin, TemplateView):
    template_name = 'workspace/dashboard.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        today = timezone.localdate()
        start = parse_date(self.request.GET.get('from', '')) or today.replace(month=1, day=1)
        end = parse_date(self.request.GET.get('to', '')) or today
        if start > end:
            start, end = end, start
        docs = Document.objects.visible_for_user(user).active().exclude(status=Document.STATUS_ARCHIVED)
        requests = ChangeRequest.objects.visible_to(user)
        activities = Activity.objects.visible_to(user).filter(parent__isnull=True)
        findings = Finding.objects.visible_to(user)
        actions = CorrectiveAction.objects.visible_to(user)
        office = self.request.GET.get('office', '')
        if office.isdigit():
            docs = docs.filter(office_id=office)
            requests = requests.filter(office_id=office)
            activities = activities.filter(office_id=office)
            findings = findings.filter(audit__office_id=office)
            actions = actions.filter(finding__audit__office_id=office)
        def card(label, value, note, route=None, query=''):
            if route and office.isdigit():
                query += ('&' if query else '?') + urlencode({'office': office})
            return {'label': label, 'value': value, 'note': note, 'url': reverse(route) + query if route else None}
        cards = [card('Total documents', docs.count(), 'Active records in your scope', 'documents:masterlist', '?active=1'),
                 card('Pending requests', requests.exclude(status__in=['completed', 'cancelled']).count(), 'Awaiting processing or completion', 'documents:request_list', '?active=1'),
                 card('Activities completed', activities.filter(status='completed', verified_at__isnull=False, completed_on__range=(start, end)).count(), 'Verified within the reporting period', 'activities:list', '?' + urlencode({'status': 'completed', 'root': '1', 'from': start, 'to': end})),
                 card('Overdue activities', activities.filter(due_date__lt=today).exclude(status__in=['completed', 'cancelled']).count(), 'All unfinished activities past target', 'activities:list', '?overdue=1&root=1')]
        if user.is_director or user.is_iso:
            cards.append(card('Open audit findings', findings.exclude(status='closed').count(), 'Includes reopened findings', 'internalaudit:findings', '?open=1'))
        else:
            cards.append(card('My corrective actions', actions.exclude(status='verified').count(), 'Assigned actions awaiting verification', 'internalaudit:actions', '?active=1'))
        cards.append(card('Evidence submissions', '—', 'Accreditation module · later phase'))
        status_counts = list(activities.values('status').annotate(total=Count('pk')).order_by('status'))
        labels = dict(Activity.STATUS)
        chart = {'labels': [labels.get(row['status'], row['status']) for row in status_counts], 'values': [row['total'] for row in status_counts]}
        role_notes = {'head': 'An overview of document control, office delivery and ISO assurance.',
                      'secretary': 'Coordinate incoming records, document requests and administrative work.',
                      'iso': 'Keep controlled documents current and corrective actions moving.',
                      'paascu': 'Access authorized records. Accreditation tools will follow in the next phase.'}
        context.update(cards=cards, today=today, date_from=start, date_to=end, offices=Office.objects.filter(is_active=True),
                       selected_office=office, role_note=role_notes.get(user.role, ''), chart_data=chart,
                       work_items=work_items(user)[:6], recent_documents=docs.select_related('office', 'current_version')[:5],
                       overdue_actions=actions.filter(due_date__lt=today).exclude(status='verified').count(),
                       recent_updates=ActivityLog.objects.select_related('user').all()[:5] if user.is_director else [],
                       upcoming=Activity.objects.visible_to(user).filter(due_date__gte=today).exclude(status__in=['completed', 'cancelled'])[:5])
        return context


class MyWork(LoginRequiredMixin, TemplateView):
    template_name = 'workspace/my_work.html'
    notifications = False

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['items'] = work_items(self.request.user, self.notifications)
        context['notifications_only'] = self.notifications
        return context


class Notifications(MyWork):
    notifications = True


class Search(LoginRequiredMixin, TemplateView):
    template_name = 'workspace/search.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        q = self.request.GET.get('q', '').strip()[:150]
        results = []
        if q:
            for document in Document.objects.visible_for_user(self.request.user).active().filter(Q(title__icontains=q) | Q(reference_number__icontains=q) | Q(controlled_code__icontains=q))[:20]:
                results.append({'kind': 'Document', 'title': document.title, 'detail': document.reference_number, 'url': reverse('documents:document_detail', args=[document.pk])})
            for activity in Activity.objects.visible_to(self.request.user).filter(title__icontains=q)[:20]:
                results.append({'kind': 'Activity', 'title': activity.title, 'detail': activity.get_status_display(), 'url': reverse('activities:detail', args=[activity.pk])})
            for record in ChangeRequest.objects.visible_to(self.request.user).filter(title__icontains=q)[:20]:
                results.append({'kind': 'Change request', 'title': record.title, 'detail': record.get_status_display(), 'url': reverse('documents:request_detail', args=[record.pk])})
            for finding in Finding.objects.visible_to(self.request.user).filter(title__icontains=q)[:20]:
                results.append({'kind': 'Finding', 'title': finding.title, 'detail': finding.get_status_display(), 'url': reverse('internalaudit:finding_detail', args=[finding.pk])})
        context.update(query=q, results=results)
        return context


REPORTS = [('documents', 'Document masterlist'), ('requests', 'Document request control log'),
           ('activities', 'Activities & accomplishments'), ('actions', 'Corrective actions'),
           ('findings', 'Audit findings')]


def report_data(user, dataset, params):
    office = params.get('office', '')
    start = parse_date(params.get('from', ''))
    end = parse_date(params.get('to', ''))
    if dataset == 'documents':
        qs = Document.objects.visible_for_user(user).active().select_related('office', 'current_version')
        date_field, office_field = 'date_received_sent', 'office_id'
        headers = ['Code', 'Title', 'Office', 'Revision', 'Status', 'Registered']
        row = lambda item: [item.controlled_code or item.reference_number, item.title, str(item.office or ''), item.current_version.revision if item.current_version else '', item.get_status_display(), str(item.date_received_sent)]
    elif dataset == 'requests':
        qs = ChangeRequest.objects.visible_to(user).select_related('office', 'controller')
        date_field, office_field = 'received_on', 'office_id'
        headers = ['Request', 'Title', 'Office', 'Controller', 'Status', 'Received', 'Completed']
        row = lambda item: [f'DCR-{item.pk:04}', item.title, str(item.office), str(item.controller or ''), item.get_status_display(), str(item.received_on), item.completed_at.strftime('%Y-%m-%d') if item.completed_at else '']
    elif dataset == 'activities':
        qs = Activity.objects.visible_to(user).select_related('office').prefetch_related('assignees')
        date_field, office_field = 'due_date', 'office_id'
        headers = ['Activity', 'Office', 'Personnel', 'Target', 'Status', 'Accomplishment', 'Verified on']
        row = lambda item: [item.title, str(item.office or ''), ', '.join(str(person) for person in item.assignees.all()), str(item.due_date), item.get_status_display(), item.accomplishment, item.completed_on.isoformat() if item.completed_on else '']
    elif dataset == 'actions':
        qs = CorrectiveAction.objects.visible_to(user).select_related('finding', 'owner', 'verified_by')
        date_field, office_field = 'due_date', 'finding__audit__office_id'
        headers = ['Action', 'Plan', 'Owner', 'Target', 'Status', 'Verified by']
        row = lambda item: [f'CA-{item.pk:04}', item.plan, str(item.owner), str(item.due_date), item.get_status_display(), str(item.verified_by or '')]
    elif dataset == 'findings':
        if not (user.is_director or user.is_iso):
            raise PermissionDenied('Audit findings are restricted to the Director and ISO Staff.')
        qs = Finding.objects.visible_to(user).select_related('audit', 'audit__office')
        date_field, office_field = 'audit__audit_date', 'audit__office_id'
        headers = ['Finding', 'Audit', 'Office', 'Classification', 'Root cause', 'Status']
        row = lambda item: [item.title, item.audit.reference, str(item.audit.office), item.classification, item.root_cause, item.get_status_display()]
    else:
        raise Http404
    if office.isdigit():
        qs = qs.filter(**{office_field: office})
    if start:
        qs = qs.filter(**{date_field + '__gte': start})
    if end:
        qs = qs.filter(**{date_field + '__lte': end})
    return headers, [row(item) for item in qs]


class Reports(LoginRequiredMixin, TemplateView):
    template_name = 'workspace/reports.html'

    def get(self, request, *args, **kwargs):
        dataset = request.GET.get('dataset', 'documents')
        headers, rows = report_data(request.user, dataset, request.GET)
        export = request.GET.get('export')
        if export == 'xlsx':
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
            book = Workbook()
            sheet = book.active
            sheet.title = 'PQARM Report'
            sheet.append(['PQARM IMIS', dict(REPORTS)[dataset], timezone.localdate().isoformat()])
            office_label = request.GET.get('office', '')
            from_date, to_date = parse_date(request.GET.get('from')), parse_date(request.GET.get('to'))
            sheet.append(['Office filter', office_label if office_label.isdigit() else 'All', 'From',
                          from_date.isoformat() if from_date else '', 'To', to_date.isoformat() if to_date else ''])
            sheet.append(headers)
            for cell in sheet[3]:
                cell.font = Font(bold=True, color='FFFFFF')
                cell.fill = PatternFill('solid', fgColor='163F38')
            for row in rows:
                sheet.append(["'" + value if isinstance(value, str) and value.startswith(('=', '+', '-', '@')) else value for value in row])
            sheet.freeze_panes = 'A4'
            for column in sheet.columns:
                sheet.column_dimensions[column[0].column_letter].width = 24
            buffer = BytesIO()
            book.save(buffer)
            response = HttpResponse(buffer.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            response['Content-Disposition'] = f'attachment; filename="pqarm_{dataset}.xlsx"'
            return response
        if export == 'pdf':
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A4, landscape
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.platypus import SimpleDocTemplate, Paragraph, LongTable, TableStyle, Spacer
            buffer = BytesIO()
            styles = getSampleStyleSheet()
            body = styles['BodyText']
            body.fontSize, body.leading = 8, 11
            table_rows = [[Paragraph(escape(str(value)), body) for value in row] for row in [headers, *rows]]
            table = LongTable(table_rows, repeatRows=1, colWidths=[740 / len(headers)] * len(headers))
            table.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#dce9e4')), ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LINEBELOW', (0, 0), (-1, -1), .3, colors.HexColor('#dce5df'))]))
            subtitle = f'Generated {timezone.localdate()} · Office {request.GET.get("office") or "All"} · {request.GET.get("from") or "Any date"} to {request.GET.get("to") or "Any date"}'
            SimpleDocTemplate(buffer, pagesize=landscape(A4), leftMargin=35, rightMargin=35).build([
                Paragraph('PQARM IMIS · ' + dict(REPORTS)[dataset], styles['Heading1']),
                Paragraph(escape(subtitle), styles['Normal']), Spacer(1, 15), table])
            response = HttpResponse(buffer.getvalue(), content_type='application/pdf')
            response['Content-Disposition'] = f'attachment; filename="pqarm_{dataset}.pdf"'
            return response
        context = self.get_context_data(**kwargs)
        context.update(headers=headers, rows=rows, dataset=dataset, offices=Office.objects.filter(is_active=True),
                       datasets=[item for item in REPORTS if item[0] != 'findings' or request.user.is_director or request.user.is_iso],
                       export_query=request.GET.copy())
        context['export_query'].pop('export', None)
        context['export_query'] = context['export_query'].urlencode()
        return self.render_to_response(context)
