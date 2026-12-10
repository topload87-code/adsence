from django.http import Http404
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.pagination import StandardPagination
from apps.notifications.models import Notification


def _notification_data(notification):
    return {
        'id': str(notification.pk),
        'code': notification.code,
        'title': notification.title,
        'message': notification.message,
        'data': notification.data,
        'read_at': notification.read_at,
        'created_at': notification.created_at,
    }


class NotificationListView(APIView):
    def get(self, request):
        items = Notification.objects.filter(user=request.user).order_by('-created_at')
        paginator = StandardPagination()
        page = paginator.paginate_queryset(items, request, view=self)
        return paginator.get_paginated_response([_notification_data(item) for item in page])


class NotificationMarkReadView(APIView):
    def post(self, request, notification_id):
        notification = Notification.objects.filter(pk=notification_id, user=request.user).first()
        if notification is None:
            raise Http404
        if notification.read_at is None:
            notification.read_at = timezone.now()
            notification.save(update_fields=['read_at'])
        return Response(_notification_data(notification))
