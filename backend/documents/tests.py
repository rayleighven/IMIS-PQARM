from datetime import date, timedelta
import io
import tempfile
import zipfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.urls.exceptions import Resolver404
from django.urls import resolve
from django.utils import timezone
from .models import Document, DocumentAttachment, DocumentHistory

User = get_user_model()


def build_minimal_docx(text):
    """Return a minimal valid .docx file containing one paragraph of text."""
    document_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p><w:r><w:t>{text}</w:t></w:r></w:p>
  </w:body>
</w:document>'''
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr('word/document.xml', document_xml)
    return buffer.getvalue()


class DocumentModelTests(TestCase):
    """Tests for reference numbering and overdue logic."""

    def setUp(self):
        now = timezone.now()
        self.head_user = User.objects.create_user(
            username='head_test',
            password='Password123!',
            role=User.ROLE_HEAD,
            privacy_accepted_at=now
        )

    def test_reference_number_sequential_and_format(self):
        # Create 3 documents in the current year
        year = timezone.localdate().year
        d1 = Document.objects.create(
            title="First Doc",
            doc_type=Document.TYPE_LETTER,
            direction=Document.DIR_INCOMING,
            party="City Hall",
            date_received_sent=timezone.localdate(),
            created_by=self.head_user,
            reference_number=Document.generate_reference_number(year)
        )
        d2 = Document.objects.create(
            title="Second Doc",
            doc_type=Document.TYPE_MEMO,
            direction=Document.DIR_OUTGOING,
            party="Regional Director",
            date_received_sent=timezone.localdate(),
            created_by=self.head_user,
            reference_number=Document.generate_reference_number(year)
        )
        d3 = Document.objects.create(
            title="Third Doc",
            doc_type=Document.TYPE_REPORT,
            direction=Document.DIR_INCOMING,
            party="Finance Bureau",
            date_received_sent=timezone.localdate(),
            created_by=self.head_user,
            reference_number=Document.generate_reference_number(year)
        )

        self.assertEqual(d1.reference_number, f"DOC-{year}-0001")
        self.assertEqual(d2.reference_number, f"DOC-{year}-0002")
        self.assertEqual(d3.reference_number, f"DOC-{year}-0003")

    def test_reference_number_resets_per_year(self):
        # 2026 sequence
        ref_2026 = Document.generate_reference_number(2026)
        Document.objects.create(
            title="2026 Doc",
            doc_type=Document.TYPE_LETTER,
            party="Sender A",
            date_received_sent=date(2026, 1, 15),
            created_by=self.head_user,
            reference_number=ref_2026
        )
        self.assertEqual(ref_2026, "DOC-2026-0001")

        # 2027 sequence starts from 0001
        ref_2027 = Document.generate_reference_number(2027)
        self.assertEqual(ref_2027, "DOC-2027-0001")

    def test_is_overdue_property(self):
        today = timezone.localdate()
        yesterday = today - timedelta(days=1)
        tomorrow = today + timedelta(days=1)

        # Overdue: due date yesterday + status Received
        doc_overdue = Document(
            due_date=yesterday,
            status=Document.STATUS_RECEIVED,
            is_deleted=False
        )
        self.assertTrue(doc_overdue.is_overdue)

        # In Progress with past due date is also overdue
        doc_inprogress = Document(
            due_date=yesterday,
            status=Document.STATUS_IN_PROGRESS,
            is_deleted=False
        )
        self.assertTrue(doc_inprogress.is_overdue)

        # Not overdue: Completed or Archived
        doc_completed = Document(
            due_date=yesterday,
            status=Document.STATUS_COMPLETED,
            is_deleted=False
        )
        self.assertFalse(doc_completed.is_overdue)

        doc_archived = Document(
            due_date=yesterday,
            status=Document.STATUS_ARCHIVED,
            is_deleted=False
        )
        self.assertFalse(doc_archived.is_overdue)

        # Not overdue: due date is in the future
        doc_future = Document(
            due_date=tomorrow,
            status=Document.STATUS_RECEIVED,
            is_deleted=False
        )
        self.assertFalse(doc_future.is_overdue)

        # Not overdue: no due date
        doc_nodue = Document(
            due_date=None,
            status=Document.STATUS_RECEIVED,
            is_deleted=False
        )
        self.assertFalse(doc_nodue.is_overdue)

        # Soft-deleted records retain the same deadline calculation.
        doc_deleted = Document(
            due_date=yesterday,
            status=Document.STATUS_RECEIVED,
            is_deleted=True
        )
        self.assertTrue(doc_deleted.is_overdue)


class DocumentVisibilityAndPermissionTests(TestCase):
    """
    Tests checking:
    - Staff can only see assigned/authored documents
    - Staff cannot open other people's documents by URL (returns 404)
    - Head & Secretary see all documents
    - Overdue badge shows in list and detail
    - Soft delete and restore permissions
    """

    def setUp(self):
        now = timezone.now()
        self.head = User.objects.create_user(
            username='head_user',
            password='Password123!',
            role=User.ROLE_HEAD,
            privacy_accepted_at=now
        )
        self.secretary = User.objects.create_user(
            username='sec_user',
            password='Password123!',
            role=User.ROLE_SECRETARY,
            privacy_accepted_at=now
        )
        self.staff_a = User.objects.create_user(
            username='staff_a',
            password='Password123!',
            role=User.ROLE_STAFF,
            privacy_accepted_at=now
        )
        self.staff_b = User.objects.create_user(
            username='staff_b',
            password='Password123!',
            role=User.ROLE_STAFF,
            privacy_accepted_at=now
        )

        today = timezone.localdate()
        yesterday = today - timedelta(days=2)

        # Document 1: Created by staff_a
        self.doc1 = Document.objects.create(
            title="Staff A Author Document",
            doc_type=Document.TYPE_LETTER,
            direction=Document.DIR_INCOMING,
            party="Supplier Alpha",
            date_received_sent=today,
            created_by=self.staff_a,
            reference_number="DOC-2026-0001"
        )

        # Document 2: Created by staff_b, assigned to staff_b
        self.doc2 = Document.objects.create(
            title="Staff B Private Document",
            doc_type=Document.TYPE_MEMO,
            direction=Document.DIR_OUTGOING,
            party="Supplier Beta",
            date_received_sent=today,
            created_by=self.staff_b,
            assigned_to=self.staff_b,
            reference_number="DOC-2026-0002"
        )

        # Document 3: Created by head, assigned to staff_a (Overdue!)
        self.doc3 = Document.objects.create(
            title="Head Assigned To Staff A",
            doc_type=Document.TYPE_REQUEST,
            direction=Document.DIR_INCOMING,
            party="Audit Board",
            date_received_sent=yesterday,
            due_date=yesterday,
            status=Document.STATUS_RECEIVED,
            created_by=self.head,
            assigned_to=self.staff_a,
            reference_number="DOC-2026-0003"
        )

    def test_staff_sees_only_assigned_or_authored_in_list(self):
        self.client.force_login(self.staff_a)
        response = self.client.get(reverse('documents:document_list'))
        self.assertEqual(response.status_code, 200)

        # Staff A sees Doc 1 (authored) and Doc 3 (assigned)
        self.assertContains(response, self.doc1.reference_number)
        self.assertContains(response, self.doc3.reference_number)

        # Staff A DOES NOT see Doc 2 (neither authored nor assigned)
        self.assertNotContains(response, self.doc2.reference_number)

    def test_staff_cannot_open_other_peoples_document_by_url(self):
        self.client.force_login(self.staff_a)
        # Attempt to access Doc 2 detail directly by URL
        detail_url = reverse('documents:document_detail', args=[self.doc2.pk])
        resp_detail = self.client.get(detail_url)
        self.assertEqual(resp_detail.status_code, 404)

        # Attempt to access Doc 2 edit directly by URL
        edit_url = reverse('documents:document_edit', args=[self.doc2.pk])
        resp_edit = self.client.get(edit_url)
        self.assertEqual(resp_edit.status_code, 404)

    def test_staff_can_open_own_documents_by_url(self):
        self.client.force_login(self.staff_a)
        resp1 = self.client.get(reverse('documents:document_detail', args=[self.doc1.pk]))
        self.assertEqual(resp1.status_code, 200)

        resp3 = self.client.get(reverse('documents:document_detail', args=[self.doc3.pk]))
        self.assertEqual(resp3.status_code, 200)

    def test_head_and_secretary_see_all_documents(self):
        for user in [self.head, self.secretary]:
            self.client.force_login(user)
            response = self.client.get(reverse('documents:document_list'))
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, self.doc1.reference_number)
            self.assertContains(response, self.doc2.reference_number)
            self.assertContains(response, self.doc3.reference_number)

    def test_overdue_badge_displays_in_list_and_detail(self):
        self.client.force_login(self.head)

        # List view contains OVERDUE badge
        list_resp = self.client.get(reverse('documents:document_list'))
        self.assertContains(list_resp, "OVERDUE")

        # Detail view of overdue doc contains alert
        detail_resp = self.client.get(reverse('documents:document_detail', args=[self.doc3.pk]))
        self.assertContains(detail_resp, "Attention: Action Overdue!")

    def test_staff_cannot_soft_delete_or_access_deleted_list(self):
        self.client.force_login(self.staff_a)

        # Soft delete view returns 403 Forbidden
        delete_url = reverse('documents:document_delete', args=[self.doc1.pk])
        self.assertEqual(self.client.get(delete_url).status_code, 403)
        self.assertEqual(self.client.post(delete_url).status_code, 403)

        # Deleted records list returns 403 Forbidden
        self.assertEqual(self.client.get(reverse('documents:document_deleted_list')).status_code, 403)

    def test_only_director_can_soft_delete_and_restore(self):
        self.client.force_login(self.secretary)
        delete_url = reverse('documents:document_delete', args=[self.doc1.pk])
        self.assertEqual(self.client.post(delete_url).status_code, 403)
        self.client.force_login(self.head)

        # Execute soft delete
        resp = self.client.post(delete_url, follow=True)
        self.assertEqual(resp.status_code, 200)

        self.doc1.refresh_from_db()
        self.assertTrue(self.doc1.is_deleted)
        self.assertEqual(self.doc1.deleted_by, self.head)
        self.assertIsNotNone(self.doc1.deleted_at)

        # Doc 1 is removed from normal document list
        list_resp = self.client.get(reverse('documents:document_list'))
        self.assertNotContains(list_resp, self.doc1.reference_number)

        # Doc 1 is present in deleted list
        deleted_list_resp = self.client.get(reverse('documents:document_deleted_list'))
        self.assertContains(deleted_list_resp, self.doc1.reference_number)

        # Head restores the document
        self.client.force_login(self.head)
        restore_url = reverse('documents:document_restore', args=[self.doc1.pk])
        restore_resp = self.client.post(restore_url, follow=True)
        self.assertEqual(restore_resp.status_code, 200)

        self.doc1.refresh_from_db()
        self.assertFalse(self.doc1.is_deleted)
        self.assertIsNone(self.doc1.deleted_at)
        self.assertIsNone(self.doc1.deleted_by)

        # Back in normal list
        active_list_resp = self.client.get(reverse('documents:document_list'))
        self.assertContains(active_list_resp, self.doc1.reference_number)

    def test_document_creation_generates_safe_reference_number(self):
        self.client.force_login(self.staff_a)
        data = {
            'title': 'New Staff Upload',
            'doc_type': Document.TYPE_LETTER,
            'direction': Document.DIR_INCOMING,
            'party': 'Provincial Governor',
            'date_received_sent': timezone.localdate().strftime('%Y-%m-%d'),
            'status': Document.STATUS_RECEIVED,
            'remarks': 'Priority attention needed.'
        }
        create_url = reverse('documents:document_create')
        resp = self.client.post(create_url, data, follow=True)
        self.assertEqual(resp.status_code, 200)

        new_doc = Document.objects.get(title='New Staff Upload')
        self.assertEqual(new_doc.created_by, self.staff_a)
        self.assertTrue(new_doc.reference_number.startswith('DOC-'))
        # Should be DOC-YYYY-0004 since 0001, 0002, 0003 exist
        year = timezone.localdate().year
        self.assertEqual(new_doc.reference_number, f"DOC-{year}-0004")


class DocumentWorkflowTests(TestCase):
    def setUp(self):
        now = timezone.now()
        self.head = User.objects.create_user('workflow_head', password='Password123!', role=User.ROLE_HEAD, privacy_accepted_at=now)
        self.staff = User.objects.create_user('workflow_staff', password='Password123!', role=User.ROLE_STAFF, privacy_accepted_at=now)
        self.other_staff = User.objects.create_user('workflow_other', password='Password123!', role=User.ROLE_STAFF, privacy_accepted_at=now)
        self.doc = Document.objects.create(
            title='Workflow record', party='Sender', date_received_sent=timezone.localdate(),
            created_by=self.head, reference_number='DOC-2026-7101',
        )
        self.media = tempfile.TemporaryDirectory()
        self.settings_override = override_settings(MEDIA_ROOT=self.media.name)
        self.settings_override.enable()

    def tearDown(self):
        self.settings_override.disable()
        self.media.cleanup()

    def test_create_status_assignment_and_attachment_each_record_history(self):
        self.client.force_login(self.head)
        create_response = self.client.post(reverse('documents:document_create'), {
            'title': 'Created in workflow', 'doc_type': 'letter', 'direction': 'incoming',
            'party': 'Office', 'date_received_sent': timezone.localdate().isoformat(),
            'remarks': '',
        })
        created = Document.objects.get(title='Created in workflow')
        self.assertEqual(created.history.filter(action=DocumentHistory.ACTION_CREATED).count(), 1)
        self.assertEqual(create_response.status_code, 302)

        self.client.post(reverse('documents:document_status', args=[self.doc.pk]), {
            'status': Document.STATUS_COMPLETED, 'note': 'Finished review',
        })
        self.client.post(reverse('documents:document_assign', args=[self.doc.pk]), {
            'assigned_to': self.staff.pk, 'note': 'Please process',
        })
        upload = SimpleUploadedFile('memo.pdf', b'%PDF-1.4 test', content_type='application/pdf')
        self.client.post(reverse('documents:document_attachment_upload', args=[self.doc.pk]), {'file': upload})
        actions = list(DocumentHistory.objects.filter(document=self.doc).values_list('action', flat=True))
        self.assertCountEqual(actions, [
            DocumentHistory.ACTION_STATUS_CHANGED,
            DocumentHistory.ACTION_ASSIGNED,
            DocumentHistory.ACTION_ATTACHMENT_ADDED,
        ])
        self.assertEqual(DocumentHistory.objects.get(action=DocumentHistory.ACTION_STATUS_CHANGED, document=self.doc).note, 'Finished review')

    def test_register_document_accepts_validated_file_attachment(self):
        import io
        import zipfile

        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            archive.writestr('xl/workbook.xml', '<workbook/>')

        self.client.force_login(self.head)
        response = self.client.post(reverse('documents:document_create'), {
            'title': 'Report with attachment',
            'doc_type': Document.TYPE_MEMO,
            'direction': Document.DIR_INCOMING,
            'party': 'Records Office',
            'date_received_sent': timezone.localdate().isoformat(),
            'remarks': '',
            'attachment': SimpleUploadedFile('summary.xlsx', buffer.getvalue()),
        })
        self.assertEqual(response.status_code, 302)
        document = Document.objects.get(title='Report with attachment')
        attachment = DocumentAttachment.objects.get(document=document)
        self.assertEqual(attachment.original_name, 'summary.xlsx')
        self.assertEqual(attachment.uploaded_by, self.head)
        self.assertTrue(document.history.filter(action=DocumentHistory.ACTION_ATTACHMENT_ADDED).exists())

    def test_register_document_rejects_file_that_fails_safety_check(self):
        self.client.force_login(self.head)
        response = self.client.post(reverse('documents:document_create'), {
            'title': 'Unsafe attachment',
            'doc_type': Document.TYPE_MEMO,
            'direction': Document.DIR_INCOMING,
            'party': 'Records Office',
            'date_received_sent': timezone.localdate().isoformat(),
            'remarks': '',
            'attachment': SimpleUploadedFile('payload.exe', b'MZ'),
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Document.objects.filter(title='Unsafe attachment').exists())
        self.assertFalse(DocumentAttachment.objects.exists())

    def test_attachment_download_is_private_and_media_has_no_public_route(self):
        self.client.force_login(self.head)
        response = self.client.post(reverse('documents:document_attachment_upload', args=[self.doc.pk]), {
            'file': SimpleUploadedFile('private.pdf', b'%PDF-1.4 private', content_type='application/pdf'),
        })
        self.assertEqual(response.status_code, 302)
        attachment = DocumentAttachment.objects.get(document=self.doc)
        url = reverse('documents:document_attachment_download', args=[attachment.pk])
        self.client.force_login(self.other_staff)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.head)
        download = self.client.get(url)
        self.assertEqual(download.status_code, 200)
        b''.join(download.streaming_content)
        download.close()
        for close_resource in download._resource_closers:
            close_resource()
        with self.assertRaises(Resolver404):
            resolve('/media/' + attachment.file.name)

    def test_attachment_extension_and_size_are_rejected(self):
        self.client.force_login(self.head)
        url = reverse('documents:document_attachment_upload', args=[self.doc.pk])
        bad_type = self.client.post(url, {'file': SimpleUploadedFile('bad.exe', b'MZ')})
        self.assertEqual(bad_type.status_code, 302)
        self.assertFalse(DocumentAttachment.objects.exists())
        too_large = self.client.post(url, {'file': SimpleUploadedFile('large.pdf', b'%PDF-' + b'x' * (10 * 1024 * 1024))})
        self.assertEqual(too_large.status_code, 302)
        self.assertFalse(DocumentAttachment.objects.exists())

    def test_staff_cannot_assign_or_change_controlled_status(self):
        self.client.force_login(self.staff)
        response = self.client.post(reverse('documents:document_assign', args=[self.doc.pk]), {'assigned_to': self.staff.pk})
        self.assertEqual(response.status_code, 403)
        status_url = reverse('documents:document_status', args=[self.doc.pk])
        self.assertEqual(self.client.post(status_url, {'status': 'Completed'}).status_code, 403)
        self.doc.assigned_to = self.staff
        self.doc.save(update_fields=['assigned_to'])
        self.assertEqual(self.client.post(status_url, {'status': 'Completed'}).status_code, 403)
        self.client.force_login(self.head)
        self.assertEqual(self.client.post(status_url, {'status': 'Completed'}).status_code, 302)
        self.assertTrue(DocumentHistory.objects.filter(document=self.doc, action=DocumentHistory.ACTION_STATUS_CHANGED).exists())


class DocumentUploadedFilePreviewPrintTests(TestCase):
    """
    Tests ensuring that for the uploaded official document:
    - Users see the preview of the uploaded file when clicked
    - The preview provides the Print button to print the uploaded document
    - Unauthorized users cannot preview uploaded files
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.media_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls._override = override_settings(MEDIA_ROOT=cls.media_dir.name)
        cls._override.enable()

    @classmethod
    def tearDownClass(cls):
        cls._override.disable()
        try:
            cls.media_dir.cleanup()
        except Exception:
            pass
        super().tearDownClass()

    @classmethod
    def setUpTestData(cls):
        now = timezone.now()
        cls.head = User.objects.create_user(
            username='head_up_preview',
            password='Password123!',
            role=User.ROLE_HEAD,
            privacy_accepted_at=now,
        )
        cls.staff = User.objects.create_user(
            username='staff_up_preview',
            password='Password123!',
            role=User.ROLE_STAFF,
            privacy_accepted_at=now,
        )

        today = timezone.localdate()
        cls.doc = Document.objects.create(
            title="Official Approved Document", access_scope="office",
            doc_type=Document.TYPE_MEMO,
            direction=Document.DIR_INCOMING,
            party="Governor Office",
            date_received_sent=today,
            is_approved=True,
            approved_by=cls.head,
            approved_at=now,
            created_by=cls.head,
            reference_number="DOC-2026-9501",
        )

    def setUp(self):
        self.attachment = DocumentAttachment(
            document=self.doc,
            original_name="official_memo.pdf",
            uploaded_by=self.head,
        )
        self.attachment.file.save("official_memo.pdf", ContentFile(b"%PDF-1.4 official content"), save=True)

    def create_docx_attachment(self, name="official_memo.docx", text="Approved Budget Memo"):
        attachment = DocumentAttachment(
            document=self.doc,
            original_name=name,
            uploaded_by=self.head,
        )
        attachment.file.save(name, ContentFile(build_minimal_docx(text)), save=True)
        return attachment

    def tearDown(self):
        if hasattr(self, 'attachment') and self.attachment.file:
            try:
                self.attachment.file.close()
            except Exception:
                pass

    def test_uploaded_document_content_view_serves_inline_for_preview(self):
        """Content view serves the uploaded file inline so it can be previewed."""
        self.client.force_login(self.staff)
        url = reverse('documents:document_attachment_content', args=[self.attachment.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get('Content-Type'), 'application/pdf')
        self.assertIn('inline', response.headers.get('Content-Disposition', ''))

    def test_uploaded_document_preview_page_has_preview_and_print_button(self):
        """Dedicated preview page renders file preview frame and Print Uploaded Document button."""
        self.client.force_login(self.staff)
        url = reverse('documents:document_attachment_preview', args=[self.attachment.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.attachment.original_name)
        self.assertContains(response, "Print Uploaded Document")
        self.assertContains(response, "attachmentFileEmbed")

    def test_docx_preview_page_renders_document_contents(self):
        """Word attachments are converted to HTML and shown inline for preview/print."""
        attachment = self.create_docx_attachment()
        self.client.force_login(self.staff)
        url = reverse('documents:document_attachment_preview', args=[attachment.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'docx-preview')
        self.assertContains(response, 'Approved Budget Memo')
        self.assertContains(response, "Print Uploaded Document")

    def test_docx_preview_embed_renders_contents_without_page_chrome(self):
        """The modal iframe receives just the rendered document."""
        attachment = self.create_docx_attachment(text='Embedded Word Preview')
        self.client.force_login(self.staff)
        url = reverse('documents:document_attachment_preview', args=[attachment.pk])
        response = self.client.get(url + '?embed=1')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'docx-preview')
        self.assertContains(response, 'Embedded Word Preview')
        self.assertNotContains(response, 'Print Uploaded Document')

    def test_broken_docx_preview_shows_helpful_fallback(self):
        """A corrupt Word file should not break the preview page."""
        attachment = DocumentAttachment(
            document=self.doc,
            original_name="broken.docx",
            uploaded_by=self.head,
        )
        attachment.file.save("broken.docx", ContentFile(b'not-a-real-docx'), save=True)
        self.client.force_login(self.staff)
        url = reverse('documents:document_attachment_preview', args=[attachment.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Preview unavailable')
        self.assertContains(response, 'Download Document')

    def test_attachment_preview_type_flags(self):
        docx = DocumentAttachment(original_name='memo.docx')
        pdf = DocumentAttachment(original_name='memo.pdf')
        image = DocumentAttachment(original_name='scan.PNG')
        other = DocumentAttachment(original_name='legacy.doc')
        self.assertTrue(docx.is_docx)
        self.assertTrue(docx.is_previewable)
        self.assertTrue(pdf.is_previewable)
        self.assertTrue(image.is_previewable)
        self.assertFalse(other.is_previewable)

    def test_document_detail_displays_uploaded_file_preview_trigger_and_modal(self):
        """Document detail view provides preview and print modal for the uploaded official document."""
        self.client.force_login(self.staff)
        url = reverse('documents:document_detail', args=[self.doc.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Official Uploaded Document")
        self.assertContains(response, "uploadedFilePreviewModal")
        self.assertContains(response, "Print Uploaded Document")
        self.assertContains(response, "openUploadedFilePreview")
