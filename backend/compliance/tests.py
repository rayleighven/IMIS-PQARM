import os
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from auditlog.models import ActivityLog
from documents.models import Document, DocumentAttachment

from .models import BreachIncident, DataSubjectRequest, RetentionPolicy
from .services import dispose_document, request_is_overdue

User = get_user_model()

TEMP_MEDIA_ROOT = tempfile.mkdtemp()


class ComplianceTestBase(TestCase):
    """Shared users and documents for compliance tests."""

    def setUp(self):
        self.now = timezone.now()
        self.today = timezone.localdate()

        self.head = User.objects.create_user(
            username='cp_head', password='Password123!',
            role=User.ROLE_HEAD, privacy_accepted_at=self.now,
        )
        self.secretary = User.objects.create_user(
            username='cp_secretary', password='Password123!',
            role=User.ROLE_SECRETARY, privacy_accepted_at=self.now,
        )
        self.staff = User.objects.create_user(
            username='cp_staff', password='Password123!',
            role=User.ROLE_STAFF, privacy_accepted_at=self.now,
        )


class DataSubjectRequestTests(ComplianceTestBase):
    """List, create, edit, close; head and secretary only."""

    def test_staff_cannot_access_requests(self):
        self.client.force_login(self.staff)
        for name in ['request_list', 'request_create']:
            self.assertEqual(
                self.client.get(reverse(f'compliance:{name}')).status_code, 403,
            )

    def test_head_and_secretary_can_list_create_edit_close(self):
        for manager in [self.head, self.secretary]:
            self.client.force_login(manager)

            # List
            self.assertEqual(
                self.client.get(reverse('compliance:request_list')).status_code, 200,
            )

            # Create
            requester_name = f'Juan Dela Cruz ({manager.username})'
            create = self.client.post(reverse('compliance:request_create'), {
                'requester_name': requester_name,
                'contact': 'juan@example.com',
                'request_type': DataSubjectRequest.REQUEST_ACCESS,
                'details': 'Please provide my personal data.',
                'date_received': self.today.isoformat(),
                'status': DataSubjectRequest.STATUS_OPEN,
                'handled_by': manager.pk,
                'outcome_notes': '',
            })
            self.assertEqual(create.status_code, 302)
            req = DataSubjectRequest.objects.get(requester_name=requester_name)

            # Logged
            self.assertTrue(ActivityLog.objects.filter(
                action=ActivityLog.ACTION_USER_CREATE, target_repr__contains='Juan Dela Cruz',
            ).exists())

            # Edit
            edit = self.client.post(reverse('compliance:request_edit', args=[req.pk]), {
                'requester_name': 'Juan Dela Cruz',
                'contact': 'juan@example.com',
                'request_type': DataSubjectRequest.REQUEST_ACCESS,
                'details': 'Updated details.',
                'date_received': self.today.isoformat(),
                'status': DataSubjectRequest.STATUS_OPEN,
                'handled_by': manager.pk,
                'outcome_notes': '',
            })
            self.assertEqual(edit.status_code, 302)
            req.refresh_from_db()
            self.assertEqual(req.details, 'Updated details.')

            # Close
            close = self.client.post(reverse('compliance:request_close', args=[req.pk]), {
                'status': DataSubjectRequest.STATUS_CLOSED,
                'handled_by': manager.pk,
                'outcome_notes': 'Fulfilled.',
            })
            self.assertEqual(close.status_code, 302)
            req.refresh_from_db()
            self.assertEqual(req.status, DataSubjectRequest.STATUS_CLOSED)
            self.assertIsNotNone(req.closed_at)
            self.assertEqual(req.handled_by, manager)

            self.client.logout()

    def test_request_overdue_logic(self):
        req = DataSubjectRequest.objects.create(
            requester_name='Overdue User', contact='o@example.com',
            request_type=DataSubjectRequest.REQUEST_DELETION,
            details='Delete my data.', date_received=self.today - timezone.timedelta(days=31),
            status=DataSubjectRequest.STATUS_OPEN,
        )
        self.assertTrue(request_is_overdue(req))
        self.assertTrue(req.is_overdue)

        closed = DataSubjectRequest.objects.create(
            requester_name='Closed User', contact='c@example.com',
            request_type=DataSubjectRequest.REQUEST_ACCESS,
            details='Access.', date_received=self.today - timezone.timedelta(days=60),
            status=DataSubjectRequest.STATUS_CLOSED,
        )
        self.assertFalse(request_is_overdue(closed))
        self.assertFalse(closed.is_overdue)


