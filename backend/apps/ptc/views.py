from decimal import Decimal

from django.db.models import Case, Count, DecimalField, F, Q, Value, When, Sum
from django.db.models.functions import Coalesce
from django.http import Http404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from apps.common.throttling import FailClosedScopedRateThrottle
from rest_framework.views import APIView

from apps.common.pagination import StandardPagination
from apps.business_rules.services import get_decimal_rule
from apps.ptc.models import Advertisement, PTCClick
from apps.ptc.services import (
    click_access_summary,
    cancel_click,
    complete_click,
    create_advertisement,
    issue_advertisement_quote_token,
    quote_advertisement_budget,
    transition_advertisement,
    validate_advertisement_destination_url,
    start_click,
)


def _ad_data(ad):
    max_spend = (
        ad.reward_per_view * ad.max_impressions
        if ad.reward_per_view is not None and ad.max_impressions is not None
        else None
    )
    completed_impressions = getattr(ad, 'completed_impressions', None)
    if completed_impressions is None:
        completed_impressions = ad.clicks.filter(status=PTCClick.Status.COMPLETED).count()
    active_impressions = getattr(ad, 'active_impressions', None)
    if active_impressions is None:
        active_impressions = ad.clicks.filter(
            status=PTCClick.Status.STARTED,
            expires_at__gt=timezone.now(),
        ).count()
    amount_spent = getattr(ad, 'amount_spent', None)
    if amount_spent is None:
        amount_spent = ad.clicks.filter(
            status=PTCClick.Status.COMPLETED,
        ).aggregate(total=Sum('advertiser_charge'))['total']
    amount_spent = amount_spent or Decimal('0')
    remaining_impressions = (
        max(0, ad.max_impressions - completed_impressions - active_impressions)
        if ad.max_impressions is not None
        else None
    )
    remaining_budget = (
        max(Decimal('0'), ad.budget - amount_spent - (
            ad.reward_per_view * active_impressions if ad.reward_per_view is not None else Decimal('0')
        ))
    )
    return {
        'id': str(ad.pk),
        'title': ad.title,
        'description': ad.description,
        'destination_url': ad.destination_url,
        'duration_seconds': ad.duration_seconds,
        'budget': str(ad.budget),
        'currency': ad.currency,
        'is_platform_campaign': ad.is_platform_campaign,
        'reward_per_view': str(ad.reward_per_view) if ad.reward_per_view is not None else None,
        'max_impressions': ad.max_impressions,
        'max_spend': str(max_spend) if max_spend is not None else None,
        'unallocated_budget': str(ad.budget - max_spend) if max_spend is not None else None,
        'completed_impressions': completed_impressions,
        'active_impressions': active_impressions,
        'remaining_impressions': remaining_impressions,
        'amount_spent': str(amount_spent),
        'remaining_budget': str(remaining_budget),
        'review_reason': ad.rule_snapshot.get('rejection_reason', ''),
        'status': ad.status,
        'created_at': ad.created_at,
        'starts_at': ad.starts_at,
        'ends_at': ad.ends_at,
    }


class AdvertisementBudgetQuoteSerializer(serializers.Serializer):
    currency = serializers.CharField(min_length=3, max_length=3)
    budget = serializers.DecimalField(max_digits=20, decimal_places=8, min_value=0)
    reward_per_view = serializers.DecimalField(max_digits=20, decimal_places=8, min_value=0)
    duration_seconds = serializers.IntegerField(min_value=1, max_value=3600)


