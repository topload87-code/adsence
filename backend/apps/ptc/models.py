import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class Advertisement(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending review'
        ACTIVE = 'active', 'Active'
        PAUSED = 'paused', 'Paused'
        REJECTED = 'rejected', 'Rejected'
        ENDED = 'ended', 'Ended'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='ptc_advertisements')
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    destination_url = models.URLField(max_length=2048)
    duration_seconds = models.PositiveSmallIntegerField()
    budget = models.DecimalField(max_digits=20, decimal_places=8)
    currency = models.CharField(max_length=3)
    is_platform_campaign = models.BooleanField(default=False)
    reward_per_view = models.DecimalField(max_digits=20, decimal_places=8, null=True, blank=True)
    max_impressions = models.PositiveIntegerField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='approved_ptc_ads')
    funding_journal = models.ForeignKey('wallet.LedgerJournal', on_delete=models.PROTECT, null=True, blank=True, related_name='funded_ptc_ads')
    rule_snapshot = models.JSONField(default=dict, blank=True)
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(condition=Q(budget__gt=0), name='ptc_ad_budget_positive'),
            models.CheckConstraint(condition=Q(duration_seconds__gt=0), name='ptc_ad_duration_positive'),
            models.CheckConstraint(
                condition=(
                    Q(is_platform_campaign=False)
                    | Q(
                        is_platform_campaign=True,
                        reward_per_view__isnull=False,
                        reward_per_view__gt=0,
                        max_impressions__isnull=False,
                        max_impressions__gt=0,
                    )
                ),
                name='ptc_platform_campaign_limits_configured',
            ),
        ]
        indexes = [models.Index(fields=['status', 'starts_at', 'ends_at'])]
        permissions = [
            ('review_advertisement', 'Can review PTC advertisements'),
            ('manage_platform_advertisements', 'Can manage platform PTC advertisements'),
        ]

    def save(self, *args, **kwargs):
        self.currency = self.currency.upper()
        super().save(*args, **kwargs)


class PTCClick(models.Model):
    class Status(models.TextChoices):
        STARTED = 'started', 'Started'
        COMPLETED = 'completed', 'Completed'
        INVALID = 'invalid', 'Invalid'
        EXPIRED = 'expired', 'Expired'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='ptc_clicks')
    advertisement = models.ForeignKey(Advertisement, on_delete=models.PROTECT, related_name='clicks')
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.STARTED, db_index=True)
    claim_token_hash = models.CharField(max_length=64, unique=True)
    started_at = models.DateTimeField()
    expires_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    reward_amount = models.DecimalField(max_digits=20, decimal_places=8, null=True, blank=True)
    advertiser_charge = models.DecimalField(max_digits=20, decimal_places=8, null=True, blank=True)
    currency = models.CharField(max_length=3)
    rule_snapshot = models.JSONField(default=dict, blank=True)
    ledger_journal = models.ForeignKey('wallet.LedgerJournal', on_delete=models.PROTECT, null=True, blank=True, related_name='ptc_clicks')
    referral_journal = models.ForeignKey('wallet.LedgerJournal', on_delete=models.PROTECT, null=True, blank=True, related_name='ptc_referral_clicks')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-started_at']
        constraints = [
            models.UniqueConstraint(fields=['user', 'advertisement', 'started_at'], name='ptc_user_ad_started_unique'),
            models.UniqueConstraint(
                fields=['user', 'advertisement'],
                condition=Q(status='completed'),
                name='ptc_completed_user_ad_uniq',
            ),
            models.CheckConstraint(condition=Q(reward_amount__isnull=True) | Q(reward_amount__gte=0), name='ptc_reward_nonnegative'),
            models.CheckConstraint(condition=Q(advertiser_charge__isnull=True) | Q(advertiser_charge__gte=0), name='ptc_advertiser_charge_nonnegative'),
            models.CheckConstraint(
                condition=(Q(status='completed', completed_at__isnull=False, ledger_journal__isnull=False)
                           | ~Q(status='completed')),
                name='ptc_completion_has_journal',
            ),
        ]
        indexes = [
            models.Index(fields=['user', 'started_at']),
            models.Index(fields=['advertisement', 'status']),
            models.Index(fields=['status', 'expires_at'], name='ptc_click_status_expiry_idx'),
        ]

    def save(self, *args, **kwargs):
        self.currency = self.currency.upper()
        super().save(*args, **kwargs)
