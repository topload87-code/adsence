import csv
import io
import uuid
from decimal import Decimal
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.db import transaction
from django.db.models import Count, Exists, Max, OuterRef, Q, Sum
from django.http import Http404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.parsers import MultiPartParser
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import RoleAssignment, User
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.blog.models import BlogCategory, BlogPost
from apps.business_rules.models import RuleVersion
from apps.common.pagination import StandardPagination
from apps.common.permissions import AuthenticatedPermission, IsStaffWithPermission
from apps.common.crypto import decrypt_sensitive_value
from apps.contact.models import ContactMessage
from apps.commissions.models import Commission
from apps.commissions.services import approve_commission, pay_commission
from apps.deposits.models import DepositRequest
from apps.deposits.services import approve_crypto_deposit, reject_deposit_request
from apps.plans.models import Coupon, Plan, PlanGrant, PlanSubscription
from apps.plans.services import grant_plan, revoke_plan_grant
from apps.ptc.models import Advertisement, PTCClick
from apps.ptc.services import (
    REFERRAL_PTC_REWARD,
    create_platform_advertisement,
    review_advertisement,
    transition_advertisement,
)
from apps.policies.models import Policy, PolicyRevision
from apps.tickets.models import Ticket, TicketMessage
from apps.wallet.models import LedgerEntry, LedgerJournal, Wallet
from apps.wallet.services import create_admin_wallet_transaction, wallet_balances
from apps.withdrawals.models import WithdrawalRequest
from apps.withdrawals.services import (
    approve_withdrawal,
    mark_withdrawal_failed,
    mark_withdrawal_paid,
    mark_withdrawal_processing,
    reject_withdrawal,
)

PLATFORM_AD_BULK_COLUMNS = (
    'title',
    'destination_url',
    'description',
    'duration_seconds',
    'reward_per_view',
    'budget',
    'max_impressions',
)
PLATFORM_AD_BULK_MAX_ROWS = 500
PLATFORM_AD_BULK_MAX_FILE_SIZE = 5 * 1024 * 1024
PLATFORM_AD_BULK_MAX_UNCOMPRESSED_SIZE = 20 * 1024 * 1024


class AdminPlatformAdvertisementBulkUploadSerializer(serializers.Serializer):
    file = serializers.FileField()


class AdminPlatformAdvertisementBulkResultSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    title = serializers.CharField()
    destination_url = serializers.URLField()
    status = serializers.CharField()


class AdminPlatformAdvertisementBulkResponseSerializer(serializers.Serializer):
    created_count = serializers.IntegerField()
    advertisements = AdminPlatformAdvertisementBulkResultSerializer(many=True)


def _validate_platform_ad_payload(data):
    allowed = set(PLATFORM_AD_BULK_COLUMNS)
    required = allowed - {'description'}
    if set(data.keys()) - allowed or not required.issubset(data.keys()):
        raise serializers.ValidationError({
            'detail': 'Provide title, destination_url, duration_seconds, reward_per_view, budget, and max_impressions; description is optional.',
        })
    payload = {
        'title': serializers.CharField(max_length=160, trim_whitespace=True).run_validation(data['title']),
        'description': serializers.CharField(max_length=10000, allow_blank=True, required=False).run_validation(
            data.get('description') if data.get('description') is not None else ''
        ),
        'destination_url': serializers.URLField(max_length=2048).run_validation(data['destination_url']),
        'duration_seconds': serializers.IntegerField(min_value=1, max_value=3600).run_validation(data['duration_seconds']),
        'reward_per_view': serializers.DecimalField(max_digits=20, decimal_places=8, min_value=0).run_validation(
            data['reward_per_view']
        ),
        'budget': serializers.DecimalField(max_digits=20, decimal_places=8, min_value=0).run_validation(data['budget']),
        'max_impressions': serializers.IntegerField(min_value=1, max_value=1000000).run_validation(data['max_impressions']),
    }
    if payload['reward_per_view'] <= 0 or payload['budget'] <= 0:
        raise serializers.ValidationError({'detail': 'Reward and budget must be positive.'})
    return payload


def _read_platform_ad_bulk_rows(upload):
    filename = str(upload.name or '').lower()
    if not filename.endswith(('.xlsx', '.csv')):
        raise serializers.ValidationError({'file': 'Upload an .xlsx Excel file or a .csv file exported from Excel.'})
    if upload.size > PLATFORM_AD_BULK_MAX_FILE_SIZE:
        raise serializers.ValidationError({'file': 'The upload may not exceed 5 MB.'})

    content = upload.read(PLATFORM_AD_BULK_MAX_FILE_SIZE + 1)
    if len(content) > PLATFORM_AD_BULK_MAX_FILE_SIZE:
        raise serializers.ValidationError({'file': 'The upload may not exceed 5 MB.'})

    if filename.endswith('.csv'):
        try:
            csv_content = content.decode('utf-8-sig')
            try:
                dialect = csv.Sniffer().sniff(csv_content[:4096], delimiters=',;\t')
            except csv.Error:
                dialect = csv.excel
            reader = csv.reader(io.StringIO(csv_content, newline=''), dialect)
            table = list(reader)
        except (UnicodeDecodeError, csv.Error):
            raise serializers.ValidationError({'file': 'The CSV file must be valid UTF-8.'})
        if not table:
            raise serializers.ValidationError({'file': 'The spreadsheet is empty.'})
        headers = [str(value or '').strip() for value in table[0]]
        raw_rows = [
            (row_number, dict(zip(headers, values)))
            for row_number, values in enumerate(table[1:], start=2)
            if any(str(value or '').strip() for value in values)
        ]
    else:
        from openpyxl import load_workbook
        from openpyxl.utils.exceptions import InvalidFileException

        workbook = None
        try:
            with ZipFile(io.BytesIO(content)) as archive:
                files = archive.infolist()
                if (
                    len(files) > 1000
                    or sum(item.file_size for item in files) > PLATFORM_AD_BULK_MAX_UNCOMPRESSED_SIZE
                ):
                    raise serializers.ValidationError({'file': 'The uncompressed Excel file may not exceed 20 MB.'})
            workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=False)
            sheet = workbook.active
            if sheet is None:
                raise serializers.ValidationError({'file': 'The Excel file does not contain a worksheet.'})
            if sheet.max_row is None or sheet.max_row < 1:
                raise serializers.ValidationError({'file': 'The spreadsheet is empty.'})
            if sheet.max_row > PLATFORM_AD_BULK_MAX_ROWS + 1:
                raise serializers.ValidationError({'file': f'A spreadsheet may contain at most {PLATFORM_AD_BULK_MAX_ROWS} advertisements.'})
            row_iterator = sheet.iter_rows(values_only=False)
            header_cells = next(row_iterator, ())
            headers = [str(cell.value or '').strip() for cell in header_cells]
            raw_rows = []
            for row_number, cells in enumerate(row_iterator, start=2):
                if all(cell.value is None or str(cell.value).strip() == '' for cell in cells):
                    continue
                if any(cell.data_type == 'f' for cell in cells):
                    raise serializers.ValidationError({'file': f'Formula cells are not allowed (row {row_number}). Enter values instead.'})
                raw_rows.append((row_number, dict(zip(headers, (cell.value for cell in cells)))))
        except serializers.ValidationError:
            raise
        except (BadZipFile, InvalidFileException, OSError, ParseError, ValueError, KeyError):
            raise serializers.ValidationError({'file': 'The Excel file is invalid or could not be read.'})
        finally:
            if workbook is not None:
                workbook.close()

    if len(headers) != len(set(headers)):
        raise serializers.ValidationError({'file': 'Column names must be unique.'})
    missing_columns = set(PLATFORM_AD_BULK_COLUMNS) - set(headers)
    if missing_columns:
        raise serializers.ValidationError({
            'file': f'Missing required columns: {", ".join(sorted(missing_columns))}.',
        })
    if len(raw_rows) > PLATFORM_AD_BULK_MAX_ROWS:
        raise serializers.ValidationError({'file': f'A spreadsheet may contain at most {PLATFORM_AD_BULK_MAX_ROWS} advertisements.'})
    if not raw_rows:
        raise serializers.ValidationError({'file': 'Add at least one advertisement row below the header.'})
    return raw_rows


