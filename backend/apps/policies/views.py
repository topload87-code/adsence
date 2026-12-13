from django.http import Http404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.policies.models import Policy, PolicyAcceptance, PolicyRevision


class PolicyDetailView(APIView):
    permission_classes = []

    def get(self, request, policy_type):
        policy = Policy.objects.filter(code=policy_type).first()
        if policy is None:
            raise Http404
        revision = PolicyRevision.objects.filter(
            policy=policy,
            published=True,
            effective_at__lte=timezone.now(),
        ).order_by('-version').first()
        if revision is None:
            raise Http404
        return Response({
            'code': policy.code,
            'title': policy.title,
            'version': revision.version,
            'content': revision.content,
            'effective_at': revision.effective_at,
        })


class PolicyAcceptanceCreateView(APIView):
    def post(self, request):
        revision_id = request.data.get('revision_id')
        revision = PolicyRevision.objects.filter(
            pk=revision_id,
            published=True,
            effective_at__lte=timezone.now(),
        ).first()
        if revision is None:
            raise Http404
        current = PolicyRevision.objects.filter(
            policy=revision.policy,
            published=True,
            effective_at__lte=timezone.now(),
        ).order_by('-version').first()
        if current is None or current.pk != revision.pk:
            raise serializers.ValidationError({'revision_id': 'Only the current revision can be accepted.'})
        acceptance, _ = PolicyAcceptance.objects.get_or_create(
            user=request.user,
            revision=revision,
            defaults={'request_id': getattr(request, 'request_id', '')},
        )
        return Response({
            'id': str(acceptance.pk),
            'revision_id': str(revision.pk),
            'accepted_at': acceptance.accepted_at,
        }, status=201)
