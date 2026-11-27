"""Report data builders. Every report is computed live from documents the user may see."""

import calendar
from datetime import date

from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from django.db.models.functions import ExtractMonth, ExtractYear
from django.utils import timezone

from documents.models import Document

User = get_user_model()

CLOSED_STATUSES = [Document.STATUS_COMPLETED, Document.STATUS_ARCHIVED]

REPORT_TITLES = {
    'documents_by_status': 'Documents by Status',
    'overdue_documents': 'Overdue Documents',
    'incoming_outgoing_monthly': 'Incoming vs Outgoing per Month',
    'workload_per_staff': 'Workload per Staff Member',
    'documents_by_date_range': 'Documents by Date Range',
}

VALID_REPORT_TYPES = set(REPORT_TITLES)

REPORT_ORDER = [
    'documents_by_status',
    'overdue_documents',
    'incoming_outgoing_monthly',
    'documents_by_date_range',
    'workload_per_staff',
]


def accessible_documents(user):
    """Active documents visible to the user, per role-based visibility rules."""
    if not user or not user.is_authenticated:
        return Document.objects.none()
    return Document.objects.visible_for_user(user).active().filter(is_approved=True)


def apply_filters(queryset, filters):
    """Apply the common report filter form to a document queryset."""
    qs = queryset
    date_from = (filters.get('date_from') or '').strip()
    date_to = (filters.get('date_to') or '').strip()
    status = (filters.get('status') or '').strip()
    direction = (filters.get('direction') or '').strip()
    assigned_to = (filters.get('assigned_to') or '').strip()
    overdue = (filters.get('overdue') or '').strip()

    if date_from:
        qs = qs.filter(date_received_sent__gte=date_from)
    if date_to:
        qs = qs.filter(date_received_sent__lte=date_to)
    if status:
        qs = qs.filter(status=status)
    if direction:
        qs = qs.filter(direction=direction)
    if assigned_to:
        if assigned_to == 'unassigned':
            qs = qs.filter(assigned_to__isnull=True)
        else:
            qs = qs.filter(assigned_to_id=assigned_to)
    if overdue in ('1', 'true', 'yes', 'on'):
        today = timezone.localdate()
        qs = qs.filter(due_date__lt=today).exclude(status__in=CLOSED_STATUSES)
    return qs


def assigned_to_label(value):
    """Human label for an assigned_to filter value."""
    if value == 'unassigned':
        return 'Unassigned'
    user = User.objects.filter(pk=value).first()
    if user is None:
        return value
    return user.get_full_name() or user.username


def filters_text(filters):
    """Human-readable summary of the filters in effect."""
    parts = []
    date_from = (filters.get('date_from') or '').strip()
    date_to = (filters.get('date_to') or '').strip()
    status = (filters.get('status') or '').strip()
    direction = (filters.get('direction') or '').strip()
    assigned_to = (filters.get('assigned_to') or '').strip()
    overdue = (filters.get('overdue') or '').strip()

    if date_from:
        parts.append(f'Date from: {date_from}')
    if date_to:
        parts.append(f'Date to: {date_to}')
    if status:
        parts.append(f'Status: {status}')
    if direction:
        parts.append(f'Direction: {direction}')
    if assigned_to:
        parts.append(f'Assigned to: {assigned_to_label(assigned_to)}')
    if overdue in ('1', 'true', 'yes', 'on'):
        parts.append('Overdue only: Yes')
    return ' | '.join(parts) if parts else 'None'


def last_twelve_months(today):
    months = []
    for offset in range(11, -1, -1):
        month_index = today.month - offset
        year = today.year + (month_index - 1) // 12
        month = (month_index - 1) % 12 + 1
        months.append((year, month))
    return months


def report_documents_by_status(qs):
    rows = (
        qs.order_by()
        .values('status')
        .annotate(count=Count('pk'))
        .order_by('status')
    )
    label_map = dict(Document.STATUS_CHOICES)
    data = []
    total = 0
    for row in rows:
        label = label_map.get(row['status'], row['status'])
        count = row['count']
        total += count
        data.append([label, count])
    data.append(['Total', total])
    return ['Status', 'Documents'], data