class AdminWithdrawalReviewView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'withdrawals.review_withdrawalrequest'

    def post(self, request, withdrawal_id):
        action = request.data.get('action')
        if action == 'approve':
            item = approve_withdrawal(withdrawal_id=withdrawal_id, reviewer=request.user, request=request)
        elif action == 'processing':
            item = mark_withdrawal_processing(withdrawal_id=withdrawal_id, reviewer=request.user, request=request)
        elif action == 'failed':
            item = mark_withdrawal_failed(
                withdrawal_id=withdrawal_id,
                reviewer=request.user,
                reason=request.data.get('reason', ''),
                request=request,
            )
        elif action == 'reject':
            item = reject_withdrawal(
                withdrawal_id=withdrawal_id,
                reviewer=request.user,
                reason=request.data.get('reason', ''),
                request=request,
            )
        else:
            raise serializers.ValidationError({'action': 'Choose approve, reject, processing, or failed.'})
        return Response(_withdrawal_data(item))


class AdminDashboardView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'accounts.manage_users'

    def get(self, request):
        now = timezone.now()
        return Response({
            'users_total': User.objects.count(),
            'users_active': User.objects.filter(status=User.Status.ACTIVE).count(),
            'users_joined_today': User.objects.filter(date_joined__date=timezone.localdate(now)).count(),
            'subscriptions_active': PlanSubscription.objects.filter(
                status=PlanSubscription.Status.ACTIVE,
                starts_at__lte=now,
            ).filter(Q(ends_at__isnull=True) | Q(ends_at__gt=now)).count(),
            'deposits_pending': DepositRequest.objects.filter(status=DepositRequest.Status.PENDING).count(),
            'withdrawals_pending': WithdrawalRequest.objects.filter(
                status__in=[WithdrawalRequest.Status.PENDING, WithdrawalRequest.Status.APPROVED],
            ).count(),
            'advertisements_pending': Advertisement.objects.filter(status=Advertisement.Status.PENDING).count(),
            'tickets_open': Ticket.objects.exclude(
                status__in=[Ticket.Status.RESOLVED, Ticket.Status.CLOSED],
            ).count(),
            'commissions_pending': Commission.objects.filter(status=Commission.Status.PENDING).count(),
        })


class AdminCouponInputSerializer(serializers.Serializer):
    code = serializers.RegexField(r'^[A-Za-z0-9][A-Za-z0-9_-]*$', max_length=32)
    discount_type = serializers.ChoiceField(choices=Coupon.DiscountType.choices)
    discount_value = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'))
    currency = serializers.RegexField(r'^[A-Za-z]{3}$', required=False, default='USD')
    is_active = serializers.BooleanField(required=False, default=True)
    starts_at = serializers.DateTimeField(required=False, allow_null=True)
    ends_at = serializers.DateTimeField(required=False, allow_null=True)
    max_uses = serializers.IntegerField(min_value=1, required=False, allow_null=True)

    def validate(self, attrs):
        discount_type = attrs['discount_type']
        discount_value = attrs['discount_value']
        if discount_type == Coupon.DiscountType.PERCENTAGE and discount_value > 100:
            raise serializers.ValidationError({'discount_value': 'Percentage discounts cannot exceed 100.'})
        starts_at = attrs.get('starts_at')
        ends_at = attrs.get('ends_at')
        if starts_at and ends_at and ends_at <= starts_at:
            raise serializers.ValidationError({'ends_at': 'The end date must be later than the start date.'})
        return attrs


class AdminCouponListCreateView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'plans.manage_plans'

    def get(self, request):
        coupons = Coupon.objects.annotate(usage_count=Count('redemptions')).order_by('-created_at')
        paginator = StandardPagination()
        page = paginator.paginate_queryset(coupons, request, view=self)
        return paginator.get_paginated_response([{
            'id': str(coupon.pk),
            'code': coupon.code,
            'discount_type': coupon.discount_type,
            'discount_value': str(coupon.discount_value),
            'currency': coupon.currency,
            'is_active': coupon.is_active,
            'starts_at': coupon.starts_at,
            'ends_at': coupon.ends_at,
            'max_uses': coupon.max_uses,
            'usage_count': coupon.usage_count,
            'created_at': coupon.created_at,
        } for coupon in page])

    def post(self, request):
        serializer = AdminCouponInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        coupon = Coupon(**serializer.validated_data)
        coupon.full_clean()
        coupon.save()
        record_event(
            action='admin.coupon.created',
            actor=request.user,
            resource=coupon,
            request=request,
            metadata={
                'code': coupon.code,
                'discount_type': coupon.discount_type,
                'discount_value': str(coupon.discount_value),
                'currency': coupon.currency,
                'max_uses': coupon.max_uses,
            },
        )
        return Response({
            'id': str(coupon.pk),
            'code': coupon.code,
            'discount_type': coupon.discount_type,
            'discount_value': str(coupon.discount_value),
            'currency': coupon.currency,
            'is_active': coupon.is_active,
            'starts_at': coupon.starts_at,
            'ends_at': coupon.ends_at,
            'max_uses': coupon.max_uses,
            'usage_count': 0,
            'created_at': coupon.created_at,
        }, status=201)


class AdminWithdrawalListView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'withdrawals.review_withdrawalrequest'

    def get(self, request):
        items = WithdrawalRequest.objects.filter(
            status__in=[WithdrawalRequest.Status.PENDING, WithdrawalRequest.Status.APPROVED]
        ).select_related('user').order_by('submitted_at')
        paginator = StandardPagination()
        page = paginator.paginate_queryset(items, request, view=self)
        return paginator.get_paginated_response([_withdrawal_data(item) for item in page])


class AdminDepositListView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'deposits.reconcile_depositrequest'

    def get(self, request):
        items = DepositRequest.objects.filter(status=DepositRequest.Status.PENDING).select_related('user', 'provider').order_by('created_at')
        paginator = StandardPagination()
        page = paginator.paginate_queryset(items, request, view=self)
        return paginator.get_paginated_response([{
            'id': str(item.pk),
            'user_id': str(item.user_id),
            'user_email': item.user.email,
            'provider': item.provider.code if item.provider_id else 'crypto_manual_review',
            'reference': item.public_reference,
            'amount': str(item.amount),
            'currency': item.currency,
            'asset': item.asset,
            'network': item.network,
            'wallet_address': item.wallet_address,
            'transaction_hash': item.transaction_hash,
            'status': item.status,
            'rejection_reason': item.rejection_reason,
            'created_at': item.created_at,
        } for item in page])


