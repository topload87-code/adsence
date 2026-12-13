import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class Commission(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        APPROVED = 'approved', 'Approved'
        PAID = 'paid', 'Paid'
        VOID = 'void', 'Voided'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    beneficiary = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='commissions')
    source_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='commission_sources')
    source_type = models.CharField(max_length=40)
    source_id = models.CharField(max_length=100)
    commission_type = models.CharField(max_length=40)
    rule_version = models.ForeignKey('business_rules.RuleVersion', on_delete=models.PROTECT, related_name='commissions')
    rate_snapshot = models.DecimalField(max_digits=20, decimal_places=8)
    amount = models.DecimalField(max_digits=20, decimal_places=8)
    currency = models.CharField(max_length=3)
    rule_snapshot = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    ledger_journal = models.ForeignKey('wallet.LedgerJournal', on_delete=models.PROTECT, null=True, blank=True, related_name='commissions')
    created_at = models.DateTimeField(auto_now_add=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['beneficiary', 'source_type', 'source_id', 'commission_type'],
                name='commission_source_beneficiary_unique',
            ),
            models.CheckConstraint(condition=Q(amount__gte=0), name='commission_amount_nonnegative'),
            models.CheckConstraint(condition=Q(rate_snapshot__gte=0), name='commission_rate_nonnegative'),
        ]
        indexes = [models.Index(fields=['beneficiary', 'created_at']), models.Index(fields=['status', 'created_at'])]
        permissions = [
            ('approve_commission', 'Can approve commissions'),
            ('pay_commission', 'Can settle approved commissions'),
        ]

    def clean(self):
        super().clean()
        if self.pk:
            previous = Commission.objects.filter(pk=self.pk).first()
            if previous:
                immutable_fields = (
                    'beneficiary_id',
                    'source_user_id',
                    'source_type',
                    'source_id',
                    'commission_type',
                    'rule_version_id',
                    'rate_snapshot',
                    'amount',
                    'currency',
                    'rule_snapshot',
                )
                if any(getattr(previous, field) != getattr(self, field) for field in immutable_fields):
                    raise ValidationError('Commission calculation data is immutable.')
                allowed_transitions = {
                    self.Status.PENDING: {self.Status.PENDING, self.Status.APPROVED, self.Status.VOID},
                    self.Status.APPROVED: {self.Status.APPROVED, self.Status.PAID},
                    self.Status.PAID: {self.Status.PAID},
                    self.Status.VOID: {self.Status.VOID},
                }
                if self.status not in allowed_transitions[previous.status]:
                    raise ValidationError('This commission status transition is not allowed.')

    def save(self, *args, **kwargs):
        self.currency = self.currency.upper()
        self.clean()
        super().save(*args, **kwargs)
