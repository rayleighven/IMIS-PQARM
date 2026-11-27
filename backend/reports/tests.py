from datetime import timedelta

import io

import openpyxl

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from documents.models import Document

User = get_user_model()


class ReportTestBase(TestCase):
    """Shared office fixture for report visibility and export tests."""

    def setUp(self):
        self.now = timezone.now()
        self.today = timezone.localdate()

        self.head = User.objects.create_user(
            username='rp_head', password='Password123',
            role=User.ROLE_HEAD, privacy_accepted_at=self.now,
        )
        self.secretary = User.objects.create_user(
            username='rp_secretary', password='Password123',
            role=User.ROLE_SECRETARY, privacy_accepted_at=self.now,
        )
        self.staff_a = User.objects.create_user(
            username='rp_staff_a', password='Password123',
            role=User.ROLE_STAFF, privacy_accepted_at=self.now,
        )
        self.staff_b = User.objects.create_user(
            username='rp_staff_b', password='Password123',
            role=User.ROLE_STAFF, privacy_accepted_at=self.now,
        )

        # Staff A: current incoming + current overdue assignment.
        self.a_incoming = Document.objects.create(
            reference_number='DOC-2026-6001', title='Current Incoming',
            direction=Document.DIR_INCOMING, party='Supplier',
            date_received_sent=self.today, status=Document.STATUS_RECEIVED,
            created_by=self.staff_a,
        )
        self.a_open = Document.objects.create(
            reference_number='DOC-2026-6002', title='Current Open Assignment',
            direction=Document.DIR_OUTGOING, party='Agency',
            date_received_sent=self.today, status=Document.STATUS_IN_PROGRESS,
            due_date=self.today - timedelta(days=2),
            assigned_to=self.staff_a, created_by=self.head,
        )
        # Staff A: historical records (outside the current month).
        self.a_old_completed = Document.objects.create(
            reference_number='DOC-2026-6003', title='Old Completed Record',
            direction=Document.DIR_INCOMING, party='Office',
            date_received_sent=self.today - timedelta(days=60),
            status=Document.STATUS_COMPLETED, created_by=self.staff_a,
        )
        self.a_old_overdue = Document.objects.create(
            reference_number='DOC-2026-6004', title='Old Overdue Record',
            direction=Document.DIR_OUTGOING, party='Office',
            date_received_sent=self.today - timedelta(days=60),
            status=Document.STATUS_IN_PROGRESS,
            due_date=self.today - timedelta(days=10),
            assigned_to=self.staff_a, created_by=self.head,
        )
        # Staff B: current completed record (visible to managers only in staff scoping).
        self.b_completed = Document.objects.create(
            reference_number='DOC-2026-6005', title='Staff B Completed Memo',
            direction=Document.DIR_OUTGOING, party='Office',
            date_received_sent=self.today, status=Document.STATUS_COMPLETED,
            assigned_to=self.staff_b, created_by=self.staff_b,
        )
        # Ancient record, only relevant to all-time reports.
        self.ancient = Document.objects.create(
            reference_number='DOC-2024-6006', title='Two Year Old Record',
            direction=Document.DIR_INCOMING, party='Archive',
            date_received_sent=self.today - timedelta(days=800),
            status=Document.STATUS_COMPLETED, created_by=self.head,
        )
        # Soft-deleted: must never appear in any report or export.
        self.deleted = Document.objects.create(
            reference_number='DOC-2026-6007', title='Deleted Record',
            direction=Document.DIR_INCOMING, party='Office',
            date_received_sent=self.today, status=Document.STATUS_RECEIVED,
            is_deleted=True, created_by=self.staff_a,
        )

    def xlsx_rows(self, response):
        workbook = openpyxl.load_workbook(io.BytesIO(response.content))
        sheet = workbook.active
        return [list(cell.value for cell in row) for row in sheet.iter_rows()]


