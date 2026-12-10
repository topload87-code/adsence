import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class Policy(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.SlugField(max_length=80, unique=True)
    title = models.CharField(max_length=160)
    created_at = models.DateTimeField(auto_now_add=True)


class PolicyRevision(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    policy = models.ForeignKey(Policy, on_delete=models.PROTECT, related_name='revisions')
    version = models.PositiveIntegerField()
    content = models.TextField()
    effective_at = models.DateTimeField()
    published = models.BooleanField(default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='policy_revisions')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['policy', '-version']
        constraints = [
            models.UniqueConstraint(fields=['policy', 'version'], name='policy_revision_version_unique'),
        ]
        permissions = [('manage_policyrevision', 'Can create and publish policy revisions')]

    def save(self, *args, **kwargs):
        if self.pk and PolicyRevision.objects.filter(pk=self.pk).exists():
            raise ValidationError('Policy revisions are immutable.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Policy revisions cannot be deleted.')


class PolicyAcceptance(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='policy_acceptances')
    revision = models.ForeignKey(PolicyRevision, on_delete=models.PROTECT, related_name='acceptances')
    accepted_at = models.DateTimeField(auto_now_add=True)
    request_id = models.CharField(max_length=64, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['user', 'revision'], name='policy_user_revision_acceptance_unique'),
        ]
