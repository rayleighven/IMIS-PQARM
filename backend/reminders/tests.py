from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from announcements.models import Announcement, AnnouncementRead
from documents.models import Document
from .models import Reminder
from .services import get_current_reminder_count, get_reminders_for

User = get_user_model()


class ReminderTestBase(TestCase):
    """Shared fixture: two staff portfolios, automatic sources and personal notes."""

    def setUp(self):
        now = timezone.now()
        today = timezone.localdate()
        self.head = User.objects.create_user(
            username='rem_head', password='Password123!',
            role=User.ROLE_HEAD, privacy_accepted_at=now,
        )
        self.secretary = User.objects.create_user(
            username='rem_secretary', password='Password123!',
            role=User.ROLE_SECRETARY, privacy_accepted_at=now,
        )
        self.staff_a = User.objects.create_user(
            username='rem_staff_a', password='Password123!',
            role=User.ROLE_STAFF, privacy_accepted_at=now,
        )
        self.staff_b = User.objects.create_user(
            username='rem_staff_b', password='Password123!',
            role=User.ROLE_STAFF, privacy_accepted_at=now,
        )

        # A: overdue, assigned to staff A (appears in both automatic categories).
        self.overdue_doc = Document.objects.create(
            reference_number='DOC-2026-5001', title='Overdue Letter',
            party='Supplier', date_received_sent=today - timedelta(days=10),
            due_date=today - timedelta(days=2), status=Document.STATUS_RECEIVED,
            assigned_to=self.staff_a, created_by=self.head,
        )
        # B: open assignment for staff A that is not overdue.
        self.assigned_doc = Document.objects.create(
            reference_number='DOC-2026-5002', title='Pending Memo',
            party='Office', date_received_sent=today,
            due_date=today + timedelta(days=5), status=Document.STATUS_IN_PROGRESS,
            assigned_to=self.staff_a, created_by=self.head,
        )
        # C: closed and soft-deleted documents must never raise a reminder.
        self.closed_doc = Document.objects.create(
            reference_number='DOC-2026-5003', title='Closed Assignment',
            party='Office', date_received_sent=today,
            status=Document.STATUS_ARCHIVED,
            assigned_to=self.staff_a, created_by=self.head,
        )
        self.deleted_doc = Document.objects.create(
            reference_number='DOC-2026-5004', title='Deleted Assignment',
            party='Office', date_received_sent=today,
            due_date=today - timedelta(days=1), is_deleted=True,
            assigned_to=self.staff_a, created_by=self.head,
        )
        # D: staff B's private document (invisible to staff A).
        self.other_doc = Document.objects.create(
            reference_number='DOC-2026-5005', title='Staff B Document',
            party='Office', date_received_sent=today,
            assigned_to=self.staff_b, created_by=self.staff_b,
        )

        self.unread_ann = Announcement.objects.create(
            title='Unread Notice', body='Please read this.', created_by=self.head,
        )
        self.read_ann = Announcement.objects.create(
            title='Already Read Notice', body='Nothing to do.', created_by=self.head,
        )
        for user in [self.head, self.secretary, self.staff_a, self.staff_b]:
            AnnouncementRead.objects.create(announcement=self.read_ann, user=user)
        Announcement.objects.create(
            title='Expired Notice', body='Old.', created_by=self.head,
            expires_at=now - timedelta(hours=1),
        )
        Announcement.objects.create(
            title='Archived Notice', body='Hidden.', created_by=self.head,
            is_archived=True,
        )

        self.own_due = Reminder.objects.create(
            user=self.staff_a, document=self.overdue_doc,
            message='Own due task', remind_on=today,
        )
        self.own_past = Reminder.objects.create(
            user=self.staff_a, message='Own past task',
            remind_on=today - timedelta(days=1),
        )
        self.own_future = Reminder.objects.create(
            user=self.staff_a, message='Own future task',
            remind_on=today + timedelta(days=1),
        )
        self.own_done = Reminder.objects.create(
            user=self.staff_a, message='Own done task',
            remind_on=today, is_done=True,
        )
        self.other_reminder = Reminder.objects.create(
            user=self.staff_b, message='Staff B private note', remind_on=today,
        )


