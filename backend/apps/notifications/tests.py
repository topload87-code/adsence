from django.test import TestCase
from django.db import transaction
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.notifications.models import Notification
from apps.notifications.services import create_notification


class NotificationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='notifications@example.com',
            password='StrongPassphrase#2026',
            first_name='Notify',
            last_name='User',
        )
        self.other = User.objects.create_user(
            email='notifications-other@example.com',
            password='StrongPassphrase#2026',
            first_name='Other',
            last_name='User',
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_duplicate_event_creates_only_one_notification(self):
        first, created = create_notification(
            user=self.user,
            code='withdrawal.paid',
            title='Withdrawal paid',
            message='Settled',
            event_key='withdrawal:test:paid',
        )
        second, duplicate_created = create_notification(
            user=self.user,
            code='withdrawal.paid',
            title='Withdrawal paid',
            message='Settled',
            event_key='withdrawal:test:paid',
        )
        self.assertTrue(created)
        self.assertFalse(duplicate_created)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(Notification.objects.filter(user=self.user, event_key='withdrawal:test:paid').count(), 1)

    def test_users_cannot_read_other_users_notifications(self):
        notification = Notification.objects.create(
            user=self.other,
            code='private.event',
            title='Private',
            message='Private',
        )
        response = self.client.post(f'/api/v1/notifications/{notification.pk}/read/')
        self.assertEqual(response.status_code, 404)

    def test_read_unread_operations_work(self):
        notification, _ = create_notification(
            user=self.user,
            code='ticket.reply',
            title='Support reply',
            message='A reply was posted.',
            event_key='ticket:test:reply',
        )
        listed = self.client.get('/api/v1/notifications/')
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.data['results'][0]['id'], str(notification.pk))
        marked = self.client.post(f'/api/v1/notifications/{notification.pk}/read/')
        self.assertEqual(marked.status_code, 200)
        notification.refresh_from_db()
        self.assertIsNotNone(notification.read_at)

    def test_rolled_back_event_does_not_create_success_notification(self):
        event_key = 'withdrawal:test:rolled-back'
        try:
            with transaction.atomic():
                create_notification(
                    user=self.user,
                    code='withdrawal.paid',
                    title='Withdrawal paid',
                    message='Settled',
                    event_key=event_key,
                )
                raise RuntimeError('simulate a rolled-back settlement')
        except RuntimeError:
            pass

        self.assertFalse(Notification.objects.filter(user=self.user, event_key=event_key).exists())