class AdvertisementListCreateView(APIView):
    def get(self, request):
        now = timezone.now()
        access = click_access_summary(user=request.user, now=now)
        if access['requires_plan'] or access['remaining_today'] <= 0 or access['active_view']:
            items = Advertisement.objects.none()
        else:
            items = Advertisement.objects.filter(
                status=Advertisement.Status.ACTIVE,
            ).exclude(owner=request.user).filter(
                models_q_active(now),
            ).filter(
                Q(is_platform_campaign=True)
                | Q(funding_journal__state='posted')
            )
            legacy_currencies = items.filter(
                reward_per_view__isnull=True,
            ).values_list('currency', flat=True).distinct()
            legacy_cost_cases = [
                When(
                    currency=currency,
                    reward_per_view__isnull=True,
                    then=Value(get_decimal_rule(
                        'ptc.click.advertiser_charge',
                        currency,
                    )[0]),
                )
                for currency in legacy_currencies
            ]
            items = items.annotate(
                completed_impressions=Count(
                    'clicks',
                    filter=Q(clicks__status=PTCClick.Status.COMPLETED),
                ),
                active_impressions=Count(
                    'clicks',
                    filter=Q(
                        clicks__status=PTCClick.Status.STARTED,
                        clicks__expires_at__gt=now,
                    ),
                ),
                amount_spent=Coalesce(
                    Sum(
                        'clicks__advertiser_charge',
                        filter=Q(clicks__status=PTCClick.Status.COMPLETED),
                    ),
                    Value(Decimal('0')),
                    output_field=DecimalField(max_digits=20, decimal_places=8),
                ),
            ).annotate(
                committed_impressions=F('completed_impressions') + F('active_impressions'),
                next_view_cost=Case(
                    *legacy_cost_cases,
                    default=F('reward_per_view'),
                    output_field=DecimalField(max_digits=20, decimal_places=8),
                ),
                next_view_spend=(
                    F('amount_spent')
                    + F('next_view_cost') * (F('active_impressions') + Value(1))
                ),
            ).filter(
                Q(max_impressions__isnull=True)
                | Q(committed_impressions__lt=F('max_impressions')),
            ).filter(
                next_view_spend__lte=F('budget'),
            ).exclude(
            clicks__user=request.user,
            clicks__status=PTCClick.Status.COMPLETED,
            ).distinct().order_by('-created_at')
        search = request.query_params.get('q', '').strip()
        if len(search) > 100:
            raise serializers.ValidationError({'q': 'Search text must be 100 characters or fewer.'})
        if search:
            items = items.filter(Q(title__icontains=search) | Q(description__icontains=search))
        currency = request.query_params.get('currency', '').strip().upper()
        if currency:
            if len(currency) != 3 or not currency.isalpha():
                raise serializers.ValidationError({'currency': 'Enter a three-letter currency code.'})
            items = items.filter(currency=currency)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(items, request, view=self)
        return paginator.get_paginated_response([_ad_data(item) for item in page])

    def post(self, request):
        ad = create_advertisement(
            user=request.user,
            payload=request.data,
            idempotency_key=request.headers.get('Idempotency-Key'),
            request=request,
        )
        return Response(_ad_data(ad), status=201)


class AdvertisementBudgetQuoteView(APIView):
    def post(self, request):
        serializer = AdvertisementBudgetQuoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        quote = quote_advertisement_budget(**serializer.validated_data)
        return Response({
            'currency': quote['currency'],
            'requested_budget': str(quote['requested_budget']),
            'reward_per_view': str(quote['reward_per_view']),
            'max_impressions': quote['max_impressions'],
            'max_spend': str(quote['max_spend']),
            'unallocated_budget': str(quote['unallocated_budget']),
            'quote_token': issue_advertisement_quote_token(user=request.user, quote=quote),
        })


class PtcAccessView(APIView):
    def get(self, request):
        return Response(click_access_summary(user=request.user))


def models_q_active(now):
    from django.db.models import Q
    return (Q(starts_at__isnull=True) | Q(starts_at__lte=now)) & (
        Q(ends_at__isnull=True) | Q(ends_at__gt=now)
    )


class MyAdvertisementsView(APIView):
    def get(self, request):
        now = timezone.now()
        items = Advertisement.objects.filter(owner=request.user).annotate(
            completed_impressions=Count(
                'clicks',
                filter=Q(clicks__status=PTCClick.Status.COMPLETED),
            ),
            active_impressions=Count(
                'clicks',
                filter=Q(
                    clicks__status=PTCClick.Status.STARTED,
                    clicks__expires_at__gt=now,
                ),
            ),
            amount_spent=Coalesce(
                Sum(
                    'clicks__advertiser_charge',
                    filter=Q(clicks__status=PTCClick.Status.COMPLETED),
                ),
                Value(Decimal('0')),
                output_field=DecimalField(max_digits=20, decimal_places=8),
            ),
        ).order_by('-created_at')
        paginator = StandardPagination()
        page = paginator.paginate_queryset(items, request, view=self)
        return paginator.get_paginated_response([_ad_data(item) for item in page])


