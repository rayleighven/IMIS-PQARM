from datetime import timedelta
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from announcements.models import Announcement
from auditlog.models import ActivityLog
from auditlog.services import log_action
from documents.models import Document
from reminders.services import get_reminders_for

User = get_user_model()


@override_settings(ROOT_URLCONF='records_system.test_urls')
class DashboardTestBase(TestCase):
    """Shared office fixture: accessible, manager-only and hidden documents."""

    def setUp(self):
        now = timezone.now()
        self.today = timezone.localdate()

        self.head = User.objects.create_user(
            username='dash_head', password='Password123!',
            role=User.ROLE_HEAD, privacy_accepted_at=now,
        )
        self.secretary = User.objects.create_user(
            username='dash_secretary', password='Password123!',
            role=User.ROLE_SECRETARY, privacy_accepted_at=now,
        )
        self.staff_a = User.objects.create_user(
            username='dash_staff_a', password='Password123!',
            role=User.ROLE_STAFF, privacy_accepted_at=now,
        )
        self.staff_b = User.objects.create_user(
            username='dash_staff_b', password='Password123!',
            role=User.ROLE_STAFF, privacy_accepted_at=now,
        )

        # Staff A: one current incoming, one current open/overdue assignment.
        self.a_incoming = Document.objects.create(
            reference_number='DOC-2026-7001', title='Current Incoming Letter',
            direction=Document.DIR_INCOMING, party='Supplier',
            date_received_sent=self.today, status=Document.STATUS_RECEIVED,
            created_by=self.staff_a,
        )
        self.a_open = Document.objects.create(
            reference_number='DOC-2026-7002', title='Current Open Assignment',
            direction=Document.DIR_OUTGOING, party='Agency',
            date_received_sent=self.today, status=Document.STATUS_IN_PROGRESS,
            due_date=self.today - timedelta(days=2),
            assigned_to=self.staff_a, created_by=self.head,
        )
        # Staff A historical records, outside the current month.
        self.a_old_completed = Document.objects.create(
            reference_number='DOC-2026-7003', title='Old Completed Record',
            direction=Document.DIR_INCOMING, party='Office',
            date_received_sent=self.today - timedelta(days=60),
            status=Document.STATUS_COMPLETED, created_by=self.staff_a,
        )
        self.a_old_overdue = Document.objects.create(
            reference_number='DOC-2026-7004', title='Old Overdue Record',
            direction=Document.DIR_OUTGOING, party='Office',
            date_received_sent=self.today - timedelta(days=60),
            status=Document.STATUS_IN_PROGRESS,
            due_date=self.today - timedelta(days=10),
            assigned_to=self.staff_a, created_by=self.head,
        )
        # Hidden from every dashboard and list.
        self.deleted = Document.objects.create(
            reference_number='DOC-2026-7005', title='Deleted Record',
            direction=Document.DIR_INCOMING, party='Office',
            date_received_sent=self.today, status=Document.STATUS_RECEIVED,
            is_deleted=True, created_by=self.staff_a,
        )
        # Staff B's private current record, visible to managers only.
        self.b_completed = Document.objects.create(
            reference_number='DOC-2026-7006', title='Staff B Completed Memo',
            direction=Document.DIR_OUTGOING, party='Office',
            date_received_sent=self.today, status=Document.STATUS_COMPLETED,
            assigned_to=self.staff_b, created_by=self.staff_b,
        )
        # A record old enough to distinguish "this year" from "all time".
        self.ancient = Document.objects.create(
            reference_number='DOC-2024-7007', title='Two Year Old Record',
            direction=Document.DIR_INCOMING, party='Archive',
            date_received_sent=self.today - timedelta(days=800),
            status=Document.STATUS_COMPLETED, created_by=self.head,
        )

        self.pinned_announcement = Announcement.objects.create(
            title='Pinned Office Notice', body='Pinned body.',
            pinned=True, created_by=self.head,
        )
        self.regular_announcement = Announcement.objects.create(
            title='Regular Office Notice', body='Regular body.',
            created_by=self.secretary,
        )
        Announcement.objects.create(
            title='Expired Notice', body='Old body.',
            expires_at=now - timedelta(hours=1), created_by=self.head,
        )
        Announcement.objects.create(
            title='Archived Notice', body='Hidden body.',
            is_archived=True, created_by=self.head,
        )

        log_action(self.head, ActivityLog.ACTION_USER_CREATE, self.staff_a, 'Created staff A.')
        log_action(self.staff_a, ActivityLog.ACTION_LOGIN, self.staff_a, 'Signed in.')

    def cards(self, response):
        return {card['key']: card for card in response.context['summary_cards']}


