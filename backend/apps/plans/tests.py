from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier

from django.contrib.auth.models import Permission
from django.db import connection, connections, DatabaseError, transaction
from django.test import Client, TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.common.exceptions import InsufficientFunds, StateConflict
from apps.commissions.models import Commission
from apps.deposits.models import DepositRequest
from apps.payment_providers.models import PaymentAttempt
from apps.plans.models import Coupon, CouponRedemption, Plan, PlanGrant, PlanSubscription
from apps.plans.services import grant_plan, revoke_plan_grant, subscribe
from apps.ptc.services import click_access_summary
from apps.referrals.models import Referral
from apps.wallet.models import LedgerAccount, LedgerEntry, LedgerJournal
from apps.wallet.services import ensure_wallet, lock_wallet_accounts, post_journal, system_account, wallet_balances


class SubscriptionListApiTests(TestCase):
    def test_subscriptions_can_be_filtered_by_status_and_are_owner_scoped(self):
        user = User.objects.create_user(
            email='subscription-user@example.com',
            password='StrongPassphrase#2026',
            first_name='Subscription',
            last_name='User',
        )
        other_user = User.objects.create_user(
            email='other-subscription-user@example.com',
            password='StrongPassphrase#2026',
            first_name='Other',
            last_name='User',
        )
        plan = Plan.objects.create(
            code='subscription-test',
            name='Subscription Test',
            price=Decimal('0.00'),
            currency='USD',
            version=1,
            status=Plan.Status.PUBLISHED,
        )
        PlanSubscription.objects.create(
            user=user,
            plan=plan,
            plan_snapshot={},
            status=PlanSubscription.Status.ACTIVE,
            starts_at=timezone.now(),
        )
        PlanSubscription.objects.create(
            user=other_user,
            plan=plan,
            plan_snapshot={'name': plan.name, 'code': plan.code},
            status=PlanSubscription.Status.ACTIVE,
            starts_at=timezone.now(),
        )
        client = APIClient()
        client.force_authenticate(user)

        active = client.get('/api/v1/subscriptions/?status=active')

        self.assertEqual(active.data['count'], 1)
        self.assertEqual(active.data['results'][0]['plan']['code'], plan.code)
        self.assertEqual(active.data['results'][0]['plan']['name'], plan.name)
        self.assertEqual(client.get('/api/v1/subscriptions/?status=unknown').status_code, 400)

    def test_subscription_api_reports_effective_expiry_and_plan_details(self):
        user = User.objects.create_user(
            email='subscription-details@example.com',
            password='StrongPassphrase#2026',
            first_name='Subscription',
            last_name='Details',
        )
        plan = Plan.objects.get(code='google-pro', version=1)
        subscription = PlanSubscription.objects.create(
            user=user,
            plan=plan,
            plan_snapshot={'name': plan.name, 'code': plan.code, 'features': plan.features},
            starts_at=timezone.now() - timedelta(days=40),
            ends_at=timezone.now() - timedelta(days=10),
        )
        client = APIClient()
        client.force_authenticate(user)

        history = client.get('/api/v1/subscriptions/')
        expired = client.get('/api/v1/subscriptions/?status=expired')
        active = client.get('/api/v1/subscriptions/?status=active')

        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.data['results'][0]['id'], str(subscription.pk))
        self.assertEqual(history.data['results'][0]['status'], PlanSubscription.Status.EXPIRED)
        self.assertEqual(history.data['results'][0]['plan']['features'], plan.features)
        self.assertIsNotNone(history.data['results'][0]['purchased_at'])
        self.assertEqual(expired.data['count'], 1)
        self.assertEqual(active.data['count'], 0)

    def test_existing_purchase_records_default_to_monthly_billing_details(self):
        user = User.objects.create_user(
            email='legacy-monthly-details@example.com',
            password='StrongPassphrase#2026',
            first_name='Legacy',
            last_name='Monthly',
        )
        plan = Plan.objects.get(code='google-pro', version=1)
        subscription = PlanSubscription.objects.create(
            user=user,
            plan=plan,
            plan_snapshot={'name': plan.name, 'code': plan.code},
            activation_type=PlanSubscription.ActivationType.PURCHASED,
            starts_at=timezone.now(),
            ends_at=timezone.now() + timedelta(days=30),
        )
        client = APIClient()
        client.force_authenticate(user)

        response = client.get('/api/v1/subscriptions/')

        self.assertEqual(response.status_code, 200)
        record = response.data['results'][0]
        self.assertEqual(record['id'], str(subscription.pk))
        self.assertEqual(record['billing_period'], 'monthly')
        self.assertEqual(record['billing_period_label'], 'Monthly')
        self.assertEqual(record['duration_days'], 30)


