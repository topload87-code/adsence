from math import ceil

from django.db.models import Q
from django.http import Http404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.pagination import StandardPagination
from apps.plans.models import Plan, PlanSubscription
from apps.referrals.services import plan_referral_bonus_rates
from apps.plans.services import (
    BILLING_PERIODS,
    active_subscriptions,
    billing_period_options,
    pending_subscriptions,
    quote_coupon,
    subscribe,
    subscription_status,
)
from apps.ptc.models import PTCClick


def _plan_data(plan, referral_bonus_rates=None):
    return {
        'id': str(plan.pk),
        'code': plan.code,
        'name': plan.name,
        'description': plan.description,
        'price': str(plan.price),
        'currency': plan.currency,
        'version': plan.version,
        'features': plan.features,
        'referral_bonus_rates': referral_bonus_rates or plan_referral_bonus_rates(plan.currency),
        'billing_options': billing_period_options(plan),
    }


def _active_plan_filter(now):
    return (Q(active_from__isnull=True) | Q(active_from__lte=now)) & (
        Q(active_to__isnull=True) | Q(active_to__gt=now)
    )


class CouponQuoteSerializer(serializers.Serializer):
    plan_id = serializers.UUIDField()
    code = serializers.CharField(max_length=32, trim_whitespace=True)
    billing_period = serializers.ChoiceField(
        choices=tuple(BILLING_PERIODS),
        required=False,
        default='monthly',
    )


class SubscriptionCreateSerializer(serializers.Serializer):
    plan_id = serializers.UUIDField()
    coupon_code = serializers.CharField(max_length=32, trim_whitespace=True, required=False, allow_blank=True)
    use_deposited_balance = serializers.BooleanField(required=False, default=False)
    billing_period = serializers.ChoiceField(
        choices=tuple(BILLING_PERIODS),
        required=False,
        default='monthly',
    )


class PlanListView(APIView):
    permission_classes = []

    def get(self, request):
        plans = Plan.objects.filter(status=Plan.Status.PUBLISHED).filter(
            _active_plan_filter(timezone.now())
        ).order_by('price', 'name')
        paginator = StandardPagination()
        page = paginator.paginate_queryset(plans, request, view=self)
        rates_by_currency = {
            currency: plan_referral_bonus_rates(currency)
            for currency in {plan.currency for plan in page}
        }
        return paginator.get_paginated_response([
            _plan_data(plan, rates_by_currency[plan.currency])
            for plan in page
        ])


class PlanDetailView(APIView):
    permission_classes = []

    def get(self, request, code):
        plan = Plan.objects.filter(
            code=code,
            status=Plan.Status.PUBLISHED,
        ).filter(_active_plan_filter(timezone.now())).order_by('-version').first()
        if plan is None:
            raise Http404
        return Response(_plan_data(plan))


class CouponQuoteView(APIView):
    def post(self, request):
        serializer = CouponQuoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        plan = Plan.objects.filter(
            pk=serializer.validated_data['plan_id'],
            status=Plan.Status.PUBLISHED,
        ).filter(_active_plan_filter(timezone.now())).first()
        if plan is None:
            raise Http404
        return Response(quote_coupon(
            plan=plan,
            code=serializer.validated_data['code'],
            billing_period=serializer.validated_data['billing_period'],
        ))