class AdminDepositReviewView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'deposits.reconcile_depositrequest'

    def post(self, request, deposit_id):
        action = request.data.get('action')
        if action == 'approve':
            deposit = approve_crypto_deposit(
                deposit_id=deposit_id,
                reviewer=request.user,
                manual_verification_confirmed=request.data.get('manual_verification_confirmed') is True,
                request=request,
            )
        elif action == 'reject':
            deposit = reject_deposit_request(
                deposit_id=deposit_id,
                reviewer=request.user,
                reason=request.data.get('reason', ''),
                request=request,
            )
        else:
            raise serializers.ValidationError({'action': 'Choose approve or reject.'})
        return Response({
            'id': str(deposit.pk),
            'status': deposit.status,
            'ledger_journal_id': str(deposit.ledger_journal_id) if deposit.ledger_journal_id else None,
        })


class AdminWithdrawalPaidView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'withdrawals.pay_withdrawalrequest'

    def post(self, request, withdrawal_id):
        item = mark_withdrawal_paid(
            withdrawal_id=withdrawal_id,
            reviewer=request.user,
            evidence={
                'payout_reference': request.data.get('payout_reference', request.data.get('transaction_reference', '')),
                'paid_amount': request.data.get('paid_amount'),
                'currency': request.data.get('currency'),
                'destination_mask': request.data.get('destination_mask'),
                'executed_at': request.data.get('executed_at'),
                'external_execution_confirmed': request.data.get('external_execution_confirmed'),
                'supporting_reference': request.data.get('supporting_reference'),
            },
            request=request,
        )
        return Response(_withdrawal_data(item))


class AdminAdvertisementReviewView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'ptc.review_advertisement'

    def post(self, request, ad_id):
        approved = request.data.get('approved')
        if not isinstance(approved, bool):
            raise serializers.ValidationError({'approved': 'A boolean approval decision is required.'})
        ad = review_advertisement(
            ad_id=ad_id,
            reviewer=request.user,
            approved=approved,
            reason=request.data.get('reason', ''),
            request=request,
        )
        record_event(
            action='ptc.advertisement.reviewed',
            actor=request.user,
            resource=ad,
            request=request,
            metadata={'approved': approved, 'reason': request.data.get('reason', '')},
        )
        return Response({'id': str(ad.pk), 'status': ad.status})


class AdminCustomerAdvertisementListView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'ptc.review_advertisement'

    def get(self, request):
        items = Advertisement.objects.filter(
            status=Advertisement.Status.PENDING,
            is_platform_campaign=False,
        ).select_related('owner', 'funding_journal').annotate(
            completed_impressions=Count(
                'clicks',
                filter=Q(clicks__status=PTCClick.Status.COMPLETED),
            ),
            amount_spent=Sum(
                'clicks__advertiser_charge',
                filter=Q(clicks__status=PTCClick.Status.COMPLETED),
            ),
        ).order_by('created_at')
        paginator = StandardPagination()
        page = paginator.paginate_queryset(items, request, view=self)
        return paginator.get_paginated_response([{
            'id': str(item.pk),
            'owner_email': item.owner.email,
            'title': item.title,
            'description': item.description,
            'destination_url': item.destination_url,
            'duration_seconds': item.duration_seconds,
            'budget': str(item.budget),
            'currency': item.currency,
            'reward_per_view': str(item.reward_per_view) if item.reward_per_view is not None else None,
            'max_impressions': item.max_impressions,
            'completed_impressions': item.completed_impressions,
            'amount_spent': format(item.amount_spent or 0, '.8f'),
            'funding_status': item.funding_journal.state if item.funding_journal_id else 'missing',
            'created_at': item.created_at,
        } for item in page])


class AdminPlatformAdvertisementStatusView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'ptc.manage_platform_advertisements'

    def post(self, request, ad_id):
        action = request.data.get('action')
        if action not in {'pause', 'activate'}:
            raise serializers.ValidationError({'action': 'Choose pause or activate.'})
        ad = transition_advertisement(
            ad_id=ad_id,
            actor=request.user,
            action=action,
        )
        record_event(
            action=f'ptc.platform_advertisement.{action}d',
            actor=request.user,
            resource=ad,
            request=request,
            metadata={'status': ad.status},
        )
        return Response({'id': str(ad.pk), 'status': ad.status})


class AdminPlatformAdvertisementListCreateView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'ptc.manage_platform_advertisements'

    def get(self, request):
        items = Advertisement.objects.filter(is_platform_campaign=True).annotate(
            completed_impressions=Count(
                'clicks',
                filter=Q(clicks__status=PTCClick.Status.COMPLETED),
            ),
            amount_spent=Sum(
                'clicks__advertiser_charge',
                filter=Q(clicks__status=PTCClick.Status.COMPLETED),
            ),
        ).order_by('-created_at')
        paginator = StandardPagination()
        page = paginator.paginate_queryset(items, request, view=self)
        return paginator.get_paginated_response([{
            'id': str(item.pk),
            'title': item.title,
            'destination_url': item.destination_url,
            'duration_seconds': item.duration_seconds,
            'budget': str(item.budget),
            'reward_per_view': str(item.reward_per_view),
            'max_impressions': item.max_impressions,
            'completed_impressions': item.completed_impressions,
            'amount_spent': format(item.amount_spent or 0, '.8f'),
            'status': item.status,
            'created_at': item.created_at,
        } for item in page])

    def post(self, request):
        payload = _validate_platform_ad_payload(request.data)
        ad = create_platform_advertisement(user=request.user, payload=payload, request=request)
        return Response({
            'id': str(ad.pk),
            'title': ad.title,
            'destination_url': ad.destination_url,
            'duration_seconds': ad.duration_seconds,
            'budget': str(ad.budget),
            'reward_per_view': str(ad.reward_per_view),
            'max_impressions': ad.max_impressions,
            'status': ad.status,
            'created_at': ad.created_at,
        }, status=201)


class AdminPlatformAdvertisementBulkCreateView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'ptc.manage_platform_advertisements'
    parser_classes = [MultiPartParser]

    @extend_schema(
        request=AdminPlatformAdvertisementBulkUploadSerializer,
        responses={201: AdminPlatformAdvertisementBulkResponseSerializer},
    )
    def post(self, request):
        uploaded_file = request.FILES.get('file')
        if uploaded_file is None:
            raise serializers.ValidationError({'file': 'Choose an Excel or CSV file to upload.'})

        raw_rows = _read_platform_ad_bulk_rows(uploaded_file)
        validated_rows = []
        row_errors = []
        for row_number, row in raw_rows:
            try:
                validated_rows.append(_validate_platform_ad_payload(row))
            except serializers.ValidationError as error:
                row_errors.append({'row': row_number, 'errors': error.detail})
        if row_errors:
            raise serializers.ValidationError({'rows': row_errors})

        with transaction.atomic():
            advertisements = [
                create_platform_advertisement(user=request.user, payload=payload, request=request)
                for payload in validated_rows
            ]
        return Response({
            'created_count': len(advertisements),
            'advertisements': [{
                'id': str(ad.pk),
                'title': ad.title,
                'destination_url': ad.destination_url,
                'status': ad.status,
            } for ad in advertisements],
        }, status=201)