class DashboardAccessAndRoleTests(DashboardTestBase):
    """Anonymous access, default range, and staff vs manager panels."""

    def test_anonymous_users_are_sent_to_login(self):
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response.url)

    def test_default_range_is_this_month(self):
        self.client.force_login(self.secretary)
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['selected_range'], 'month')
        self.assertEqual(response.context['selected_range_label'], 'This Month')
        self.assertIsNotNone(response.context['range_start'])
        self.assertContains(response, '?range=week')
        self.assertContains(response, '?range=all')

    def test_staff_sees_only_accessible_documents_and_no_manager_panels(self):
        self.client.force_login(self.staff_a)
        response = self.client.get(reverse('home'))
        cards = self.cards(response)

        self.assertEqual(cards['total']['value'], 2)
        self.assertEqual(cards['incoming']['value'], 1)
        self.assertEqual(cards['outgoing']['value'], 1)
        self.assertEqual(cards['processing']['value'], 1)
        self.assertEqual(cards['completed']['value'], 0)
        self.assertEqual(cards['overdue']['value'], 2)  # inclusive of old overdue

        self.assertEqual(len(response.context['recent_documents']), 4)
        self.assertNotIn(self.deleted, response.context['recent_documents'])
        self.assertNotIn(self.b_completed, response.context['recent_documents'])

        self.assertFalse(response.context['is_manager'])
        self.assertEqual(response.context['workload'], [])
        self.assertEqual(response.context['recent_activity'], [])
        self.assertNotContains(response, 'Workload per staff')
        self.assertNotContains(response, 'Recent activity')
        self.assertContains(response, 'Latest announcements')
        self.assertContains(response, 'Reminders')

    def test_secretary_sees_office_wide_numbers_and_manager_panels(self):
        self.client.force_login(self.secretary)
        response = self.client.get(reverse('home'))
        cards = self.cards(response)

        # Current month for all active documents: A incoming, A open, B completed.
        self.assertEqual(cards['total']['value'], 3)
        self.assertEqual(cards['incoming']['value'], 1)
        self.assertEqual(cards['outgoing']['value'], 2)
        self.assertEqual(cards['processing']['value'], 1)
        self.assertEqual(cards['completed']['value'], 1)
        self.assertEqual(cards['overdue']['value'], 2)

        self.assertTrue(response.context['is_manager'])
        self.assertContains(response, 'Workload per staff')
        self.assertContains(response, 'Recent activity')

        workload = {person.username: person.open_documents for person in response.context['workload']}
        self.assertEqual(workload, {'dash_staff_a': 2})

    def test_latest_announcements_are_active_pinned_first_and_limited_to_five(self):
        for index in range(5):
            Announcement.objects.create(
                title=f'Extra Notice {index}', body='Body.', created_by=self.head,
            )
        self.client.force_login(self.staff_a)
        response = self.client.get(reverse('home'))
        announcements = response.context['latest_announcements']

        self.assertEqual(len(announcements), 5)
        self.assertEqual(announcements[0], self.pinned_announcement)
        self.assertNotIn('Expired Notice', [item.title for item in announcements])
        self.assertNotIn('Archived Notice', [item.title for item in announcements])

    def test_reminders_panel_uses_live_automatic_reminders(self):
        self.client.force_login(self.staff_a)
        response = self.client.get(reverse('home'))
        expected = get_reminders_for(self.staff_a)

        self.assertEqual(response.context['dashboard_reminder_count'], len(expected))
        self.assertEqual(len(response.context['reminders']), len(expected))
        kinds = {item['kind'] for item in response.context['reminders']}
        self.assertEqual(kinds, {'overdue', 'assigned', 'unread'})
        for item in response.context['reminders']:
            self.assertTrue(item['url'].startswith('/documents/') or item['url'].startswith('/announcements/'))


