import json
import os
import secrets
import sys
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.development')
django.setup()

from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.utils import timezone

from apps.accounts.models import RoleAssignment, User
from apps.business_rules.models import RuleVersion
from apps.payment_providers.models import PaymentProvider
from apps.plans.models import Plan, PlanSubscription
from apps.plans.services import subscribe
from apps.profiles.models import UserProfile
from apps.ptc.services import (
    create_advertisement,
    create_platform_advertisement,
    issue_advertisement_quote_token,
    quote_advertisement_budget,
)
from apps.tickets.models import Ticket, TicketMessage
from apps.wallet.models import LedgerAccount, LedgerEntry
from apps.wallet.services import ensure_wallet, post_journal
from apps.withdrawals.services import create_withdrawal


ADMIN_PERMISSIONS = (
    'accounts.manage_users',
    'accounts.assign_roles',
    'withdrawals.review_withdrawalrequest',
    'deposits.reconcile_depositrequest',
    'withdrawals.pay_withdrawalrequest',
    'ptc.review_advertisement',
    'ptc.manage_platform_advertisements',
    'commissions.view_commission',
    'commissions.approve_commission',
    'commissions.pay_commission',
    'plans.manage_plans',
    'audit.view_auditevent',
    'tickets.manage_ticket',
    'contact.manage_contactmessage',
    'blog.manage_blogpost',
    'policies.manage_policyrevision',
)


def load_credentials():
    credentials_path = Path(os.environ['ADSENZE_TEST_CREDENTIALS']).resolve()
    lines = credentials_path.read_text(encoding='utf-8-sig').splitlines()
    values = {}
    current = None
    for line in lines:
        if line.startswith('User: '):
            current = 'ordinary'
            values[current] = {'email': line.removeprefix('User: ')}
        elif line.startswith('Password: ') and current:
            values[current]['password'] = line.removeprefix('Password: ')
            if current == 'ordinary':
                current = None
        elif line.startswith('Staff operator: '):
            current = 'admin'
            values[current] = {'email': line.removeprefix('Staff operator: ')}
        elif line.startswith('Password: ') and current == 'admin':
            values[current]['password'] = line.removeprefix('Password: ')
            current = None
    if set(values) != {'ordinary', 'admin'} or any(
        not values[role].get('password') for role in values
    ):
        raise RuntimeError('The local credentials file is incomplete.')
    return values


def add_rule(admin, key, value, *, currency='USD', scope='global'):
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
        changed_by=admin,
        change_reason='Explicit isolated local test configuration',
    )


def fund_wallet(user, amount):
    wallet = ensure_wallet(user, 'USD')
    available = wallet.ledger_accounts.get(
        account_type=LedgerAccount.Type.AVAILABLE,
    )
    clearing = LedgerAccount.objects.create(
        code=f'test:seed:{user.pk}:USD',
        currency='USD',
        account_type=LedgerAccount.Type.ASSET,
    )
    post_journal(
        journal_type='test_funding',
        source_type='test_fixture',
        source_id=f'{user.pk}:USD',
        actor=user,
        lines=[
            (clearing, LedgerEntry.Side.DEBIT, Decimal(amount)),
            (available, LedgerEntry.Side.CREDIT, Decimal(amount)),
        ],
    )
    return wallet