class AdminPtcFinancialSummaryView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'ptc.manage_platform_advertisements'

    def get(self, request):
        rows = PTCClick.objects.filter(
            status=PTCClick.Status.COMPLETED,
        ).values(
            'currency',
            'advertisement__is_platform_campaign',
        ).annotate(
            views=Count('id'),
            viewer_rewards=Sum('reward_amount'),
            advertiser_charges=Sum('advertiser_charge'),
        )
        totals = {}
        for row in rows:
            currency = row['currency']
            item = totals.setdefault(currency, {
                'currency': currency,
                'customer_ad_views': 0,
                'customer_advertiser_paid': Decimal('0'),
                'customer_ad_viewer_rewards': Decimal('0'),
                'platform_ad_views': 0,
                'platform_ad_viewer_rewards': Decimal('0'),
                'customer_ad_referral_cost': Decimal('0'),
                'platform_ad_referral_cost': Decimal('0'),
            })
            if row['advertisement__is_platform_campaign']:
                item['platform_ad_views'] = row['views']
                item['platform_ad_viewer_rewards'] = row['viewer_rewards'] or Decimal('0')
            else:
                item['customer_ad_views'] = row['views']
                item['customer_advertiser_paid'] = row['advertiser_charges'] or Decimal('0')
                item['customer_ad_viewer_rewards'] = row['viewer_rewards'] or Decimal('0')

        referral_rows = PTCClick.objects.filter(
            status=PTCClick.Status.COMPLETED,
            referral_journal__isnull=False,
        ).values(
            'advertisement__is_platform_campaign',
        ).annotate(referral_count=Count('id'))
        for row in referral_rows:
            item = totals.setdefault('USD', {
                'currency': 'USD',
                'customer_ad_views': 0,
                'customer_advertiser_paid': Decimal('0'),
                'customer_ad_viewer_rewards': Decimal('0'),
                'platform_ad_views': 0,
                'platform_ad_viewer_rewards': Decimal('0'),
                'customer_ad_referral_cost': Decimal('0'),
                'platform_ad_referral_cost': Decimal('0'),
            })
            cost = Decimal(row['referral_count']) * REFERRAL_PTC_REWARD
            if row['advertisement__is_platform_campaign']:
                item['platform_ad_referral_cost'] = cost
            else:
                item['customer_ad_referral_cost'] = cost

        currencies = []
        for item in totals.values():
            referral_cost = item['customer_ad_referral_cost'] + item['platform_ad_referral_cost']
            platform_cost = (
                item['platform_ad_viewer_rewards']
                + referral_cost
            )
            currencies.append({
                key: (format(value, '.8f') if isinstance(value, Decimal) else value)
                for key, value in {
                    **item,
                    'total_referral_cost': referral_cost,
                    'platform_ptc_cost': platform_cost,
                }.items()
            })
        return Response({'currencies': sorted(currencies, key=lambda item: item['currency'])})


class AdminCommissionListView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'commissions.view_commission'

    def get(self, request):
        items = Commission.objects.select_related('beneficiary', 'source_user', 'rule_version')
        status_value = request.query_params.get('status')
        if status_value:
            if status_value not in Commission.Status.values:
                raise serializers.ValidationError({'status': 'Choose a supported commission status.'})
            items = items.filter(status=status_value)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(items, request, view=self)
        return paginator.get_paginated_response([_commission_data(item) for item in page])


class AdminCommissionApproveView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'commissions.approve_commission'

    def post(self, request, commission_id):
        item = approve_commission(commission_id=commission_id, reviewer=request.user, request=request)
        return Response(_commission_data(item))


class AdminCommissionPayView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'commissions.pay_commission'

    def post(self, request, commission_id):
        item = pay_commission(
            commission_id=commission_id,
            reviewer=request.user,
            idempotency_key=request.headers.get('Idempotency-Key'),
            request=request,
        )
        return Response(_commission_data(item))


class AdminUserDetailView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'accounts.manage_users'

    def get(self, request, user_id):
        user = _admin_user_queryset().filter(pk=user_id).first()
        if user is None:
            raise Http404
        return Response(_admin_user_data(user))

    @transaction.atomic
    def patch(self, request, user_id):
        user = _admin_user_queryset().select_for_update().filter(pk=user_id).first()
        if user is None:
            raise Http404
        allowed_fields = {
            'status',
            'reason',
            'withdrawal_wait_days_override',
            'withdrawal_restriction_exempt',
        }
        if set(request.data.keys()) - allowed_fields:
            raise serializers.ValidationError({'detail': 'Only account status, suspension reason, and withdrawal policy may be changed here.'})
        status_value = request.data.get('status', user.status)
        if status_value not in User.Status.values:
            raise serializers.ValidationError({'status': 'Choose a supported account status.'})
        if user.pk == request.user.pk and status_value != User.Status.ACTIVE:
            raise serializers.ValidationError({'status': 'You cannot suspend or close your own admin account.'})
        reason = serializers.CharField(max_length=500, trim_whitespace=True, required=False, allow_blank=True).run_validation(
            request.data.get('reason', user.status_reason)
        )
        if status_value == User.Status.SUSPENDED and not reason:
            raise serializers.ValidationError({'reason': 'A reason is required when suspending an account.'})
        before_status = user.status
        before_reason = user.status_reason
        before_wait_days = user.withdrawal_wait_days_override
        before_exempt = user.withdrawal_restriction_exempt
        wait_days = user.withdrawal_wait_days_override
        if 'withdrawal_wait_days_override' in request.data:
            wait_days = serializers.IntegerField(
                min_value=0,
                max_value=3650,
                allow_null=True,
            ).run_validation(request.data['withdrawal_wait_days_override'])
        exempt = user.withdrawal_restriction_exempt
        if 'withdrawal_restriction_exempt' in request.data:
            exempt = serializers.BooleanField().run_validation(request.data['withdrawal_restriction_exempt'])
        user.status = status_value
        user.status_reason = reason if status_value != User.Status.ACTIVE else ''
        user.is_active = status_value == User.Status.ACTIVE
        user.withdrawal_wait_days_override = wait_days
        user.withdrawal_restriction_exempt = exempt
        user.save(update_fields=[
            'status',
            'status_reason',
            'is_active',
            'withdrawal_wait_days_override',
            'withdrawal_restriction_exempt',
            'updated_at',
        ])
        if before_status != user.status or before_reason != user.status_reason:
            record_event(
                action='admin.user.status_changed',
                actor=request.user,
                resource=user,
                request=request,
                metadata={'before': before_status, 'after': user.status, 'reason': user.status_reason},
            )
        if before_wait_days != wait_days or before_exempt != exempt:
            record_event(
                action='admin.user.withdrawal_policy_changed',
                actor=request.user,
                resource=user,
                request=request,
                metadata={
                    'before': {
                        'wait_days_override': before_wait_days,
                        'restriction_exempt': before_exempt,
                    },
                    'after': {
                        'wait_days_override': wait_days,
                        'restriction_exempt': exempt,
                    },
                },
            )
        return Response(_admin_user_data(user))