class RetentionPolicyTests(ComplianceTestBase):
    """Create, edit, delete retention policies; head only."""

    def test_staff_and_secretary_cannot_access_retention(self):
        self.client.force_login(self.staff)
        self.assertEqual(
            self.client.get(reverse('compliance:retention_list')).status_code, 403,
        )
        self.client.force_login(self.secretary)
        self.assertEqual(
            self.client.get(reverse('compliance:retention_list')).status_code, 403,
        )

    def test_head_can_create_edit_delete_policy(self):
        self.client.force_login(self.head)

        created = self.client.post(reverse('compliance:retention_create'), {
            'doc_type': Document.TYPE_LETTER,
            'retention_years': 5,
        })
        self.assertEqual(created.status_code, 302)
        policy = RetentionPolicy.objects.get(doc_type=Document.TYPE_LETTER)
        self.assertEqual(policy.retention_years, 5)
        self.assertTrue(ActivityLog.objects.filter(
            action=ActivityLog.ACTION_USER_CREATE, target_repr__contains='Letter',
        ).exists())

        edited = self.client.post(reverse('compliance:retention_edit', args=[policy.pk]), {
            'doc_type': Document.TYPE_LETTER,
            'retention_years': 7,
        })
        self.assertEqual(edited.status_code, 302)
        policy.refresh_from_db()
        self.assertEqual(policy.retention_years, 7)

        deleted = self.client.post(reverse('compliance:retention_delete', args=[policy.pk]))
        self.assertEqual(deleted.status_code, 302)
        self.assertFalse(RetentionPolicy.objects.filter(pk=policy.pk).exists())


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class RetentionDisposalTests(ComplianceTestBase):
    """Disposal lists archived docs past retention and permanently deletes them + files."""

    def setUp(self):
        super().setUp()
        # A retention policy: letters retained 1 year.
        RetentionPolicy.objects.create(
            doc_type=Document.TYPE_LETTER, retention_years=1,
        )
        # Archived letter received 2 years ago -> past retention (eligible).
        self.eligible = Document.objects.create(
            reference_number='DOC-2024-9001', title='Old Letter',
            doc_type=Document.TYPE_LETTER, direction=Document.DIR_INCOMING,
            party='Supplier', date_received_sent=self.today - timezone.timedelta(days=800),
            status=Document.STATUS_ARCHIVED, archived_at=self.now - timezone.timedelta(days=100),
            created_by=self.head,
        )
        attachment = self.eligible.attachments.create(
            original_name='old_letter.pdf',
            uploaded_by=self.head,
        )
        attachment.file.save('old_letter.pdf', SimpleUploadedFile(
            'old_letter.pdf', b'%PDF-1.4 dummy', content_type='application/pdf'
        ))
        self.attachment_path = attachment.file.path
        self.attachment_pk = attachment.pk
        self.assertTrue(os.path.exists(self.attachment_path))

        # Archived memo received yesterday -> not past retention (no policy anyway).
        self.not_due = Document.objects.create(
            reference_number='DOC-2026-9002', title='Recent Memo',
            doc_type=Document.TYPE_MEMO, direction=Document.DIR_OUTGOING,
            party='Office', date_received_sent=self.today - timezone.timedelta(days=1),
            status=Document.STATUS_ARCHIVED, archived_at=self.now,
            created_by=self.head,
        )
        # Active document (not archived) even if old -> not eligible.
        self.active_old = Document.objects.create(
            reference_number='DOC-2024-9003', title='Active Old',
            doc_type=Document.TYPE_LETTER, direction=Document.DIR_INCOMING,
            party='Office', date_received_sent=self.today - timezone.timedelta(days=800),
            status=Document.STATUS_RECEIVED, created_by=self.head,
        )

    def test_staff_cannot_access_disposal(self):
        self.client.force_login(self.staff)
        self.assertEqual(
            self.client.get(reverse('compliance:retention_disposal')).status_code, 403,
        )

    def test_head_sees_only_past_retention_archived_documents(self):
        self.client.force_login(self.head)
        response = self.client.get(reverse('compliance:retention_disposal'))
        self.assertEqual(response.status_code, 200)
        titles = [d.title for d in response.context['due_for_disposal']]
        self.assertIn('Old Letter', titles)
        self.assertNotIn('Recent Memo', titles)
        self.assertNotIn('Active Old', titles)

    def test_dispose_permanently_deletes_record_and_file_and_logs(self):
        self.client.force_login(self.head)
        ref = self.eligible.reference_number
        self.assertTrue(os.path.exists(self.attachment_path))

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('compliance:retention_dispose', args=[self.eligible.pk]))
        self.assertEqual(response.status_code, 302)

        # Record gone.
        self.assertFalse(Document.objects.filter(reference_number=ref).exists())
        # File gone from disk.
        self.assertFalse(os.path.exists(self.attachment_path))
        # Attachment row gone too (cascade delete).
        self.assertFalse(DocumentAttachment.objects.filter(pk=self.attachment_pk).exists())

        # Log entry keeps only reference number, type, disposal date.
        log = ActivityLog.objects.get(action=ActivityLog.ACTION_DOCUMENT_DELETE)
        self.assertIn(ref, log.target_repr)
        self.assertIn('Letter', log.details)
        self.assertIn('Disposed (retention expired)', log.details)
        self.assertIn(timezone.localdate().isoformat(), log.details)

    def test_disposal_redirects_back_to_disposal_list(self):
        self.client.force_login(self.head)
        response = self.client.post(reverse('compliance:retention_dispose', args=[self.eligible.pk]))
        self.assertRedirects(response, reverse('compliance:retention_disposal'))


