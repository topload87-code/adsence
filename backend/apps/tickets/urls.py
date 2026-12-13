from django.urls import path

from apps.tickets.views import (
    TicketAttachmentDownloadView,
    TicketAttachmentUploadView,
    TicketDetailView,
    TicketListCreateView,
    TicketMessageCreateView,
)

urlpatterns = [
    path('tickets/', TicketListCreateView.as_view(), name='ticket-list-create'),
    path('tickets/<uuid:ticket_id>/', TicketDetailView.as_view(), name='ticket-detail'),
    path('tickets/<uuid:ticket_id>/messages/', TicketMessageCreateView.as_view(), name='ticket-message-create'),
    path('tickets/<uuid:ticket_id>/attachments/', TicketAttachmentUploadView.as_view(), name='ticket-attachment-upload'),
    path('ticket-attachments/<uuid:attachment_id>/download/', TicketAttachmentDownloadView.as_view(), name='ticket-attachment-download'),
]