class FixedPlanTests(TestCase):
    def test_complimentary_grant_activates_full_plan_without_financial_records(self):
        user = User.objects.create_user(
            email='manual-plan-user@example.com',
            password='StrongPassphrase#2026',
            first_name='Manual',
            last_name='Plan',
        )
        admin_user = User.objects.create_superuser(
            email='manual-plan-admin@example.com',
            password='StrongPassphrase#2026',
            first_name='Manual',
            last_name='Admin',
        )
        plan = Plan.objects.get(code='google-pro', version=1)
        starts_at = timezone.now()
        grant, subscription = grant_plan(
            user=user,
            plan=plan,
            granted_by=admin_user,
            starts_at=starts_at,
            duration_days=14,
            reason='Customer appreciation',
        )

        subscription.refresh_from_db()
        grant.refresh_from_db()
        self.assertEqual(subscription.activation_type, PlanSubscription.ActivationType.ADMIN_GRANT)
        self.assertEqual(subscription.grant_id, grant.pk)
        self.assertEqual(subscription.starts_at, starts_at)
        self.assertEqual(subscription.ends_at - subscription.starts_at, timedelta(days=14))
        self.assertEqual(subscription.plan_snapshot['features'], plan.features)
        self.assertIsNone(subscription.ledger_journal_id)
        self.assertFalse(user.wallets.exists())
        self.assertFalse(LedgerJournal.objects.filter(journal_type='plan_subscription').exists())
        self.assertFalse(DepositRequest.objects.exists())
        self.assertFalse(PaymentAttempt.objects.exists())

        access = click_access_summary(user=user)
        self.assertEqual(access['mode'], 'plan')
        self.assertEqual(access['daily_limit'], plan.features['daily_limit'])

        history = APIClient()
        history.force_authenticate(user)
        response = history.get('/api/v1/subscriptions/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['results'][0]['activation_type'], 'admin_grant')
        self.assertEqual(response.data['results'][0]['grant_reason'], 'Customer appreciation')

        event = AuditEvent.objects.get(action='plan.admin_grant.created', resource_id=str(grant.pk))
        self.assertEqual(event.actor_id, admin_user.pk)
        self.assertEqual(event.metadata['user_id'], str(user.pk))
        self.assertEqual(event.metadata['plan_code'], plan.code)

    def test_complimentary_grants_reject_overlap_and_can_be_revoked_with_audit(self):
        user = User.objects.create_user(
            email='grant-revoke-user@example.com',
            password='StrongPassphrase#2026',
            first_name='Grant',
            last_name='User',
        )
        admin_user = User.objects.create_superuser(
            email='grant-revoke-admin@example.com',
            password='StrongPassphrase#2026',
            first_name='Grant',
            last_name='Admin',
        )
        plan = Plan.objects.get(code='google-pro', version=1)
        starts_at = timezone.now()
        grant, subscription = grant_plan(
            user=user,
            plan=plan,
            granted_by=admin_user,
            starts_at=starts_at,
            duration_days=30,
        )

        with self.assertRaises(StateConflict):
            grant_plan(
                user=user,
                plan=plan,
                granted_by=admin_user,
                starts_at=starts_at,
                duration_days=30,
            )

        revoked = revoke_plan_grant(
            grant_id=grant.pk,
            revoked_by=admin_user,
            reason='Grant entered in error',
        )
        subscription.refresh_from_db()
        self.assertEqual(revoked.status, PlanGrant.Status.REVOKED)
        self.assertEqual(revoked.revoked_by_id, admin_user.pk)
        self.assertEqual(subscription.status, PlanSubscription.Status.CANCELLED)
        self.assertNotEqual(click_access_summary(user=user)['mode'], 'plan')
        self.assertTrue(AuditEvent.objects.filter(
            action='plan.admin_grant.revoked',
            actor=admin_user,
            resource_id=str(grant.pk),
        ).exists())

    @override_settings(STORAGES={
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    })
    def test_complimentary_activation_requires_admin_permission_in_django_admin(self):
        user = User.objects.create_user(
            email='admin-permission-user@example.com',
            password='StrongPassphrase#2026',
            first_name='Permission',
            last_name='User',
        )
        plan = Plan.objects.get(code='google-pro', version=1)
        staff = User.objects.create_user(
            email='plan-activation-staff@example.com',
            password='StrongPassphrase#2026',
            first_name='Plan',
            last_name='Staff',
            is_staff=True,
        )
        client = Client()
        client.force_login(staff)
        url = '/admin/plans/plansubscription/add/'
        self.assertEqual(client.get(url).status_code, 403)

        permission = Permission.objects.get(
            content_type__app_label='plans',
            codename='manage_plan_activations',
        )
        staff.user_permissions.add(permission)
        staff = User.objects.get(pk=staff.pk)
        client.force_login(staff)
        self.assertEqual(client.get(url).status_code, 200)

        response = client.post(url, {
            'user': str(user.pk),
            'plan': str(plan.pk),
            'activation_type': PlanSubscription.ActivationType.ADMIN_GRANT,
            'starts_at': timezone.now().strftime('%Y-%m-%d %H:%M:%S'),
            'duration_days': '30',
            'reason': 'Admin form grant',
            'idempotency_key': 'admin-grant-paid-mode-test',
            '_save': 'Save',
        })
        self.assertEqual(response.status_code, 302)
        subscription = PlanSubscription.objects.get(user=user)
        self.assertEqual(subscription.activation_type, PlanSubscription.ActivationType.ADMIN_GRANT)
        self.assertEqual(subscription.grant.granted_by_id, staff.pk)

    @override_settings(STORAGES={
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    })
    def test_paid_activation_in_django_admin_charges_wallet_through_purchase_service(self):
        user = User.objects.create_user(
            email='paid-admin-activation-user@example.com',
            password='StrongPassphrase#2026',
            first_name='Paid',
            last_name='User',
        )
        admin_user = User.objects.create_superuser(
            email='paid-admin-activation-admin@example.com',
            password='StrongPassphrase#2026',
            first_name='Paid',
            last_name='Admin',
        )
        plan = Plan.objects.get(code='google-pro', version=1)
        wallet = ensure_wallet(user, 'USD')
        accounts = lock_wallet_accounts(wallet)
        funding = system_account(
            code=f'test:paid-admin-activation:{user.pk}',
            currency='USD',
            account_type=LedgerAccount.Type.ASSET,
        )
        post_journal(
            journal_type='crypto_deposit_manual_credit',
            source_type='test',
            source_id=str(user.pk),
            actor=admin_user,
            lines=[
                (funding, LedgerEntry.Side.DEBIT, Decimal('100.00')),
                (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, Decimal('100.00')),
            ],
        )
        client = Client()
        client.force_login(admin_user)

        response = client.post('/admin/plans/plansubscription/add/', {
            'user': str(user.pk),
            'plan': str(plan.pk),
            'activation_type': PlanSubscription.ActivationType.PURCHASED,
            'idempotency_key': 'admin-paid-plan-purchase',
            '_save': 'Save',
        })

        self.assertEqual(response.status_code, 302)
        subscription = PlanSubscription.objects.get(user=user)
        self.assertEqual(subscription.activation_type, PlanSubscription.ActivationType.PURCHASED)
        self.assertIsNone(subscription.grant_id)
        self.assertIsNotNone(subscription.ledger_journal_id)
        self.assertEqual(wallet_balances(wallet)['available'], Decimal('1.00000000'))
        self.assertTrue(AuditEvent.objects.filter(
            action='admin.plan.paid_activation',
            actor=admin_user,
            resource_id=str(subscription.pk),
        ).exists())

        subscription.refresh_from_db()
        self.assertEqual(subscription.plan_snapshot['code'], plan.code)
        self.assertEqual(subscription.plan_snapshot['name'], plan.name)
        self.assertEqual(subscription.plan_snapshot['features'], plan.features)

    def test_fixed_plans_are_published_with_the_supplied_terms(self):
        plans = {plan.code: plan for plan in Plan.objects.filter(code__in=[
            'google-pro',
            'google-master',
            'google-partner',
        ])}

        self.assertEqual(set(plans), {'google-pro', 'google-master', 'google-partner'})
        self.assertEqual(
            (plans['google-pro'].name, plans['google-pro'].price, plans['google-pro'].features['daily_limit']),
            ('Google Pro', Decimal('99.00000000'), 42),
        )
        self.assertEqual(plans['google-master'].price, Decimal('149.00000000'))
        self.assertEqual(plans['google-master'].features['daily_limit'], 84)
        self.assertEqual(plans['google-partner'].price, Decimal('499.00000000'))
        self.assertEqual(plans['google-partner'].features['daily_limit'], 168)
        for plan in plans.values():
            self.assertEqual(plan.status, Plan.Status.PUBLISHED)
            self.assertEqual(plan.currency, 'USD')
            self.assertEqual(plan.features['duration_days'], 30)

    def test_published_plans_are_available_to_the_public_api(self):
        response = APIClient().get('/api/v1/plans/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [plan['code'] for plan in response.data['results']],
            ['google-pro', 'google-master', 'google-partner'],
        )
        expected_prices = {
            'google-pro': ['99.00000000', '267.30000000', '475.20000000', '831.60000000'],
            'google-master': ['149.00000000', '402.30000000', '715.20000000', '1251.60000000'],
            'google-partner': ['499.00000000', '1347.30000000', '2395.20000000', '4191.60000000'],
        }
        expected_periods = ['monthly', 'quarterly', 'semi_annual', 'annual']
        for item in response.data['results']:
            self.assertEqual(
                [option['billing_period'] for option in item['billing_options']],
                expected_periods,
            )
            self.assertEqual(
                [option['period_price'] for option in item['billing_options']],
                expected_prices[item['code']],
            )
            self.assertEqual(item['referral_bonus_rates'], [
                {'level': 1, 'percentage': '5'},
                {'level': 2, 'percentage': '3'},
                {'level': 3, 'percentage': '2'},
            ])

    def test_purchase_debits_wallet_and_activates_plan_for_thirty_days(self):
        user = User.objects.create_user(
            email='plan-buyer@example.com',
            password='StrongPassphrase#2026',
            first_name='Plan',
            last_name='Buyer',
        )
        plan = Plan.objects.get(code='google-pro', version=1)
        wallet = ensure_wallet(user, 'USD')
        accounts = lock_wallet_accounts(wallet)
        funding = system_account(
            code=f'test:plan-funding:{user.pk}',
            currency='USD',
            account_type=LedgerAccount.Type.ASSET,
        )
        post_journal(
            journal_type='crypto_deposit_manual_credit',
            source_type='test',
            source_id=str(user.pk),
            actor=user,
            lines=[
                (funding, LedgerEntry.Side.DEBIT, Decimal('100.00')),
                (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, Decimal('100.00')),
            ],
        )

        client = APIClient()
        client.force_authenticate(user)
        response = client.post(
            '/api/v1/subscriptions/',
            {'plan_id': str(plan.pk), 'use_deposited_balance': True},
            format='json',
            HTTP_IDEMPOTENCY_KEY='plan-purchase-test',
        )
        replay = client.post(
            '/api/v1/subscriptions/',
            {'plan_id': str(plan.pk), 'use_deposited_balance': True},
            format='json',
            HTTP_IDEMPOTENCY_KEY='plan-purchase-test',
        )

        subscription = PlanSubscription.objects.get(pk=response.data['id'])
        self.assertEqual(response.status_code, 201)
        self.assertEqual(replay.status_code, 201)
        self.assertEqual(replay.data['id'], response.data['id'])
        self.assertEqual(wallet_balances(wallet)['available'], Decimal('1.00000000'))
        self.assertEqual(subscription.ends_at - subscription.starts_at, timedelta(days=30))
        self.assertIsNotNone(subscription.ledger_journal_id)
        self.assertEqual(subscription.activation_type, PlanSubscription.ActivationType.PURCHASED)
        self.assertEqual(subscription.plan_snapshot['billing_period'], 'monthly')
        self.assertEqual(subscription.plan_snapshot['charged_price'], '99.00000000')
        self.assertEqual(response.data['billing_period_label'], 'Monthly')

    def test_all_billing_periods_charge_backend_prices_and_set_durations(self):
        plan = Plan.objects.get(code='google-pro', version=1)
        periods = [
            ('monthly', 1, '99.00000000', '0'),
            ('quarterly', 3, '267.30000000', '10'),
            ('semi_annual', 6, '475.20000000', '20'),
            ('annual', 12, '831.60000000', '30'),
        ]
        for billing_period, months, expected_charge, expected_discount in periods:
            with self.subTest(billing_period=billing_period):
                user = User.objects.create_user(
                    email=f'{billing_period}-billing-buyer@example.com',
                    password='StrongPassphrase#2026',
                    first_name='Billing',
                    last_name='Buyer',
                )
                wallet = ensure_wallet(user, 'USD')
                accounts = lock_wallet_accounts(wallet)
                funding = system_account(
                    code=f'test:billing-period-funding:{billing_period}:{user.pk}',
                    currency='USD',
                    account_type=LedgerAccount.Type.ASSET,
                )
                post_journal(
                    journal_type='crypto_deposit_manual_credit',
                    source_type='test',
                    source_id=str(user.pk),
                    actor=user,
                    lines=[
                        (funding, LedgerEntry.Side.DEBIT, Decimal('1000.00')),
                        (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, Decimal('1000.00')),
                    ],
                )
                client = APIClient()
                client.force_authenticate(user)

                response = client.post(
                    '/api/v1/subscriptions/',
                    {
                        'plan_id': str(plan.pk),
                        'billing_period': billing_period,
                        'use_deposited_balance': True,
                    },
                    format='json',
                    HTTP_IDEMPOTENCY_KEY=f'billing-period-{billing_period}',
                )

                self.assertEqual(response.status_code, 201)
                self.assertEqual(response.data['charged_price'], expected_charge)
                self.assertEqual(response.data['billing_discount_percent'], expected_discount)
                self.assertEqual(response.data['billing_period'], billing_period)
                self.assertEqual(response.data['duration_days'], 30 * months)
                subscription = PlanSubscription.objects.get(pk=response.data['id'])
                self.assertEqual(
                    subscription.ends_at - subscription.starts_at,
                    timedelta(days=30 * months),
                )
                self.assertEqual(subscription.plan_snapshot['charged_price'], expected_charge)
                self.assertEqual(
                    wallet_balances(wallet)['available'],
                    Decimal('1000.00000000') - Decimal(expected_charge),
                )

    def test_purchase_api_rejects_frontend_price_discount_and_duration_overrides(self):
        user = User.objects.create_user(
            email='billing-price-tampering@example.com',
            password='StrongPassphrase#2026',
            first_name='Billing',
            last_name='Tampering',
        )
        plan = Plan.objects.get(code='google-pro', version=1)
        client = APIClient()
        client.force_authenticate(user)

        response = client.post(
            '/api/v1/subscriptions/',
            {
                'plan_id': str(plan.pk),
                'billing_period': 'annual',
                'price': '1.00',
                'discount_percent': '99',
                'duration_days': 1,
            },
            format='json',
            HTTP_IDEMPOTENCY_KEY='billing-price-tampering',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(PlanSubscription.objects.filter(user=user).exists())
        self.assertFalse(user.wallets.exists())

    def test_scheduled_subscription_also_blocks_a_second_purchase(self):
        user = User.objects.create_user(
            email='scheduled-plan-purchase@example.com',
            password='StrongPassphrase#2026',
            first_name='Scheduled',
            last_name='Plan',
        )
        plan = Plan.objects.get(code='google-pro', version=1)
        starts_at = timezone.now() + timedelta(days=400)
        PlanSubscription.objects.create(
            user=user,
            plan=plan,
            plan_snapshot={'name': plan.name, 'code': plan.code},
            starts_at=starts_at,
            ends_at=starts_at + timedelta(days=30),
        )
        client = APIClient()
        client.force_authenticate(user)

        response = client.post(
            '/api/v1/subscriptions/',
            {'plan_id': str(plan.pk)},
            format='json',
            HTTP_IDEMPOTENCY_KEY='purchase-while-scheduled-plan',
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(PlanSubscription.objects.filter(user=user).count(), 1)

    def test_active_plan_blocks_other_api_purchases_but_expired_history_is_preserved(self):
        user = User.objects.create_user(
            email='single-active-plan@example.com',
            password='StrongPassphrase#2026',
            first_name='Single',
            last_name='Plan',
        )
        features = {'billing_mode': 'one_time', 'duration_days': 30, 'daily_limit': 5}
        first_plan = Plan.objects.create(
            code='first-free-plan',
            name='First Free Plan',
            price=Decimal('0'),
            currency='USD',
            version=1,
            features=features,
            status=Plan.Status.PUBLISHED,
        )
        second_plan = Plan.objects.create(
            code='second-free-plan',
            name='Second Free Plan',
            price=Decimal('0'),
            currency='USD',
            version=1,
            features=features,
            status=Plan.Status.PUBLISHED,
        )
        client = APIClient()
        client.force_authenticate(user)

        first = client.post(
            '/api/v1/subscriptions/',
            {'plan_id': str(first_plan.pk)},
            format='json',
            HTTP_IDEMPOTENCY_KEY='first-free-plan-purchase',
        )
        blocked = client.post(
            '/api/v1/subscriptions/',
            {'plan_id': str(second_plan.pk)},
            format='json',
            HTTP_IDEMPOTENCY_KEY='second-free-plan-purchase',
        )
        dashboard_data = client.get('/api/v1/subscriptions/?status=active&page_size=1')

        self.assertEqual(first.status_code, 201)
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(PlanSubscription.objects.filter(user=user).count(), 1)
        self.assertEqual(dashboard_data.status_code, 200)
        active = dashboard_data.data['results'][0]
        self.assertEqual(active['status'], PlanSubscription.Status.ACTIVE)
        self.assertEqual(active['daily_usage'], {'allowed': 5, 'used': 0, 'remaining': 5})
        self.assertIsNotNone(active['purchased_at'])
        self.assertIsNotNone(active['progress_percent'])

        expired_subscription = PlanSubscription.objects.get(pk=first.data['id'])
        expired_subscription.starts_at = timezone.now() - timedelta(days=40)
        expired_subscription.ends_at = timezone.now() - timedelta(days=10)
        expired_subscription.save(update_fields=['starts_at', 'ends_at'])
        repurchase = client.post(
            '/api/v1/subscriptions/',
            {'plan_id': str(second_plan.pk)},
            format='json',
            HTTP_IDEMPOTENCY_KEY='repurchase-after-expiry',
        )

        self.assertEqual(repurchase.status_code, 201)
        self.assertEqual(PlanSubscription.objects.filter(user=user).count(), 2)
        self.assertEqual(
            client.get('/api/v1/subscriptions/?status=expired').data['count'],
            1,
        )


    def test_purchase_requires_sufficient_wallet_balance(self):
        user = User.objects.create_user(
            email='plan-buyer-low-balance@example.com',
            password='StrongPassphrase#2026',
            first_name='Plan',
            last_name='Buyer',
        )
        plan = Plan.objects.get(code='google-pro', version=1)

        with self.assertRaises(InsufficientFunds):
            subscribe(user=user, plan=plan, idempotency_key='plan-purchase-no-funds')

        self.assertFalse(PlanSubscription.objects.filter(user=user).exists())

    def test_staff_price_change_publishes_new_version_without_rewriting_old_terms(self):
        admin = User.objects.create_superuser(
            email='plan-admin@example.com',
            password='StrongPassphrase#2026',
            first_name='Plan',
            last_name='Admin',
        )
        plan = Plan.objects.get(code='google-pro', version=1)
        client = APIClient()
        client.force_authenticate(admin)

        response = client.post(
            f'/api/v1/admin/plans/{plan.pk}/price/',
            {'price': '109.00', 'reason': 'Annual price review'},
            format='json',
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['version'], 2)
        self.assertEqual(response.data['price'], '109.00000000')
        plan.refresh_from_db()
        self.assertEqual(plan.price, Decimal('99.00000000'))
        self.assertIsNotNone(plan.active_to)

        current = APIClient().get('/api/v1/plans/').data['results']
        self.assertEqual([item['code'] for item in current].count('google-pro'), 1)


@skipUnlessDBFeature('has_select_for_update')
class ConcurrentPlanPurchaseTests(TransactionTestCase):
    def test_simultaneous_different_plan_purchases_only_activate_once(self):
        user = User.objects.create_user(
            email='concurrent-plan-buyer@example.com',
            password='StrongPassphrase#2026',
            first_name='Concurrent',
            last_name='Buyer',
        )
        features = {'billing_mode': 'one_time', 'duration_days': 30}
        plans = [
            Plan.objects.create(
                code=f'concurrent-plan-{index}',
                name=f'Concurrent Plan {index}',
                price=Decimal('0'),
                currency='USD',
                version=1,
                features=features,
                status=Plan.Status.PUBLISHED,
            )
            for index in (1, 2)
        ]
        barrier = Barrier(2)

        def purchase(index):
            connections.close_all()
            buyer = User.objects.get(pk=user.pk)
            client = APIClient()
            client.force_authenticate(buyer)
            barrier.wait(timeout=10)
            response = client.post(
                '/api/v1/subscriptions/',
                {'plan_id': str(plans[index].pk)},
                format='json',
                HTTP_IDEMPOTENCY_KEY=f'concurrent-plan-purchase-{index}',
            )
            connections.close_all()
            return response.status_code

        with ThreadPoolExecutor(max_workers=2) as executor:
            statuses = list(executor.map(purchase, (0, 1)))

        self.assertCountEqual(statuses, [201, 409])
        self.assertEqual(PlanSubscription.objects.filter(user=user).count(), 1)


class CouponPurchaseTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='coupon-buyer@example.com',
            password='StrongPassphrase#2026',
            first_name='Coupon',
            last_name='Buyer',
        )
        self.plan = Plan.objects.get(code='google-pro', version=1)
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_quarterly_coupon_quote_stacks_on_the_backend_period_discount(self):
        Coupon.objects.create(
            code='quarterly10',
            discount_type=Coupon.DiscountType.PERCENTAGE,
            discount_value=Decimal('10.00'),
        )

        quote = self.client.post(
            '/api/v1/plans/coupons/validate/',
            {
                'plan_id': str(self.plan.pk),
                'code': 'quarterly10',
                'billing_period': 'quarterly',
            },
            format='json',
        )

        self.assertEqual(quote.status_code, 200)
        self.assertEqual(quote.data['original_price'], '297.00000000')
        self.assertEqual(quote.data['billing_discount_amount'], '29.70000000')
        self.assertEqual(quote.data['period_price'], '267.30000000')
        self.assertEqual(quote.data['discount_amount'], '26.73000000')
        self.assertEqual(quote.data['total_discount_amount'], '56.43000000')
        self.assertEqual(quote.data['final_price'], '240.57000000')

    def test_coupon_quote_and_purchase_apply_discount_to_ledger_charge(self):
        coupon = Coupon.objects.create(
            code='save10',
            discount_type=Coupon.DiscountType.PERCENTAGE,
            discount_value=Decimal('10.00'),
            max_uses=1,
        )
        wallet = ensure_wallet(self.user, 'USD')
        accounts = lock_wallet_accounts(wallet)
        funding = system_account(
            code=f'test:coupon-funding:{self.user.pk}',
            currency='USD',
            account_type=LedgerAccount.Type.ASSET,
        )
        post_journal(
            journal_type='crypto_deposit_manual_credit',
            source_type='test',
            source_id=str(self.user.pk),
            actor=self.user,
            lines=[
                (funding, LedgerEntry.Side.DEBIT, Decimal('100.00')),
                (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, Decimal('100.00')),
            ],
        )

        quote = self.client.post(
            '/api/v1/plans/coupons/validate/',
            {'plan_id': str(self.plan.pk), 'code': 'save10'},
            format='json',
        )
        response = self.client.post(
            '/api/v1/subscriptions/',
            {
                'plan_id': str(self.plan.pk),
                'coupon_code': 'save10',
                'use_deposited_balance': True,
            },
            format='json',
            HTTP_IDEMPOTENCY_KEY='coupon-purchase-test',
        )

        self.assertEqual(quote.status_code, 200)
        self.assertEqual(quote.data['discount_amount'], '9.90000000')
        self.assertEqual(quote.data['final_price'], '89.10000000')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['charged_price'], '89.10000000')
        self.assertEqual(wallet_balances(wallet)['available'], Decimal('10.90000000'))
        subscription = PlanSubscription.objects.get(pk=response.data['id'])
        self.assertEqual(subscription.plan_snapshot['coupon_code'], coupon.code)
        self.assertEqual(subscription.plan_snapshot['discount_amount'], '9.90000000')
        self.assertEqual(CouponRedemption.objects.filter(coupon=coupon).count(), 1)

    def test_paid_plan_purchase_creates_three_level_pending_commissions_on_discounted_charge(self):
        wallet = ensure_wallet(self.user, 'USD')
        accounts = lock_wallet_accounts(wallet)
        funding = system_account(
            code=f'test:referral-plan-funding:{self.user.pk}',
            currency='USD',
            account_type=LedgerAccount.Type.ASSET,
        )
        post_journal(
            journal_type='crypto_deposit_manual_credit',
            source_type='test',
            source_id=str(self.user.pk),
            actor=self.user,
            lines=[
                (funding, LedgerEntry.Side.DEBIT, Decimal('100.00')),
                (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, Decimal('100.00')),
            ],
        )
        ancestors = [
            User.objects.create_user(
                email=f'plan-referrer-{level}@example.com',
                password='StrongPassphrase#2026',
                first_name='Plan',
                last_name=f'Referrer {level}',
            )
            for level in range(1, 4)
        ]
        downstream = self.user
        for ancestor in ancestors:
            Referral.objects.create(
                referrer=ancestor,
                referred_user=downstream,
                referral_code_snapshot=f'plan-referrer-{ancestor.pk}',
                status=Referral.Status.ACTIVE,
            )
            downstream = ancestor
        Coupon.objects.create(
            code='planreferral10',
            discount_type=Coupon.DiscountType.PERCENTAGE,
            discount_value=Decimal('10.00'),
        )

        response = self.client.post(
            '/api/v1/subscriptions/',
            {
                'plan_id': str(self.plan.pk),
                'coupon_code': 'planreferral10',
                'use_deposited_balance': True,
            },
            format='json',
            HTTP_IDEMPOTENCY_KEY='plan-referral-commission-test',
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['charged_price'], '89.10000000')
        commissions = list(Commission.objects.order_by('commission_type'))
        self.assertEqual(
            [(item.beneficiary_id, item.commission_type, item.rate_snapshot, item.amount, item.status) for item in commissions],
            [
                (ancestors[0].pk, 'plan_referral_level_1', Decimal('5'), Decimal('4.46'), Commission.Status.PENDING),
                (ancestors[1].pk, 'plan_referral_level_2', Decimal('3'), Decimal('2.67'), Commission.Status.PENDING),
                (ancestors[2].pk, 'plan_referral_level_3', Decimal('2'), Decimal('1.78'), Commission.Status.PENDING),
            ],
        )
        self.assertTrue(all(item.rule_snapshot['base_amount'] == '89.10000000' for item in commissions))
        self.assertTrue(all(item.ledger_journal_id is None for item in commissions))

    def test_reward_balance_is_not_accepted_as_plan_payment(self):
        wallet = ensure_wallet(self.user, 'USD')
        accounts = lock_wallet_accounts(wallet)
        funding = system_account(
            code=f'test:coupon-shortfall-funding:{self.user.pk}',
            currency='USD',
            account_type=LedgerAccount.Type.ASSET,
        )
        post_journal(
            journal_type='test_wallet_funding',
            source_type='test',
            source_id=str(self.user.pk),
            actor=self.user,
            lines=[
                (funding, LedgerEntry.Side.DEBIT, Decimal('120.00')),
                (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, Decimal('120.00')),
            ],
        )

        response = self.client.post(
            '/api/v1/subscriptions/',
            {'plan_id': str(self.plan.pk), 'use_deposited_balance': True},
            format='json',
            HTTP_IDEMPOTENCY_KEY='plan-purchase-shortfall-test',
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['error']['code'], 'insufficient_funds')
        self.assertEqual(response.data['error']['fields']['required_amount'], '99.00000000')
        self.assertEqual(response.data['error']['fields']['available_amount'], '0')
        self.assertEqual(response.data['error']['fields']['deposit_amount'], '99.00')
        self.assertEqual(response.data['error']['fields']['currency'], 'USD')
        self.assertEqual(wallet_balances(wallet)['available'], Decimal('120.00000000'))
        self.assertFalse(PlanSubscription.objects.filter(user=self.user).exists())

    def test_purchase_without_wallet_consent_requests_the_full_price_and_preserves_deposit(self):
        wallet = ensure_wallet(self.user, 'USD')
        accounts = lock_wallet_accounts(wallet)
        deposit_funding = system_account(
            code=f'test:consent-deposit-funding:{self.user.pk}',
            currency='USD',
            account_type=LedgerAccount.Type.ASSET,
        )
        post_journal(
            journal_type='crypto_deposit_manual_credit',
            source_type='deposit_request',
            source_id=str(self.user.pk),
            actor=self.user,
            lines=[
                (deposit_funding, LedgerEntry.Side.DEBIT, Decimal('10.00')),
                (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, Decimal('10.00')),
            ],
        )

        response = self.client.post(
            '/api/v1/subscriptions/',
            {'plan_id': str(self.plan.pk)},
            format='json',
            HTTP_IDEMPOTENCY_KEY='plan-purchase-wallet-consent-test',
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['error']['fields']['required_amount'], '99.00000000')
        self.assertEqual(response.data['error']['fields']['available_amount'], '0')
        self.assertEqual(response.data['error']['fields']['deposit_amount'], '99.00')
        self.assertEqual(wallet_balances(wallet)['available'], Decimal('10.00000000'))
        self.assertFalse(PlanSubscription.objects.filter(user=self.user).exists())

    def test_deposited_balance_reduces_the_plan_deposit_amount_but_rewards_remain_untouched(self):
        wallet = ensure_wallet(self.user, 'USD')
        accounts = lock_wallet_accounts(wallet)
        deposit_funding = system_account(
            code=f'test:coupon-deposit-funding:{self.user.pk}',
            currency='USD',
            account_type=LedgerAccount.Type.ASSET,
        )
        reward_funding = system_account(
            code=f'test:coupon-reward-funding:{self.user.pk}',
            currency='USD',
            account_type=LedgerAccount.Type.ASSET,
        )
        post_journal(
            journal_type='crypto_deposit_manual_credit',
            source_type='deposit_request',
            source_id=str(self.user.pk),
            actor=self.user,
            lines=[
                (deposit_funding, LedgerEntry.Side.DEBIT, Decimal('20.00')),
                (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, Decimal('20.00')),
            ],
        )
        post_journal(
            journal_type='ptc_click_reward',
            source_type='test',
            source_id=str(self.user.pk),
            actor=self.user,
            lines=[
                (reward_funding, LedgerEntry.Side.DEBIT, Decimal('70.00')),
                (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, Decimal('70.00')),
            ],
        )
        post_journal(
            journal_type='ptc_ad_budget_reservation',
            source_type='test',
            source_id=str(self.user.pk),
            actor=self.user,
            lines=[
                (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.DEBIT, Decimal('50.00')),
                (accounts[LedgerAccount.Type.RESERVED], LedgerEntry.Side.CREDIT, Decimal('50.00')),
            ],
        )

        response = self.client.post(
            '/api/v1/subscriptions/',
            {'plan_id': str(self.plan.pk), 'use_deposited_balance': True},
            format='json',
            HTTP_IDEMPOTENCY_KEY='plan-purchase-mixed-balance-test',
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['error']['fields']['required_amount'], '99.00000000')
        self.assertEqual(response.data['error']['fields']['available_amount'], '20.000000000')
        self.assertEqual(response.data['error']['fields']['shortfall'], '79.000000000')
        self.assertEqual(response.data['error']['fields']['deposit_amount'], '79.00')
        self.assertEqual(wallet_balances(wallet)['available'], Decimal('40.000000000'))
        self.assertFalse(PlanSubscription.objects.filter(user=self.user).exists())

    def test_full_discount_activates_plan_without_creating_a_zero_value_journal(self):
        Coupon.objects.create(
            code='free-plan',
            discount_type=Coupon.DiscountType.PERCENTAGE,
            discount_value=Decimal('100.00'),
        )

        response = self.client.post(
            '/api/v1/subscriptions/',
            {'plan_id': str(self.plan.pk), 'coupon_code': 'free-plan'},
            format='json',
            HTTP_IDEMPOTENCY_KEY='full-discount-plan-test',
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['charged_price'], '0.00000000')
        self.assertIsNone(response.data['journal_id'])

    def test_invalid_or_exhausted_coupon_is_rejected(self):
        response = self.client.post(
            '/api/v1/plans/coupons/validate/',
            {'plan_id': str(self.plan.pk), 'code': 'NOT-A-COUPON'},
            format='json',
        )
        self.assertEqual(response.status_code, 400)

        coupon = Coupon.objects.create(
            code='once',
            discount_type=Coupon.DiscountType.FIXED,
            discount_value=Decimal('10.00'),
            max_uses=1,
        )
        first_subscription = PlanSubscription.objects.create(
            user=self.user,
            plan=self.plan,
            plan_snapshot={'name': self.plan.name},
            starts_at=timezone.now(),
        )
        CouponRedemption.objects.create(
            coupon=coupon,
            user=self.user,
            subscription=first_subscription,
            discount_amount=Decimal('10.00'),
        )

        exhausted = self.client.post(
            '/api/v1/plans/coupons/validate/',
            {'plan_id': str(self.plan.pk), 'code': 'once'},
            format='json',
        )
        self.assertEqual(exhausted.status_code, 400)

    def test_coupon_management_requires_permission_and_superuser_can_create(self):
        staff = User.objects.create_user(
            email='coupon-staff@example.com',
            password='StrongPassphrase#2026',
            first_name='Coupon',
            last_name='Staff',
            is_staff=True,
        )
        staff_client = APIClient()
        staff_client.force_authenticate(staff)
        denied = staff_client.get('/api/v1/admin/coupons/')
        self.assertEqual(denied.status_code, 403)
        staff.user_permissions.add(
            Permission.objects.get(content_type__app_label='plans', codename='manage_plans')
        )

        staff = User.objects.get(pk=staff.pk)
        admin_client = APIClient()
        admin_client.force_authenticate(staff)
        created = admin_client.post(
            '/api/v1/admin/coupons/',
            {
                'code': 'summer25',
                'discount_type': 'percentage',
                'discount_value': '25.00',
                'currency': 'USD',
                'is_active': True,
                'max_uses': 20,
            },
            format='json',
        )
        listing = admin_client.get('/api/v1/admin/coupons/')

        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.data['code'], 'SUMMER25')
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.data['results'][0]['usage_count'], 0)


class GiftedPlanApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='gifted-api-user@example.com',
            password='StrongPassphrase#2026',
            first_name='Gifted',
            last_name='User',
        )
        self.plan = Plan.objects.get(code='google-pro', version=1)

    def test_gifted_plan_api_requires_manage_permission(self):
        staff = User.objects.create_user(
            email='gifted-api-staff@example.com',
            password='StrongPassphrase#2026',
            first_name='Gifted',
            last_name='Staff',
            is_staff=True,
        )
        client = APIClient()
        client.force_authenticate(staff)

        denied = client.post(
            '/api/v1/admin/plan-grants/',
            {
                'user_id': str(self.user.pk),
                'plan_id': str(self.plan.pk),
                'duration_days': 14,
                'reason': 'Customer appreciation',
            },
            format='json',
        )
        self.assertEqual(denied.status_code, 403)
        self.assertFalse(PlanGrant.objects.exists())

    def test_authorized_gift_is_admin_grant_without_wallet_deduction_or_fake_transaction(self):
        staff = User.objects.create_superuser(
            email='gifted-api-admin@example.com',
            password='StrongPassphrase#2026',
            first_name='Gifted',
            last_name='Admin',
        )
        client = APIClient()
        client.force_authenticate(staff)

        response = client.post(
            '/api/v1/admin/plan-grants/',
            {
                'user_id': str(self.user.pk),
                'plan_id': str(self.plan.pk),
                'duration_days': 14,
                'reason': 'Customer appreciation',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['activation_type'], PlanSubscription.ActivationType.ADMIN_GRANT)
        self.assertIsNone(response.data['ledger_journal_id'])
        subscription = PlanSubscription.objects.get(pk=response.data['subscription_id'])
        self.assertEqual(subscription.activation_type, PlanSubscription.ActivationType.ADMIN_GRANT)
        self.assertIsNone(subscription.ledger_journal_id)
        self.assertFalse(self.user.wallets.exists())
        self.assertFalse(LedgerJournal.objects.filter(journal_type='plan_subscription').exists())
        self.assertTrue(AuditEvent.objects.filter(
            action='plan.admin_grant.created',
            actor=staff,
            resource_id=response.data['id'],
        ).exists())


class PostgreSQLActivePlanGuardMigrationTests(TransactionTestCase):
    reset_sequences = True

    def test_sqlite_keeps_historical_and_expired_records_compatible(self):
        if connection.vendor == 'postgresql':
            self.skipTest('This compatibility assertion is for SQLite or non-PostgreSQL development.')
        user = User.objects.create_user(
            email='sqlite-plan-history@example.com',
            password='StrongPassphrase#2026',
            first_name='Plan',
            last_name='History',
        )
        plan = Plan.objects.create(
            code='sqlite-plan-history',
            name='SQLite Plan History',
            price=Decimal('1.00'),
            currency='USD',
            version=1,
            status=Plan.Status.PUBLISHED,
        )
        now = timezone.now()
        PlanSubscription.objects.create(
            user=user,
            plan=plan,
            plan_snapshot={},
            status=PlanSubscription.Status.EXPIRED,
            starts_at=now - timedelta(days=60),
            ends_at=now - timedelta(days=30),
        )
        PlanSubscription.objects.create(
            user=user,
            plan=plan,
            plan_snapshot={},
            status=PlanSubscription.Status.ACTIVE,
            starts_at=now - timedelta(days=20),
            ends_at=now - timedelta(days=10),
        )
        self.assertEqual(PlanSubscription.objects.filter(user=user).count(), 2)

    def test_postgresql_database_rejects_overlapping_active_and_scheduled_plans(self):
        if connection.vendor != 'postgresql':
            self.skipTest('PostgreSQL trigger verification requires PostgreSQL.')
        user = User.objects.create_user(
            email='postgres-plan-guard@example.com',
            password='StrongPassphrase#2026',
            first_name='PostgreSQL',
            last_name='Guard',
        )
        plan = Plan.objects.create(
            code='postgres-plan-guard',
            name='PostgreSQL Plan Guard',
            price=Decimal('1.00'),
            currency='USD',
            version=1,
            status=Plan.Status.PUBLISHED,
        )
        now = timezone.now()
        PlanSubscription.objects.create(
            user=user,
            plan=plan,
            plan_snapshot={},
            status=PlanSubscription.Status.ACTIVE,
            starts_at=now,
            ends_at=now + timedelta(days=30),
        )
        with transaction.atomic():
            with self.assertRaises(DatabaseError):
                PlanSubscription.objects.create(
                    user=user,
                    plan=plan,
                    plan_snapshot={},
                    status=PlanSubscription.Status.ACTIVE,
                    starts_at=now + timedelta(days=15),
                    ends_at=now + timedelta(days=45),
                )
