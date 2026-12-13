from decimal import Decimal

from django.http import Http404
from rest_framework import serializers
from rest_framework.response import Response
from apps.common.throttling import FailClosedScopedRateThrottle
from rest_framework.views import APIView

from apps.common.pagination import StandardPagination
from apps.deposits.models import DepositRequest
from apps.deposits.services import (
    crypto_deposit_quote,
    create_crypto_deposit,
    create_provider_checkout_attempt,
    crypto_deposit_options,
)


class CryptoDepositQuoteSerializer(serializers.Serializer):
    asset = serializers.CharField(max_length=16)
    network = serializers.CharField(max_length=64)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'))


class ProviderCheckoutSerializer(serializers.Serializer):
    provider_code = serializers.ChoiceField(choices=('paypal', 'visa'))
    amount = serializers.DecimalField(max_digits=20, decimal_places=2, min_value=Decimal('0.01'))
    currency = serializers.ChoiceField(choices=('USD',))


def _deposit_data(deposit):
    return {
        'id': str(deposit.pk),
        'reference': deposit.public_reference,
        'provider': deposit.provider.code if deposit.provider_id else 'crypto_manual_review',
        'amount': str(deposit.amount),
        'currency': deposit.currency,
        'asset': deposit.asset,
        'network': deposit.network,
        'wallet_address': deposit.wallet_address,
        'transaction_hash': deposit.transaction_hash,
        'status': deposit.status,
        'rejection_reason': deposit.rejection_reason,
        'created_at': deposit.created_at,
        'settled_at': deposit.settled_at,
        'reviewed_at': deposit.reviewed_at,
    }


class DepositOptionsView(APIView):
    def get(self, request):
        return Response({'results': crypto_deposit_options()})


class DepositQuoteView(APIView):
    throttle_classes = [FailClosedScopedRateThrottle]
    throttle_scope = 'deposit_quote'

    def get(self, request):
        serializer = CryptoDepositQuoteSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        quote = crypto_deposit_quote(**serializer.validated_data)
        return Response(quote)


class DepositListCreateView(APIView):
    def get(self, request):
        items = DepositRequest.objects.filter(user=request.user).select_related('provider').order_by('-created_at')
        paginator = StandardPagination()
        page = paginator.paginate_queryset(items, request, view=self)
        return paginator.get_paginated_response([_deposit_data(item) for item in page])

    def post(self, request):
        if request.data.get('method') != 'crypto':
            raise serializers.ValidationError(
                {'detail': 'This payment method is currently unavailable. Please try again later.'}
            )
        result, code = create_crypto_deposit(
            user=request.user,
            payload=request.data,
            idempotency_key=request.headers.get('Idempotency-Key'),
            request=request,
        )
        return Response(result, status=code)


class DepositProviderCheckoutView(APIView):
    throttle_classes = [FailClosedScopedRateThrottle]
    throttle_scope = 'financial'

    def post(self, request):
        allowed_fields = {'provider_code', 'amount', 'currency'}
        if set(request.data) - allowed_fields:
            raise serializers.ValidationError(
                {'detail': 'Only payment method, amount, and currency are accepted.'}
            )
        serializer = ProviderCheckoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        create_provider_checkout_attempt(
            user=request.user,
            provider_code=serializer.validated_data['provider_code'],
            request=request,
        )


class DepositDetailView(APIView):
    def get(self, request, deposit_id):
        deposit = DepositRequest.objects.filter(
            pk=deposit_id,
            user=request.user,
        ).select_related('provider').first()
        if deposit is None:
            raise Http404
        return Response(_deposit_data(deposit))
