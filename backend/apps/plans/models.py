import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q


class Coupon(models.Model):
    class DiscountType(models.TextChoices):
        PERCENTAGE = 'percentage', 'Percentage'
        FIXED = 'fixed', 'Fixed amount'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(
        max_length=32,
        unique=True,
        validators=[RegexValidator(r'^[A-Za-z0-9][A-Za-z0-9_-]*$')],
    )
    discount_type = models.CharField(max_length=10, choices=DiscountType.choices)
    discount_value = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default='USD')
    is_active = models.BooleanField(default=True)
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    max_uses = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(condition=Q(discount_value__gt=0), name='coupon_discount_positive'),
            models.CheckConstraint(
                condition=Q(discount_type='percentage', discount_value__lte=100)
                | Q(discount_type='fixed'),
                name='coupon_percentage_at_most_100',
            ),
            models.CheckConstraint(
                condition=Q(ends_at__isnull=True) | Q(starts_at__isnull=True) | Q(ends_at__gt=models.F('starts_at')),
                name='coupon_valid_period',
            ),
            models.CheckConstraint(
                condition=Q(max_uses__isnull=True) | Q(max_uses__gte=1),
                name='coupon_max_uses_positive',
            ),
        ]
        permissions = [('manage_coupons', 'Can manage discount coupons')]

    def clean(self):
        super().clean()
        self.code = self.code.strip().upper()
        self.currency = self.currency.strip().upper()
        if self.discount_type == self.DiscountType.PERCENTAGE and self.discount_value > 100:
            raise ValidationError({'discount_value': 'Percentage discounts cannot exceed 100.'})
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError({'ends_at': 'The end date must be later than the start date.'})
        if self.max_uses == 0:
            raise ValidationError({'max_uses': 'The usage limit must be greater than zero.'})

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        self.currency = self.currency.strip().upper()
        super().save(*args, **kwargs)


class Plan(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'draft', 'Draft'
        PUBLISHED = 'published', 'Published'
        ARCHIVED = 'archived', 'Archived'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.SlugField(max_length=80)
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=20, decimal_places=8)
    currency = models.CharField(max_length=3)
    version = models.PositiveIntegerField()
    features = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    active_from = models.DateTimeField(null=True, blank=True)
    active_to = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['price', 'name']
        constraints = [
            models.UniqueConstraint(fields=['code', 'version'], name='plan_code_version_unique'),
            models.CheckConstraint(condition=Q(price__gte=0), name='plan_price_nonnegative'),
            models.CheckConstraint(
                condition=Q(active_to__isnull=True) | Q(active_from__isnull=True) | Q(active_to__gt=models.F('active_from')),
                name='plan_valid_period',
            ),
        ]
        permissions = [('manage_plans', 'Can manage plans')]

    def clean(self):
        super().clean()
        if self.pk and Plan.objects.filter(pk=self.pk).exists():
            old = Plan.objects.get(pk=self.pk)
            if old.status == self.Status.PUBLISHED and (
                old.price != self.price or old.currency != self.currency or old.features != self.features
            ):
                raise ValidationError('Published plan terms are immutable; publish a new version.')

    def save(self, *args, **kwargs):
        self.currency = self.currency.upper()
        self.clean()
        super().save(*args, **kwargs)


class PlanSubscription(models.Model):
    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        EXPIRED = 'expired', 'Expired'
        CANCELLED = 'cancelled', 'Cancelled'

    class ActivationType(models.TextChoices):
        PURCHASED = 'purchased', 'Purchased'
        ADMIN_GRANT = 'admin_grant', 'Gifted by Admin'
        LEGACY = 'legacy', 'Unclassified legacy activation'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='plan_subscriptions')
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name='subscriptions')
    plan_snapshot = models.JSONField()
    activation_type = models.CharField(
        max_length=12,
        choices=ActivationType.choices,
        default=ActivationType.LEGACY,
    )
    grant = models.OneToOneField(
        'plans.PlanGrant',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='subscription',
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(null=True, blank=True)
    ledger_journal = models.ForeignKey('wallet.LedgerJournal', on_delete=models.PROTECT, null=True, blank=True, related_name='plan_subscriptions')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-starts_at']
        indexes = [models.Index(fields=['user', 'status', 'ends_at'])]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(
                        activation_type='admin_grant',
                        grant__isnull=False,
                        ledger_journal__isnull=True,
                    )
                    | Q(activation_type='purchased', grant__isnull=True)
                    | Q(activation_type='legacy', grant__isnull=True)
                ),
                name='plan_subscription_grant_matches_source',
            ),
        ]


class PlanGrant(models.Model):
    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        REVOKED = 'revoked', 'Revoked'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='plan_grants')
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name='grants')
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='issued_plan_grants',
    )
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    duration_days = models.PositiveIntegerField()
    reason = models.TextField(blank=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.ACTIVE)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='revoked_plan_grants',
    )
    revoke_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        permissions = [('manage_plan_activations', 'Can manage paid and complimentary plan activations')]
        constraints = [
            models.CheckConstraint(
                condition=Q(duration_days__gte=1),
                name='plan_grant_duration_positive',
            ),
            models.CheckConstraint(
                condition=Q(ends_at__gt=models.F('starts_at')),
                name='plan_grant_valid_period',
            ),
            models.CheckConstraint(
                condition=(
                    Q(status='active', revoked_at__isnull=True, revoked_by__isnull=True)
                    | Q(status='revoked', revoked_at__isnull=False, revoked_by__isnull=False)
                ),
                name='plan_grant_revocation_consistent',
            ),
        ]

    def __str__(self):
        return f'{self.user} · {self.plan} · {self.status}'


class CouponRedemption(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    coupon = models.ForeignKey(Coupon, on_delete=models.PROTECT, related_name='redemptions')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='coupon_redemptions')
    subscription = models.OneToOneField(
        PlanSubscription,
        on_delete=models.PROTECT,
        related_name='coupon_redemption',
    )
    discount_amount = models.DecimalField(max_digits=20, decimal_places=8)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(condition=Q(discount_amount__gte=0), name='coupon_redemption_discount_nonnegative'),
        ]
