import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone


class RuleVersion(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    key = models.CharField(max_length=100, db_index=True)
    scope = models.CharField(max_length=64, default='global')
    currency = models.CharField(max_length=3, blank=True)
    version = models.PositiveIntegerField()
    value = models.JSONField()
    effective_from = models.DateTimeField(default=timezone.now)
    effective_to = models.DateTimeField(null=True, blank=True)
    active = models.BooleanField(default=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='business_rule_changes',
    )
    change_reason = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['key', 'scope', 'currency', '-version']
        constraints = [
            models.UniqueConstraint(
                fields=['key', 'scope', 'currency', 'version'],
                name='business_rule_version_scope_unique',
            ),
            models.CheckConstraint(
                condition=Q(effective_to__isnull=True) | Q(effective_to__gt=models.F('effective_from')),
                name='business_rule_valid_period',
            ),
        ]
        permissions = [
            ('view_business_rules', 'Can view business rules'),
            ('manage_business_rules', 'Can create business rule versions'),
        ]

    def clean(self):
        if not self.key or not self.key.replace('.', '').replace('_', '').isalnum():
            raise ValidationError({'key': 'Use a dotted alphanumeric rule key.'})
        if self.currency and (len(self.currency) != 3 or not self.currency.isalpha()):
            raise ValidationError({'currency': 'Currency must be a three-letter code.'})
        if not self.change_reason.strip():
            raise ValidationError({'change_reason': 'An audit reason is required.'})

    def save(self, *args, **kwargs):
        if self.pk and RuleVersion.objects.filter(pk=self.pk).exists():
            raise ValidationError('Rule versions are immutable; create a new version instead.')
        self.currency = self.currency.upper()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Rule versions cannot be deleted.')
