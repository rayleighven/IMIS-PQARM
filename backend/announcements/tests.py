from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Announcement, AnnouncementRead

User = get_user_model()


class AnnouncementModelTests(TestCase):
    """Active filtering, ordering and the one-read-per-user rule."""

    def setUp(self):
        now = timezone.now()
        self.head = User.objects.create_user(
            username='ann_head', password='Password123!',
            role=User.ROLE_HEAD, privacy_accepted_at=now,
        )
        self.notice = Announcement.objects.create(
            title='Regular Notice', body='Body', created_by=self.head,
        )
        self.pinned = Announcement.objects.create(
            title='Pinned Notice', body='Body', pinned=True, created_by=self.head,
        )
        self.expired = Announcement.objects.create(
            title='Expired Notice', body='Body',
            expires_at=now - timedelta(hours=1), created_by=self.head,
        )
        self.archived = Announcement.objects.create(
            title='Archived Notice', body='Body', is_archived=True, created_by=self.head,
        )

    def test_active_excludes_expired_and_archived_and_sorts_pinned_first(self):
        titles = list(Announcement.objects.active().values_list('title', flat=True))
        self.assertEqual(titles, ['Pinned Notice', 'Regular Notice'])
        self.assertEqual(
            list(Announcement.objects.archived().values_list('title', flat=True)),
            ['Archived Notice'],
        )

    def test_is_expired_property_and_no_expiry(self):
        self.assertTrue(self.expired.is_expired)
        self.assertFalse(self.notice.is_expired)
        self.assertFalse(self.pinned.is_expired)

    def test_read_is_unique_per_announcement_and_user(self):
        AnnouncementRead.objects.create(announcement=self.notice, user=self.head)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AnnouncementRead.objects.create(announcement=self.notice, user=self.head)
        self.assertEqual(self.notice.reads.count(), 1)

    def test_mark_read_for_is_idempotent(self):
        first = self.notice.mark_read_for(self.head)
        second = self.notice.mark_read_for(self.head)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(self.notice.reads.count(), 1)
        self.assertIsNotNone(first.read_at)


class AnnouncementPermissionTests(TestCase):
    """Server-side role checks: only head/secretary may manage announcements."""

    def setUp(self):
        now = timezone.now()
        self.head = User.objects.create_user(
            username='head_user', password='Password123!',
            role=User.ROLE_HEAD, privacy_accepted_at=now,
        )
        self.secretary = User.objects.create_user(
            username='secretary_user', password='Password123!',
            role=User.ROLE_SECRETARY, privacy_accepted_at=now,
        )
        self.staff = User.objects.create_user(
            username='staff_user', password='Password123!',
            role=User.ROLE_STAFF, privacy_accepted_at=now,
        )
        self.notice = Announcement.objects.create(
            title='Original Title', body='Original body', created_by=self.head,
        )
        self.future_expiry = (now + timedelta(days=3)).strftime('%Y-%m-%dT%H:%M')

    def publish_data(self, title='Published Notice'):
        return {
            'title': title,
            'body': 'Published directly, no approval needed.',
            'pinned': 'on',
            'expires_at': self.future_expiry,
        }

    def test_staff_cannot_create_or_edit(self):
        self.client.force_login(self.staff)
        create_url = reverse('announcements:announcement_create')
        edit_url = reverse('announcements:announcement_edit', args=[self.notice.pk])

        for method_url in [create_url, edit_url]:
            self.assertEqual(self.client.get(method_url).status_code, 403)

        self.assertEqual(self.client.post(create_url, self.publish_data()).status_code, 403)
        self.assertEqual(
            self.client.post(edit_url, self.publish_data(title='Hacked Title')).status_code,
            403,
        )
        self.assertFalse(Announcement.objects.filter(title='Published Notice').exists())
        self.notice.refresh_from_db()
        self.assertEqual(self.notice.title, 'Original Title')

    def test_head_and_secretary_publish_edit_pin_and_set_expiry(self):
        for index, manager in enumerate([self.head, self.secretary]):
            self.client.force_login(manager)
            title = f'Published Notice {index}'
            response = self.client.post(
                reverse('announcements:announcement_create'), self.publish_data(title),
                follow=True,
            )
            self.assertEqual(response.status_code, 200)

            published = Announcement.objects.get(title=title)
            self.assertEqual(published.created_by, manager)
            self.assertTrue(published.pinned)
            self.assertIsNotNone(published.expires_at)
            self.assertContains(response, title)  # live immediately, no approval step

            edit_url = reverse('announcements:announcement_edit', args=[published.pk])
            self.assertEqual(self.client.get(edit_url).status_code, 200)
            update = self.client.post(edit_url, {
                'title': f'Edited Notice {index}',
                'body': 'Updated body',
            })
            self.assertEqual(update.status_code, 302)
            published.refresh_from_db()
            self.assertEqual(published.title, f'Edited Notice {index}')
            self.assertEqual(published.body, 'Updated body')
            self.assertFalse(published.pinned)
            self.assertIsNone(published.expires_at)

    def test_staff_cannot_archive_or_view_management_pages(self):
        self.client.force_login(self.staff)
        self.assertEqual(
            self.client.post(
                reverse('announcements:announcement_archive', args=[self.notice.pk]),
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse('announcements:announcement_archived_list')).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse('announcements:announcement_readers', args=[self.notice.pk])).status_code,
            403,
        )
        self.notice.refresh_from_db()
        self.assertFalse(self.notice.is_archived)

    def test_only_director_can_archive_and_unarchive(self):
        self.client.force_login(self.secretary)
        archive_url = reverse('announcements:announcement_archive', args=[self.notice.pk])
        self.assertEqual(self.client.post(archive_url).status_code, 403)
        self.client.force_login(self.head)
        self.assertEqual(self.client.get(archive_url).status_code, 405)  # post only
        self.assertEqual(self.client.post(archive_url).status_code, 302)

        self.notice.refresh_from_db()
        self.assertTrue(self.notice.is_archived)
        list_response = self.client.get(reverse('announcements:announcement_list'))
        self.assertEqual(list(list_response.context['announcements']), [])
        archived_response = self.client.get(reverse('announcements:announcement_archived_list'))
        self.assertContains(archived_response, 'Original Title')

        self.client.force_login(self.head)
        unarchive_url = reverse('announcements:announcement_unarchive', args=[self.notice.pk])
        self.assertEqual(self.client.post(unarchive_url).status_code, 302)
        self.notice.refresh_from_db()
        self.assertFalse(self.notice.is_archived)
        self.assertContains(
            self.client.get(reverse('announcements:announcement_list')), 'Original Title',
        )

    def test_anonymous_users_are_redirected_to_login(self):
        for name in ['announcement_list', 'announcement_create', 'announcement_archived_list']:
            response = self.client.get(reverse(f'announcements:{name}'))
            self.assertEqual(response.status_code, 302)
            self.assertIn('/accounts/login/', response.url)


