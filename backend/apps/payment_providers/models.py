import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class PaymentProvider(models.Model):
    class Mode(models.TextChoices):
        SANDBOX = 'sandbox', 'Sandbox'
        LIVE = 'live', 'Live'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.SlugField(max_length=48, unique=True)
    display_name = models.CharField(max_length=100)
    enabled = models.BooleanField(default=False)
    mode = models.CharField(max_length=8, choices=Mode.choices, default=Mode.SANDBOX)
    supported_currencies = models.JSONField(default=list)
    public_configuration = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        from django.conf import settings

        if settings.SANDBOX_ONLY and self.mode != self.Mode.SANDBOX:
            raise ValidationError({'mode': 'Live payment providers are disabled in sandbox-only mode.'})
        if not isinstance(self.supported_currencies, list):
            raise ValidationError({'supported_currencies': 'Provide a list of supported currency codes.'})
        if any(
            not isinstance(code, str) or len(code) != 3 or not code.isalpha()
            for code in self.supported_currencies
        ):
            raise ValidationError({'supported_currencies': 'Currencies must be three-letter alphabetic codes.'})
        sensitive_markers = ('secret', 'password', 'token', 'credential', 'signature', 'private_key', 'api_key')

        def contains_sensitive_key(value):
            if isinstance(value, dict):
                return any(
                    any(marker in str(key).lower() for marker in sensitive_markers)
                    or contains_sensitive_key(item)
                    for key, item in value.items()
                )
            if isinstance(value, list):
                return any(contains_sensitive_key(item) for item in value)
            return False

        if contains_sensitive_key(self.public_configuration):
            raise ValidationError({'public_configuration': 'Provider credentials must not be stored in public configuration.'})

    def save(self, *args, **kwargs):
        self.supported_currencies = [str(code).upper() for code in self.supported_currencies]
        self.full_clean()
        super().save(*args, **kwargs)


class PaymentAttempt(models.Model):
    class State(models.TextChoices):
        CREATED = 'created', 'Created'
        PENDING = 'pending', 'Pending'
        SUCCEEDED = 'succeeded', 'Succeeded'
        FAILED = 'failed', 'Failed'
        CANCELLED = 'cancelled', 'Cancelled'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.ForeignKey(PaymentProvider, on_delete=models.PROTECT, related_name='attempts')
    deposit = models.ForeignKey('deposits.DepositRequest', on_delete=models.PROTECT, null=True, blank=True, related_name='payment_attempts')
    withdrawal = models.ForeignKey('withdrawals.WithdrawalRequest', on_delete=models.PROTECT, null=True, blank=True, related_name='payment_attempts')
    provider_reference = models.CharField(max_length=200, null=True, blank=True)
    state = models.CharField(max_length=10, choices=State.choices, default=State.CREATED)
    amount = models.DecimalField(max_digits=20, decimal_places=8)
    currency = models.CharField(max_length=3)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(Q(deposit__isnull=False, withdrawal__isnull=True) | Q(deposit__isnull=True, withdrawal__isnull=False)),
                name='payment_attempt_exactly_one_request',
            ),
            models.CheckConstraint(condition=Q(amount__gt=0), name='payment_attempt_amount_positive'),
            models.UniqueConstraint(
                fields=['provider', 'provider_reference'],
                condition=Q(provider_reference__isnull=False),
                name='payment_provider_reference_unique',
            ),
        ]

    def save(self, *args, **kwargs):
        self.currency = self.currency.upper()
        super().save(*args, **kwargs)


class WebhookEvent(models.Model):
    class State(models.TextChoices):
        RECEIVED = 'received', 'Received'
        VERIFIED = 'verified', 'Verified'
        PROCESSED = 'processed', 'Processed'
        REJECTED = 'rejected', 'Rejected'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.ForeignKey(PaymentProvider, on_delete=models.PROTECT, related_name='webhook_events')
    event_id = models.CharField(max_length=200)
    received_at = models.DateTimeField(auto_now_add=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    state = models.CharField(max_length=10, choices=State.choices, default=State.RECEIVED)
    payload_hash = models.CharField(max_length=64)
    redacted_payload = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['provider', 'event_id'], name='payment_provider_event_id_unique'),
        ]
