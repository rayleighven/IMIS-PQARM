from datetime import timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from activities.models import Activity
from documents.models import Document, DocumentAttachment, DocumentVersion, ChangeRequest
from internalaudit.models import Audit, Finding, CorrectiveAction
from offices.models import Office

User = get_user_model()


class PQARMWorkflowTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.files = TemporaryDirectory()
        cls.media_override = override_settings(MEDIA_ROOT=cls.files.name)
        cls.media_override.enable()

    @classmethod
    def tearDownClass(cls):
        cls.media_override.disable()
        cls.files.cleanup()
        super().tearDownClass()

    def setUp(self):
        self.today = timezone.localdate()
        self.director = self.person('director', 'head')
        self.secretary = self.person('secretary', 'secretary')
        self.iso = self.person('iso', 'iso')
        self.other_iso = self.person('other_iso', 'iso')
        self.paascu = self.person('paascu', 'paascu')
        self.office, _ = Office.objects.get_or_create(code='PQARM', defaults={'name': 'Quality Assurance Office'})
        self.doc = Document.objects.create(reference_number='DOC-2026-9001', title='Quality manual',
            doc_type='memo', date_received_sent=self.today, created_by=self.director, office=self.office, access_scope='office')
        self.file = DocumentAttachment.objects.create(document=self.doc, uploaded_by=self.director,
            original_name='quality.pdf', file=SimpleUploadedFile('quality.pdf', b'%PDF-1.4\nEvidence'))
        self.version = DocumentVersion.objects.create(document=self.doc, attachment=self.file, revision='00',
            change_summary='Approved baseline.', status='effective', created_by=self.director,
            approved_by=self.director, approved_on=self.today, effective_on=self.today)
        self.doc.current_version = self.version
        self.doc.save()
        self.audit = Audit.objects.create(reference='ISO-2026-01', title='Quality audit', office=self.office,
            audit_date=self.today, scope='Document controls', created_by=self.iso)
        self.finding = Finding.objects.create(audit=self.audit, title='Missing review records',
            description='Review records were incomplete.', classification='Nonconformity',
            root_cause='No assigned review owner.', created_by=self.iso)

    def person(self, username, role):
        return User.objects.create_user(username=username, password='ValidPassword123!', role=role,
            first_name=username.title(), privacy_accepted_at=timezone.now())

    def sign_in(self, user):
        self.client.force_login(user, backend='django.contrib.auth.backends.ModelBackend')

    def activity(self, **kwargs):
        record = Activity.objects.create(title='Prepare quality report', due_date=self.today,
            created_by=self.director, office=self.office, **kwargs)
        record.assignees.add(self.iso)
        return record

    def test_each_role_has_a_working_dashboard_and_scoped_navigation(self):
        for user in (self.director, self.secretary, self.iso, self.paascu):
            self.sign_in(user)
            response = self.client.get('/')
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, user.get_role_display())
            self.assertContains(response, 'pqarm-sidebar')
            self.assertContains(response, 'workspace.css')
            if user.is_director:
                self.assertContains(response, 'User management')
            else:
                self.assertNotContains(response, 'href="/accounts/users/"')
            if user.is_director or user.is_iso:
                self.assertContains(response, 'Internal audits')
            else:
                self.assertNotContains(response, 'href="/internal-audit/"')

    def test_secretary_cannot_access_user_administration_or_internal_audits(self):
        self.sign_in(self.secretary)
        for name in ('accounts:user_list', 'internalaudit:audits', 'auditlog:activity_log_list'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403)

    def test_paascu_cannot_create_first_phase_records_by_direct_url(self):
        self.sign_in(self.paascu)
        for name in ('activities:create', 'documents:request_create', 'internalaudit:finding_create', 'offices:create'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403)

    def test_restricted_documents_are_hidden_in_search_and_exports(self):
        self.doc.title, self.doc.access_scope = 'Confidential assessment', 'restricted'
        self.doc.save()
        self.sign_in(self.secretary)
        response = self.client.get(reverse('workspace:search'), {'q': 'Confidential'})
        self.assertNotContains(response, 'Confidential assessment')
        self.assertEqual(self.client.get(reverse('documents:document_detail', args=[self.doc.pk])).status_code, 404)
        response = self.client.get(reverse('workspace:reports'), {'dataset': 'documents', 'export': 'xlsx'})
        rows = list(load_workbook(BytesIO(response.content)).active.values)
        self.assertFalse(any('Confidential assessment' in row for row in rows))

    def test_draft_revision_file_is_private_even_when_document_is_shared(self):
        draft_file = DocumentAttachment.objects.create(document=self.doc, uploaded_by=self.iso,
            original_name='draft.pdf', file=SimpleUploadedFile('draft.pdf', b'%PDF-1.4\nDraft'))
        DocumentVersion.objects.create(document=self.doc, attachment=draft_file, revision='01',
            change_summary='Pending change.', created_by=self.iso)
        self.sign_in(self.secretary)
        for name in ('document_attachment_download', 'document_attachment_content', 'document_attachment_preview'):
            self.assertEqual(self.client.get(reverse('documents:' + name, args=[draft_file.pk])).status_code, 404)
        self.sign_in(self.iso)
        self.assertEqual(self.client.get(reverse('documents:document_attachment_download', args=[draft_file.pk])).status_code, 200)

    def test_revision_review_keeps_current_file_until_director_approves(self):
        self.sign_in(self.iso)
        response = self.client.post(reverse('documents:version_create', args=[self.doc.pk]),
            {'revision': '01', 'change_summary': 'Update responsibilities.', 'file': SimpleUploadedFile('revision.pdf', b'%PDF-1.4\nRevision')})
        self.assertEqual(response.status_code, 302)
        version = DocumentVersion.objects.get(revision='01')
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.current_version_id, self.version.pk)
        self.client.post(reverse('documents:version_decision', args=[version.pk]), {'decision': 'review', 'note': 'Ready for review.'})
        version.refresh_from_db()
        self.assertEqual(version.status, 'review')
        response = self.client.post(reverse('documents:version_decision', args=[version.pk]),
            {'decision': 'approve', 'note': 'Self approval', 'approved_on': self.today, 'effective_on': self.today})
        self.assertEqual(response.status_code, 403)
        self.sign_in(self.director)
        self.client.post(reverse('documents:version_decision', args=[version.pk]),
            {'decision': 'approve', 'note': 'Approved.', 'approved_on': self.today, 'effective_on': self.today})
        self.doc.refresh_from_db()
        self.version.refresh_from_db()
        self.assertEqual(self.doc.current_version_id, version.pk)
        self.assertEqual(self.version.status, 'superseded')
        self.assertTrue(self.file.file.storage.exists(self.file.file.name))

    def test_future_effectivity_does_not_replace_current_revision(self):
        version = DocumentVersion.objects.create(document=self.doc, attachment=self.file, revision='02',
            change_summary='Future release.', created_by=self.iso, status='review')
        self.sign_in(self.director)
        self.client.post(reverse('documents:version_decision', args=[version.pk]),
            {'decision': 'approve', 'note': 'Approved for next month.', 'approved_on': self.today,
             'effective_on': self.today + timedelta(days=30)})
        self.doc.refresh_from_db()
        version.refresh_from_db()
        self.assertEqual(version.status, 'approved')
        self.assertEqual(self.doc.current_version_id, self.version.pk)

    def test_request_intake_assignment_processing_and_approved_completion(self):
        self.sign_in(self.secretary)
        response = self.client.post(reverse('documents:request_create'), {'title': 'Update quality manual',
            'description': 'Change the responsible officer.', 'office': self.office.pk, 'document': self.doc.pk,
            'received_on': self.today, 'due_date': self.today + timedelta(days=3)})
        self.assertEqual(response.status_code, 302)
        record = ChangeRequest.objects.get()
        url = reverse('documents:request_transition', args=[record.pk])
        self.client.post(url, {'status': 'assigned', 'controller': self.iso.pk, 'note': 'Unauthorized assignment'})
        record.refresh_from_db()
        self.assertEqual(record.status, 'received')
        self.sign_in(self.director)
        self.client.post(url, {'status': 'assigned', 'controller': self.iso.pk, 'note': 'Please process.'})
        record.refresh_from_db()
        self.assertEqual(record.controller, self.iso)
        self.sign_in(self.iso)
        for status in ('in_progress', 'review'):
            self.client.post(url, {'status': status, 'note': 'Work updated.'})
        self.client.post(url, {'status': 'completed', 'note': 'No approved result yet.'})
        record.refresh_from_db()
        self.assertEqual(record.status, 'review')
        self.client.post(url, {'status': 'completed', 'resulting_version': self.version.pk, 'note': 'Approved result linked.'})
        record.refresh_from_db()
        self.assertEqual(record.status, 'completed')
        self.assertIsNotNone(record.completed_at)
        self.assertEqual(record.updates.count(), 5)

    def test_other_iso_cannot_open_unassigned_request(self):
        record = ChangeRequest.objects.create(title='Assigned request', description='A change', office=self.office,
            created_by=self.secretary, controller=self.iso, status='assigned')
        self.sign_in(self.other_iso)
        self.assertEqual(self.client.get(reverse('documents:request_detail', args=[record.pk])).status_code, 404)

    def test_director_assignment_grants_access_without_replacing_the_document_assignee(self):
        self.doc.access_scope = 'restricted'
        self.doc.assigned_to = self.other_iso
        self.doc.save()
        record = ChangeRequest.objects.create(title='Restricted revision', description='A controlled change',
            office=self.office, created_by=self.director, document=self.doc)
        self.sign_in(self.director)
        self.client.post(reverse('documents:request_transition', args=[record.pk]),
            {'status': 'assigned', 'controller': self.iso.pk, 'note': 'Authorized to process.'})
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.assigned_to, self.other_iso)
        self.sign_in(self.iso)
        self.assertEqual(self.client.get(reverse('documents:document_detail', args=[self.doc.pk])).status_code, 200)
        self.sign_in(self.secretary)
        self.assertEqual(self.client.get(reverse('documents:document_detail', args=[self.doc.pk])).status_code, 404)

    def test_activity_requires_submission_and_director_verification(self):
        activity = self.activity()
        url = reverse('activities:transition', args=[activity.pk])
        self.sign_in(self.iso)
        self.client.post(url, {'status': 'completed', 'note': 'Skip review'})
        activity.refresh_from_db()
        self.assertEqual(activity.status, 'pending')
        self.client.post(url, {'status': 'in_progress', 'note': 'Started'})
        self.client.post(url, {'status': 'review', 'note': 'Ready', 'accomplishment': 'Report prepared.', 'evidence_version': self.version.pk})
        self.client.post(url, {'status': 'completed', 'note': 'Unauthorized verification'})
        activity.refresh_from_db()
        self.assertEqual(activity.status, 'review')
        self.sign_in(self.director)
        self.client.post(url, {'status': 'completed', 'note': 'Evidence checked.'})
        activity.refresh_from_db()
        self.assertEqual(activity.verified_by, self.director)
        self.assertEqual(activity.status, 'completed')

    def test_dashboard_counts_root_activities_once_and_excludes_cancelled_overdue(self):
        parent = self.activity(status='completed', completed_on=self.today, verified_at=timezone.now(), verified_by=self.director)
        self.activity(parent=parent, status='completed', completed_on=self.today, verified_at=timezone.now(), verified_by=self.director)
        Activity.objects.create(title='Cancelled', due_date=self.today - timedelta(days=4), status='cancelled', created_by=self.director)
        self.sign_in(self.director)
        response = self.client.get('/')
        cards = {card['label']: card['value'] for card in response.context['cards']}
        self.assertEqual(cards['Activities completed'], 1)
        self.assertEqual(cards['Overdue activities'], 0)
        self.assertEqual(cards['Open audit findings'], 1)

    def test_audit_action_requires_evidence_and_independent_verification_before_closure(self):
        action = CorrectiveAction.objects.create(finding=self.finding, plan='Assign review ownership.', owner=self.iso, due_date=self.today)
        url = reverse('internalaudit:action_transition', args=[action.pk])
        self.sign_in(self.iso)
        self.client.post(url, {'status': 'in_progress', 'note': 'Started'})
        self.client.post(url, {'status': 'review', 'note': 'Done', 'implementation': 'Owner assigned.'})
        action.refresh_from_db()
        self.assertEqual(action.status, 'in_progress')
        self.client.post(url, {'status': 'review', 'note': 'Evidence supplied.', 'implementation': 'Owner assigned.', 'evidence_version': self.version.pk})
        self.iso.may_verify_findings = True
        self.iso.save()
        self.client.post(url, {'status': 'verified', 'note': 'Self verification is rejected.'})
        action.refresh_from_db()
        self.assertEqual(action.status, 'review')
        self.sign_in(self.director)
        closure = reverse('internalaudit:finding_decision', args=[self.finding.pk])
        self.client.post(closure, {'decision': 'close', 'note': 'Too early'})
        self.finding.refresh_from_db()
        self.assertNotEqual(self.finding.status, 'closed')
        self.client.post(url, {'status': 'verified', 'note': 'Independent evidence check passed.'})
        self.client.post(closure, {'decision': 'close', 'note': 'All actions verified.'})
        self.finding.refresh_from_db()
        self.assertEqual(self.finding.status, 'closed')
        self.client.post(closure, {'decision': 'reopen', 'note': 'Follow-up finding.'})
        self.finding.refresh_from_db()
        self.assertEqual(self.finding.status, 'reopened')

    def test_secretary_only_sees_their_assigned_corrective_actions(self):
        own = CorrectiveAction.objects.create(finding=self.finding, plan='Secretary action', owner=self.secretary, due_date=self.today)
        other = CorrectiveAction.objects.create(finding=self.finding, plan='ISO private action', owner=self.iso, due_date=self.today)
        self.sign_in(self.secretary)
        self.assertEqual(self.client.get(reverse('internalaudit:action_detail', args=[own.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('internalaudit:action_detail', args=[other.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('workspace:reports'), {'dataset': 'findings', 'export': 'pdf'}).status_code, 403)

    def test_module_pages_and_exports_render(self):
        activity = self.activity()
        record = ChangeRequest.objects.create(title='Example request', description='A change', office=self.office, created_by=self.secretary)
        action = CorrectiveAction.objects.create(finding=self.finding, plan='Example action', owner=self.iso, due_date=self.today)
        self.sign_in(self.director)
        targets = [('offices:list', []), ('offices:create', []), ('documents:masterlist', []),
                   ('documents:request_list', []), ('documents:request_detail', [record.pk]), ('documents:versions', [self.doc.pk]),
                   ('activities:list', []), ('activities:create', []), ('activities:detail', [activity.pk]),
                   ('internalaudit:audits', []), ('internalaudit:findings', []), ('internalaudit:finding_detail', [self.finding.pk]),
                   ('internalaudit:actions', []), ('internalaudit:action_detail', [action.pk]), ('workspace:my_work', []), ('workspace:notifications', [])]
        for name, args in targets:
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 200, name)
        for dataset in ('documents', 'requests', 'activities', 'actions', 'findings'):
            for export in ('xlsx', 'pdf'):
                response = self.client.get(reverse('workspace:reports'), {'dataset': dataset, 'export': export})
                self.assertEqual(response.status_code, 200, (dataset, export))

    def test_browser_cookie_names_are_project_specific(self):
        response = self.client.get(reverse('accounts:login'))
        self.assertIn('pqarm_imis_csrf', response.cookies)
        self.assertEqual(settings.SESSION_COOKIE_NAME, 'pqarm_imis_session')

    def test_new_superuser_has_director_access(self):
        admin = User.objects.create_superuser('new_director', 'director@example.test', 'ValidPassword123!')
        self.assertTrue(admin.is_director)
        self.assertTrue(admin.is_superuser)

    def test_all_office_roles_register_files_immediately_with_the_selected_scope(self):
        for user in (self.director, self.secretary, self.iso, self.paascu):
            with self.subTest(role=user.role):
                self.sign_in(user)
                title = f'Procedure from {user.role}'
                response = self.client.post(reverse('documents:document_create'), {
                    'title': title, 'doc_type': 'memo', 'office': self.office.pk,
                    'date_received_sent': self.today, 'access_scope': 'office',
                    'attachment': SimpleUploadedFile('procedure.pdf', b'%PDF-1.4\nProcedure'),
                })
                self.assertEqual(response.status_code, 302)
                document = Document.objects.get(title=title)
                self.assertTrue(document.is_approved)
                self.assertEqual(document.current_version.status, 'effective')
                self.assertEqual(document.current_version.effective_on, self.today)
                self.assertIsNone(document.current_version.approved_by_id)
                self.sign_in(self.paascu if user != self.paascu else self.iso)
                download = self.client.get(reverse('documents:document_attachment_download', args=[document.current_version.attachment_id]))
                self.assertEqual(download.status_code, 200)
                download.close()
        self.sign_in(self.director)
        response = self.client.get(reverse('workspace:my_work'))
        self.assertNotContains(response, 'Procedure from secretary')

    def test_controlled_documents_cannot_be_disposed_through_legacy_route(self):
        from compliance.models import RetentionPolicy
        RetentionPolicy.objects.create(doc_type=self.doc.doc_type, retention_years=1)
        self.doc.status = Document.STATUS_ARCHIVED
        self.doc.date_received_sent = self.today - timedelta(days=900)
        self.doc.save()
        self.sign_in(self.director)
        self.client.post(reverse('compliance:retention_dispose', args=[self.doc.pk]))
        self.assertTrue(Document.objects.filter(pk=self.doc.pk).exists())
        self.assertTrue(self.file.file.storage.exists(self.file.file.name))

    def test_dashboard_filter_links_match_the_records_counted(self):
        activity = self.activity(status='completed', completed_on=self.today, verified_by=self.director, verified_at=timezone.now())
        self.activity(parent=activity, status='completed', completed_on=self.today, verified_by=self.director, verified_at=timezone.now())
        self.sign_in(self.director)
        response = self.client.get('/', {'office': self.office.pk, 'from': self.today.isoformat(), 'to': self.today.isoformat()})
        for card in response.context['cards']:
            if card['url'] and card['label'] != 'Open audit findings':
                listing = self.client.get(card['url'])
                self.assertEqual(listing.context['paginator'].count, card['value'], card['label'])

    def test_invalid_calendar_dates_do_not_crash_dashboard_or_reports(self):
        self.sign_in(self.director)
        for url in ('/', reverse('workspace:reports')):
            self.assertEqual(self.client.get(url, {'from': '2026-99-99', 'to': 'bad'}).status_code, 200)
