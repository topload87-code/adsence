import hashlib
import hmac

from django.conf import settings
from django.utils.decorators import method_decorator
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from apps.common.throttling import FailClosedScopedRateThrottle
from rest_framework.views import APIView
from django.views.decorators.csrf import csrf_protect

from apps.audit.services import record_event
from apps.contact.models import ContactMessage


@method_decorator(csrf_protect, name='dispatch')
class ContactMessageCreateView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [FailClosedScopedRateThrottle]
    throttle_scope = 'contact'

    def post(self, request):
        name = serializers.CharField(max_length=150, trim_whitespace=True).run_validation(request.data.get('name'))
        email = serializers.EmailField().run_validation(request.data.get('email'))
        subject = serializers.CharField(max_length=180, trim_whitespace=True).run_validation(request.data.get('subject'))
        message = serializers.CharField(max_length=10000, trim_whitespace=True).run_validation(request.data.get('message'))
        remote_ip = request.META.get('REMOTE_ADDR', '')
        ip_hash = hmac.new(
            settings.SECRET_KEY.encode(),
            remote_ip.encode(),
            hashlib.sha256,
        ).hexdigest() if remote_ip else ''
        contact = ContactMessage.objects.create(
            name=name,
            email=email,
            subject=subject,
            message=message,
            ip_hash=ip_hash,
        )
        record_event(action='contact.message_submitted', request=request, resource=contact)
        return Response({'id': str(contact.pk), 'status': contact.status}, status=201)
