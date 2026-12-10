import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower


class DepositRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'
        CONFIRMED = 'confirmed', 'Confirmed'
        FAILED = 'failed', 'Failed'
        CANCELLED = 'cancelled', 'Cancelled'
        EXPIRED = 'expired', 'Expired'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='deposit_requests')
    provider = models.ForeignKey('payment_providers.PaymentProvider', on_delete=models.PROTECT, null=True, blank=True, related_name='deposits')
    amount = models.DecimalField(max_digits=20, decimal_places=8)
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    public_reference = models.CharField(max_length=64, unique=True)
    provider_reference = models.CharField(max_length=200, null=True, blank=True)
    asset = models.CharField(max_length=16, blank=True)
    network = models.CharField(max_length=64, blank=True)
    wallet_address = models.CharField(max_length=256, blank=True)
    transaction_hash = models.CharField(max_length=200, blank=True)
    rejection_reason = models.CharField(max_length=500, blank=True)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='reviewed_deposits')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rule_snapshot = models.JSONField(default=dict, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    settled_at = models.DateTimeField(null=True, blank=True)
    ledger_journal = models.ForeignKey('wallet.LedgerJournal', on_delete=models.PROTECT, null=True, blank=True, related_name='deposits')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name='deposit_amount_positive'),
            models.UniqueConstraint(fields=['provider', 'provider_reference'], condition=Q(provider_reference__isnull=False), name='deposit_provider_ref_unique'),
            models.UniqueConstraint(
                Lower('transaction_hash'),
                condition=~Q(transaction_hash=''),
                name='deposit_transaction_hash_ci_unique',
            ),
            models.CheckConstraint(
                condition=(
                    Q(status__in=['confirmed', 'approved'], settled_at__isnull=False, ledger_journal__isnull=False)
                    | ~Q(status__in=['confirmed', 'approved'])
                ),
                name='deposit_settled_has_journal',
            ),
            models.CheckConstraint(condition=~Q(status='rejected') | ~Q(rejection_reason=''), name='deposit_rejected_has_reason'),
        ]
        indexes = [models.Index(fields=['user', 'created_at'])]
        permissions = [('reconcile_depositrequest', 'Can reconcile deposit requests')]

    def clean(self):
        super().clean()
        if self.provider_id and self.provider.mode != 'sandbox' and settings.SANDBOX_ONLY:
            raise ValidationError({'provider': 'Live payment processing is disabled in sandbox-only mode.'})

    def save(self, *args, **kwargs):
        self.currency = self.currency.upper()
        self.asset = self.asset.upper()
        self.clean()
        super().save(*args, **kwargs)
