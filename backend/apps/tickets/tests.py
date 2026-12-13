from django.test import TestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.tickets.models import Ticket, TicketMessage


class TicketApiWorkflowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='ticket-owner@example.com',
            password='StrongPassphrase#2026',
            first_name='Ticket',
            last_name='Owner',
        )
        self.other = User.objects.create_user(
            email='ticket-other@example.com',
            password='StrongPassphrase#2026',
            first_name='Other',
            last_name='User',
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_ticket_creation_reply_and_detail_are_persisted(self):
        created = self.client.post(
            '/api/v1/tickets/',
            {
                'subject': 'Account question',
                'priority': 'medium',
                'message': 'Please help me review this account question.',
            },
            format='json',
        )
        self.assertEqual(created.status_code, 201)
        ticket_id = created.data['id']
        self.assertEqual(Ticket.objects.get(pk=ticket_id).user, self.user)
        self.assertEqual(TicketMessage.objects.filter(ticket_id=ticket_id).count(), 1)

        reply = self.client.post(
            f'/api/v1/tickets/{ticket_id}/messages/',
            {'message': 'Here is an additional detail for support.'},
            format='json',
        )
        self.assertEqual(reply.status_code, 201)
        detail = self.client.get(f'/api/v1/tickets/{ticket_id}/')
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(len(detail.data['messages']), 2)

    def test_ticket_detail_is_not_visible_to_another_user(self):
        ticket = Ticket.objects.create(user=self.other, subject='Private ticket')
        response = self.client.get(f'/api/v1/tickets/{ticket.pk}/')
        self.assertEqual(response.status_code, 404)

    def test_attachment_upload_requires_a_selected_file(self):
        ticket = Ticket.objects.create(user=self.user, subject='Upload configuration')

        response = self.client.post(
            f'/api/v1/tickets/{ticket.pk}/attachments/',
            {},
            format='multipart',
        )

        self.assertEqual(response.status_code, 400)

    def test_valid_attachment_upload_and_owner_download(self):
        ticket = Ticket.objects.create(user=self.user, subject='Safe attachment')
        upload = SimpleUploadedFile(
            'receipt.txt',
            b'UTF-8 controlled ticket attachment',
            content_type='text/plain',
        )
        uploaded = self.client.post(
            f'/api/v1/tickets/{ticket.pk}/attachments/',
            {'file': upload},
            format='multipart',
        )
        self.assertEqual(uploaded.status_code, 201, uploaded.data)
        downloaded = self.client.get(
            f'/api/v1/ticket-attachments/{uploaded.data["id"]}/download/'
        )
        self.assertEqual(downloaded.status_code, 200)

    def test_cross_user_attachment_download_is_hidden(self):
        ticket = Ticket.objects.create(user=self.other, subject='Private attachment')
        message = TicketMessage.objects.create(ticket=ticket, sender=self.other, message='Private')
        from apps.tickets.models import TicketAttachment
        attachment = TicketAttachment.objects.create(
            message=message,
            file=SimpleUploadedFile('private.txt', b'private', content_type='text/plain'),
            original_name='private.txt',
            content_type='text/plain',
            size_bytes=7,
        )
        response = self.client.get(
            f'/api/v1/ticket-attachments/{attachment.pk}/download/'
        )
        self.assertEqual(response.status_code, 404)

    def test_staff_can_read_and_reply_to_a_ticket(self):
        admin = User.objects.create_superuser(
            email='ticket-admin@example.com',
            password='StrongPassphrase#2026',
            first_name='Ticket',
            last_name='Admin',
        )
        ticket = Ticket.objects.create(user=self.user, subject='Need support')
        TicketMessage.objects.create(ticket=ticket, sender=self.user, message='Please help me.')
        self.client.force_authenticate(admin)

        detail = self.client.get(f'/api/v1/admin/tickets/{ticket.pk}/')
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.data['user_email'], self.user.email)
        self.assertEqual(len(detail.data['messages']), 1)

        reply = self.client.post(
            f'/api/v1/admin/tickets/{ticket.pk}/messages/',
            {'message': 'We are reviewing your request.'},
            format='json',
        )

        self.assertEqual(reply.status_code, 201)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.WAITING)
        self.assertTrue(TicketMessage.objects.filter(ticket=ticket, sender=admin, is_internal=False).exists())

    def test_staff_must_reopen_closed_ticket_before_replying(self):
        admin = User.objects.create_superuser(
            email='closed-ticket-admin@example.com',
            password='StrongPassphrase#2026',
            first_name='Ticket',
            last_name='Admin',
        )
        ticket = Ticket.objects.create(user=self.user, subject='Closed ticket', status=Ticket.Status.CLOSED)
        self.client.force_authenticate(admin)

        response = self.client.post(
            f'/api/v1/admin/tickets/{ticket.pk}/messages/',
            {'message': 'Reply should be blocked.'},
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(TicketMessage.objects.filter(ticket=ticket).exists())
