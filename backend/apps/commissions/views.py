from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.commissions.models import Commission
from apps.common.permissions import AuthenticatedPermission
from apps.common.pagination import StandardPagination


class CommissionListView(APIView):
    permission_classes = [AuthenticatedPermission]

    def get(self, request):
        items = Commission.objects.filter(beneficiary=request.user).order_by('-created_at')
        commission_status = request.query_params.get('status')
        if commission_status is not None:
            if commission_status not in Commission.Status.values:
                raise serializers.ValidationError({'status': 'Choose a valid commission status.'})
            items = items.filter(status=commission_status)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(items, request, view=self)
        return paginator.get_paginated_response([
            {
                'id': str(item.pk),
                'source_type': item.source_type,
                'commission_type': item.commission_type,
                'amount': str(item.amount),
                'currency': item.currency,
                'status': item.status,
                'created_at': item.created_at,
                'paid_at': item.paid_at,
            }
            for item in page
        ])
