from django.apps import apps
from django.contrib import admin
from django.contrib.auth.models import Group, Permission
from django.utils import timezone
from datetime import timedelta
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import RoleAssignment, User
from apps.wallet.services import ensure_wallet


class DjangoAdminCrudTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser(
            email='django-admin@example.com',
            password='StrongPassphrase#2026',
            first_name='Django',
            last_name='Admin',
        )
        self.request = RequestFactory().get('/admin/')
        self.request.user = self.admin_user

    def test_all_project_models_are_registered_in_admin(self):
        for app_config in apps.get_app_configs():
            if not app_config.name.startswith('apps.'):
                continue
            for model in app_config.get_models():
                with self.subTest(model=model.__name__):
                    self.assertTrue(admin.site.is_registered(model))

    def test_admin_respects_crud_and_immutable_model_rules(self):
        coupon_admin = admin.site._registry[apps.get_model('plans', 'Coupon')]
        audit_admin = admin.site._registry[apps.get_model('audit', 'AuditEvent')]
        rule_admin = admin.site._registry[apps.get_model('business_rules', 'RuleVersion')]

        self.assertTrue(coupon_admin.has_add_permission(self.request))
        self.assertTrue(coupon_admin.has_change_permission(self.request))
        self.assertTrue(coupon_admin.has_delete_permission(self.request))
        for model_admin in (audit_admin, rule_admin):
            self.assertTrue(model_admin.has_add_permission(self.request))
            self.assertFalse(model_admin.has_change_permission(self.request))
            self.assertFalse(model_admin.has_delete_permission(self.request))

    def test_registered_admin_forms_label_and_explain_every_editable_field(self):
        for app_config in apps.get_app_configs():
            if not app_config.name.startswith('apps.'):
                continue
            for model in app_config.get_models():
                model_admin = admin.site._registry[model]
                form = model_admin.get_form(self.request)()
                for field_name, field in form.fields.items():
                    with self.subTest(model=model.__name__, field=field_name):
                        self.assertTrue(field.label)
                        self.assertTrue(field.help_text)
                for model_field in model._meta.concrete_fields:
                    if not model_field.choices or model_field.name not in form.fields:
                        continue
                    displayed_choices = dict(form.fields[model_field.name].choices)
                    for value, _ in model_field.choices:
                        with self.subTest(model=model.__name__, field=model_field.name, choice=value):
                            self.assertTrue(
                                any('\u0600' <= character <= '\u06ff' for character in displayed_choices[value])
                            )

        coupon_admin = admin.site._registry[apps.get_model('plans', 'Coupon')]
        coupon_form = coupon_admin.get_form(self.request)()
        self.assertEqual(coupon_form.fields['discount_value'].label, 'مقدار تخفیف')
        self.assertIn('عدد اعشاری', coupon_form.fields['discount_value'].help_text)
        plan = apps.get_model('plans', 'Plan')
        plan_form = admin.site._registry[plan].get_form(self.request)()
        self.assertEqual(plan._meta.verbose_name, 'طرح اشتراک')
        self.assertEqual(dict(plan_form.fields['status'].choices)['draft'], 'پیش‌نویس')
        user_admin = admin.site._registry[User]
        user_form = user_admin.get_form(self.request, self.admin_user)()
        self.assertEqual(user_form._meta.labels['updated_at'], 'زمان آخرین به‌روزرسانی')
        self.assertIn('خودکار', user_form._meta.help_texts['updated_at'])

    def test_admin_user_creation_hashes_password(self):
        self.client.force_login(self.admin_user)
        response = self.client.post(
            reverse('admin:accounts_user_add'),
            {
                'email': 'new-user@example.com',
                'first_name': 'New',
                'last_name': 'User',
                'password1': 'AnotherStrongPassphrase#2026',
                'password2': 'AnotherStrongPassphrase#2026',
                '_save': 'Save',
            },
        )

        self.assertEqual(response.status_code, 302)
        new_user = User.objects.get(email='new-user@example.com')
        self.assertTrue(new_user.check_password('AnotherStrongPassphrase#2026'))

    def test_admin_change_persists_email_verification_for_only_the_selected_user(self):
        member = User.objects.create_user(
            email='admin-verified@example.com',
            password='StrongPassphrase#2026',
            first_name='Admin',
            last_name='Verified',
        )
        other_member = User.objects.create_user(
            email='admin-unverified@example.com',
            password='StrongPassphrase#2026',
            first_name='Other',
            last_name='Unverified',
        )
        member_client = self.client_class()
        member_client.force_login(member)
        self.assertFalse(member_client.get('/api/v1/auth/me/').json()['user']['email_verified'])

        self.client.force_login(self.admin_user)
        response = self.client.post(
            reverse('admin:accounts_user_change', args=[member.pk]),
            {
                'email': member.email,
                'first_name': member.first_name,
                'last_name': member.last_name,
                'status': User.Status.ACTIVE,
                'status_reason': '',
                'email_verified': 'on',
                'is_active': 'on',
                '_save': 'Save',
            },
        )

        self.assertEqual(response.status_code, 302)
        member.refresh_from_db()
        other_member.refresh_from_db()
        self.assertTrue(member.email_verified)
        self.assertFalse(other_member.email_verified)
        self.assertTrue(member_client.get('/api/v1/auth/me/').json()['user']['email_verified'])

    @override_settings(
        STORAGES={
            'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
            'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
        }
    )
    def test_invalid_admin_values_show_form_errors_instead_of_saving(self):
        self.client.force_login(self.admin_user)
        response = self.client.post(
            reverse('admin:plans_coupon_add'),
            {
                'code': 'TOO-MUCH',
                'discount_type': 'percentage',
                'discount_value': '150',
                'currency': 'USD',
                'is_active': 'on',
                'starts_at': '',
                'ends_at': '',
                'max_uses': '',
                '_save': 'Save',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Percentage discounts cannot exceed 100.')
        self.assertFalse(apps.get_model('plans', 'Coupon').objects.filter(code='TOO-MUCH').exists())


@override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
class AdminUserManagementTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            email='user-manager@example.com',
            password='StrongPassphrase#2026',
            first_name='User',
            last_name='Manager',
        )
        self.member = User.objects.create_user(
            email='member@example.com',
            password='StrongPassphrase#2026',
            first_name='Test',
            last_name='Member',
        )
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def test_staff_can_search_users_and_change_account_status(self):
        response = self.client.get('/api/v1/admin/users/?q=member')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['email'], self.member.email)

        changed = self.client.patch(
            f'/api/v1/admin/users/{self.member.pk}/',
            {'status': User.Status.SUSPENDED, 'reason': 'Restricted-country policy review'},
            format='json',
        )

        self.assertEqual(changed.status_code, 200)
        self.member.refresh_from_db()
        self.assertEqual(self.member.status, User.Status.SUSPENDED)
        self.assertEqual(self.member.status_reason, 'Restricted-country policy review')
        self.assertFalse(self.member.is_active)

    def test_admin_cannot_suspend_their_own_account(self):
        response = self.client.patch(
            f'/api/v1/admin/users/{self.admin.pk}/',
            {'status': User.Status.SUSPENDED},
            format='json',
        )

        self.assertEqual(response.status_code, 400)

    def test_staff_can_set_per_user_withdrawal_policy_and_view_user_balances(self):
        ensure_wallet(self.member, 'USD')
        response = self.client.patch(
            f'/api/v1/admin/users/{self.member.pk}/',
            {
                'withdrawal_wait_days_override': 3,
                'withdrawal_restriction_exempt': False,
            },
            format='json',
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.member.refresh_from_db()
        self.assertEqual(self.member.withdrawal_wait_days_override, 3)
        self.assertFalse(self.member.withdrawal_restriction_exempt)
        self.assertEqual(response.data['withdrawal_wait_days_override'], 3)

        listed = self.client.get('/api/v1/admin/users/?q=member')
        user_data = listed.data['results'][0]
        self.assertIn('has_active_plan', user_data)
        self.assertIn('balances', user_data)
        self.assertFalse(user_data['has_active_plan'])
        self.assertEqual(user_data['balances'], [{'currency': 'USD', 'available': '0'}])
        self.assertEqual(user_data['withdrawal_wait_days_override'], 3)

    def test_staff_can_exempt_a_user_from_withdrawal_restrictions(self):
        response = self.client.patch(
            f'/api/v1/admin/users/{self.member.pk}/',
            {'withdrawal_restriction_exempt': True},
            format='json',
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.member.refresh_from_db()
        self.assertTrue(self.member.withdrawal_restriction_exempt)

    def test_withdrawal_wait_override_is_bounded(self):
        response = self.client.patch(
            f'/api/v1/admin/users/{self.member.pk}/',
            {'withdrawal_wait_days_override': 3651},
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.member.refresh_from_db()
        self.assertIsNone(self.member.withdrawal_wait_days_override)


class RolePermissionScopeTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user(
            email='role-manager@example.com',
            password='StrongPassphrase#2026',
            first_name='Role',
            last_name='Manager',
            is_staff=True,
        )
        self.manager.user_permissions.add(
            Permission.objects.get(
                content_type__app_label='accounts',
                codename='assign_roles',
            )
        )
        self.member = User.objects.create_user(
            email='role-member@example.com',
            password='StrongPassphrase#2026',
            first_name='Test',
            last_name='Member',
            is_staff=True,
        )
        self.manage_rules = Permission.objects.get(
            content_type__app_label='business_rules',
            codename='manage_business_rules',
        )
        self.client = APIClient()
        self.client.force_authenticate(self.manager)

    def test_role_manager_cannot_create_role_with_unheld_permission(self):
        response = self.client.post(
            '/api/v1/admin/roles/',
            {
                'name': 'Financial rule manager',
                'permissions': ['business_rules.manage_business_rules'],
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Group.objects.filter(name='Financial rule manager').exists())

    def test_role_manager_cannot_assign_existing_escalated_role(self):
        role = Group.objects.create(name='Existing financial rule manager')
        role.permissions.add(self.manage_rules)

        response = self.client.put(
            f'/api/v1/admin/users/{self.manager.pk}/roles/{role.pk}/',
            {},
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.manager.groups.filter(pk=role.pk).exists())

    def test_role_manager_cannot_add_unheld_permission_to_existing_role(self):
        role = Group.objects.create(name='Editable role')

        response = self.client.patch(
            f'/api/v1/admin/roles/{role.pk}/',
            {'permissions': ['business_rules.manage_business_rules']},
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(role.permissions.filter(pk=self.manage_rules.pk).exists())

    def test_role_manager_can_create_and_assign_role_with_held_permission(self):
        response = self.client.post(
            '/api/v1/admin/roles/',
            {
                'name': 'Role assignment manager',
                'permissions': ['accounts.assign_roles'],
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201)
        role_id = response.data['id']
        assigned = self.client.put(
            f'/api/v1/admin/users/{self.member.pk}/roles/{role_id}/',
            {},
            format='json',
        )
        self.assertEqual(assigned.status_code, 201)
        self.assertTrue(self.member.groups.filter(pk=role_id).exists())

    def test_role_assignment_expiration_and_revocation_stop_permissions(self):
        role = Group.objects.create(name='Expiring review role')
        role.permissions.add(
            Permission.objects.get(
                content_type__app_label='withdrawals',
                codename='review_withdrawalrequest',
            )
        )
        now = timezone.now()
        assignment = RoleAssignment.objects.create(
            user=self.member,
            group=role,
            granted_by=self.manager,
            granted_at=now - timedelta(hours=1),
            expires_at=now + timedelta(minutes=5),
        )
        self.member.groups.add(role)
        self.assertTrue(self.member.has_perm('withdrawals.review_withdrawalrequest'))

        assignment.expires_at = now
        assignment.save(update_fields=['expires_at'])
        self.member.groups.remove(role)
        self.assertFalse(self.member.has_perm('withdrawals.review_withdrawalrequest'))

        assignment.expires_at = now + timedelta(hours=1)
        assignment.revoked_at = now
        assignment.save(update_fields=['expires_at', 'revoked_at'])
        self.assertFalse(self.member.has_perm('withdrawals.review_withdrawalrequest'))

    def test_future_role_assignment_is_not_active_prematurely(self):
        role = Group.objects.create(name='Future review role')
        role.permissions.add(
            Permission.objects.get(
                content_type__app_label='withdrawals',
                codename='review_withdrawalrequest',
            )
        )
        assignment = RoleAssignment.objects.create(
            user=self.member,
            group=role,
            granted_by=self.manager,
            granted_at=timezone.now() + timedelta(hours=1),
        )
        self.assertFalse(assignment.is_effective)
        self.assertFalse(self.member.has_perm('withdrawals.review_withdrawalrequest'))

    def test_superuser_can_create_role_with_permissions_they_do_not_hold_explicitly(self):
        superuser = User.objects.create_superuser(
            email='role-superuser@example.com',
            password='StrongPassphrase#2026',
            first_name='Role',
            last_name='Superuser',
        )
        self.client.force_authenticate(superuser)

        response = self.client.post(
            '/api/v1/admin/roles/',
            {
                'name': 'Superuser-managed role',
                'permissions': ['business_rules.manage_business_rules'],
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201)