class AdminUserListView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'accounts.manage_users'

    def get(self, request):
        users = _admin_user_queryset().order_by('-date_joined')
        search = request.query_params.get('q', '').strip()
        if search:
            users = users.filter(
                Q(email__icontains=search)
                | Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
            )
        status_value = request.query_params.get('status')
        if status_value:
            if status_value not in User.Status.values:
                raise serializers.ValidationError({'status': 'Choose a supported account status.'})
            users = users.filter(status=status_value)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(users, request, view=self)
        return paginator.get_paginated_response([_admin_user_data(user) for user in page])


class AdminFinancialUserSearchView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'wallet.add_ledgerjournal'

    def get(self, request):
        search = request.query_params.get('q', '').strip()
        if not search:
            return Response({'results': []})
        users = User.objects.filter(
            Q(email__icontains=search)
            | Q(first_name__icontains=search)
            | Q(last_name__icontains=search)
        )
        try:
            user_id = uuid.UUID(search)
        except ValueError:
            pass
        else:
            users = User.objects.filter(Q(pk=user_id) | Q(pk__in=users.values('pk')))
        return Response({
            'results': [
                {
                    'id': str(user.pk),
                    'email': user.email,
                    'first_name': user.first_name,
                    'last_name': user.last_name,
                }
                for user in users.order_by('email')[:10]
            ],
        })


class AdminUserWalletListView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'wallet.add_ledgerjournal'

    def get(self, request, user_id):
        if not User.objects.filter(pk=user_id).exists():
            raise Http404
        wallets = Wallet.objects.filter(user_id=user_id).order_by('currency')
        return Response([
            {
                'currency': wallet.currency,
                'status': wallet.status,
                **{key: str(value) for key, value in wallet_balances(wallet).items()},
            }
            for wallet in wallets
        ])


class AdminUserTransactionListView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'wallet.add_ledgerjournal'

    def get(self, request, user_id):
        if not User.objects.filter(pk=user_id).exists():
            raise Http404
        entries = LedgerEntry.objects.filter(
            account__wallet__user_id=user_id,
            journal__state__in=[LedgerJournal.State.POSTED, LedgerJournal.State.REVERSED],
        ).select_related('journal', 'account').order_by('-created_at', '-id')[:25]
        return Response([
            {
                'id': str(entry.pk),
                'type': entry.journal.journal_type,
                'side': entry.side,
                'amount': str(entry.amount),
                'currency': entry.currency,
                'created_at': entry.created_at,
                'admin_operation': entry.journal.metadata.get('admin_operation'),
                'admin_manual': entry.journal.metadata.get('admin_manual', False),
                'description': entry.journal.metadata.get('description', ''),
                'reference': entry.journal.metadata.get('reference', ''),
                'withdrawal_status': entry.journal.metadata.get('withdrawal_status'),
                'external_payment': entry.journal.metadata.get('external_payment'),
            }
            for entry in entries
        ])


class AdminWalletTransactionInputSerializer(serializers.Serializer):
    user_id = serializers.UUIDField()
    operation = serializers.ChoiceField(choices=('deposit', 'withdrawal', 'balance_credit', 'balance_debit'))
    amount = serializers.DecimalField(
        max_digits=21,
        decimal_places=9,
    )
    currency = serializers.RegexField(r'^[A-Za-z]{3}$')
    reason = serializers.CharField(max_length=500, trim_whitespace=True, required=False, allow_blank=True, default='')
    reference = serializers.CharField(max_length=200, trim_whitespace=True, required=False, allow_blank=True, default='')
    payout_destination = serializers.CharField(max_length=500, trim_whitespace=True, required=False, allow_blank=True, default='')
    payout_status = serializers.ChoiceField(choices=('pending', 'paid'), required=False, default='pending')

    def validate_currency(self, value):
        currency = value.upper()
        if currency not in {'USD', *settings.WITHDRAWAL_NETWORKS.keys()}:
            raise serializers.ValidationError('Choose a supported wallet currency.')
        return currency

    def validate(self, attrs):
        minimum = Decimal('0.000000001') if attrs.get('currency') == 'TON' else Decimal('0.00000001')
        if attrs['amount'] < minimum:
            raise serializers.ValidationError({
                'amount': f'Amount must be at least {minimum} {attrs["currency"]}.',
            })
        return attrs


class AdminWalletTransactionCreateView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'wallet.add_ledgerjournal'

    def post(self, request):
        serializer = AdminWalletTransactionInputSerializer(data=request.data)
        if set(request.data.keys()) - set(serializer.fields.keys()):
            raise serializers.ValidationError({'detail': 'Unknown fields are not allowed.'})
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(pk=serializer.validated_data['user_id']).first()
        if user is None:
            raise Http404
        result, status_code = create_admin_wallet_transaction(
            user=user,
            operation=serializer.validated_data['operation'],
            amount=serializer.validated_data['amount'],
            currency=serializer.validated_data['currency'],
            reason=serializer.validated_data['reason'],
            reference=serializer.validated_data['reference'],
            payout_destination=serializer.validated_data['payout_destination'],
            payout_status=serializer.validated_data['payout_status'],
            actor=request.user,
            idempotency_key=request.headers.get('Idempotency-Key'),
            request=request,
        )
        return Response(result, status=status_code)


class AdminPlanGrantInputSerializer(serializers.Serializer):
    user_id = serializers.UUIDField()
    plan_id = serializers.UUIDField()
    starts_at = serializers.DateTimeField(required=False)
    duration_days = serializers.IntegerField(min_value=1, max_value=3650)
    reason = serializers.CharField(max_length=500, trim_whitespace=True)


class AdminPlanGrantListCreateView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'plans.manage_plan_activations'

    def get(self, request):
        grants = PlanGrant.objects.select_related('user', 'plan', 'granted_by').order_by('-created_at')
        paginator = StandardPagination()
        page = paginator.paginate_queryset(grants, request, view=self)
        return paginator.get_paginated_response([{
            'id': str(grant.pk),
            'user_id': str(grant.user_id),
            'user_email': grant.user.email,
            'plan_id': str(grant.plan_id),
            'plan_code': grant.plan.code,
            'status': grant.status,
            'starts_at': grant.starts_at,
            'ends_at': grant.ends_at,
            'duration_days': grant.duration_days,
            'reason': grant.reason,
            'granted_by': grant.granted_by.email,
            'created_at': grant.created_at,
        } for grant in page])

    @transaction.atomic
    def post(self, request):
        serializer = AdminPlanGrantInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = User.objects.select_for_update().filter(pk=data['user_id']).first()
        plan = Plan.objects.select_for_update().filter(pk=data['plan_id']).first()
        if user is None or plan is None:
            raise Http404
        grant, subscription = grant_plan(
            user=user,
            plan=plan,
            granted_by=request.user,
            starts_at=data.get('starts_at') or timezone.now(),
            duration_days=data['duration_days'],
            reason=data['reason'],
            request=request,
        )
        return Response({
            'id': str(grant.pk),
            'subscription_id': str(subscription.pk),
            'activation_type': subscription.activation_type,
            'status': grant.status,
            'starts_at': grant.starts_at,
            'ends_at': grant.ends_at,
            'duration_days': grant.duration_days,
            'reason': grant.reason,
            'granted_by': grant.granted_by.email,
            'ledger_journal_id': None,
        }, status=201)