class AnnouncementVisibilityAndReadTests(TestCase):
    """Active list visibility, unread badges, read receipts and readers view."""

    def setUp(self):
        now = timezone.now()
        self.head = User.objects.create_user(
            username='vis_head', password='Password123!',
            role=User.ROLE_HEAD, privacy_accepted_at=now,
        )
        self.secretary = User.objects.create_user(
            username='vis_secretary', password='Password123!',
            role=User.ROLE_SECRETARY, privacy_accepted_at=now,
        )
        self.staff = User.objects.create_user(
            username='vis_staff', password='Password123!',
            role=User.ROLE_STAFF, privacy_accepted_at=now,
        )
        self.pinned = Announcement.objects.create(
            title='Pinned Notice', body='Pinned body', pinned=True, created_by=self.head,
        )
        self.regular = Announcement.objects.create(
            title='Regular Notice', body='Regular body', created_by=self.secretary,
        )
        self.expired = Announcement.objects.create(
            title='Expired Notice', body='Old body',
            expires_at=now - timedelta(minutes=5), created_by=self.head,
        )
        self.archived = Announcement.objects.create(
            title='Archived Notice', body='Hidden body',
            is_archived=True, created_by=self.head,
        )

    def test_all_users_see_only_active_announcements_pinned_first(self):
        for user in [self.head, self.secretary, self.staff]:
            self.client.force_login(user)
            response = self.client.get(reverse('announcements:announcement_list'))
            self.assertEqual(response.status_code, 200)
            titles = [a.title for a in response.context['announcements']]
            self.assertEqual(titles, ['Pinned Notice', 'Regular Notice'])
            self.assertNotContains(response, 'Expired Notice')
            self.assertNotContains(response, 'Archived Notice')

    def test_staff_cannot_open_expired_or_archived_by_url(self):
        self.client.force_login(self.staff)
        self.assertEqual(
            self.client.get(reverse('announcements:announcement_detail', args=[self.expired.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse('announcements:announcement_detail', args=[self.archived.pk])).status_code,
            404,
        )
        # Managers may still inspect old notices.
        self.client.force_login(self.head)
        self.assertEqual(
            self.client.get(reverse('announcements:announcement_detail', args=[self.archived.pk])).status_code,
            200,
        )

    def test_unread_marker_changes_after_opening(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse('announcements:announcement_list'))
        self.assertTrue(all(not a.is_read for a in response.context['announcements']))
        self.assertContains(response, 'Unread')

        detail_url = reverse('announcements:announcement_detail', args=[self.pinned.pk])
        detail_response = self.client.get(detail_url)
        self.assertEqual(detail_response.status_code, 200)
        self.assertContains(detail_response, 'You marked this as read')

        response = self.client.get(reverse('announcements:announcement_list'))
        states = {a.title: a.is_read for a in response.context['announcements']}
        self.assertEqual(states, {'Pinned Notice': True, 'Regular Notice': False})
        self.assertEqual(response.context['unread_count'], 1)

    def test_opening_creates_one_read_receipt_per_user(self):
        detail_url = reverse('announcements:announcement_detail', args=[self.regular.pk])
        self.client.force_login(self.staff)
        self.client.get(detail_url)
        self.client.get(detail_url)  # repeat view must not duplicate the row
        self.assertEqual(self.regular.reads.count(), 1)

        read = AnnouncementRead.objects.get(announcement=self.regular, user=self.staff)
        self.assertIsNotNone(read.read_at)

        self.client.force_login(self.secretary)
        self.client.get(detail_url)
        self.assertEqual(self.regular.reads.count(), 2)
        self.assertTrue(self.regular.reads.filter(user=self.secretary).exists())

    def test_readers_page_is_manager_only_and_lists_readers(self):
        self.client.force_login(self.staff)
        self.client.get(reverse('announcements:announcement_detail', args=[self.regular.pk]))

        readers_url = reverse('announcements:announcement_readers', args=[self.regular.pk])
        self.client.force_login(self.secretary)
        self.assertEqual(self.client.get(readers_url).status_code, 403)
        self.client.force_login(self.head)
        response = self.client.get(readers_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'vis_staff')
        self.assertEqual(len(response.context['readers']), 1)
        self.assertEqual(response.context['total_users'], 3)

        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(readers_url).status_code, 403)