class ReportPageTests(ReportTestBase):
    """Access, role scoping and panel visibility on the reports page."""

    def test_anonymous_users_are_redirected_to_login(self):
        response = self.client.get(reverse('reports:report_list'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response.url)

    def test_staff_sees_only_accessible_documents_and_no_workload_panel(self):
        self.client.force_login(self.staff_a)
        response = self.client.get(reverse('reports:report_list'))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['is_manager'])

        by_status = next(r for r in response.context['reports'] if r['key'] == 'documents_by_status')
        counts = {label: value for label, value in by_status['rows'] if label != 'Total'}
        self.assertEqual(counts.get('Received'), 1)
        self.assertEqual(counts.get('In Progress'), 2)  # current + old overdue assignment
        self.assertEqual(counts.get('Completed'), 1)
        self.assertEqual(sum(counts.values()), 4)
        self.assertNotIn('Staff B Completed Memo', str(by_status['rows']))
        self.assertNotContains(response, 'Workload per Staff Member')

        # Workload export is forbidden for staff.
        url = reverse('reports:report_export', args=['workload_per_staff', 'xlsx'])
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_manager_sees_all_documents_and_workload_panel(self):
        self.client.force_login(self.head)
        response = self.client.get(reverse('reports:report_list'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['is_manager'])
        self.assertContains(response, 'Workload per Staff Member')

        by_status = next(r for r in response.context['reports'] if r['key'] == 'documents_by_status')
        counts = {label: value for label, value in by_status['rows'] if label != 'Total'}
        self.assertEqual(counts.get('Received'), 1)
        self.assertEqual(counts.get('In Progress'), 2)
        self.assertEqual(counts.get('Completed'), 3)
        self.assertEqual(sum(counts.values()), 6)
        self.assertNotContains(response, 'Deleted Record')

    def test_unknown_report_type_returns_404(self):
        self.client.force_login(self.head)
        self.assertEqual(
            self.client.get(reverse('reports:report_export', args=['nope', 'xlsx'])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse('reports:report_export', args=['documents_by_status', 'csv'])).status_code,
            404,
        )


class ReportExportTests(ReportTestBase):
    """Exported numbers match the table and include required metadata."""

    def test_xlsx_export_matches_table_and_includes_metadata(self):
        self.client.force_login(self.staff_a)
        table = next(r for r in self.client.get(reverse('reports:report_list')).context['reports']
                     if r['key'] == 'documents_by_status')

        response = self.client.get(
            reverse('reports:report_export', args=['documents_by_status', 'xlsx']),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response['Content-Type'],
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        self.assertIn('attachment; filename=', response['Content-Disposition'])

        rows = self.xlsx_rows(response)
        # Row 1-4: metadata, row 5: blank, row 6: headers, then data.
        self.assertEqual(rows[0], ['Report', 'Documents by Status'])
        self.assertEqual(rows[1][0], 'Filters used')
        self.assertEqual(rows[1][1], 'None')
        self.assertEqual(rows[2][0], 'Date generated')
        self.assertTrue(rows[2][1])  # non-empty timestamp
        self.assertEqual(rows[3][0], 'Generated by')
        self.assertEqual(rows[3][1], self.staff_a.username)
        self.assertEqual(rows[5], ['Status', 'Documents'])
        data = {label: value for label, value in rows[6:] if label != 'Total'}
        self.assertEqual(data.get('Received'), 1)
        self.assertEqual(data.get('In Progress'), 2)
        total_value = next(value for label, value in table['rows'] if label == 'Total')
        self.assertEqual(sum(data.values()), total_value)

    def test_pdf_export_contains_metadata(self):
        self.client.force_login(self.secretary)
        response = self.client.get(
            reverse('reports:report_export', args=['overdue_documents', 'pdf']),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertIn('attachment; filename=', response['Content-Disposition'])
        # PDF text streams are compressed; metadata is stored in the trailer.
        content = response.content.decode('latin-1')
        self.assertIn('/Title (Overdue Documents)', content)
        self.assertIn('/Author (rp_secretary', content)
        self.assertIn(b'CreationDate', response.content)

    def test_filters_apply_to_table_and_export(self):
        self.client.force_login(self.head)
        params = {'status': Document.STATUS_IN_PROGRESS}
        table = next(
            r for r in self.client.get(reverse('reports:report_list'), params).context['reports']
            if r['key'] == 'documents_by_status'
        )
        response = self.client.get(
            reverse('reports:report_export', args=['documents_by_status', 'xlsx']),
            params,
        )
        rows = self.xlsx_rows(response)
        data = {label: value for label, value in rows[6:] if label != 'Total'}
        table_counts = {label: value for label, value in table['rows'] if label != 'Total'}
        self.assertEqual(data.get('In Progress'), table_counts.get('In Progress'))
        self.assertEqual(data, table_counts)

    def test_overdue_report_includes_only_current_overdue(self):
        self.client.force_login(self.staff_a)
        response = self.client.get(reverse('reports:report_list'))
        overdue = next(r for r in response.context['reports'] if r['key'] == 'overdue_documents')
        titles = {row[1] for row in overdue['rows']}
        self.assertEqual(titles, {'Current Open Assignment', 'Old Overdue Record'})
        self.assertNotIn('Deleted Record', titles)

    def test_deleted_documents_never_appear_in_any_export(self):
        self.client.force_login(self.head)
        for report_type in ['documents_by_status', 'documents_by_date_range']:
            response = self.client.get(
                reverse('reports:report_export', args=[report_type, 'xlsx']),
            )
            rows = self.xlsx_rows(response)
            flat = [str(cell) for row in rows for cell in row]
            self.assertNotIn('Deleted Record', flat)


class ReportDataTests(ReportTestBase):
    """Correctness of each report type."""

    def test_documents_by_date_range_respects_bounds(self):
        self.client.force_login(self.head)
        params = {
            'date_from': (self.today - timedelta(days=30)).isoformat(),
            'date_to': self.today.isoformat(),
        }
        response = self.client.get(reverse('reports:report_list'), params)
        date_range = next(r for r in response.context['reports'] if r['key'] == 'documents_by_date_range')
        titles = {row[1] for row in date_range['rows']}
        self.assertEqual(titles, {'Current Incoming', 'Current Open Assignment', 'Staff B Completed Memo'})
        self.assertNotIn('Two Year Old Record', titles)

    def test_manager_workload_counts_open_documents_per_staff(self):
        self.client.force_login(self.head)
        response = self.client.get(reverse('reports:report_list'))
        workload = next(r for r in response.context['reports'] if r['key'] == 'workload_per_staff')
        people = {row[0]: row[2] for row in workload['rows'] if row[0] != 'Total'}
        self.assertEqual(people.get(self.staff_a.get_full_name() or self.staff_a.username), 2)
        self.assertNotIn(self.staff_b.get_full_name() or self.staff_b.username, people)

    def test_staff_sees_no_other_users_documents_in_monthly_report(self):
        self.client.force_login(self.staff_a)
        response = self.client.get(reverse('reports:report_list'))
        monthly = next(r for r in response.context['reports'] if r['key'] == 'incoming_outgoing_monthly')
        # Staff A: 1 incoming and 1 outgoing in Nov 2026; records from Sep 2026
        # also fall inside the trailing 12 months.
        totals = {row[0]: (row[1], row[2]) for row in monthly['rows']}
        nov = f'{self.today.strftime("%B")} {self.today.year}'
        self.assertEqual(totals.get(nov, (0, 0)), (1, 1))