class AdminPlanGrantRevokeView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'plans.manage_plan_activations'

    @transaction.atomic
    def post(self, request, grant_id):
        reason = serializers.CharField(max_length=500, trim_whitespace=True).run_validation(
            request.data.get('reason', '')
        )
        if not reason:
            raise serializers.ValidationError({'reason': 'A revocation reason is required.'})
        grant = revoke_plan_grant(
            grant_id=grant_id,
            revoked_by=request.user,
            reason=reason,
            request=request,
        )
        return Response({'id': str(grant.pk), 'status': grant.status, 'reason': grant.revoke_reason})


class AdminPlanPriceVersionView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'plans.manage_plans'

    @transaction.atomic
    def post(self, request, plan_id):
        if set(request.data.keys()) != {'price', 'reason'}:
            raise serializers.ValidationError({'detail': 'Provide only price and reason.'})
        now = timezone.now()
        plan = Plan.objects.select_for_update().filter(
            pk=plan_id,
            status=Plan.Status.PUBLISHED,
        ).filter(
            Q(active_to__isnull=True) | Q(active_to__gt=now),
        ).first()
        if plan is None:
            raise Http404
        price = serializers.DecimalField(max_digits=20, decimal_places=8, min_value=0).run_validation(
            request.data.get('price')
        )
        reason = serializers.CharField(max_length=500, trim_whitespace=True).run_validation(
            request.data.get('reason')
        )
        next_version = (Plan.objects.filter(code=plan.code).aggregate(max_version=Max('version'))['max_version'] or 0) + 1
        Plan.objects.filter(
            code=plan.code,
            status=Plan.Status.PUBLISHED,
        ).filter(
            Q(active_to__isnull=True) | Q(active_to__gt=now),
        ).update(active_to=now, updated_at=now)
        new_plan = Plan(
            code=plan.code,
            name=plan.name,
            description=plan.description,
            price=price,
            currency=plan.currency,
            version=next_version,
            features=plan.features,
            status=Plan.Status.PUBLISHED,
            active_from=now,
        )
        new_plan.full_clean()
        new_plan.save()
        record_event(
            action='admin.plan.price_changed',
            actor=request.user,
            resource=new_plan,
            request=request,
            metadata={
                'previous_version': plan.version,
                'new_version': new_plan.version,
                'previous_price': str(plan.price),
                'new_price': str(new_plan.price),
                'reason': reason,
            },
        )
        return Response({
            'id': str(new_plan.pk),
            'code': new_plan.code,
            'name': new_plan.name,
            'description': new_plan.description,
            'price': str(new_plan.price),
            'currency': new_plan.currency,
            'version': new_plan.version,
            'features': new_plan.features,
        }, status=201)


class AdminRoleListCreateView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'accounts.assign_roles'

    def get(self, request):
        groups = Group.objects.prefetch_related('permissions').order_by('name')
        return Response([
            {
                'id': group.pk,
                'name': group.name,
                'permissions': [
                    f'{permission.content_type.app_label}.{permission.codename}'
                    for permission in group.permissions.all()
                ],
            }
            for group in groups
        ])

    @transaction.atomic
    def post(self, request):
        name = serializers.CharField(max_length=150, trim_whitespace=True).run_validation(request.data.get('name'))
        if Group.objects.filter(name=name).exists():
            raise serializers.ValidationError({'name': 'A role with this name already exists.'})
        permission_codes = request.data.get('permissions', [])
        permissions = _role_permissions_for_actor(request.user, permission_codes)
        group = Group.objects.create(name=name)
        group.permissions.set(permissions)
        record_event(action='admin.role.created', actor=request.user, resource=group, request=request, metadata={'permissions': permission_codes})
        return Response({'id': group.pk, 'name': group.name, 'permissions': permission_codes}, status=201)


def _role_permissions_for_actor(actor, permission_codes):
    if not isinstance(permission_codes, list) or len(permission_codes) > 50:
        raise serializers.ValidationError({'permissions': 'Provide up to 50 permission codes.'})
    permissions = []
    for value in permission_codes:
        if not isinstance(value, str) or '.' not in value:
            raise serializers.ValidationError({'permissions': 'Permission codes must use app_label.codename format.'})
        app_label, codename = value.split('.', 1)
        permission = Permission.objects.filter(
            content_type__app_label=app_label,
            codename=codename,
        ).first()
        if permission is None or app_label in {'admin', 'sessions'}:
            raise serializers.ValidationError({'permissions': f'Permission "{value}" is not assignable.'})
        if not actor.is_superuser and not actor.has_perm(f'{app_label}.{codename}'):
            raise serializers.ValidationError({
                'permissions': f'You cannot grant permission "{value}".',
            })
        permissions.append(permission)
    return permissions


class AdminRoleDetailView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'accounts.assign_roles'

    @transaction.atomic
    def patch(self, request, role_id):
        group = Group.objects.filter(pk=role_id).first()
        if group is None:
            raise Http404
        if set(request.data.keys()) - {'name', 'permissions'}:
            raise serializers.ValidationError({'detail': 'Only role name and permissions may be changed.'})
        if 'name' in request.data:
            name = serializers.CharField(max_length=150, trim_whitespace=True).run_validation(request.data['name'])
            if Group.objects.exclude(pk=group.pk).filter(name=name).exists():
                raise serializers.ValidationError({'name': 'A role with this name already exists.'})
            group.name = name
        if 'permissions' in request.data:
            permission_codes = request.data['permissions']
            permissions = _role_permissions_for_actor(request.user, permission_codes)
            group.permissions.set(permissions)
        group.save()
        record_event(action='admin.role.updated', actor=request.user, resource=group, request=request)
        return Response({'id': group.pk, 'name': group.name})

    def delete(self, request, role_id):
        group = Group.objects.filter(pk=role_id).first()
        if group is None:
            raise Http404
        if RoleAssignment.objects.filter(group=group).exists():
            raise serializers.ValidationError('Revoke all role assignments before deleting this role.')
        role_name = group.name
        group.delete()
        record_event(action='admin.role.deleted', actor=request.user, request=request, metadata={'role': role_name})
        return Response(status=204)


class AdminUserRoleView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'accounts.assign_roles'

    @transaction.atomic
    def put(self, request, user_id, role_id):
        user = User.objects.select_for_update().filter(pk=user_id).first()
        group = Group.objects.filter(pk=role_id).first()
        if user is None or group is None:
            raise Http404
        if not request.user.is_superuser and any(
            not request.user.has_perm(
                f'{permission.content_type.app_label}.{permission.codename}'
            )
            for permission in group.permissions.select_related('content_type')
        ):
            raise serializers.ValidationError({
                'role': 'You cannot assign a role that grants permissions you do not have.',
            })
        granted_at = request.data.get('granted_at')
        expires_at = request.data.get('expires_at')
        granted_at = timezone.now() if granted_at in (None, '') else serializers.DateTimeField().run_validation(granted_at)
        expires_at = None if expires_at in (None, '') else serializers.DateTimeField().run_validation(expires_at)
        if expires_at is not None and expires_at <= granted_at:
            raise serializers.ValidationError({'expires_at': 'Expiration must be later than the assignment start time.'})
        assignment, created = RoleAssignment.objects.get_or_create(
            user=user,
            group=group,
            defaults={'granted_by': request.user, 'granted_at': granted_at, 'expires_at': expires_at},
        )
        assignment.revoked_at = None
        assignment.granted_by = request.user
        assignment.granted_at = granted_at
        assignment.expires_at = expires_at
        assignment.save(update_fields=['revoked_at', 'granted_by', 'granted_at', 'expires_at'])
        if assignment.is_effective:
            user.groups.add(group)
        else:
            user.groups.remove(group)
        record_event(action='admin.role.granted', actor=request.user, resource=user, request=request, metadata={'role': group.name})
        return Response({
            'user_id': str(user.pk),
            'role_id': group.pk,
            'active': assignment.is_effective,
            'granted_at': assignment.granted_at,
            'expires_at': assignment.expires_at,
        }, status=201 if created else 200)

    @transaction.atomic
    def delete(self, request, user_id, role_id):
        assignment = RoleAssignment.objects.select_for_update().filter(
            user_id=user_id,
            group_id=role_id,
            revoked_at__isnull=True,
        ).first()
        if assignment is None:
            raise Http404
        assignment.revoked_at = timezone.now()
        assignment.save(update_fields=['revoked_at'])
        assignment.user.groups.remove(assignment.group)
        record_event(
            action='admin.role.revoked',
            actor=request.user,
            resource=assignment.user,
            request=request,
            metadata={'role': assignment.group.name},
        )
        return Response(status=204)


