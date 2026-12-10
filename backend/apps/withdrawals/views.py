from django.http import Http404
from django.conf import settings
from decimal import Decimal
from django.db import OperationalError, connection
from rest_framework import serializers
from rest_framework.response import Response
from apps.common.throttling import FailClosedScopedRateThrottle
from rest_framework.views import APIView

from apps.common.pagination import StandardPagination
from apps.common.exceptions import StateConflict
from apps.withdrawals.models import WithdrawalRequest
from apps.withdrawals.services import (
    WITHDRAWAL_METHODS,
    cancel_withdrawal,
    create_withdrawal,
    quote_withdrawal,
)


def _withdrawal_data(withdrawal):
    return {
        'id': str(withdrawal.pk),
        'amount': str(withdrawal.amount),
        'fee_amount': str(withdrawal.fee_amount),
        'net_amount': str(withdrawal.net_amount),
        'currency': withdrawal.currency,
        'network': withdrawal.network,
        'payout_currency': withdrawal.payout_currency or withdrawal.currency,
        'payout_amount': str(withdrawal.payout_amount if withdrawal.payout_amount is not None else withdrawal.net_amount),
        'status': withdrawal.status,
        'rejection_reason': withdrawal.rejection_reason,
        'payout_reference': withdrawal.payout_reference,
        'submitted_at': withdrawal.submitted_at,
        'reviewed_at': withdrawal.reviewed_at,
        'paid_at': withdrawal.paid_at,
    }


class WithdrawalOptionsView(APIView):
    def get(self, request):
        return Response({
            'currencies': [
                {'code': currency, 'network': network}
                for currency, network in sorted(settings.WITHDRAWAL_NETWORKS.items())
                if currency in {'USD', 'BTC', 'TON'}
            ],
            'methods': WITHDRAWAL_METHODS if 'USD' in settings.WITHDRAWAL_NETWORKS else [],
        })


class WithdrawalQuoteSerializer(serializers.Serializer):
    method = serializers.CharField(max_length=32)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'))


class WithdrawalQuoteView(APIView):
    throttle_classes = [FailClosedScopedRateThrottle]
    throttle_scope = 'financial'

    def get(self, request):
        serializer = WithdrawalQuoteSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        return Response(quote_withdrawal(
            method_code=serializer.validated_data['method'],
            amount=serializer.validated_data['amount'],
        ))


class WithdrawalListCreateView(APIView):
    def get(self, request):
        items = WithdrawalRequest.objects.filter(user=request.user).order_by('-submitted_at')
        paginator = StandardPagination()
        page = paginator.paginate_queryset(items, request, view=self)
        return paginator.get_paginated_response([_withdrawal_data(item) for item in page])

    def post(self, request):
        try:
            result, code = create_withdrawal(
                user=request.user,
                payload=request.data,
                idempotency_key=request.headers.get('Idempotency-Key'),
                request=request,
            )
        except OperationalError as error:
            if connection.vendor != 'sqlite' or 'locked' not in str(error).lower():
                raise
            raise StateConflict('Another withdrawal is being processed. Please retry shortly.') from error
        return Response(result, status=code)


class WithdrawalDetailView(APIView):
    def get(self, request, withdrawal_id):
        withdrawal = WithdrawalRequest.objects.filter(pk=withdrawal_id, user=request.user).first()
        if withdrawal is None:
            raise Http404
        return Response(_withdrawal_data(withdrawal))


class WithdrawalCancelView(APIView):
    def post(self, request, withdrawal_id):
        result, code = cancel_withdrawal(
            withdrawal_id=withdrawal_id,
            user=request.user,
            idempotency_key=request.headers.get('Idempotency-Key'),
            request=request,
        )
        return Response(result, status=code)