def report_overdue_documents(qs):
    today = timezone.localdate()
    qs = (
        qs.filter(due_date__lt=today)
        .exclude(status__in=CLOSED_STATUSES)
        .order_by('due_date', '-pk')
        .select_related('assigned_to')
    )
    data = []
    for doc in qs:
        assignee = (
            doc.assigned_to.get_full_name() or doc.assigned_to.username
            if doc.assigned_to else 'Unassigned'
        )
        data.append([
            doc.reference_number,
            doc.title,
            doc.get_direction_display(),
            doc.get_status_display(),
            doc.due_date.strftime('%Y-%m-%d') if doc.due_date else '',
            assignee,
        ])
    return [
        'Reference No.', 'Title', 'Direction', 'Status', 'Due Date', 'Assigned To'
    ], data


def report_incoming_outgoing_monthly(qs, today):
    months = last_twelve_months(today)
    first_day = date(months[0][0], months[0][1], 1)
    rows = (
        qs.filter(date_received_sent__gte=first_day, date_received_sent__lte=today)
        .order_by()
        .annotate(
            y=ExtractYear('date_received_sent'),
            m=ExtractMonth('date_received_sent'),
        )
        .values('y', 'm', 'direction')
        .annotate(count=Count('pk'))
    )
    incoming = {m: 0 for m in months}
    outgoing = {m: 0 for m in months}
    for row in rows:
        bucket = (row['y'], row['m'])
        if bucket not in incoming:
            continue
        if row['direction'] == Document.DIR_INCOMING:
            incoming[bucket] += row['count']
        else:
            outgoing[bucket] += row['count']
    data = []
    for year, month in months:
        data.append([
            f'{calendar.month_name[month]} {year}',
            incoming[(year, month)],
            outgoing[(year, month)],
        ])
    return ['Month', 'Incoming', 'Outgoing'], data


def report_workload_per_staff(qs):
    open_filter = (
        Q(assigned_documents__is_deleted=False)
        & Q(assigned_documents__is_approved=True)
        & ~Q(assigned_documents__status__in=CLOSED_STATUSES)
    )
    people = (
        User.objects.filter(is_active=True)
        .annotate(
            open_documents=Count('assigned_documents', filter=open_filter)
        )
        .filter(open_documents__gt=0)
        .order_by('-open_documents', 'first_name', 'username')
    )
    data = [
        [person.get_full_name() or person.username, person.get_role_display(), person.open_documents]
        for person in people
    ]
    total = sum(person.open_documents for person in people)
    data.append(['Total', '', total])
    return ['Staff Member', 'Role', 'Open Documents'], data


def report_documents_by_date_range(qs):
    qs = qs.order_by('-date_received_sent', '-pk').select_related('assigned_to')
    data = []
    for doc in qs:
        assignee = (
            doc.assigned_to.get_full_name() or doc.assigned_to.username
            if doc.assigned_to else 'Unassigned'
        )
        data.append([
            doc.reference_number,
            doc.title,
            doc.get_direction_display(),
            doc.get_status_display(),
            doc.date_received_sent.strftime('%Y-%m-%d'),
            assignee,
        ])
    return [
        'Reference No.', 'Title', 'Direction', 'Status', 'Date', 'Assigned To'
    ], data


REPORT_BUILDERS = {
    'documents_by_status': report_documents_by_status,
    'overdue_documents': report_overdue_documents,
    'incoming_outgoing_monthly': report_incoming_outgoing_monthly,
    'workload_per_staff': report_workload_per_staff,
    'documents_by_date_range': report_documents_by_date_range,
}


def build_report(report_type, user, filters):
    """Return (title, headers, rows) for a report type, honoring visibility and filters."""
    if report_type not in VALID_REPORT_TYPES:
        raise ValueError(f'Unknown report type: {report_type}')
    qs = apply_filters(accessible_documents(user), filters)
    today = timezone.localdate()
    builder = REPORT_BUILDERS[report_type]
    if report_type == 'incoming_outgoing_monthly':
        headers, rows = builder(qs, today)
    else:
        headers, rows = builder(qs)
    return REPORT_TITLES[report_type], headers, rows
