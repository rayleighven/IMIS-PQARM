"""Context assembly for the role-based home dashboard (UC-04)."""

import calendar
from datetime import date, timedelta
from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from django.db.models.functions import ExtractMonth, ExtractYear
from django.urls import reverse
from django.utils import timezone

from announcements.models import Announcement
from auditlog.models import ActivityLog
from documents.models import Document
from reminders.services import get_reminders_for

User = get_user_model()

CLOSED_STATUSES = [Document.STATUS_COMPLETED, Document.STATUS_ARCHIVED]

RANGE_OPTIONS = [
    ('week', 'This Week'),
    ('month', 'This Month'),
    ('year', 'This Year'),
    ('all', 'All Time'),
]
DEFAULT_RANGE = 'month'
VALID_RANGES = {key for key, _label in RANGE_OPTIONS}

STATUS_COLORS = {
    Document.STATUS_PENDING: '#0d6efd',
    Document.STATUS_PROCESSING: '#f59e0b',
    Document.STATUS_COMPLETED: '#198754',
    Document.STATUS_ARCHIVED: '#6c757d',
}


def resolve_date_range(range_key):
    """Return (key, start, end). All-time has no bounds; anything else ends today."""
    key = range_key if range_key in VALID_RANGES else DEFAULT_RANGE
    today = timezone.localdate()

    if key == 'all':
        return key, None, None
    if key == 'week':
        start = today - timedelta(days=today.weekday())
    elif key == 'year':
        start = date(today.year, 1, 1)
    else:
        start = date(today.year, today.month, 1)
    return key, start, today


def _documents_url(start, end, **filters):
    """Build a documents-list URL so every card opens the matching filtered list."""
    params = {key: value for key, value in filters.items() if value not in (None, '')}
    if start is not None:
        params['date_from'] = start.isoformat()
    if end is not None:
        params['date_to'] = end.isoformat()
    url = reverse('documents:document_list')
    return f'{url}?{urlencode(params)}' if params else url


def _summary_cards(queryset, start, end, overdue_count):
    counts = queryset.aggregate(
        total=Count('pk'),
        incoming=Count('pk', filter=Q(direction=Document.DIR_INCOMING)),
        outgoing=Count('pk', filter=Q(direction=Document.DIR_OUTGOING)),
        processing=Count('pk', filter=Q(status=Document.STATUS_PROCESSING)),
        completed=Count('pk', filter=Q(status=Document.STATUS_COMPLETED)),
    )

    return [
        {
            'key': 'total', 'label': 'Total documents', 'value': counts['total'],
            'tone': 'primary', 'url': _documents_url(start, end),
        },
        {
            'key': 'incoming', 'label': 'Incoming', 'value': counts['incoming'],
            'tone': 'info',
            'url': _documents_url(start, end, direction=Document.DIR_INCOMING),
        },
        {
            'key': 'outgoing', 'label': 'Outgoing', 'value': counts['outgoing'],
            'tone': 'secondary',
            'url': _documents_url(start, end, direction=Document.DIR_OUTGOING),
        },
        {
            'key': 'processing', 'label': 'Processing', 'value': counts['processing'],
            'tone': 'warning',
            'url': _documents_url(start, end, status=Document.STATUS_PROCESSING),
        },
        {
            'key': 'completed', 'label': 'Completed', 'value': counts['completed'],
            'tone': 'success',
            'url': _documents_url(start, end, status=Document.STATUS_COMPLETED),
        },
        {
            'key': 'overdue', 'label': 'Overdue', 'value': overdue_count,
            'tone': 'danger', 'note': 'All current overdue',
            'url': _documents_url(None, None, overdue='1'),
        },
    ]


def _status_chart(queryset):
    # Clearing ordering keeps the default model ordering out of GROUP BY.
    counts = {
        row['status']: row['total']
        for row in queryset.order_by().values('status').annotate(total=Count('pk'))
    }
    labels, values, colors, breakdown = [], [], [], []
    for value, label in Document.STATUS_CHOICES:
        count = counts.get(value, 0)
        labels.append(label)
        values.append(count)
        colors.append(STATUS_COLORS[value])
        breakdown.append({'label': label, 'value': count, 'color': STATUS_COLORS[value]})
    return labels, values, colors, breakdown


def _last_twelve_months(today):
    months = []
    for offset in range(11, -1, -1):
        month_index = today.month - offset
        year = today.year + (month_index - 1) // 12
        month = (month_index - 1) % 12 + 1
        months.append((year, month))
    return months