class BreachIncidentTests(ComplianceTestBase):
    """Create, edit, 72-hour deadline, NPC notification highlight."""

    def test_staff_and_secretary_cannot_access_breaches(self):
        for user in [self.staff, self.secretary]:
            self.client.force_login(user)
            self.assertEqual(
                self.client.get(reverse('compliance:breach_list')).status_code, 403,
            )

    def test_head_can_create_and_edit_breach(self):
        self.client.force_login(self.head)

        created = self.client.post(reverse('compliance:breach_create'), {
            'date_discovered': self.today.isoformat(),
            'description': 'Lost USB drive with client records.',
            'data_affected': 'Names, addresses, ID numbers.',
            'persons_affected_count': 150,
            'cause': 'Human error.',
            'actions_taken': 'Remote wipe performed.',
            'npc_notified': BreachIncident.NO,
            'persons_notified': BreachIncident.NO,
            'status': BreachIncident.STATUS_OPEN,
        })
        self.assertEqual(created.status_code, 302)
        breach = BreachIncident.objects.get(description='Lost USB drive with client records.')
        self.assertEqual(breach.reported_by, self.head)
        self.assertTrue(ActivityLog.objects.filter(
            action=ActivityLog.ACTION_USER_CREATE, target_repr__contains=str(breach.pk),
        ).exists())

        edited = self.client.post(reverse('compliance:breach_edit', args=[breach.pk]), {
            'date_discovered': self.today.isoformat(),
            'description': 'Lost USB drive with client records (updated).',
            'data_affected': 'Names, addresses, ID numbers.',
            'persons_affected_count': 150,
            'cause': 'Human error.',
            'actions_taken': 'Remote wipe performed; reported.',
            'npc_notified': BreachIncident.YES,
            'npc_notified_date': self.today.isoformat(),
            'persons_notified': BreachIncident.YES,
            'persons_notified_date': self.today.isoformat(),
            'status': BreachIncident.STATUS_CLOSED,
        })
        self.assertEqual(edited.status_code, 302)
        breach.refresh_from_db()
        self.assertEqual(breach.npc_notified, BreachIncident.YES)
        self.assertEqual(breach.status, BreachIncident.STATUS_CLOSED)

    def test_deadline_is_72_hours_after_discovery(self):
        discovered = self.today
        breach = BreachIncident.objects.create(
            date_discovered=discovered, description='x', data_affected='y',
            persons_affected_count=1, cause='z', actions_taken='w',
            reported_by=self.head,
        )
        expected = timezone.datetime.combine(
            discovered, timezone.datetime.min.time()
        ) + timezone.timedelta(hours=72)
        self.assertEqual(breach.notification_deadline, timezone.make_aware(expected))

    def test_npc_notification_overdue_highlight(self):
        # Discovered 4 days ago, NPC not notified -> overdue.
        past = self.today - timezone.timedelta(days=4)
        overdue = BreachIncident.objects.create(
            date_discovered=past, description='Old breach', data_affected='Data',
            persons_affected_count=10, cause='Cause', actions_taken='Actions',
            npc_notified=BreachIncident.NO, reported_by=self.head,
        )
        self.assertTrue(overdue.deadline_passed)
        self.assertTrue(overdue.npc_notification_overdue)

        # Discovered 4 days ago but NPC notified -> not overdue.
        notified = BreachIncident.objects.create(
            date_discovered=past, description='Notified breach', data_affected='Data',
            persons_affected_count=10, cause='Cause', actions_taken='Actions',
            npc_notified=BreachIncident.YES, npc_notified_date=self.today,
            reported_by=self.head,
        )
        self.assertTrue(notified.deadline_passed)
        self.assertFalse(notified.npc_notification_overdue)

        # Discovered today -> not passed.
        recent = BreachIncident.objects.create(
            date_discovered=self.today, description='Recent breach', data_affected='Data',
            persons_affected_count=10, cause='Cause', actions_taken='Actions',
            npc_notified=BreachIncident.NO, reported_by=self.head,
        )
        self.assertFalse(recent.deadline_passed)
        self.assertFalse(recent.npc_notification_overdue)


class DocumentArchivedAtTests(ComplianceTestBase):
    """archived_at is set when status becomes Archived."""

    def test_archived_at_set_on_archive_and_cleared_on_unarchive(self):
        self.client.force_login(self.head)
        doc = Document.objects.create(
            reference_number='DOC-2026-9101', title='To Archive',
            direction=Document.DIR_INCOMING, party='Office',
            date_received_sent=self.today, status=Document.STATUS_RECEIVED,
            created_by=self.head,
        )
        self.assertIsNone(doc.archived_at)

        self.client.post(reverse('documents:document_status', args=[doc.pk]), {
            'status': Document.STATUS_ARCHIVED, 'note': 'Archiving.',
        })
        doc.refresh_from_db()
        self.assertIsNotNone(doc.archived_at)
        self.assertTrue(ActivityLog.objects.filter(
            action=ActivityLog.ACTION_DOCUMENT_STATUS,
        ).exists())

        self.client.post(reverse('documents:document_status', args=[doc.pk]), {
            'status': Document.STATUS_RECEIVED, 'note': 'Unarchiving.',
        })
        doc.refresh_from_db()
        self.assertIsNone(doc.archived_at)