class SubscriptionListCreateView(APIView):
    def get(self, request):
        now = timezone.now()
        subscriptions = PlanSubscription.objects.filter(user=request.user)
        status_filter = request.query_params.get('status')
        if status_filter is not None:
            if status_filter == 'active':
                subscriptions = active_subscriptions(user=request.user, now=now)
            elif status_filter == 'pending':
                subscriptions = pending_subscriptions(user=request.user, now=now)
            elif status_filter == PlanSubscription.Status.EXPIRED:
                subscriptions = subscriptions.filter(
                    Q(status=PlanSubscription.Status.EXPIRED)
                    | Q(status=PlanSubscription.Status.ACTIVE, ends_at__lte=now)
                )
            elif status_filter in PlanSubscription.Status.values:
                subscriptions = subscriptions.filter(status=status_filter)
            else:
                raise serializers.ValidationError({'status': 'Choose a valid subscription status.'})
        subscriptions = subscriptions.select_related('plan', 'grant').order_by('-starts_at')
        paginator = StandardPagination()
        page = paginator.paginate_queryset(subscriptions, request, view=self)
        has_active = any(subscription_status(item, now=now) == PlanSubscription.Status.ACTIVE for item in page)
        daily_used = (
            PTCClick.objects.filter(
                user=request.user,
                status=PTCClick.Status.COMPLETED,
                completed_at__date=timezone.localdate(now),
            ).count()
            if has_active
            else None
        )
        results = []
        referral_rates_by_currency = {
            currency: plan_referral_bonus_rates(currency)
            for currency in {item.plan.currency for item in page}
        }
        for item in page:
            snapshot = item.plan_snapshot if isinstance(item.plan_snapshot, dict) else {}
            features = snapshot.get('features')
            if not isinstance(features, dict):
                features = item.plan.features if isinstance(item.plan.features, dict) else {}
            effective_status = subscription_status(item, now=now)
            daily_limit = features.get('daily_limit')
            daily_usage = None
            if (
                effective_status == PlanSubscription.Status.ACTIVE
                and isinstance(daily_limit, int)
                and not isinstance(daily_limit, bool)
                and daily_limit > 0
            ):
                daily_usage = {
                    'allowed': daily_limit,
                    'used': daily_used,
                    'remaining': max(0, daily_limit - daily_used),
                }
            duration_seconds = (
                (item.ends_at - item.starts_at).total_seconds()
                if item.ends_at is not None
                else None
            )
            stored_billing_period = snapshot.get('billing_period')
            billing_period = (
                stored_billing_period
                if stored_billing_period in BILLING_PERIODS
                else (
                    'monthly'
                    if item.activation_type == PlanSubscription.ActivationType.PURCHASED
                    else None
                )
            )
            billing_period_info = BILLING_PERIODS.get(billing_period)
            duration_days = snapshot.get('duration_days')
            if not isinstance(duration_days, int) or isinstance(duration_days, bool):
                duration_days = ceil(duration_seconds / 86400) if duration_seconds is not None else None
            progress_percent = None
            days_remaining = None
            validity_remaining_percent = None
            if duration_seconds and duration_seconds > 0:
                elapsed_seconds = (now - item.starts_at).total_seconds()
                progress_percent = round(min(100, max(0, elapsed_seconds / duration_seconds * 100)), 2)
                validity_remaining_percent = round(100 - progress_percent, 2)
                days_remaining = max(0, ceil((item.ends_at - now).total_seconds() / 86400))
            results.append({
                'id': str(item.pk),
                'plan': {
                    **snapshot,
                    'code': snapshot.get('code') or item.plan.code,
                    'name': snapshot.get('name') or item.plan.name,
                    'version': snapshot.get('version') or item.plan.version,
                    'features': features,
                    'referral_bonus_rates': snapshot.get('referral_bonus_rates')
                    or referral_rates_by_currency[item.plan.currency],
                },
                'status': effective_status,
                'purchased_at': item.created_at,
                'starts_at': item.starts_at,
                'ends_at': item.ends_at,
                'billing_period': billing_period,
                'billing_period_label': (
                    snapshot.get('billing_period_label')
                    or (billing_period_info['label'] if billing_period_info else None)
                    or (f'{duration_days} days' if duration_days else None)
                ),
                'billing_period_months': snapshot.get(
                    'billing_period_months',
                    billing_period_info['months'] if billing_period_info else None,
                ),
                'duration_days': duration_days,
                'monthly_price': snapshot.get('monthly_price') or snapshot.get('price'),
                'charged_price': snapshot.get('charged_price'),
                'billing_discount_percent': snapshot.get('billing_discount_percent', '0'),
                'billing_discount_amount': snapshot.get('billing_discount_amount', '0'),
                'days_remaining': days_remaining,
                'progress_percent': progress_percent,
                'validity_remaining_percent': validity_remaining_percent,
                'daily_usage': daily_usage,
                'journal_id': str(item.ledger_journal_id) if item.ledger_journal_id else None,
                'activation_type': item.activation_type,
                'grant_reason': item.grant.reason if item.grant_id else None,
            })
        return paginator.get_paginated_response(results)

    def post(self, request):
        unexpected_fields = set(request.data) - {
            'plan_id',
            'coupon_code',
            'billing_period',
            'use_deposited_balance',
        }
        if unexpected_fields:
            raise serializers.ValidationError(
                {'detail': 'Only plan_id, billing_period, optional coupon_code, and use_deposited_balance may be submitted.'}
            )
        serializer = SubscriptionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        plan = Plan.objects.filter(
            pk=serializer.validated_data['plan_id'],
            status=Plan.Status.PUBLISHED,
        ).first()
        if plan is None:
            raise Http404
        result, code = subscribe(
            user=request.user,
            plan=plan,
            idempotency_key=request.headers.get('Idempotency-Key'),
            coupon_code=serializer.validated_data.get('coupon_code'),
            billing_period=serializer.validated_data['billing_period'],
            use_deposited_balance=serializer.validated_data['use_deposited_balance'],
            request=request,
        )
        return Response(result, status=code)