class AutomaticReminderTests(ReminderTestBase):
    """The three automatic types are live calculations, never stored rows."""

    def reminders_of_kind(self, user, kind):
        return [r for r in get_reminders_for(user) if r['kind'] == kind]

    def test_overdue_documents_follow_visibility_and_open_status(self):
        overdue = self.reminders_of_kind(self.staff_a, 'overdue')
        self.assertEqual(len(overdue), 1)
        self.assertIn(self.overdue_doc.reference_number, overdue[0]['title'])
        self.assertEqual(
            overdue[0]['url'],
            reverse('documents:document_detail', args=[self.overdue_doc.pk]),
        )
        self.assertEqual(overdue[0]['due_on'], self.overdue_doc.due_date)

        # Staff B cannot see this document; head sees all documents.
        self.assertEqual(self.reminders_of_kind(self.staff_b, 'overdue'), [])
        self.assertEqual(len(self.reminders_of_kind(self.head, 'overdue')), 1)

    def test_assigned_open_documents_are_included_per_user(self):
        assigned = self.reminders_of_kind(self.staff_a, 'assigned')
        titles = [r['title'] for r in assigned]
        self.assertEqual(len(titles), 2)
        self.assertTrue(any(self.overdue_doc.reference_number in t for t in titles))
        self.assertTrue(any(self.assigned_doc.reference_number in t for t in titles))
        self.assertFalse(any('Closed Assignment' in t or 'Deleted Assignment' in t for t in titles))

        self.assertEqual(len(self.reminders_of_kind(self.staff_b, 'assigned')), 1)
        self.assertEqual(self.reminders_of_kind(self.head, 'assigned'), [])

    def test_unread_announcements_have_links_and_become_read(self):
        unread = self.reminders_of_kind(self.staff_a, 'unread')
        self.assertEqual(len(unread), 1)
        self.assertEqual(unread[0]['title'], 'Unread Notice')
        self.assertEqual(
            unread[0]['url'],
            reverse('announcements:announcement_detail', args=[self.unread_ann.pk]),
        )

        self.unread_ann.mark_read_for(self.staff_a)
        self.assertEqual(self.reminders_of_kind(self.staff_a, 'unread'), [])
        self.assertEqual(len(self.reminders_of_kind(self.staff_b, 'unread')), 1)

    def test_counts_are_correct_per_user_without_writing_rows(self):
        reminders_before = Reminder.objects.count()
        reads_before = AnnouncementRead.objects.count()
        expected = {
            self.head: 2,       # 1 overdue + 1 unread announcement
            self.secretary: 2,  # 1 overdue + 1 unread announcement
            self.staff_a: 4,    # 1 overdue + 2 assigned + 1 unread announcement
            self.staff_b: 2,    # 1 assigned + 1 unread announcement
        }
        for user, count in expected.items():
            with self.subTest(user=user.username):
                self.assertEqual(len(get_reminders_for(user)), count)

        self.assertEqual(Reminder.objects.count(), reminders_before)
        self.assertEqual(AnnouncementRead.objects.count(), reads_before)

    def test_anonymous_user_has_no_automatic_reminders(self):
        self.assertEqual(get_reminders_for(None), [])


