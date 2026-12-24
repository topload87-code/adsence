import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import Group, PermissionsMixin
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError('An email address is required.')
        user = self.model(email=self.normalize_email(email).lower(), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_active', True)
        if extra_fields.get('is_staff') is not True:
            raise ValueError('A superuser must have is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('A superuser must have is_superuser=True.')
        return self.create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        SUSPENDED = 'suspended', 'Suspended'
        CLOSED = 'closed', 'Closed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(max_length=254, unique=True)
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    status_reason = models.CharField(max_length=500, blank=True)
    withdrawal_wait_days_override = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text='Custom withdrawal waiting period in days; blank uses the platform default.',
    )
    withdrawal_restriction_exempt = models.BooleanField(
        default=False,
        help_text='Allow withdrawals without a plan purchase or waiting period.',
    )
    email_verified = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(auto_now=True)
    groups = models.ManyToManyField(
        Group,
        related_name='adsenze_users',
        blank=True,
        help_text='Roles are managed through Django Groups and explicit RoleAssignment records.',
    )

    objects = UserManager()

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['first_name', 'last_name']

    class Meta:
        ordering = ['-date_joined']
        constraints = [
            models.UniqueConstraint(Lower('email'), name='accounts_user_email_ci_unique'),
        ]
        permissions = [
            ('manage_users', 'Can manage user accounts'),
            ('assign_roles', 'Can assign user roles'),
        ]

    def __str__(self):
        return self.email

    def get_full_name(self):
        return f'{self.first_name} {self.last_name}'.strip()

    def get_short_name(self):
        return self.first_name

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        if self.status != self.Status.ACTIVE:
            self.is_active = False
        super().save(*args, **kwargs)

    def has_perm(self, perm, obj=None):
        if not self.is_active or self.status != self.Status.ACTIVE or not isinstance(perm, str):
            return False
        if self.is_superuser:
            return True
        if not self.is_staff:
            return False
        if self.user_permissions.filter(
            codename=perm.rsplit('.', 1)[-1],
            content_type__app_label=perm.rsplit('.', 1)[0],
        ).exists():
            return True
        now = timezone.now()
        assignment_ids = [
            assignment.pk
            for assignment in self.role_assignments.select_related('group').filter(
                revoked_at__isnull=True,
                granted_at__lte=now,
            ).filter(
                models.Q(expires_at__isnull=True) | models.Q(expires_at__gt=now)
            )
        ]
        if not assignment_ids:
            return False
        app_label, codename = perm.rsplit('.', 1)
        return self.role_assignments.filter(
            pk__in=assignment_ids,
            group__permissions__content_type__app_label=app_label,
            group__permissions__codename=codename,
        ).exists()

    def get_all_permissions(self, obj=None):
        if not self.is_active or self.status != self.Status.ACTIVE:
            return set()
        if self.is_superuser:
            from django.contrib.auth.models import Permission
            return {
                f'{permission.content_type.app_label}.{permission.codename}'
                for permission in Permission.objects.select_related('content_type').all()
            }
        if not self.is_staff:
            return set()
        now = timezone.now()
        assignment_ids = [
            assignment.pk
            for assignment in self.role_assignments.filter(
                revoked_at__isnull=True,
                granted_at__lte=now,
            ).filter(
                models.Q(expires_at__isnull=True) | models.Q(expires_at__gt=now)
            )
        ]
        permissions = set()
        if assignment_ids:
            for permission in self.role_assignments.filter(pk__in=assignment_ids).values_list(
                'group__permissions__content_type__app_label',
                'group__permissions__codename',
            ):
                app_label, codename = permission
                if app_label and codename:
                    permissions.add(f'{app_label}.{codename}')
        for permission in self.user_permissions.select_related('content_type').all():
            permissions.add(f'{permission.content_type.app_label}.{permission.codename}')
        return permissions


class RoleAssignment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name='role_assignments')
    group = models.ForeignKey(Group, on_delete=models.PROTECT, related_name='adsenze_assignments')
    granted_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='roles_granted')
    granted_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'group'], name='accounts_user_group_unique')]
        indexes = [models.Index(fields=['user', 'expires_at'])]

    @property
    def is_effective(self, now=None):
        now = now or timezone.now()
        return (
            self.revoked_at is None
            and self.granted_at <= now
            and (self.expires_at is None or self.expires_at > now)
        )
