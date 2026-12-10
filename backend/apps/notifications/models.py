import uuid

from django.conf import settings
from django.db import models


class Notification(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications')
    code = models.CharField(max_length=80)
    title = models.CharField(max_length=180)
    message = models.TextField(max_length=2000)
    data = models.JSONField(default=dict, blank=True)
    event_key = models.CharField(max_length=120, null=True, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['user', 'read_at', 'created_at'])]
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'event_key'],
                condition=~models.Q(event_key='') & models.Q(event_key__isnull=False),
                name='notifications_unique_user_event',
            ),
        ]
