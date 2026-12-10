import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone


AMOUNT_FIELD = models.DecimalField(max_digits=20, decimal_places=8)


class Wallet(models.Model):
    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        FROZEN = 'frozen', 'Frozen'
        CLOSED = 'closed', 'Closed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='wallets')
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['user', 'currency'], name='wallet_user_currency_unique'),
        ]
        ordering = ['currency']

    def save(self, *args, **kwargs):
        self.currency = self.currency.upper()
        super().save(*args, **kwargs)


class LedgerAccount(models.Model):
    class Type(models.TextChoices):
        AVAILABLE = 'available', 'User available balance'
        RESERVED = 'reserved', 'User reserved balance'
        ASSET = 'asset', 'System asset or clearing'
        LIABILITY = 'liability', 'System liability'
        REVENUE = 'revenue', 'System revenue'
        EXPENSE = 'expense', 'System expense'
        EQUITY = 'equity', 'System equity'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=100, unique=True)
    currency = models.CharField(max_length=3)
    account_type = models.CharField(max_length=12, choices=Type.choices)
    wallet = models.ForeignKey(Wallet, on_delete=models.PROTECT, null=True, blank=True, related_name='ledger_accounts')
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['wallet', 'account_type', 'currency'],
                condition=Q(wallet__isnull=False),
                name='ledger_wallet_account_type_currency_unique',
            ),
            models.CheckConstraint(
                condition=Q(account_type__in=['available', 'reserved'], wallet__isnull=False)
                | Q(account_type__in=['asset', 'liability', 'revenue', 'expense', 'equity'], wallet__isnull=True),
                name='ledger_wallet_system_account_consistency',
            ),
        ]

    def clean(self):
        if self.account_type in {self.Type.AVAILABLE, self.Type.RESERVED} and self.wallet_id is None:
            raise ValidationError({'wallet': 'User balance accounts must belong to a wallet.'})
        if self.account_type not in {self.Type.AVAILABLE, self.Type.RESERVED} and self.wallet_id is not None:
            raise ValidationError({'wallet': 'System accounts cannot belong to a user wallet.'})

    def save(self, *args, **kwargs):
        self.currency = self.currency.upper()
        self.clean()
        super().save(*args, **kwargs)


class IdempotencyRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    scope = models.CharField(max_length=150)
    key = models.CharField(max_length=128)
    request_hash = models.CharField(max_length=64)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    state = models.CharField(max_length=12, default='processing')
    result_status = models.PositiveSmallIntegerField(null=True, blank=True)
    result_body = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['scope', 'key'], name='wallet_idempotency_scope_key_unique'),
        ]
        indexes = [models.Index(fields=['created_at'])]


class LedgerJournal(models.Model):
    class State(models.TextChoices):
        DRAFT = 'draft', 'Draft'
        POSTED = 'posted', 'Posted'
        REVERSED = 'reversed', 'Reversed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    journal_type = models.CharField(max_length=40, db_index=True)
    source_type = models.CharField(max_length=80)
    source_id = models.CharField(max_length=100)
    metadata = models.JSONField(default=dict, blank=True)
    state = models.CharField(max_length=8, choices=State.choices, default=State.DRAFT)
    idempotency = models.ForeignKey(IdempotencyRecord, on_delete=models.PROTECT, null=True, blank=True, related_name='journals')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    reversal_of = models.OneToOneField('self', on_delete=models.PROTECT, null=True, blank=True, related_name='reversal')
    posted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=['source_type', 'source_id']), models.Index(fields=['state', 'posted_at'])]
        constraints = [
            models.CheckConstraint(
                condition=(Q(state='draft', posted_at__isnull=True) | Q(state__in=['posted', 'reversed'], posted_at__isnull=False)),
                name='ledger_journal_state_posted_at_consistent',
            ),
        ]

    def clean(self):
        if self.pk:
            old = LedgerJournal.objects.filter(pk=self.pk).first()
            if old and old.state in {self.State.POSTED, self.State.REVERSED}:
                raise ValidationError('Posted journals are immutable; create a reversing journal.')

    def save(self, *args, **kwargs):
        self.clean()
        if self.state != self.State.DRAFT and self.posted_at is None:
            self.posted_at = timezone.now()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.state != self.State.DRAFT:
            raise ValidationError('Posted journals cannot be deleted.')
        return super().delete(*args, **kwargs)


class LedgerEntry(models.Model):
    class Side(models.TextChoices):
        DEBIT = 'debit', 'Debit'
        CREDIT = 'credit', 'Credit'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    journal = models.ForeignKey(LedgerJournal, on_delete=models.PROTECT, related_name='entries')
    account = models.ForeignKey(LedgerAccount, on_delete=models.PROTECT, related_name='entries')
    side = models.CharField(max_length=6, choices=Side.choices)
    amount = models.DecimalField(max_digits=21, decimal_places=9)
    currency = models.CharField(max_length=3)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name='ledger_entry_amount_positive'),
        ]
        indexes = [models.Index(fields=['account', 'created_at'])]

    def clean(self):
        if self.pk and LedgerEntry.objects.filter(pk=self.pk).exists():
            raise ValidationError('Ledger entries are immutable.')
        if self.journal_id and self.journal.state != LedgerJournal.State.DRAFT:
            raise ValidationError({'journal': 'Entries can only be added to a draft journal.'})
        if self.account_id and self.currency.upper() != self.account.currency:
            raise ValidationError({'currency': 'Entry currency must match its ledger account.'})

    def save(self, *args, **kwargs):
        self.currency = self.currency.upper()
        self.full_clean()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.journal.state != LedgerJournal.State.DRAFT:
            raise ValidationError('Posted ledger entries are immutable.')
        return super().delete(*args, **kwargs)
