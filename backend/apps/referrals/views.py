import secrets

from django.conf import settings
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.pagination import StandardPagination
from apps.referrals.models import Referral, ReferralCode


def _ensure_code(user):
    referral, _ = ReferralCode.objects.get_or_create(
        user=user,
        defaults={'code': secrets.token_urlsafe(12)},
    )
    return referral


class ReferralListView(APIView):
    def get(self, request):
        referral_code = _ensure_code(request.user)
        referrals = Referral.objects.filter(referrer=request.user).order_by('-created_at')
        paginator = StandardPagination()
        page = paginator.paginate_queryset(referrals, request, view=self)
        response = paginator.get_paginated_response([
            {
                'id': str(item.pk),
                'user_id': str(item.referred_user_id),
                'status': item.status,
                'created_at': item.created_at,
            }
            for item in page
        ])
        response.data['code'] = referral_code.code
        response.data['url'] = f'{settings.FRONTEND_BASE_URL}/user/register?ref={referral_code.code}'
        return response