def main():
    if not settings.DEBUG or not settings.SANDBOX_ONLY:
        raise RuntimeError('Test seeding requires DEBUG and SANDBOX_ONLY settings.')
    if settings.CRYPTO_DEPOSIT_WALLETS:
        raise RuntimeError('Test seeding refuses real cryptocurrency deposit addresses.')
    database_name = str(settings.DATABASES['default']['NAME'])
    expected_database = str(Path(os.environ['ADSENZE_TEST_DATABASE']).resolve())
    if Path(database_name).resolve() != Path(expected_database):
        raise RuntimeError('The configured database is not the dedicated isolated test database.')
    if User.objects.exists():
        raise RuntimeError('Refusing to seed a non-empty isolated test database.')

    credentials = load_credentials()
    user = User.objects.create_user(
        email=credentials['ordinary']['email'],
        password=credentials['ordinary']['password'],
        first_name='Local',
        last_name='Tester',
        email_verified=True,
    )
    admin = User.objects.create_user(
        email=credentials['admin']['email'],
        password=credentials['admin']['password'],
        first_name='Local',
        last_name='Operator',
        email_verified=True,
        is_staff=True,
        is_superuser=False,
    )
    UserProfile.objects.create(user=user, country='Testland', locale='en')
    UserProfile.objects.create(user=admin, country='Testland', locale='en')

    group = Group.objects.create(name='Local Test Operations')
    permissions = []
    for code in ADMIN_PERMISSIONS:
        app_label, codename = code.split('.', 1)
        permission = Permission.objects.filter(
            content_type__app_label=app_label,
            codename=codename,
        ).first()
        if permission is None:
            raise RuntimeError(f'Required explicit admin permission is missing: {code}')
        permissions.append(permission)
    group.permissions.set(permissions)
    admin.groups.add(group)
    RoleAssignment.objects.create(user=admin, group=group, granted_by=admin)

    fund_wallet(user, '1000.00')
    plan = Plan.objects.get(code='google-pro', status=Plan.Status.PUBLISHED)
    subscription_payload, _ = subscribe(
        user=user,
        plan=plan,
        idempotency_key=f'local-test-plan-{secrets.token_hex(12)}',
    )
    historic_start = timezone.now() - timedelta(days=21)
    PlanSubscription.objects.filter(pk=subscription_payload['id']).update(
        starts_at=historic_start,
        ends_at=historic_start + timedelta(days=30),
        created_at=historic_start,
    )

    quote = quote_advertisement_budget(
        currency='USD',
        budget='25.00',
        reward_per_view='0.50',
        duration_seconds=15,
    )
    quote_token = issue_advertisement_quote_token(user=user, quote=quote)
    create_advertisement(
        user=user,
        idempotency_key=f'local-test-ad-{secrets.token_hex(12)}',
        payload={
            'title': 'Seeded customer campaign - pending review',
            'description': 'Disposable local review scenario. No external visit is required.',
            'destination_url': 'https://example.com/local-test-campaign',
            'duration_seconds': 15,
            'budget': '25.00',
            'reward_per_view': '0.50',
            'currency': 'USD',
            'quote_token': quote_token,
        },
    )
    create_platform_advertisement(
        user=admin,
        payload={
            'title': 'Seeded platform campaign',
            'description': 'Local sandbox advertisement for click-session testing.',
            'destination_url': 'https://example.com/local-test-platform',
            'duration_seconds': 15,
            'budget': '100.00',
            'reward_per_view': '0.25',
            'max_impressions': 400,
        },
    )

    add_rule(admin, 'withdrawal.minimum', '100.00')
    add_rule(admin, 'withdrawal.maximum', '500.00')
    add_rule(admin, 'withdrawal.fee.fixed', '0.25')
    add_rule(admin, 'withdrawal.fee.percentage', '1')
    add_rule(admin, 'currency.rounding_mode', 'ROUND_HALF_UP')
    create_withdrawal(
        user=user,
        payload={
            'amount': '100.00',
            'currency': 'USD',
            'payout_destination': 'LOCAL-ONLY-TEST-DESTINATION',
        },
        idempotency_key=f'local-test-withdrawal-{secrets.token_hex(12)}',
    )

    ticket = Ticket.objects.create(
        user=user,
        assigned_to=admin,
        subject='Seeded local test support ticket',
        priority=Ticket.Priority.NORMAL,
    )
    TicketMessage.objects.create(
        ticket=ticket,
        sender=user,
        message='This is disposable test data for the local isolated environment.',
    )

    live_provider = PaymentProvider(
        code='local-test-live-guard',
        display_name='Must never be saved',
        enabled=True,
        mode=PaymentProvider.Mode.LIVE,
        supported_currencies=['USD'],
    )
    try:
        live_provider.full_clean()
    except Exception as error:
        from django.core.exceptions import ValidationError

        if not isinstance(error, ValidationError):
            raise
    else:
        raise RuntimeError('SANDBOX_ONLY did not reject a live provider configuration.')

    if PaymentProvider.objects.filter(enabled=True).exists():
        raise RuntimeError('A payment provider must not be enabled without a verified integration.')
    if admin.is_superuser or not admin.is_staff:
        raise RuntimeError('The test operator must be staff, but must not be a superuser.')

    print(
        'Seeded isolated test data: 2 users (1 ordinary, 1 non-superuser staff), '
        '3 plans, 1 funded pending user ad, 1 active platform ad, 1 pending withdrawal, '
        '1 support ticket, and test-only ledger balances.'
    )
    print(f'Admin role permissions: {", ".join(ADMIN_PERMISSIONS)}')


if __name__ == '__main__':
    main()