class AdminRuleListCreateView(APIView):
    permission_classes = [AuthenticatedPermission]

    def get(self, request):
        if not request.user.is_staff or not request.user.has_perm('business_rules.view_business_rules'):
            return Response({'error': {'code': 'permission_denied', 'message': 'You do not have permission to view business rules.', 'fields': {}, 'request_id': getattr(request, 'request_id', None)}}, status=403)
        items = RuleVersion.objects.select_related('changed_by').order_by('key', 'scope', 'currency', '-version')
        paginator = StandardPagination()
        page = paginator.paginate_queryset(items, request, view=self)
        return paginator.get_paginated_response([_rule_data(item) for item in page])

    @transaction.atomic
    def post(self, request):
        if not request.user.is_staff or not request.user.has_perm('business_rules.manage_business_rules'):
            return Response({'error': {'code': 'permission_denied', 'message': 'You do not have permission to create business rule versions.', 'fields': {}, 'request_id': getattr(request, 'request_id', None)}}, status=403)
        key = serializers.CharField(max_length=100).run_validation(request.data.get('key'))
        scope = serializers.CharField(max_length=64, required=False, default='global').run_validation(request.data.get('scope', 'global'))
        currency = serializers.CharField(max_length=3, required=False, allow_blank=True, default='').run_validation(request.data.get('currency', ''))
        value = serializers.JSONField().run_validation(request.data.get('value'))
        reason = serializers.CharField(max_length=500, trim_whitespace=True).run_validation(request.data.get('change_reason'))
        latest = RuleVersion.objects.select_for_update().filter(
            key=key,
            scope=scope,
            currency=currency.upper(),
        ).order_by('-version').first()
        previous = latest.version if latest else 0
        rule = RuleVersion(
            key=key,
            scope=scope,
            currency=currency.upper(),
            version=previous + 1,
            value=value,
            active=True,
            effective_from=timezone.now(),
            changed_by=request.user,
            change_reason=reason,
        )
        rule.full_clean()
        rule.save()
        record_event(
            action='business_rule.version_created',
            actor=request.user,
            resource=rule,
            request=request,
            metadata={'key': key, 'scope': scope, 'currency': currency.upper(), 'version': rule.version, 'reason': reason},
        )
        return Response(_rule_data(rule), status=201)


class AdminAuditEventListView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'audit.view_auditevent'

    def get(self, request):
        items = AuditEvent.objects.select_related('actor').order_by('-created_at')
        action = request.query_params.get('action')
        if action:
            items = items.filter(action=action)
        resource_type = request.query_params.get('resource_type')
        if resource_type:
            items = items.filter(resource_type=resource_type)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(items, request, view=self)
        return paginator.get_paginated_response([{
            'id': str(item.pk),
            'actor_id': str(item.actor_id) if item.actor_id else None,
            'action': item.action,
            'resource_type': item.resource_type,
            'resource_id': item.resource_id,
            'request_id': item.request_id,
            'outcome': item.outcome,
            'metadata': item.metadata,
            'created_at': item.created_at,
        } for item in page])


class AdminTicketListView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'tickets.manage_ticket'

    def get(self, request):
        items = Ticket.objects.select_related('user', 'assigned_to').order_by('-updated_at')
        paginator = StandardPagination()
        page = paginator.paginate_queryset(items, request, view=self)
        return paginator.get_paginated_response([_ticket_data(item) for item in page])


class AdminTicketDetailView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'tickets.manage_ticket'

    def get(self, request, ticket_id):
        ticket = Ticket.objects.select_related('user').filter(pk=ticket_id).first()
        if ticket is None:
            raise Http404
        data = _ticket_data(ticket)
        data['user_email'] = ticket.user.email
        data['messages'] = [
            {
                'id': str(message.pk),
                'sender_id': str(message.sender_id),
                'sender_email': message.sender.email,
                'sender_is_staff': message.sender.is_staff,
                'message': message.message,
                'created_at': message.created_at,
            }
            for message in ticket.messages.filter(is_internal=False).select_related('sender')
        ]
        return Response(data)

    @transaction.atomic
    def patch(self, request, ticket_id):
        ticket = Ticket.objects.select_for_update().filter(pk=ticket_id).first()
        if ticket is None:
            raise Http404
        allowed = {'status', 'priority', 'assigned_to_id'}
        if set(request.data.keys()) - allowed:
            raise serializers.ValidationError({'detail': 'Only status, priority, and assignee may be changed.'})
        if 'status' in request.data:
            if request.data['status'] not in Ticket.Status.values:
                raise serializers.ValidationError({'status': 'Choose a supported ticket status.'})
            ticket.status = request.data['status']
            if ticket.status in {Ticket.Status.RESOLVED, Ticket.Status.CLOSED}:
                ticket.closed_at = ticket.closed_at or timezone.now()
            else:
                ticket.closed_at = None
        if 'priority' in request.data:
            if request.data['priority'] not in Ticket.Priority.values:
                raise serializers.ValidationError({'priority': 'Choose a supported priority.'})
            ticket.priority = request.data['priority']
        if 'assigned_to_id' in request.data:
            assigned = User.objects.filter(pk=request.data['assigned_to_id'], is_staff=True).first()
            if assigned is None:
                raise serializers.ValidationError({'assigned_to_id': 'Choose an active support staff account.'})
            ticket.assigned_to = assigned
        ticket.save()
        record_event(action='admin.ticket.updated', actor=request.user, resource=ticket, request=request)
        return Response(_ticket_data(ticket))


class AdminTicketReplyView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'tickets.manage_ticket'

    @transaction.atomic
    def post(self, request, ticket_id):
        ticket = Ticket.objects.select_for_update().filter(pk=ticket_id).first()
        if ticket is None:
            raise Http404
        if ticket.status in {Ticket.Status.RESOLVED, Ticket.Status.CLOSED}:
            raise serializers.ValidationError('Reopen this ticket before replying.')
        message_text = serializers.CharField(max_length=10000, trim_whitespace=True).run_validation(
            request.data.get('message')
        )
        message = TicketMessage.objects.create(
            ticket=ticket,
            sender=request.user,
            message=message_text,
            is_internal=False,
        )
        ticket.status = Ticket.Status.WAITING
        if ticket.closed_at is not None:
            ticket.closed_at = None
        ticket.save(update_fields=['status', 'closed_at', 'updated_at'])
        record_event(
            action='admin.ticket.replied',
            actor=request.user,
            resource=ticket,
            request=request,
            metadata={'message_id': str(message.pk)},
        )
        return Response({
            'id': str(message.pk),
            'ticket_id': str(ticket.pk),
            'message': message.message,
            'created_at': message.created_at,
        }, status=201)


