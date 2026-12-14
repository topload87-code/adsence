import time
import io
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from openpyxl import Workbook
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.business_rules.models import RuleVersion
from apps.plans.models import Plan, PlanSubscription
from apps.ptc.models import Advertisement, PTCClick
from apps.ptc.services import review_advertisement
from apps.referrals.models import Referral
from apps.wallet.models import LedgerAccount, LedgerEntry, LedgerJournal
from apps.wallet.services import account_balance, ensure_wallet, lock_wallet_accounts, post_journal, system_account


@override_settings(
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}},
    REST_FRAMEWORK={'DEFAULT_THROTTLE_CLASSES': []},
)
class AdminPlatformAdvertisementBulkImportTests(TestCase):
    columns = (
        'title',
        'destination_url',
        'description',
        'duration_seconds',
        'reward_per_view',
        'budget',
        'max_impressions',
    )

    def setUp(self):
        admin = User.objects.create_superuser(
            email='bulk-ad-admin@example.com',
            password='StrongPassphrase#2026',
            first_name='Bulk',
            last_name='Admin',
        )
        self.client = APIClient()
        self.client.force_authenticate(admin)

    def upload_workbook(self, rows):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(self.columns)
        for row in rows:
            sheet.append(row)
        content = io.BytesIO()
        workbook.save(content)
        return SimpleUploadedFile(
            'platform-ads.xlsx',
            content.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )

    def test_bulk_import_publishes_one_hundred_ads_from_xlsx(self):
        rows = [
            [
                f'Bulk ad {number}',
                f'https://example.com/{number}',
                '' if number == 1 else f'Description {number}',
                15,
                1,
                10,
                10,
            ]
            for number in range(1, 101)
        ]

        response = self.client.post(
            '/api/v1/admin/ptc/advertisements/bulk/',
            {'file': self.upload_workbook(rows)},
            format='multipart',
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['created_count'], 100)
        self.assertEqual(
            Advertisement.objects.filter(is_platform_campaign=True).count(),
            100,
        )

    def test_bulk_import_does_not_publish_any_ads_when_a_row_is_invalid(self):
        response = self.client.post(
            '/api/v1/admin/ptc/advertisements/bulk/',
            {'file': self.upload_workbook([
                ['Valid ad', 'https://example.com/valid', '', 15, 1, 10, 10],
                ['Invalid ad', 'not-a-url', '', 15, 1, 10, 10],
            ])},
            format='multipart',
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            Advertisement.objects.filter(is_platform_campaign=True).count(),
            0,
        )

    def test_bulk_import_accepts_semicolon_delimited_excel_csv(self):
        uploaded_file = SimpleUploadedFile(
            'platform-ads.csv',
            (
                'title;destination_url;description;duration_seconds;reward_per_view;budget;max_impressions\n'
                'CSV ad;https://example.com/csv;From Excel;15;1;10;10\n'
            ).encode('utf-8'),
            content_type='text/csv',
        )

        response = self.client.post(
            '/api/v1/admin/ptc/advertisements/bulk/',
            {'file': uploaded_file},
            format='multipart',
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['created_count'], 1)