def _direction_chart(queryset, today):
    """Incoming vs outgoing counts for the last 12 calendar months."""
    months = _last_twelve_months(today)
    first_day = date(months[0][0], months[0][1], 1)

    rows = (
        queryset
        .filter(date_received_sent__gte=first_day, date_received_sent__lte=today)
        .order_by()
        .annotate(
            bucket_year=ExtractYear('date_received_sent'),
            bucket_month=ExtractMonth('date_received_sent'),
        )
        .values('bucket_year', 'bucket_month', 'direction')
        .annotate(total=Count('pk'))
    )

    incoming = {month: 0 for month in months}
    outgoing = {month: 0 for month in months}
    for row in rows:
        bucket = (row['bucket_year'], row['bucket_month'])
        if bucket not in incoming:
            continue
        if row['direction'] == Document.DIR_INCOMING:
            incoming[bucket] += row['total']
        elif row['direction'] == Document.DIR_OUTGOING:
            outgoing[bucket] += row['total']

    labels = [f'{calendar.month_abbr[month]} {year}' for year, month in months]
    return labels, [incoming[m] for m in months], [outgoing[m] for m in months]


def build_dashboard_context(user, range_key):
    """Collect every dashboard value for one signed-in user."""
    key, start, end = resolve_date_range(range_key)
    today = timezone.localdate()

    accessible = Document.objects.visible_for_user(user).active().filter(is_approved=True)
    ranged = accessible
    if start is not None:
        ranged = ranged.filter(
            date_received_sent__gte=start,
            date_received_sent__lte=end,
        )

    overdue_count = (
        accessible
        .filter(due_date__lt=today)
        .exclude(status__in=CLOSED_STATUSES)
        .count()
    )

    status_labels, status_values, status_colors, status_breakdown = _status_chart(ranged)
    direction_labels, incoming_values, outgoing_values = _direction_chart(accessible, today)

    is_manager = user.is_head or user.is_secretary
    pending_document_count = 0
    pending_announcement_count = 0
    if user.is_head:
        pending_document_count = Document.objects.active().filter(is_approved=False).count()
        pending_announcement_count = Announcement.objects.filter(is_approved=False).count()
    reminders = get_reminders_for(user)
    latest_announcements = list(
        Announcement.objects.active().filter(is_approved=True)
        .select_related('created_by')
        .order_by('-pinned', '-created_at', '-pk')[:5]
    )
    recent_documents = list(
        accessible
        .select_related('assigned_to')
        .order_by('-date_received_sent', '-pk')[:10]
    )

    workload = []
    recent_activity = []
    workload_max = 0
    if is_manager:
        open_assignment = (
            Q(assigned_documents__is_deleted=False) &
            Q(assigned_documents__is_approved=True) &
            ~Q(assigned_documents__status__in=CLOSED_STATUSES)
        )
        workload = list(
            User.objects.filter(is_active=True)
            .annotate(
                open_documents=Count(
                    'assigned_documents',
                    filter=open_assignment,
                )
            )
            .filter(open_documents__gt=0)
            .order_by('-open_documents', 'first_name', 'username')
        )
        workload_max = max((person.open_documents for person in workload), default=0)
        recent_activity = list(
            ActivityLog.objects.select_related('user')
            .order_by('-created_at', '-pk')[:10]
        )

    range_labels = dict(RANGE_OPTIONS)
    return {
        'range_options': [
            {'key': option_key, 'label': option_label}
            for option_key, option_label in RANGE_OPTIONS
        ],
        'selected_range': key,
        'selected_range_label': range_labels[key],
        'range_start': start,
        'range_end': end,
        'summary_cards': _summary_cards(ranged, start, end, overdue_count),
        'status_labels': status_labels,
        'status_values': status_values,
        'status_colors': status_colors,
        'status_breakdown': status_breakdown,
        'direction_labels': direction_labels,
        'incoming_values': incoming_values,
        'outgoing_values': outgoing_values,
        'reminders': reminders,
        # Distinct from the context processor's reminder_count, which also
        # includes the user's personal reminders for the navbar badge.
        'dashboard_reminder_count': len(reminders),
        'latest_announcements': latest_announcements,
        'recent_documents': recent_documents,
        'is_manager': is_manager,
        'pending_document_count': pending_document_count,
        'pending_announcement_count': pending_announcement_count,
        'workload': workload,
        'workload_max': workload_max,
        'recent_activity': recent_activity,
    }