class AdminContactListView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'contact.manage_contactmessage'

    def get(self, request):
        items = ContactMessage.objects.order_by('-created_at')
        paginator = StandardPagination()
        page = paginator.paginate_queryset(items, request, view=self)
        return paginator.get_paginated_response([{
            'id': str(item.pk),
            'name': item.name,
            'email': item.email,
            'subject': item.subject,
            'message': item.message,
            'status': item.status,
            'created_at': item.created_at,
        } for item in page])


class AdminBlogPostCreateView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'blog.manage_blogpost'

    def post(self, request):
        title = serializers.CharField(max_length=200, trim_whitespace=True).run_validation(request.data.get('title'))
        slug = serializers.SlugField(max_length=220).run_validation(request.data.get('slug'))
        content = serializers.CharField(trim_whitespace=True).run_validation(request.data.get('content'))
        excerpt = serializers.CharField(max_length=500, required=False, allow_blank=True).run_validation(
            request.data.get('excerpt', '')
        )
        status_value = request.data.get('status', BlogPost.Status.DRAFT)
        if status_value not in BlogPost.Status.values:
            raise serializers.ValidationError({'status': 'Choose a supported post status.'})
        category = None
        category_slug = request.data.get('category')
        if category_slug:
            category = BlogCategory.objects.filter(slug=category_slug).first()
            if category is None:
                raise Http404
        post = BlogPost(
            title=title,
            slug=slug,
            content=content,
            excerpt=excerpt,
            category=category,
            author=request.user,
            status=status_value,
            published_at=timezone.now() if status_value == BlogPost.Status.PUBLISHED else None,
        )
        post.full_clean()
        post.save()
        record_event(
            action='admin.blog_post.created',
            actor=request.user,
            resource=post,
            request=request,
            metadata={'status': post.status},
        )
        return Response({'id': str(post.pk), 'slug': post.slug, 'status': post.status}, status=201)


class AdminPolicyRevisionCreateView(APIView):
    permission_classes = [IsStaffWithPermission]
    required_permission = 'policies.manage_policyrevision'

    @transaction.atomic
    def post(self, request):
        code = serializers.SlugField(max_length=80).run_validation(request.data.get('code'))
        title = serializers.CharField(max_length=160, trim_whitespace=True).run_validation(request.data.get('title'))
        content = serializers.CharField(trim_whitespace=True).run_validation(request.data.get('content'))
        effective_at = serializers.DateTimeField().run_validation(request.data.get('effective_at'))
        published = request.data.get('published', False)
        if not isinstance(published, bool):
            raise serializers.ValidationError({'published': 'A boolean value is required.'})
        policy, _ = Policy.objects.get_or_create(code=code, defaults={'title': title})
        if policy.title != title:
            policy.title = title
            policy.save(update_fields=['title'])
        previous = policy.revisions.aggregate(version=Max('version'))['version'] or 0
        revision = PolicyRevision(
            policy=policy,
            version=previous + 1,
            content=content,
            effective_at=effective_at,
            published=published,
            created_by=request.user,
        )
        revision.full_clean()
        revision.save()
        record_event(
            action='admin.policy_revision.created',
            actor=request.user,
            resource=revision,
            request=request,
            metadata={'policy': code, 'version': revision.version, 'published': published},
        )
        return Response(
            {'id': str(revision.pk), 'policy': code, 'version': revision.version, 'published': published},
            status=201,
        )


def _withdrawal_data(item):
    return {
        'id': str(item.pk),
        'user_id': str(item.user_id),
        'user_email': item.user.email,
        'amount': str(item.amount),
        'fee_amount': str(item.fee_amount),
        'net_amount': str(item.net_amount),
        'currency': item.currency,
        'network': item.network,
        'payout_currency': item.payout_currency or item.currency,
        'payout_amount': str(item.payout_amount if item.payout_amount is not None else item.net_amount),
        'status': item.status,
        'rejection_reason': item.rejection_reason,
        'payout_reference': item.payout_reference,
        'payout_destination': decrypt_sensitive_value(item.payout_destination_encrypted),
        'submitted_at': item.submitted_at,
        'reviewed_at': item.reviewed_at,
        'paid_at': item.paid_at,
    }


def _commission_data(item):
    return {
        'id': str(item.pk),
        'beneficiary_id': str(item.beneficiary_id),
        'source_user_id': str(item.source_user_id),
        'source_type': item.source_type,
        'source_id': item.source_id,
        'commission_type': item.commission_type,
        'rule_version_id': str(item.rule_version_id),
        'rate': str(item.rate_snapshot),
        'amount': str(item.amount),
        'currency': item.currency,
        'status': item.status,
        'ledger_journal_id': str(item.ledger_journal_id) if item.ledger_journal_id else None,
        'created_at': item.created_at,
        'approved_at': item.approved_at,
        'paid_at': item.paid_at,
    }


def _user_data(user):
    return {
        'id': str(user.pk),
        'email': user.email,
        'first_name': user.first_name,
        'last_name': user.last_name,
        'status': user.status,
        'status_reason': user.status_reason,
        'withdrawal_wait_days_override': user.withdrawal_wait_days_override,
        'withdrawal_restriction_exempt': user.withdrawal_restriction_exempt,
        'email_verified': user.email_verified,
        'is_staff': user.is_staff,
        'date_joined': user.date_joined,
    }


def _admin_user_queryset():
    now = timezone.now()
    active_subscriptions = PlanSubscription.objects.filter(
        user_id=OuterRef('pk'),
        status=PlanSubscription.Status.ACTIVE,
        starts_at__lte=now,
    ).filter(Q(ends_at__isnull=True) | Q(ends_at__gt=now))
    return User.objects.annotate(
        has_active_plan=Exists(active_subscriptions),
    ).prefetch_related('wallets')


def _admin_user_data(user):
    data = _user_data(user)
    data['has_active_plan'] = user.has_active_plan
    data['balances'] = [
        {
            'currency': wallet.currency,
            'available': str(wallet_balances(wallet)['available']),
        }
        for wallet in user.wallets.all()
    ]
    return data


def _rule_data(rule):
    return {
        'id': str(rule.pk),
        'key': rule.key,
        'scope': rule.scope,
        'currency': rule.currency,
        'version': rule.version,
        'value': rule.value,
        'effective_from': rule.effective_from,
        'effective_to': rule.effective_to,
        'active': rule.active,
        'change_reason': rule.change_reason,
        'changed_by_id': str(rule.changed_by_id) if rule.changed_by_id else None,
        'created_at': rule.created_at,
    }


def _ticket_data(ticket):
    return {
        'id': str(ticket.pk),
        'user_id': str(ticket.user_id),
        'subject': ticket.subject,
        'status': ticket.status,
        'priority': ticket.priority,
        'assigned_to_id': str(ticket.assigned_to_id) if ticket.assigned_to_id else None,
        'created_at': ticket.created_at,
        'updated_at': ticket.updated_at,
    }