class PersonalReminderTests(ReminderTestBase):
    """Ownership rules, due filtering, the page and the navbar badge."""

    def test_page_shows_automatic_and_own_due_reminders_only(self):
        self.client.force_login(self.staff_a)
        response = self.client.get(reverse('reminders:reminder_list'))
        self.assertEqual(response.status_code, 200)

        automatic = response.context['automatic_reminders']
        self.assertEqual(len(automatic), 4)
        self.assertContains(response, self.overdue_doc.reference_number)
        self.assertContains(response, 'Unread Notice')

        personal = [r.message for r in response.context['personal_reminders']]
        self.assertCountEqual(personal, ['Own due task', 'Own past task'])
        self.assertContains(response, 'Own due task')
        self.assertNotContains(response, 'Staff B private note')
        self.assertNotContains(response, 'Own future task')
        self.assertEqual(
            [r.message for r in response.context['completed_reminders']],
            ['Own done task'],
        )

    def test_navbar_count_matches_each_users_current_reminders(self):
        expected = {
            self.head: 2,       # 2 automatic + 0 personal
            self.secretary: 2,
            self.staff_a: 6,    # 4 automatic + 2 personal due
            self.staff_b: 3,    # 2 automatic + 1 personal due
        }
        for user, count in expected.items():
            with self.subTest(user=user.username):
                self.client.force_login(user)
                response = self.client.get(reverse('home'))
                self.assertEqual(response.context['reminder_count'], count)
                self.assertContains(response, f'>{count}</span>')

        self.client.logout()
        anonymous = self.client.get(reverse('home'))
        self.assertEqual(anonymous.status_code, 302)
        self.assertIn('/accounts/login/', anonymous.url)

        public_page = self.client.get(reverse('accounts:privacy_notice'))
        self.assertEqual(public_page.context['reminder_count'], 0)

    def test_reading_and_marking_done_lower_the_count(self):
        self.client.force_login(self.staff_a)
        self.assertEqual(get_current_reminder_count(self.staff_a), 6)

        self.client.get(reverse('announcements:announcement_detail', args=[self.unread_ann.pk]))
        self.assertEqual(get_current_reminder_count(self.staff_a), 5)

        self.client.post(reverse('reminders:reminder_done', args=[self.own_due.pk]))
        self.own_due.refresh_from_db()
        self.assertTrue(self.own_due.is_done)
        self.assertEqual(get_current_reminder_count(self.staff_a), 4)

        self.client.post(reverse('reminders:reminder_done', args=[self.own_due.pk]))
        self.own_due.refresh_from_db()
        self.assertFalse(self.own_due.is_done)
        self.assertEqual(get_current_reminder_count(self.staff_a), 5)

    def test_create_sets_owner_and_only_offers_accessible_documents(self):
        self.client.force_login(self.staff_a)
        create_url = reverse('reminders:reminder_create')
        response = self.client.get(create_url)
        self.assertEqual(response.status_code, 200)
        allowed = list(response.context['form'].fields['document'].queryset.values_list('pk', flat=True))
        self.assertIn(self.overdue_doc.pk, allowed)
        self.assertNotIn(self.other_doc.pk, allowed)

        # Choosing another user's document is rejected by the form.
        invalid = self.client.post(create_url, {
            'message': 'Illegal link', 'document': self.other_doc.pk,
            'remind_on': timezone.localdate().isoformat(),
        })
        self.assertEqual(invalid.status_code, 200)
        self.assertFalse(Reminder.objects.filter(message='Illegal link').exists())

        valid = self.client.post(create_url, {
            'message': 'My new note', 'document': self.overdue_doc.pk,
            'remind_on': timezone.localdate().isoformat(),
        })
        self.assertEqual(valid.status_code, 302)
        created = Reminder.objects.get(message='My new note')
        self.assertEqual(created.user, self.staff_a)
        self.assertEqual(created.document, self.overdue_doc)
        self.assertEqual(get_current_reminder_count(self.staff_a), 7)

    def test_user_cannot_see_edit_done_or_delete_another_users_reminder(self):
        self.client.force_login(self.staff_a)
        urls = {
            'edit': reverse('reminders:reminder_edit', args=[self.other_reminder.pk]),
            'delete': reverse('reminders:reminder_delete', args=[self.other_reminder.pk]),
            'done': reverse('reminders:reminder_done', args=[self.other_reminder.pk]),
        }
        for name in ['edit', 'delete']:
            self.assertEqual(self.client.get(urls[name]).status_code, 404)
        for url in urls.values():
            self.assertEqual(self.client.post(url).status_code, 404)

        self.other_reminder.refresh_from_db()
        self.assertFalse(self.other_reminder.is_done)
        self.assertTrue(Reminder.objects.filter(pk=self.other_reminder.pk).exists())

        # The owner can still manage their own reminder.
        edit_url = reverse('reminders:reminder_edit', args=[self.own_due.pk])
        self.assertEqual(self.client.get(edit_url).status_code, 200)
        self.assertEqual(
            self.client.post(edit_url, {
                'message': 'Edited note', 'document': '',
                'remind_on': timezone.localdate().isoformat(),
            }).status_code,
            302,
        )
        self.own_due.refresh_from_db()
        self.assertEqual(self.own_due.message, 'Edited note')

        delete_url = reverse('reminders:reminder_delete', args=[self.own_due.pk])
        self.assertEqual(self.client.get(delete_url).status_code, 200)
        self.assertEqual(self.client.post(delete_url).status_code, 302)
        self.assertFalse(Reminder.objects.filter(pk=self.own_due.pk).exists())

    def test_changing_remind_on_to_future_removes_it_from_current_list(self):
        self.client.force_login(self.staff_a)
        edit_url = reverse('reminders:reminder_edit', args=[self.own_due.pk])
        self.client.post(edit_url, {
            'message': 'Own due task', 'document': '',
            'remind_on': (timezone.localdate() + timedelta(days=2)).isoformat(),
        })
        self.assertEqual(get_current_reminder_count(self.staff_a), 5)
        response = self.client.get(reverse('reminders:reminder_list'))
        self.assertNotContains(response, 'Own due task')

    def test_anonymous_user_is_redirected_from_reminders_page(self):
        response = self.client.get(reverse('reminders:reminder_list'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response.url)
