import uuid
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.business_rules.services import get_decimal_rule, get_rule
from apps.common.exceptions import StateConflict
from apps.plans.models import Plan, PlanSubscription
from apps.ptc.models import Advertisement, PTCClick
from apps.ptc.services import _enforce_daily_plan_limit, _token_hash, cancel_click
from apps.wallet.models import LedgerJournal


class DefaultPtcRulesTests(TestCase):
    def test_default_ptc_rules_are_seeded(self):
        minimum, _ = get_decimal_rule('ptc.advertisement.minimum_budget', 'USD')
        maximum, _ = get_decimal_rule('ptc.advertisement.maximum_budget', 'USD')
        durations = get_rule('ptc.advertisement.allowed_durations')
        funding = get_rule('ptc.funding_policy')

        self.assertEqual(minimum, Decimal('1.00'))
        self.assertEqual(maximum, Decimal('1000.00'))
        self.assertEqual(durations.value['value'], [15, 30, 60])
        self.assertEqual(funding.value['value'], 'reserve_on_submission')


class ClickCancellationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='ptc-cancel@example.com',
            password='StrongPassphrase#2026',
            first_name='PTC',
            last_name='Viewer',
        )
        self.other_user = User.objects.create_user(
            email='ptc-cancel-other@example.com',
            password='StrongPassphrase#2026',
            first_name='Other',
            last_name='Viewer',
        )
        owner = User.objects.create_user(
            email='ptc-cancel-advertiser@example.com',
            password='StrongPassphrase#2026',
            first_name='PTC',
            last_name='Advertiser',
        )
        self.advertisement = Advertisement.objects.create(
            owner=owner,
            title='Cancellation test ad',
            destination_url='https://example.com/',
            duration_seconds=30,
            budget=Decimal('1.00'),
            currency='USD',
        )
        self.claim_token = 'test-claim-token'
        self.click = PTCClick.objects.create(
            user=self.user,
            advertisement=self.advertisement,
            claim_token_hash=_token_hash(self.claim_token),
            started_at=timezone.now(),
            currency='USD',
        )

    def test_cancel_marks_a_view_expired_and_is_idempotent(self):
        result, status_code = cancel_click(
            user=self.user,
            click_id=self.click.pk,
            claim_token=self.claim_token,
        )

        self.assertEqual(status_code, 200)
        self.assertEqual(result['status'], PTCClick.Status.EXPIRED)
        self.click.refresh_from_db()
        self.assertEqual(self.click.status, PTCClick.Status.EXPIRED)

        repeated_result, repeated_status = cancel_click(
            user=self.user,
            click_id=self.click.pk,
            claim_token=self.claim_token,
        )
        self.assertEqual(repeated_status, 200)
        self.assertEqual(repeated_result, result)

    def test_cancel_requires_the_owner_and_valid_claim_token(self):
        with self.assertRaises(StateConflict):
            cancel_click(
                user=self.other_user,
                click_id=self.click.pk,
                claim_token=self.claim_token,
            )
        with self.assertRaises(ValidationError):
            cancel_click(
                user=self.user,
                click_id=self.click.pk,
                claim_token='wrong-token',
            )

        self.click.refresh_from_db()
        self.assertEqual(self.click.status, PTCClick.Status.STARTED)


class DailyPlanLimitTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='ptc-plan-limit@example.com',
            password='StrongPassphrase#2026',
            first_name='PTC',
            last_name='User',
        )
        self.plan = Plan.objects.create(
            code='daily-limit-test',
            name='Daily Limit Test',
            description='Test plan',
            price=Decimal('1.00'),
            currency='USD',
            version=1,
            features={'billing_mode': 'one_time', 'duration_days': 30, 'daily_limit': 1},
            status=Plan.Status.PUBLISHED,
        )
        self.now = timezone.now()
        PlanSubscription.objects.create(
            user=self.user,
            plan=self.plan,
            plan_snapshot={},
            status=PlanSubscription.Status.ACTIVE,
            starts_at=self.now - timedelta(minutes=1),
            ends_at=self.now + timedelta(days=30),
        )

    def test_active_plan_blocks_clicks_after_daily_limit_is_reached(self):
        advertisement = Advertisement.objects.create(
            owner=self.user,
            title='Test ad',
            destination_url='https://example.com/',
            duration_seconds=10,
            budget=Decimal('1.00'),
            currency='USD',
        )
        journal = LedgerJournal.objects.create(
            journal_type='test_ptc_click',
            source_type='test',
            source_id='daily-limit',
            state=LedgerJournal.State.POSTED,
            posted_at=self.now,
        )
        PTCClick.objects.create(
            user=self.user,
            advertisement=advertisement,
            claim_token_hash='a' * 64,
            started_at=self.now,
            completed_at=self.now,
            status=PTCClick.Status.COMPLETED,
            ledger_journal=journal,
            currency='USD',
        )

        with self.assertRaises(StateConflict):
            _enforce_daily_plan_limit(user=self.user, now=self.now)

    def test_expired_plan_does_not_grant_click_access(self):
        subscription = PlanSubscription.objects.get(user=self.user)
        subscription.ends_at = self.now - timedelta(seconds=1)
        subscription.save(update_fields=['ends_at'])

        with self.assertRaises(StateConflict):
            _enforce_daily_plan_limit(user=self.user, now=self.now)

    def test_users_without_an_active_plan_cannot_start_clicks(self):
        PlanSubscription.objects.filter(user=self.user).delete()

        _enforce_daily_plan_limit(user=self.user, now=self.now)
        journal = LedgerJournal.objects.create(
            journal_type='test_ptc_click',
            source_type='test',
            source_id='free-view',
            state=LedgerJournal.State.POSTED,
            posted_at=self.now,
        )
        advertisements = Advertisement.objects.bulk_create([
            Advertisement(
                owner=self.user,
                title=f'Free view {index}',
                destination_url='https://example.com/',
                duration_seconds=10,
                budget=Decimal('1.00'),
                currency='USD',
            )
            for index in range(42)
        ])
        PTCClick.objects.bulk_create([
            PTCClick(
                user=self.user,
                advertisement=advertisements[index],
                claim_token_hash=uuid.uuid4().hex * 2,
                started_at=self.now - timedelta(seconds=index),
                completed_at=self.now - timedelta(seconds=index),
                status=PTCClick.Status.COMPLETED,
                ledger_journal=journal,
                currency='USD',
            )
            for index in range(42)
        ])
        with self.assertRaises(StateConflict):
            _enforce_daily_plan_limit(user=self.user, now=self.now)

    def test_database_prevents_multiple_completed_rewards_for_same_ad(self):
        advertisement = Advertisement.objects.create(
            owner=self.user,
            title='Single reward ad',
            destination_url='https://example.com/',
            duration_seconds=10,
            budget=Decimal('1.00'),
            currency='USD',
        )
        journal = LedgerJournal.objects.create(
            journal_type='test_ptc_click',
            source_type='test',
            source_id='single-reward',
            state=LedgerJournal.State.POSTED,
            posted_at=self.now,
        )
        PTCClick.objects.create(
            user=self.user,
            advertisement=advertisement,
            claim_token_hash=uuid.uuid4().hex * 2,
            started_at=self.now,
            completed_at=self.now,
            status=PTCClick.Status.COMPLETED,
            ledger_journal=journal,
            currency='USD',
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PTCClick.objects.create(
                    user=self.user,
                    advertisement=advertisement,
                    claim_token_hash=uuid.uuid4().hex * 2,
                    started_at=self.now + timedelta(seconds=1),
                    completed_at=self.now + timedelta(seconds=2),
                    status=PTCClick.Status.COMPLETED,
                    ledger_journal=journal,
                    currency='USD',
                )