@override_settings(
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}},
    REST_FRAMEWORK={'DEFAULT_THROTTLE_CLASSES': []},
)
class UserFinancialWorkflowsTests(TestCase):
    def setUp(self):
        self.user = self._user('workflow-user@example.com')
        self.advertiser = self._user('workflow-advertiser@example.com')
        self.reviewer = self._user('workflow-reviewer@example.com', is_staff=True)
        self.client = APIClient()

    def _user(self, email, is_staff=False):
        return User.objects.create_user(
            email=email,
            password='StrongPassphrase#2026',
            first_name='Workflow',
            last_name='User',
            is_staff=is_staff,
            email_verified=True,
        )

    def _rule(self, key, value, *, currency='', scope='global'):
        latest = RuleVersion.objects.filter(
            key=key,
            scope=scope,
            currency=currency,
        ).order_by('-version').first()
        return RuleVersion.objects.create(
            key=key,
            scope=scope,
            currency=currency,
            version=latest.version + 1 if latest else 1,
            value={'value': value},
            changed_by=self.reviewer,
            change_reason='Explicit test-only configuration',
        )

    def _fund_wallet(self, user, amount, currency='USD'):
        wallet = ensure_wallet(user, currency)
        available = wallet.ledger_accounts.get(account_type=LedgerAccount.Type.AVAILABLE)
        clearing = LedgerAccount.objects.create(
            code=f'test:funding:{user.pk}:{currency}',
            currency=currency,
            account_type=LedgerAccount.Type.ASSET,
        )
        post_journal(
            journal_type='test_funding',
            source_type='test_fixture',
            source_id=f'{user.pk}:{currency}',
            lines=[
                (clearing, LedgerEntry.Side.DEBIT, Decimal(amount)),
                (available, LedgerEntry.Side.CREDIT, Decimal(amount)),
            ],
        )
        return wallet

    def _fund_withdrawal_treasury(self, currency, network, amount):
        treasury = system_account(
            code=f'withdrawal:treasury:available:{currency}:{network}',
            currency=currency,
            account_type=LedgerAccount.Type.ASSET,
        )
        equity = system_account(
            code=f'test:withdrawal-treasury-equity:{currency}:{network}',
            currency=currency,
            account_type=LedgerAccount.Type.EQUITY,
        )
        post_journal(
            journal_type='test_treasury_funding',
            source_type='test_fixture',
            source_id=f'{currency}:{network}',
            lines=[
                (treasury, LedgerEntry.Side.DEBIT, Decimal(amount)),
                (equity, LedgerEntry.Side.CREDIT, Decimal(amount)),
            ],
        )

    def test_funded_wallet_withdrawal_is_persisted_in_ledger(self):
        self.client.force_authenticate(self.user)
        self._fund_wallet(self.user, '101.00')

        self._rule('withdrawal.minimum', '5.00', currency='USD')
        self._rule('withdrawal.maximum', '200.00', currency='USD')
        self._rule('withdrawal.fee.fixed', '0.25', currency='USD')
        self._rule('withdrawal.fee.percentage', '1', currency='USD')
        self._rule('currency.rounding_mode', 'ROUND_HALF_UP', currency='USD')
        self._fund_withdrawal_treasury('USD', 'bank_transfer', '100.00')
        plan = Plan.objects.create(
            code='withdrawal-wait-test',
            name='Withdrawal wait test',
            price=Decimal('1.00'),
            currency='USD',
            version=1,
            status=Plan.Status.PUBLISHED,
        )
        wallet = self.user.wallets.get(currency='USD')
        accounts = lock_wallet_accounts(wallet)
        plan_revenue = system_account(
            code=f'test:withdrawal-plan-revenue:{self.user.pk}',
            currency='USD',
            account_type=LedgerAccount.Type.REVENUE,
        )
        plan_journal = post_journal(
            journal_type='plan_subscription',
            source_type='plan',
            source_id=plan.pk,
            actor=self.user,
            lines=[
                (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.DEBIT, Decimal('1.00')),
                (plan_revenue, LedgerEntry.Side.CREDIT, Decimal('1.00')),
            ],
        )
        purchase_time = timezone.now() - timedelta(days=21)
        LedgerJournal.objects.filter(pk=plan_journal.pk).update(posted_at=purchase_time)
        subscription = PlanSubscription.objects.create(
            user=self.user,
            plan=plan,
            plan_snapshot={'features': {'daily_limit': 42}},
            status=PlanSubscription.Status.ACTIVE,
            starts_at=purchase_time,
            ledger_journal=plan_journal,
        )
        below_minimum = self.client.post(
            '/api/v1/withdrawals/',
            {'amount': '99.00', 'currency': 'USD', 'payout_destination': 'sandbox-destination'},
            format='json',
            HTTP_IDEMPOTENCY_KEY='workflow-withdrawal-below-minimum',
        )
        self.assertEqual(below_minimum.status_code, 400)
        withdrawal = self.client.post(
            '/api/v1/withdrawals/',
            {'amount': '100.00', 'currency': 'USD', 'payout_destination': 'sandbox-destination'},
            format='json',
            HTTP_IDEMPOTENCY_KEY='workflow-withdrawal-1',
        )
        self.assertEqual(withdrawal.status_code, 201, withdrawal.data)
        self.assertEqual(withdrawal.data['status'], 'pending')
        self.assertEqual(withdrawal.data['fee_amount'], '1.25')
        stored = self.client.get('/api/v1/withdrawals/').data['results'][0]
        self.assertEqual(stored['id'], withdrawal.data['id'])
        wallet = self.user.wallets.get(currency='USD')
        self.assertEqual(account_balance(wallet.ledger_accounts.get(account_type=LedgerAccount.Type.RESERVED)), Decimal('100.00'))

    def test_ptc_view_session_records_reward_and_click(self):
        self._rule('currency.decimal_places', '2', currency='USD')
        self._rule('ptc.advertisement.minimum_budget', '1.00', currency='USD')
        self._rule('ptc.advertisement.maximum_budget', '100.00', currency='USD')
        self._rule('ptc.advertisement.allowed_durations', [1])
        self._rule('ptc.funding_policy', 'reserve_on_submission')
        self._rule('ptc.repeat_cooldown_seconds', '0', currency='USD')
        self._rule('ptc.click.reward', '0.25', currency='USD')
        self._rule('ptc.click.advertiser_charge', '0.50', currency='USD')
        self._fund_wallet(self.advertiser, '10.00')
        advertiser_client = APIClient()
        advertiser_client.force_authenticate(self.advertiser)
        quote = advertiser_client.post(
            '/api/v1/ptc/advertisements/quote/',
            {
                'currency': 'USD',
                'budget': '5.00',
                'reward_per_view': '0.25',
                'duration_seconds': 1,
            },
            format='json',
        )
        self.assertEqual(quote.status_code, 200, quote.data)
        created = advertiser_client.post(
            '/api/v1/ptc/advertisements/',
            {
                'title': 'Approved test campaign',
                'destination_url': 'https://example.com/campaign',
                'duration_seconds': 1,
                'budget': '5.00',
                'reward_per_view': '0.25',
                'currency': 'USD',
                'quote_token': quote.data['quote_token'],
            },
            format='json',
            HTTP_IDEMPOTENCY_KEY='workflow-ad-1',
        )
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.data['status'], Advertisement.Status.PENDING)
        advertiser_wallet = self.advertiser.wallets.get(currency='USD')
        self.assertEqual(
            account_balance(advertiser_wallet.ledger_accounts.get(account_type=LedgerAccount.Type.AVAILABLE)),
            Decimal('5.00'),
        )
        self.assertEqual(
            account_balance(advertiser_wallet.ledger_accounts.get(account_type=LedgerAccount.Type.RESERVED)),
            Decimal('5.00'),
        )
        replayed_ad = advertiser_client.post(
            '/api/v1/ptc/advertisements/',
            {
                'title': 'Approved test campaign',
                'destination_url': 'https://example.com/campaign',
                'duration_seconds': 1,
                'budget': '5.00',
                'reward_per_view': '0.25',
                'currency': 'USD',
                'quote_token': quote.data['quote_token'],
            },
            format='json',
            HTTP_IDEMPOTENCY_KEY='workflow-ad-1',
        )
        self.assertEqual(replayed_ad.status_code, 201, replayed_ad.data)
        self.assertEqual(replayed_ad.data['id'], created.data['id'])
        self.assertEqual(Advertisement.objects.filter(owner=self.advertiser).count(), 1)
        self.assertEqual(
            account_balance(advertiser_wallet.ledger_accounts.get(account_type=LedgerAccount.Type.RESERVED)),
            Decimal('5.00'),
        )
        review_advertisement(ad_id=created.data['id'], reviewer=self.reviewer, approved=True)

        self.client.force_authenticate(self.user)
        paused = advertiser_client.post(
            f"/api/v1/ptc/advertisements/{created.data['id']}/pause/",
            format='json',
        )
        self.assertEqual(paused.status_code, 200, paused.data)
        ads = self.client.get('/api/v1/ptc/advertisements/').data['results']
        self.assertEqual(ads, [])
        activated = advertiser_client.post(
            f"/api/v1/ptc/advertisements/{created.data['id']}/activate/",
            format='json',
        )
        self.assertEqual(activated.status_code, 200, activated.data)
        ads = self.client.get('/api/v1/ptc/advertisements/').data['results']
        self.assertEqual(len(ads), 1)
        with CaptureQueriesContext(connection) as captured_queries:
            session = self.client.post(
                '/api/v1/ptc/click-sessions/',
                {'advertisement_id': ads[0]['id']},
                format='json',
                HTTP_IDEMPOTENCY_KEY='workflow-click-start-1',
            )
        self.assertEqual(session.status_code, 201)
        if connection.vendor == 'postgresql':
            self.assertTrue(any(
                'FOR UPDATE OF "ptc_advertisement"' in query['sql']
                for query in captured_queries.captured_queries
            ))
        PTCClick.objects.filter(pk=session.data['id']).update(
            started_at=timezone.now() - timedelta(seconds=2),
        )
        complete = self.client.post(
            f"/api/v1/ptc/click-sessions/{session.data['id']}/complete/",
            {'claim_token': session.data['claim_token']},
            format='json',
            HTTP_IDEMPOTENCY_KEY='workflow-click-complete-1',
        )
        self.assertEqual(complete.status_code, 200)
        replayed = self.client.post(
            f"/api/v1/ptc/click-sessions/{session.data['id']}/complete/",
            {'claim_token': session.data['claim_token']},
            format='json',
            HTTP_IDEMPOTENCY_KEY='workflow-click-complete-1',
        )
        self.assertEqual(replayed.status_code, 200, replayed.data)
        self.assertEqual(replayed.data, complete.data)
        self.assertEqual(complete.data['reward_amount'], '0.25000000')
        self.assertEqual(PTCClick.objects.get(pk=session.data['id']).status, PTCClick.Status.COMPLETED)
        completed_clicks = self.client.get('/api/v1/ptc/clicks/?status=completed')
        self.assertEqual(completed_clicks.data['count'], 1)
        todays_clicks = self.client.get('/api/v1/ptc/clicks/?completed_today=true')
        self.assertEqual(todays_clicks.data['count'], 1)
        self.assertEqual(
            self.client.get('/api/v1/ptc/clicks/?status=invalid-status').status_code,
            400,
        )
        duplicate = self.client.post(
            '/api/v1/ptc/click-sessions/',
            {'advertisement_id': ads[0]['id']},
            format='json',
            HTTP_IDEMPOTENCY_KEY='workflow-click-start-duplicate',
        )
        self.assertEqual(duplicate.status_code, 409)
        wallet = self.user.wallets.get(currency='USD')
        self.assertEqual(account_balance(wallet.ledger_accounts.get(account_type=LedgerAccount.Type.AVAILABLE)), Decimal('0.25'))

    def test_advertisement_requires_a_valid_url_and_current_user_quote(self):
        self._rule('currency.decimal_places', '2', currency='USD')
        self._rule('ptc.advertisement.minimum_budget', '1.00', currency='USD')
        self._rule('ptc.advertisement.maximum_budget', '100.00', currency='USD')
        self._rule('ptc.advertisement.allowed_durations', [1])
        self._rule('ptc.funding_policy', 'reserve_on_submission')
        wallet = self._fund_wallet(self.advertiser, '10.00')
        client = APIClient()
        client.force_authenticate(self.advertiser)
        quote = client.post(
            '/api/v1/ptc/advertisements/quote/',
            {
                'currency': 'USD',
                'budget': '1.00',
                'reward_per_view': '0.50',
                'duration_seconds': 1,
            },
            format='json',
        )
        self.assertEqual(quote.status_code, 200, quote.data)

        payload = {
            'title': 'Valid customer ad',
            'destination_url': 'https://example.com/landing',
            'description': 'Safe test destination',
            'duration_seconds': 1,
            'budget': '1.00',
            'reward_per_view': '0.50',
            'currency': 'USD',
        }
        invalid_url = client.post(
            '/api/v1/ptc/advertisements/',
            {**payload, 'destination_url': 'javascript:alert(1)', 'quote_token': quote.data['quote_token']},
            format='json',
            HTTP_IDEMPOTENCY_KEY='workflow-invalid-ptc-url',
        )
        self.assertEqual(invalid_url.status_code, 400, invalid_url.data)
        missing_quote = client.post(
            '/api/v1/ptc/advertisements/',
            payload,
            format='json',
            HTTP_IDEMPOTENCY_KEY='workflow-missing-ptc-quote',
        )
        self.assertEqual(missing_quote.status_code, 409, missing_quote.data)
        another_user = self._user('ptc-quote-other-user@example.com')
        client.force_authenticate(another_user)
        other_user_quote = client.post(
            '/api/v1/ptc/advertisements/',
            {**payload, 'quote_token': quote.data['quote_token']},
            format='json',
            HTTP_IDEMPOTENCY_KEY='workflow-other-user-quote',
        )
        self.assertEqual(other_user_quote.status_code, 409, other_user_quote.data)
        poor_user = self._user('ptc-no-funds@example.com')
        client.force_authenticate(poor_user)
        poor_quote = client.post(
            '/api/v1/ptc/advertisements/quote/',
            {
                'currency': 'USD',
                'budget': '1.00',
                'reward_per_view': '0.50',
                'duration_seconds': 1,
            },
            format='json',
        )
        self.assertEqual(poor_quote.status_code, 200, poor_quote.data)
        no_funds = client.post(
            '/api/v1/ptc/advertisements/',
            {**payload, 'quote_token': poor_quote.data['quote_token']},
            format='json',
            HTTP_IDEMPOTENCY_KEY='workflow-ptc-insufficient-funds',
        )
        self.assertEqual(no_funds.status_code, 409, no_funds.data)
        self.assertFalse(Advertisement.objects.filter(owner=poor_user).exists())
        self.assertFalse(Advertisement.objects.filter(owner=self.advertiser).exists())
        self.assertEqual(
            account_balance(wallet.ledger_accounts.get(account_type=LedgerAccount.Type.AVAILABLE)),
            Decimal('10.00'),
        )
        self.assertEqual(
            account_balance(wallet.ledger_accounts.get(account_type=LedgerAccount.Type.RESERVED)),
            Decimal('0'),
        )

    @override_settings(CORS_ALLOWED_ORIGINS=['http://localhost:5173'])
    def test_advertisement_submission_cors_preflight_allows_idempotency_header(self):
        response = self.client.options(
            '/api/v1/ptc/advertisements/',
            HTTP_ORIGIN='http://localhost:5173',
            HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST',
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS='content-type,idempotency-key,x-csrftoken',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Access-Control-Allow-Origin'], 'http://localhost:5173')
        allowed_headers = {
            header.strip().lower()
            for header in response['Access-Control-Allow-Headers'].split(',')
        }
        self.assertIn('idempotency-key', allowed_headers)

    def test_ptc_quote_requires_authenticated_session_and_valid_csrf(self):
        self._rule('currency.decimal_places', '2', currency='USD')
        self._rule('ptc.advertisement.minimum_budget', '1.00', currency='USD')
        self._rule('ptc.advertisement.maximum_budget', '100.00', currency='USD')
        self._rule('ptc.advertisement.allowed_durations', [1])
        self._rule('ptc.funding_policy', 'reserve_on_submission')
        wallet = self._fund_wallet(self.advertiser, '2.00')
        payload = {
            'currency': 'USD',
            'budget': '1.00',
            'reward_per_view': '0.50',
            'duration_seconds': 1,
        }

        anonymous = APIClient()
        unauthenticated = anonymous.post(
            '/api/v1/ptc/advertisements/quote/',
            payload,
            format='json',
        )
        self.assertEqual(unauthenticated.status_code, 401)

        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.advertiser)
        bootstrap = client.get('/api/v1/auth/csrf/')
        self.assertEqual(bootstrap.status_code, 200)
        csrf_token = bootstrap.json()['csrf_token']
        missing_token = client.post(
            '/api/v1/ptc/advertisements/quote/',
            payload,
            format='json',
        )
        self.assertEqual(missing_token.status_code, 403)
        invalid_token = client.post(
            '/api/v1/ptc/advertisements/quote/',
            payload,
            format='json',
            HTTP_X_CSRFTOKEN='invalid-token',
        )
        self.assertEqual(invalid_token.status_code, 403)
        valid_token = client.post(
            '/api/v1/ptc/advertisements/quote/',
            payload,
            format='json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(valid_token.status_code, 200, valid_token.data)
        created = client.post(
            '/api/v1/ptc/advertisements/',
            {
                'title': 'Session authenticated campaign',
                'destination_url': 'https://example.com/session-campaign',
                'description': 'Created with session authentication and CSRF.',
                'duration_seconds': 1,
                'budget': '1.00',
                'reward_per_view': '0.50',
                'currency': 'USD',
                'quote_token': valid_token.data['quote_token'],
            },
            format='json',
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_IDEMPOTENCY_KEY='workflow-session-advertisement',
            HTTP_ORIGIN='http://localhost:5173',
        )
        self.assertEqual(created.status_code, 201, created.content)
        self.assertEqual(created['Access-Control-Allow-Origin'], 'http://localhost:5173')
        self.assertEqual(created.data['status'], Advertisement.Status.PENDING)
        self.assertEqual(
            account_balance(wallet.ledger_accounts.get(account_type=LedgerAccount.Type.AVAILABLE)),
            Decimal('1.00'),
        )
        self.assertEqual(
            account_balance(wallet.ledger_accounts.get(account_type=LedgerAccount.Type.RESERVED)),
            Decimal('1.00'),
        )

    def test_expired_advertisement_quote_does_not_reserve_budget(self):
        self._rule('currency.decimal_places', '2', currency='USD')
        self._rule('ptc.advertisement.minimum_budget', '1.00', currency='USD')
        self._rule('ptc.advertisement.maximum_budget', '100.00', currency='USD')
        self._rule('ptc.advertisement.allowed_durations', [1])
        self._rule('ptc.funding_policy', 'reserve_on_submission')
        wallet = self._fund_wallet(self.advertiser, '10.00')
        client = APIClient()
        client.force_authenticate(self.advertiser)
        quote = client.post(
            '/api/v1/ptc/advertisements/quote/',
            {
                'currency': 'USD',
                'budget': '2.00',
                'reward_per_view': '0.50',
                'duration_seconds': 1,
            },
            format='json',
        )
        self.assertEqual(quote.status_code, 200, quote.data)
        payload = {
            'title': 'Expired quote advertisement',
            'destination_url': 'https://example.com/expired-quote',
            'duration_seconds': 1,
            'budget': '2.00',
            'reward_per_view': '0.50',
            'currency': 'USD',
            'quote_token': quote.data['quote_token'],
        }
        expired_at = time.time() + 901
        with patch('django.core.signing.time.time', return_value=expired_at):
            expired = client.post(
                '/api/v1/ptc/advertisements/',
                payload,
                format='json',
                HTTP_IDEMPOTENCY_KEY='workflow-expired-ad-quote',
            )
        self.assertEqual(expired.status_code, 409, expired.data)
        self.assertFalse(Advertisement.objects.filter(owner=self.advertiser).exists())
        self.assertEqual(
            account_balance(wallet.ledger_accounts.get(account_type=LedgerAccount.Type.AVAILABLE)),
            Decimal('10.00'),
        )
        self.assertEqual(
            account_balance(wallet.ledger_accounts.get(account_type=LedgerAccount.Type.RESERVED)),
            Decimal('0'),
        )

    def test_advertisement_internal_error_rolls_back_funding_and_returns_http_error(self):
        self._rule('currency.decimal_places', '2', currency='USD')
        self._rule('ptc.advertisement.minimum_budget', '1.00', currency='USD')
        self._rule('ptc.advertisement.maximum_budget', '100.00', currency='USD')
        self._rule('ptc.advertisement.allowed_durations', [1])
        self._rule('ptc.funding_policy', 'reserve_on_submission')
        wallet = self._fund_wallet(self.advertiser, '10.00')
        client = APIClient()
        client.force_authenticate(self.advertiser)
        quote = client.post(
            '/api/v1/ptc/advertisements/quote/',
            {
                'currency': 'USD',
                'budget': '2.00',
                'reward_per_view': '0.50',
                'duration_seconds': 1,
            },
            format='json',
        )
        self.assertEqual(quote.status_code, 200, quote.data)
        client.raise_request_exception = False
        with patch('apps.ptc.services.post_journal', side_effect=RuntimeError('test ledger failure')):
            failed = client.post(
                '/api/v1/ptc/advertisements/',
                {
                    'title': 'Backend error test advertisement',
                    'destination_url': 'https://example.com/backend-error',
                    'duration_seconds': 1,
                    'budget': '2.00',
                    'reward_per_view': '0.50',
                    'currency': 'USD',
                    'quote_token': quote.data['quote_token'],
                },
                format='json',
                HTTP_IDEMPOTENCY_KEY='workflow-advertisement-server-error',
                HTTP_ORIGIN='http://localhost:5173',
            )
        self.assertEqual(failed.status_code, 500)
        self.assertEqual(failed['Access-Control-Allow-Origin'], 'http://localhost:5173')
        self.assertFalse(Advertisement.objects.filter(owner=self.advertiser).exists())
        self.assertEqual(
            account_balance(wallet.ledger_accounts.get(account_type=LedgerAccount.Type.AVAILABLE)),
            Decimal('10.00'),
        )
        self.assertEqual(
            account_balance(wallet.ledger_accounts.get(account_type=LedgerAccount.Type.RESERVED)),
            Decimal('0'),
        )

    def test_expired_ptc_session_cannot_be_completed(self):
        self._rule('currency.decimal_places', '2', currency='USD')
        self._rule('ptc.advertisement.minimum_budget', '1.00', currency='USD')
        self._rule('ptc.advertisement.maximum_budget', '100.00', currency='USD')
        self._rule('ptc.advertisement.allowed_durations', [1])
        self._rule('ptc.funding_policy', 'reserve_on_submission')
        self._fund_wallet(self.advertiser, '10.00')
        advertiser_client = APIClient()
        advertiser_client.force_authenticate(self.advertiser)
        quote = advertiser_client.post(
            '/api/v1/ptc/advertisements/quote/',
            {
                'currency': 'USD',
                'budget': '2.00',
                'reward_per_view': '0.50',
                'duration_seconds': 1,
            },
            format='json',
        )
        created = advertiser_client.post(
            '/api/v1/ptc/advertisements/',
            {
                'title': 'Expiry test advertisement',
                'destination_url': 'https://example.com/expiry',
                'duration_seconds': 1,
                'budget': '2.00',
                'reward_per_view': '0.50',
                'currency': 'USD',
                'quote_token': quote.data['quote_token'],
            },
            format='json',
            HTTP_IDEMPOTENCY_KEY='workflow-expiry-ad-create',
        )
        self.assertEqual(created.status_code, 201, created.data)
        review_advertisement(ad_id=created.data['id'], reviewer=self.reviewer, approved=True)
        self.client.force_authenticate(self.user)
        session = self.client.post(
            '/api/v1/ptc/click-sessions/',
            {'advertisement_id': created.data['id']},
            format='json',
            HTTP_IDEMPOTENCY_KEY='workflow-expiry-click-start',
        )
        self.assertEqual(session.status_code, 201, session.data)
        access = self.client.get('/api/v1/ptc/access/')
        self.assertTrue(access.data['active_view'])
        self.assertEqual(self.client.get('/api/v1/ptc/advertisements/').data['count'], 0)
        PTCClick.objects.filter(pk=session.data['id']).update(
            expires_at=timezone.now() - timedelta(seconds=1),
            started_at=timezone.now() - timedelta(minutes=5),
        )
        response = self.client.post(
            f"/api/v1/ptc/click-sessions/{session.data['id']}/complete/",
            {'claim_token': session.data['claim_token']},
            format='json',
            HTTP_IDEMPOTENCY_KEY='workflow-expiry-click-complete',
        )
        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(
            PTCClick.objects.get(pk=session.data['id']).status,
            PTCClick.Status.EXPIRED,
        )

    def test_admin_rejection_returns_customer_budget_once(self):
        self._rule('currency.decimal_places', '2', currency='USD')
        self._rule('ptc.advertisement.minimum_budget', '1.00', currency='USD')
        self._rule('ptc.advertisement.maximum_budget', '100.00', currency='USD')
        self._rule('ptc.advertisement.allowed_durations', [1])
        self._rule('ptc.funding_policy', 'reserve_on_submission')
        wallet = self._fund_wallet(self.advertiser, '10.00')
        advertiser_client = APIClient()
        advertiser_client.force_authenticate(self.advertiser)
        quote = advertiser_client.post(
            '/api/v1/ptc/advertisements/quote/',
            {
                'currency': 'USD',
                'budget': '2.00',
                'reward_per_view': '0.50',
                'duration_seconds': 1,
            },
            format='json',
        )
        created = advertiser_client.post(
            '/api/v1/ptc/advertisements/',
            {
                'title': 'Advertisement awaiting moderation',
                'destination_url': 'https://example.com/moderation',
                'duration_seconds': 1,
                'budget': '2.00',
                'reward_per_view': '0.50',
                'currency': 'USD',
                'quote_token': quote.data['quote_token'],
            },
            format='json',
            HTTP_IDEMPOTENCY_KEY='workflow-moderation-ad-create',
        )
        self.assertEqual(created.status_code, 201, created.data)

        admin = User.objects.create_superuser(
            email='ptc-review-admin@example.com',
            password='StrongPassphrase#2026',
            first_name='PTC',
            last_name='Reviewer',
        )
        admin_client = APIClient()
        admin_client.force_authenticate(admin)
        queue = admin_client.get('/api/v1/admin/ptc/review-queue/')
        self.assertEqual(queue.status_code, 200, queue.data)
        self.assertEqual([item['id'] for item in queue.data['results']], [created.data['id']])
        rejected = admin_client.post(
            f"/api/v1/admin/ptc/advertisements/{created.data['id']}/review/",
            {'approved': False, 'reason': 'Destination content is not allowed.'},
            format='json',
        )
        self.assertEqual(rejected.status_code, 200, rejected.data)
        self.assertEqual(rejected.data['status'], Advertisement.Status.REJECTED)
        self.assertEqual(
            account_balance(wallet.ledger_accounts.get(account_type=LedgerAccount.Type.AVAILABLE)),
            Decimal('10.00'),
        )
        self.assertEqual(
            account_balance(wallet.ledger_accounts.get(account_type=LedgerAccount.Type.RESERVED)),
            Decimal('0'),
        )
        duplicate = admin_client.post(
            f"/api/v1/admin/ptc/advertisements/{created.data['id']}/review/",
            {'approved': False, 'reason': 'Duplicate review.'},
            format='json',
        )
        self.assertEqual(duplicate.status_code, 409, duplicate.data)
        self.assertEqual(
            LedgerJournal.objects.filter(
                journal_type='ptc_ad_budget_release',
                source_type='ptc_advertisement',
                source_id=created.data['id'],
            ).count(),
            1,
        )

    def test_advertiser_sets_view_reward_and_budget_quote_caps_views_and_refunds_remainder(self):
        self._rule('currency.decimal_places', '2', currency='USD')
        self._rule('ptc.advertisement.minimum_budget', '1.00', currency='USD')
        self._rule('ptc.advertisement.maximum_budget', '100.00', currency='USD')
        self._rule('ptc.advertisement.allowed_durations', [1])
        self._rule('ptc.funding_policy', 'reserve_on_submission')
        self._fund_wallet(self.advertiser, '10.00')
        advertiser_client = APIClient()
        advertiser_client.force_authenticate(self.advertiser)

        quote = advertiser_client.post(
            '/api/v1/ptc/advertisements/quote/',
            {
                'currency': 'USD',
                'budget': '100.00',
                'reward_per_view': '0.70',
                'duration_seconds': 1,
            },
            format='json',
        )
        self.assertEqual(quote.status_code, 200, quote.data)
        self.assertEqual(quote.data['max_impressions'], 142)
        self.assertEqual(quote.data['max_spend'], '99.40')
        self.assertEqual(quote.data['unallocated_budget'], '0.60')

        referrer = self._user('customer-ad-referrer@example.com')
        Referral.objects.create(
            referrer=referrer,
            referred_user=self.user,
            referral_code_snapshot='customer-ad-invite',
            status=Referral.Status.ACTIVE,
        )
        campaign_quote = advertiser_client.post(
            '/api/v1/ptc/advertisements/quote/',
            {
                'currency': 'USD',
                'budget': '1.00',
                'reward_per_view': '0.70',
                'duration_seconds': 1,
            },
            format='json',
        )
        self.assertEqual(campaign_quote.status_code, 200, campaign_quote.data)
        created = advertiser_client.post(
            '/api/v1/ptc/advertisements/',
            {
                'title': 'Customer-funded campaign',
                'description': 'A test advertisement',
                'destination_url': 'https://example.com/customer-campaign',
                'duration_seconds': 1,
                'budget': '1.00',
                'reward_per_view': '0.70',
                'currency': 'USD',
                'quote_token': campaign_quote.data['quote_token'],
            },
            format='json',
            HTTP_IDEMPOTENCY_KEY='workflow-customer-ad-1',
        )
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.data['max_impressions'], 1)
        self.assertEqual(created.data['max_spend'], '0.70')
        self.assertEqual(created.data['unallocated_budget'], '0.30')
        review_advertisement(ad_id=created.data['id'], reviewer=self.reviewer, approved=True)

        self.client.force_authenticate(self.user)
        session = self.client.post(
            '/api/v1/ptc/click-sessions/',
            {'advertisement_id': created.data['id']},
            format='json',
            HTTP_IDEMPOTENCY_KEY='workflow-customer-ad-click-start',
        )
        self.assertEqual(session.status_code, 201, session.data)
        PTCClick.objects.filter(pk=session.data['id']).update(
            started_at=timezone.now() - timedelta(seconds=2),
        )
        completed = self.client.post(
            f"/api/v1/ptc/click-sessions/{session.data['id']}/complete/",
            {'claim_token': session.data['claim_token']},
            format='json',
            HTTP_IDEMPOTENCY_KEY='workflow-customer-ad-click-complete',
        )
        self.assertEqual(completed.status_code, 200, completed.data)
        self.assertEqual(completed.data['reward_amount'], '0.70000000')
        self.assertEqual(Advertisement.objects.get(pk=created.data['id']).status, Advertisement.Status.ENDED)

        advertiser_wallet = self.advertiser.wallets.get(currency='USD')
        self.assertEqual(
            account_balance(advertiser_wallet.ledger_accounts.get(account_type=LedgerAccount.Type.AVAILABLE)),
            Decimal('9.30'),
        )
        self.assertEqual(
            account_balance(advertiser_wallet.ledger_accounts.get(account_type=LedgerAccount.Type.RESERVED)),
            Decimal('0'),
        )

        admin = User.objects.create_superuser(
            email='ptc-finance-admin@example.com',
            password='StrongPassphrase#2026',
            first_name='PTC',
            last_name='Admin',
        )
        admin_client = APIClient()
        admin_client.force_authenticate(admin)
        summary = admin_client.get('/api/v1/admin/ptc/financial-summary/')
        self.assertEqual(summary.status_code, 200, summary.data)
        usd = next(item for item in summary.data['currencies'] if item['currency'] == 'USD')
        self.assertEqual(usd['customer_advertiser_paid'], '0.70000000')
        self.assertEqual(usd['customer_ad_viewer_rewards'], '0.70000000')
        self.assertEqual(usd['total_referral_cost'], '0.00100000')
        self.assertEqual(usd['platform_ptc_cost'], '0.00100000')

    def test_platform_ad_pays_per_view_once_and_credits_the_referrer(self):
        admin = User.objects.create_superuser(
            email='platform-ad-admin@example.com',
            password='StrongPassphrase#2026',
            first_name='Platform',
            last_name='Admin',
        )
        referrer = self._user('ptc-referrer@example.com')
        Referral.objects.create(
            referrer=referrer,
            referred_user=self.user,
            referral_code_snapshot='ptc-invite',
            status=Referral.Status.ACTIVE,
        )
        admin_client = APIClient()
        admin_client.force_authenticate(admin)
        created = admin_client.post(
            '/api/v1/admin/ptc/advertisements/',
            {
                'title': 'Platform campaign',
                'destination_url': 'https://example.com/platform',
                'description': 'Test campaign',
                'duration_seconds': 1,
                'reward_per_view': '1.00',
                'budget': '1.00',
                'max_impressions': 1,
            },
            format='json',
        )
        self.assertEqual(created.status_code, 201, created.data)
        admin_ads = admin_client.get('/api/v1/admin/ptc/advertisements/')
        self.assertEqual(admin_ads.status_code, 200)
        self.assertEqual(admin_ads.data['results'][0]['amount_spent'], '0.00000000')

        self.client.force_authenticate(self.user)
        access = self.client.get('/api/v1/ptc/access/')
        self.assertEqual(access.data['free_views_remaining'], 42)
        ads = self.client.get('/api/v1/ptc/advertisements/').data['results']
        self.assertEqual(len(ads), 1)
        session = self.client.post(
            '/api/v1/ptc/click-sessions/',
            {'advertisement_id': created.data['id']},
            format='json',
            HTTP_IDEMPOTENCY_KEY='platform-ad-click-start',
        )
        self.assertEqual(session.status_code, 201, session.data)
        PTCClick.objects.filter(pk=session.data['id']).update(
            started_at=timezone.now() - timedelta(seconds=2),
        )
        completed = self.client.post(
            f"/api/v1/ptc/click-sessions/{session.data['id']}/complete/",
            {'claim_token': session.data['claim_token']},
            format='json',
            HTTP_IDEMPOTENCY_KEY='platform-ad-click-complete',
        )
        self.assertEqual(completed.status_code, 200, completed.data)
        self.assertEqual(completed.data['reward_amount'], '1.00000000')
        self.assertEqual(completed.data['referral_commission'], '0.001')
        self.assertEqual(
            account_balance(self.user.wallets.get(currency='USD').ledger_accounts.get(
                account_type=LedgerAccount.Type.AVAILABLE,
            )),
            Decimal('1.00'),
        )
        self.assertEqual(
            account_balance(referrer.wallets.get(currency='USD').ledger_accounts.get(
                account_type=LedgerAccount.Type.AVAILABLE,
            )),
            Decimal('0.001'),
        )
        self.assertIsNotNone(PTCClick.objects.get(pk=session.data['id']).referral_journal_id)

        ad = Advertisement.objects.get(pk=created.data['id'])
        self.assertEqual(ad.status, Advertisement.Status.ENDED)
        admin_ads = admin_client.get('/api/v1/admin/ptc/advertisements/')
        self.assertEqual(admin_ads.data['results'][0]['completed_impressions'], 1)
        self.assertEqual(admin_ads.data['results'][0]['amount_spent'], '1.00000000')
        summary = admin_client.get('/api/v1/admin/ptc/financial-summary/')
        self.assertEqual(summary.status_code, 200, summary.data)
        usd = next(item for item in summary.data['currencies'] if item['currency'] == 'USD')
        self.assertEqual(usd['platform_ad_viewer_rewards'], '1.00000000')
        self.assertEqual(usd['platform_ad_referral_cost'], '0.00100000')
        self.assertEqual(usd['platform_ptc_cost'], '1.00100000')
        self.assertEqual(self.client.get('/api/v1/ptc/advertisements/').data['count'], 0)

    def test_usd_withdrawals_require_a_plan_and_a_twenty_day_wait(self):
        self._rule('withdrawal.minimum', '1.00', currency='USD')
        self._rule('withdrawal.maximum', '200.00', currency='USD')
        self._rule('withdrawal.fee.fixed', '0.00', currency='USD')
        self._rule('withdrawal.fee.percentage', '0.00', currency='USD')
        self._rule('currency.decimal_places', '2', currency='USD')
        self._rule('currency.rounding_mode', 'ROUND_HALF_UP', currency='USD')
        self.client.force_authenticate(self.user)
        payload = {'amount': '100.00', 'currency': 'USD', 'payout_destination': 'destination'}
        no_plan = self.client.post(
            '/api/v1/withdrawals/',
            payload,
            format='json',
            HTTP_IDEMPOTENCY_KEY='withdraw-no-plan',
        )
        self.assertEqual(no_plan.status_code, 409)

        plan = Plan.objects.create(
            code='withdrawal-wait-test',
            name='Withdrawal wait test',
            price=Decimal('1.00'),
            currency='USD',
            version=1,
            status=Plan.Status.PUBLISHED,
        )
        wallet = self._fund_wallet(self.user, '1.00')
        accounts = lock_wallet_accounts(wallet)
        plan_revenue = system_account(
            code=f'test:withdrawal-wait-revenue:{self.user.pk}',
            currency='USD',
            account_type=LedgerAccount.Type.REVENUE,
        )
        plan_journal = post_journal(
            journal_type='plan_subscription',
            source_type='plan',
            source_id=plan.pk,
            actor=self.user,
            lines=[
                (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.DEBIT, Decimal('1.00')),
                (plan_revenue, LedgerEntry.Side.CREDIT, Decimal('1.00')),
            ],
        )
        purchase_time = timezone.now() - timedelta(days=19)
        LedgerJournal.objects.filter(pk=plan_journal.pk).update(posted_at=purchase_time)
        subscription = PlanSubscription.objects.create(
            user=self.user,
            plan=plan,
            plan_snapshot={'features': {'daily_limit': 42}},
            status=PlanSubscription.Status.ACTIVE,
            starts_at=purchase_time,
            ledger_journal=plan_journal,
        )
        recent_plan = self.client.post(
            '/api/v1/withdrawals/',
            payload,
            format='json',
            HTTP_IDEMPOTENCY_KEY='withdraw-recent-plan',
        )
        self.assertEqual(recent_plan.status_code, 409)
