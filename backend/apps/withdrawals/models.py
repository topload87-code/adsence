import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower


class WithdrawalRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending review'
        APPROVED = 'approved', 'Approved'
        PROCESSING = 'processing', 'Processing'
        REJECTED = 'rejected', 'Rejected'
        FAILED = 'failed', 'Failed'
        PAID = 'paid', 'Paid'
        CANCELLED = 'cancelled', 'Cancelled'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='withdrawal_requests')
    provider = models.ForeignKey('payment_providers.PaymentProvider', on_delete=models.PROTECT, null=True, blank=True, related_name='withdrawals')
    amount = models.DecimalField(max_digits=21, decimal_places=9)
    fee_amount = models.DecimalField(max_digits=21, decimal_places=9, default=0)
    net_amount = models.DecimalField(max_digits=21, decimal_places=9)
    currency = models.CharField(max_length=3)
    network = models.CharField(max_length=64, blank=True)
    payout_currency = models.CharField(max_length=10, blank=True)
    payout_amount = models.DecimalField(max_digits=30, decimal_places=12, null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    idempotency = models.ForeignKey('wallet.IdempotencyRecord', on_delete=models.PROTECT, related_name='withdrawals')
    payout_destination_encrypted = models.TextField()
    fee_rule_snapshot = models.JSONField(default=dict)
    reservation_journal = models.ForeignKey('wallet.LedgerJournal', on_delete=models.PROTECT, null=True, blank=True, related_name='reserved_withdrawals')
    treasury_reservation_journal = models.ForeignKey('wallet.LedgerJournal', on_delete=models.PROTECT, null=True, blank=True, related_name='reserved_treasury_withdrawals')
    settlement_journal = models.ForeignKey('wallet.LedgerJournal', on_delete=models.PROTECT, null=True, blank=True, related_name='settled_withdrawals')
    submitted_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='reviewed_withdrawals')
    rejection_reason = models.CharField(max_length=500, blank=True)
    payout_reference = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ['-submitted_at']
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name='withdrawal_amount_positive'),
            models.CheckConstraint(condition=Q(fee_amount__gte=0), name='withdrawal_fee_nonnegative'),
            models.CheckConstraint(condition=Q(net_amount__gte=0), name='withdrawal_net_nonnegative'),
            models.CheckConstraint(
                condition=Q(amount=models.F('fee_amount') + models.F('net_amount')),
                name='withdrawal_amount_fee_net_consistent',
            ),
            models.UniqueConstraint(
                Lower('payout_reference'),
                condition=~Q(payout_reference=''),
                name='withdrawal_payout_reference_ci_unique',
            ),
        ]
        indexes = [models.Index(fields=['user', 'submitted_at']), models.Index(fields=['status', 'submitted_at'])]
        permissions = [
            ('review_withdrawalrequest', 'Can review withdrawal requests'),
            ('pay_withdrawalrequest', 'Can settle approved withdrawal requests'),
        ]

    def clean(self):
        if self.status == self.Status.REJECTED and not self.rejection_reason.strip():
            raise ValidationError({'rejection_reason': 'A rejection reason is required.'})

    def save(self, *args, **kwargs):
        self.currency = self.currency.upper()
        super().save(*args, **kwargs)


class WithdrawalSettlementEvidence(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    withdrawal = models.OneToOneField(
        WithdrawalRequest,
        on_delete=models.PROTECT,
        related_name='settlement_evidence',
    )
    payout_reference = models.CharField(max_length=200)
    paid_amount = models.DecimalField(max_digits=30, decimal_places=12)
    currency = models.CharField(max_length=10)
    destination_mask = models.CharField(max_length=500)
    executed_at = models.DateTimeField()
    administrator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='withdrawal_settlements',
    )
    external_execution_confirmed = models.BooleanField(default=False)
    supporting_reference = models.CharField(max_length=500, blank=True)
    receipt = models.FileField(upload_to='withdrawal-settlement-receipts/', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
