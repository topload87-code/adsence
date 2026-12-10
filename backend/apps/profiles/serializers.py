from django.db import transaction
from rest_framework import serializers

from apps.profiles.models import UserProfile


class UserProfileSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source='user.email', read_only=True)
    email_verified = serializers.BooleanField(source='user.email_verified', read_only=True)
    first_name = serializers.CharField(source='user.first_name', max_length=150)
    last_name = serializers.CharField(source='user.last_name', max_length=150)
    zip = serializers.CharField(source='postal_code', max_length=24, required=False, allow_blank=True)

    class Meta:
        model = UserProfile
        fields = [
            'email',
            'email_verified',
            'first_name',
            'last_name',
            'mobile',
            'address',
            'state',
            'zip',
            'city',
            'country',
        ]

    @transaction.atomic
    def update(self, instance, validated_data):
        user_data = validated_data.pop('user', {})
        for field, value in user_data.items():
            setattr(instance.user, field, value.strip())
        if user_data:
            instance.user.save(update_fields=[*user_data.keys(), 'updated_at'])
        return super().update(instance, validated_data)