class AdvertisementDetailView(APIView):
    def get(self, request, ad_id):
        ad = Advertisement.objects.filter(pk=ad_id, owner=request.user).first()
        if ad is None:
            raise Http404
        return Response(_ad_data(ad))

    def patch(self, request, ad_id):
        ad = Advertisement.objects.filter(pk=ad_id, owner=request.user).first()
        if ad is None:
            raise Http404
        if ad.status != Advertisement.Status.PENDING:
            raise serializers.ValidationError('Only pending advertisements can be edited.')
        allowed = {'title', 'description', 'destination_url'}
        if not request.data or set(request.data.keys()) - allowed:
            raise serializers.ValidationError({'detail': 'Only title, description, and destination_url may be updated.'})
        if 'title' in request.data:
            ad.title = serializers.CharField(min_length=3, max_length=160).run_validation(request.data['title'])
        if 'description' in request.data:
            ad.description = serializers.CharField(required=False, allow_blank=True, max_length=2000).run_validation(request.data['description'])
        if 'destination_url' in request.data:
            ad.destination_url = validate_advertisement_destination_url(request.data['destination_url'])
        ad.save(update_fields=['title', 'description', 'destination_url', 'updated_at'])
        return Response(_ad_data(ad))


class AdvertisementActivateView(APIView):
    def post(self, request, ad_id):
        ad = transition_advertisement(
            ad_id=ad_id,
            actor=request.user,
            action='activate',
            owner_id=request.user.pk,
        )
        return Response(_ad_data(ad))


class AdvertisementPauseView(APIView):
    def post(self, request, ad_id):
        ad = transition_advertisement(
            ad_id=ad_id,
            actor=request.user,
            action='pause',
            owner_id=request.user.pk,
        )
        return Response(_ad_data(ad))


class ClickSessionView(APIView):
    throttle_classes = [FailClosedScopedRateThrottle]
    throttle_scope = 'ptc_click'

    def post(self, request):
        result, code = start_click(
            user=request.user,
            advertisement_id=request.data.get('advertisement_id'),
            idempotency_key=request.headers.get('Idempotency-Key'),
            request=request,
        )
        return Response(result, status=code)


class ClickCompleteView(APIView):
    throttle_classes = [FailClosedScopedRateThrottle]
    throttle_scope = 'ptc_click'

    def post(self, request, click_id):
        result, code = complete_click(
            user=request.user,
            click_id=click_id,
            claim_token=request.data.get('claim_token'),
            idempotency_key=request.headers.get('Idempotency-Key'),
            request=request,
        )
        return Response(result, status=code)


class ClickCancelView(APIView):
    throttle_classes = [FailClosedScopedRateThrottle]
    throttle_scope = 'ptc_click'

    def post(self, request, click_id):
        result, code = cancel_click(
            user=request.user,
            click_id=click_id,
            claim_token=request.data.get('claim_token'),
        )
        return Response(result, status=code)


class ClickListView(APIView):
    def get(self, request):
        items = PTCClick.objects.filter(user=request.user).select_related('advertisement').order_by('-started_at')
        click_status = request.query_params.get('status')
        if click_status is not None:
            if click_status not in PTCClick.Status.values:
                raise serializers.ValidationError({'status': 'Choose a valid click status.'})
            items = items.filter(status=click_status)
        completed_today = request.query_params.get('completed_today')
        if completed_today not in (None, 'true', 'false'):
            raise serializers.ValidationError({'completed_today': 'Use true or false.'})
        if completed_today == 'true':
            items = items.filter(
                status=PTCClick.Status.COMPLETED,
                completed_at__date=timezone.localdate(),
            )
        paginator = StandardPagination()
        page = paginator.paginate_queryset(items, request, view=self)
        return paginator.get_paginated_response([
            {
                'id': str(item.pk),
                'advertisement_id': str(item.advertisement_id),
                'advertisement_title': item.advertisement.title,
                'status': item.status,
                'reward_amount': str(item.reward_amount) if item.reward_amount is not None else None,
                'currency': item.currency,
                'started_at': item.started_at,
                'completed_at': item.completed_at,
            }
            for item in page
        ])
