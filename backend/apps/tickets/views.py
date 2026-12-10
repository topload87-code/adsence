from django.db import transaction
from django.http import Http404
from django.http import FileResponse
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import record_event
from apps.common.pagination import StandardPagination
from apps.tickets.models import Ticket, TicketAttachment, TicketMessage


def _ticket_data(ticket, include_messages=False):
    data = {
        'id': str(ticket.pk),
        'subject': ticket.subject,
        'status': ticket.status,
        'priority': ticket.priority,
        'created_at': ticket.created_at,
        'updated_at': ticket.updated_at,
        'closed_at': ticket.closed_at,
    }
    if include_messages:
        data['messages'] = [
            {
                'id': str(message.pk),
                'sender_id': str(message.sender_id),
                'message': message.message,
                'created_at': message.created_at,
                'attachments': [],
            }
            for message in ticket.messages.filter(is_internal=False).select_related('sender')
        ]
    return data


class TicketListCreateView(APIView):
    def get(self, request):
        items = Ticket.objects.filter(user=request.user).order_by('-updated_at')
        paginator = StandardPagination()
        page = paginator.paginate_queryset(items, request, view=self)
        return paginator.get_paginated_response([_ticket_data(item) for item in page])

    @transaction.atomic
    def post(self, request):
        subject = serializers.CharField(max_length=180).run_validation(request.data.get('subject'))
        message = serializers.CharField(max_length=10000, trim_whitespace=True).run_validation(request.data.get('message'))
        priority = request.data.get('priority', Ticket.Priority.NORMAL)
        if priority == 'medium':
            priority = Ticket.Priority.NORMAL
        if priority not in Ticket.Priority.values:
            raise serializers.ValidationError({'priority': 'Choose a supported priority.'})
        ticket = Ticket.objects.create(user=request.user, subject=subject, priority=priority)
        TicketMessage.objects.create(ticket=ticket, sender=request.user, message=message)
        return Response(_ticket_data(ticket, include_messages=True), status=201)


class TicketDetailView(APIView):
    def get(self, request, ticket_id):
        ticket = Ticket.objects.filter(pk=ticket_id, user=request.user).first()
        if ticket is None:
            raise Http404
        return Response(_ticket_data(ticket, include_messages=True))


class TicketMessageCreateView(APIView):
    @transaction.atomic
    def post(self, request, ticket_id):
        ticket = Ticket.objects.select_for_update().filter(pk=ticket_id, user=request.user).first()
        if ticket is None:
            raise Http404
        if ticket.status in {Ticket.Status.RESOLVED, Ticket.Status.CLOSED}:
            raise serializers.ValidationError('This ticket is closed for new messages.')
        message_text = serializers.CharField(max_length=10000, trim_whitespace=True).run_validation(
            request.data.get('message')
        )
        message = TicketMessage.objects.create(ticket=ticket, sender=request.user, message=message_text)
        ticket.status = Ticket.Status.OPEN
        ticket.save(update_fields=['status', 'updated_at'])
        return Response({
            'id': str(message.pk),
            'ticket_id': str(ticket.pk),
            'message': message.message,
            'created_at': message.created_at,
        }, status=201)


class TicketAttachmentUploadView(APIView):
    MAX_SIZE = 5 * 1024 * 1024
    ALLOWED = {
        'image/png': ('png', b'\x89PNG\r\n\x1a\n'),
        'image/jpeg': ('jpg/jpeg', b'\xff\xd8\xff'),
        'application/pdf': ('pdf', b'%PDF-'),
        'text/plain': ('txt', None),
        'application/zip': ('zip', b'PK\x03\x04'),
    }

    @transaction.atomic
    def post(self, request, ticket_id):
        ticket = Ticket.objects.select_for_update().filter(pk=ticket_id, user=request.user).first()
        if ticket is None:
            raise Http404
        uploaded = request.FILES.get('file')
        if uploaded is None:
            raise serializers.ValidationError({'file': 'Select a file to attach.'})
        if uploaded.size > self.MAX_SIZE:
            raise serializers.ValidationError({'file': 'Attachments must be 5 MB or smaller.'})
        content_type = getattr(uploaded, 'content_type', '') or 'application/octet-stream'
        if content_type not in self.ALLOWED:
            raise serializers.ValidationError({'file': 'Only PNG, JPEG, PDF, TXT, and ZIP attachments are accepted.'})
        header = uploaded.read(16)
        uploaded.seek(0)
        signature = self.ALLOWED[content_type][1]
        if signature is not None and not header.startswith(signature):
            raise serializers.ValidationError({'file': 'The file content does not match the declared format.'})
        if content_type == 'text/plain':
            try:
                uploaded.read(self.MAX_SIZE).decode('utf-8')
            except UnicodeDecodeError:
                raise serializers.ValidationError({'file': 'Text attachments must use UTF-8 encoding.'})
            uploaded.seek(0)
        message = ticket.messages.filter(is_internal=False).order_by('-created_at').first()
        if message is None:
            message = TicketMessage.objects.create(ticket=ticket, sender=request.user, message='Attachment upload')
        original_name = uploaded.name.rsplit('/', 1)[-1].rsplit('\\', 1)[-1][:255]
        extension = original_name.rsplit('.', 1)[-1].lower() if '.' in original_name else ''
        allowed_extension = self.ALLOWED[content_type][0]
        if extension not in allowed_extension.split('/'):
            raise serializers.ValidationError({'file': 'The file extension does not match its content type.'})
        attachment = TicketAttachment.objects.create(
            message=message,
            file=uploaded,
            original_name=original_name,
            content_type=content_type,
            size_bytes=uploaded.size,
        )
        record_event(
            action='ticket.attachment_uploaded',
            actor=request.user,
            resource=attachment,
            metadata={'ticket_id': str(ticket.pk), 'original_name': original_name, 'size_bytes': uploaded.size},
        )
        return Response({
            'id': str(attachment.pk),
            'name': attachment.original_name,
            'content_type': attachment.content_type,
            'size_bytes': attachment.size_bytes,
        }, status=201)


class TicketAttachmentDownloadView(APIView):
    def get(self, request, attachment_id):
        attachment = TicketAttachment.objects.select_related(
            'message__ticket',
        ).filter(pk=attachment_id).first()
        if attachment is None:
            raise Http404
        ticket = attachment.message.ticket
        authorized = ticket.user_id == request.user.id
        if not authorized:
            authorized = bool(
                request.user.is_staff
                and request.user.has_perm('tickets.manage_ticket')
            )
        if not authorized:
            raise Http404
        attachment.file.open('rb')
        response = FileResponse(
            attachment.file,
            as_attachment=True,
            filename=attachment.original_name,
            content_type='application/octet-stream',
        )
        response['X-Content-Type-Options'] = 'nosniff'
        response['Content-Disposition'] = f'attachment; filename="{attachment.original_name.replace(chr(34), "")}"'
        return response
