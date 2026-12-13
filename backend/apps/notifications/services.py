from django.db import IntegrityError, transaction

from apps.notifications.models import Notification


@transaction.atomic
def create_notification(*, user, code, title, message, event_key=None, data=None):
    if event_key:
        notification, created = Notification.objects.get_or_create(
            user=user,
            event_key=event_key,
            defaults={
                'code': code,
                'title': title,
                'message': message,
                'data': data or {},
            },
        )
        return notification, created
    return Notification.objects.create(
        user=user,
        code=code,
        title=title,
        message=message,
        data=data or {},
    ), True