class DashboardDateRangeTests(DashboardTestBase):
    """Range filtering, all-time handling and the always-current overdue card."""

    def test_each_range_changes_totals_and_links(self):
        self.client.force_login(self.secretary)

        week = self.client.get(reverse('home'), {'range': 'week'})
        self.assertEqual(self.cards(week)['total']['value'], 3)
        self.assertIsNotNone(week.context['range_start'])

        year = self.client.get(reverse('home'), {'range': 'year'})
        self.assertEqual(self.cards(year)['total']['value'], 5)  # + 60-day-old records

        all_time = self.client.get(reverse('home'), {'range': 'all'})
        self.assertEqual(self.cards(all_time)['total']['value'], 6)  # + 800-day-old record
        self.assertIsNone(all_time.context['range_start'])
        self.assertIsNone(all_time.context['range_end'])
        self.assertContains(all_time, 'Showing all records')

    def test_invalid_range_falls_back_to_this_month(self):
        self.client.force_login(self.staff_a)
        response = self.client.get(reverse('home'), {'range': 'nonsense'})
        self.assertEqual(response.context['selected_range'], 'month')

    def test_overdue_is_never_limited_by_the_selected_range(self):
        self.client.force_login(self.staff_a)
        week = self.client.get(reverse('home'), {'range': 'week'})
        all_time = self.client.get(reverse('home'), {'range': 'all'})

        self.assertEqual(self.cards(week)['overdue']['value'], 2)
        self.assertEqual(self.cards(all_time)['overdue']['value'], 2)

        overdue_url = self.cards(week)['overdue']['url']
        query = parse_qs(urlparse(overdue_url).query)
        self.assertEqual(query, {'overdue': ['1']})
        self.assertNotIn('date_from', query)
        self.assertNotIn('date_to', query)

    def test_summary_card_links_match_the_documents_list(self):
        self.client.force_login(self.secretary)
        response = self.client.get(reverse('home'))

        for key, card in self.cards(response).items():
            with self.subTest(card=key):
                list_response = self.client.get(card['url'])
                self.assertEqual(list_response.status_code, 200)
                self.assertEqual(len(list_response.context['documents']), card['value'])

    def test_non_overdue_card_links_carry_the_same_date_bounds(self):
        self.client.force_login(self.staff_a)
        response = self.client.get(reverse('home'), {'range': 'month'})
        card = self.cards(response)['total']

        query = parse_qs(urlparse(card['url']).query)
        self.assertEqual(query['date_from'], [response.context['range_start'].isoformat()])
        self.assertEqual(query['date_to'], [response.context['range_end'].isoformat()])


class DashboardReminderFeedTests(DashboardTestBase):
    """The 60-second refresh endpoint returns the same live calculations."""

    def test_feed_returns_count_and_links_for_the_signed_in_user(self):
        self.client.force_login(self.staff_a)
        response = self.client.get(reverse('reminders:reminder_feed'))
        self.assertEqual(response.status_code, 200)

        payload = response.json()
        expected = get_reminders_for(self.staff_a)
        self.assertEqual(payload['count'], len(expected))
        self.assertEqual(len(payload['items']), len(expected))
        self.assertEqual(
            {item['kind'] for item in payload['items']},
            {'overdue', 'assigned', 'unread'},
        )
        for item in payload['items']:
            self.assertIn('title', item)
            self.assertIn('url', item)
            self.assertIn('label', item)
            if item['due_on'] is not None:
                self.assertIsInstance(item['due_on'], str)

    def test_feed_requires_authentication(self):
        response = self.client.get(reverse('reminders:reminder_feed'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response.url)

    def test_staff_and_secretary_receive_different_feed_counts(self):
        self.client.force_login(self.staff_a)
        staff_count = self.client.get(reverse('reminders:reminder_feed')).json()['count']

        self.client.force_login(self.secretary)
        secretary_count = self.client.get(reverse('reminders:reminder_feed')).json()['count']

        self.assertNotEqual(staff_count, secretary_count)


class DashboardOfflineTests(DashboardTestBase):
    """Charts and layout use bundled assets only."""

    def test_dashboard_uses_local_chart_asset_and_renders_chart_data(self):
        self.client.force_login(self.staff_a)
        response = self.client.get(reverse('home'))

        # Static files are served with content hashes in test/production storage.
        self.assertContains(response, 'vendor/chart.umd.min.')
        self.assertContains(response, 'id="statusChart"')
        self.assertContains(response, 'id="directionChart"')
        self.assertContains(response, 'dashboard-status-values')
        self.assertContains(response, 'dashboard-direction-labels')
        self.assertNotContains(response, 'cdn.jsdelivr.net')
        self.assertNotContains(response, 'unpkg.com')

    def test_direction_chart_covers_twelve_months(self):
        self.client.force_login(self.secretary)
        response = self.client.get(reverse('home'))

        self.assertEqual(len(response.context['direction_labels']), 12)
        self.assertEqual(len(response.context['incoming_values']), 12)
        self.assertEqual(len(response.context['outgoing_values']), 12)
        self.assertGreaterEqual(sum(response.context['incoming_values']), 1)
        self.assertGreaterEqual(sum(response.context['outgoing_values']), 1)
