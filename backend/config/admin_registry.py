import uuid

from django import forms
from django.apps import apps
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserChangeForm, UserCreationForm
from django.contrib.auth.models import Group
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.blog.models import BlogPost
from apps.business_rules.models import RuleVersion
from apps.policies.models import PolicyRevision
from apps.payment_providers.models import PaymentProvider
from apps.plans.models import Coupon, Plan, PlanGrant, PlanSubscription
from apps.plans.services import grant_plan, revoke_plan_grant, subscribe
from apps.wallet.models import LedgerEntry, LedgerJournal
from config.admin_guidance import (
    PersianAdminMixin,
    PersianGroupAdmin,
    PersianModelAdmin,
    localize_admin_metadata,
)


class AdminUserCreationForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('email', 'first_name', 'last_name', 'is_staff', 'is_superuser')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['password1'].label = 'رمز عبور'
        self.fields['password1'].help_text = 'رمز قوی انتخاب کنید؛ رمز به‌صورت امن هش می‌شود.'
        self.fields['password2'].label = 'تکرار رمز عبور'
        self.fields['password2'].help_text = 'همان رمز بالا را دوباره وارد کنید.'


class AdminUserChangeForm(UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = User
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if 'password' in self.fields:
            self.fields['password'].label = 'رمز عبور'
            self.fields['password'].help_text = 'برای تغییر رمز از پیوند تغییر رمز استفاده کنید؛ اینجا هش رمز نمایش داده می‌شود.'


class CustomUserAdmin(PersianAdminMixin, UserAdmin):
    form = AdminUserChangeForm
    add_form = AdminUserCreationForm
    ordering = ('email',)
    list_display = ('email', 'first_name', 'last_name', 'status', 'is_staff')
    search_fields = ('email', 'first_name', 'last_name')
    readonly_fields = ('last_login', 'date_joined', 'updated_at')
    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        ('اطلاعات شخصی', {'fields': ('first_name', 'last_name')}),
        ('وضعیت حساب', {'fields': ('status', 'status_reason', 'email_verified')}),
        ('مجوزها و دسترسی', {'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('زمان‌های مهم', {'fields': ('last_login', 'date_joined', 'updated_at')}),
    )
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'first_name', 'last_name', 'password1', 'password2', 'is_staff', 'is_superuser'),
        }),
    )
    filter_horizontal = ('groups', 'user_permissions')


class AddOnlyAdmin(PersianModelAdmin):
    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class LedgerJournalAdmin(PersianModelAdmin):
    readonly_fields = ('state',)

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.state != LedgerJournal.State.DRAFT:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj is None or obj.state != LedgerJournal.State.DRAFT:
            return False
        return super().has_delete_permission(request, obj)

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop('delete_selected', None)
        return actions


class LedgerEntryAdmin(PersianModelAdmin):
    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        if obj is None or obj.journal.state != LedgerJournal.State.DRAFT:
            return False
        return super().has_delete_permission(request, obj)

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop('delete_selected', None)
        return actions


for model in [User, Group]:
    if admin.site.is_registered(model):
        admin.site.unregister(model)

localize_admin_metadata(apps.get_app_config('auth'), Group)


class PaymentProviderAdmin(PersianModelAdmin):
    list_display = ['code', 'display_name', 'mode', 'enabled']
    list_filter = ['mode', 'enabled']
    readonly_fields = ['created_at', 'updated_at']

    def save_model(self, request, obj, form, change):
        obj.full_clean()
        super().save_model(request, obj, form, change)


class PlanAdmin(PersianModelAdmin):
    list_display = ['code', 'name', 'version', 'price', 'currency', 'status']
    list_filter = ['status', 'currency']
    readonly_fields = ['created_at', 'updated_at']

    def save_model(self, request, obj, form, change):
        obj.full_clean()
        super().save_model(request, obj, form, change)


class PlanActivationAdminForm(forms.ModelForm):
    activation_type = forms.ChoiceField(
        choices=(
            (PlanSubscription.ActivationType.PURCHASED, 'خریداری‌شده'),
            (PlanSubscription.ActivationType.ADMIN_GRANT, 'هدیهٔ مدیر'),
            (PlanSubscription.ActivationType.LEGACY, 'فعال‌سازی قدیمی'),
        ),
        initial=PlanSubscription.ActivationType.PURCHASED,
        label='روش فعال‌سازی پلن',
        help_text='فعال‌سازی قدیمی فقط برای سوابق مهاجرتی است و از این فرم قابل ایجاد نیست.',
    )
    starts_at = forms.DateTimeField(
        required=False,
        initial=timezone.now,
        label='زمان شروع',
        help_text='زمان شروع اعتبار پلن هدیه‌شده را انتخاب کنید.',
    )
    duration_days = forms.IntegerField(
        required=False,
        min_value=1,
        label='مدت اعتبار (روز)',
        help_text='مدت اعتبار پلن را به تعداد روزهای مثبت وارد کنید.',
    )
    reason = forms.CharField(
        required=False,
        widget=forms.Textarea,
        label='دلیل اعطای پلن رایگان',
        help_text='دلیل اعطای پلن رایگان را برای پیگیری بنویسید.',
    )
    idempotency_key = forms.CharField(
        required=True,
        initial=lambda: str(uuid.uuid4()),
        widget=forms.HiddenInput,
        label='کلید یکتای فعال‌سازی',
        help_text='شناسهٔ یکتای لازم برای جلوگیری از ثبت چندبارهٔ فعال‌سازی.',
    )

    class Meta:
        model = PlanSubscription
        fields = ('user', 'plan')

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('activation_type') == PlanSubscription.ActivationType.LEGACY:
            self.add_error('activation_type', 'فعال‌سازی قدیمی فقط برای سوابق مهاجرتی است.')
        if cleaned_data.get('activation_type') == PlanSubscription.ActivationType.ADMIN_GRANT:
            if not cleaned_data.get('starts_at'):
                self.add_error('starts_at', 'Choose a start date for the complimentary activation.')
            if not cleaned_data.get('duration_days'):
                self.add_error('duration_days', 'Choose a duration of at least one day.')
        return cleaned_data


class PlanSubscriptionAdmin(PersianModelAdmin):
    form = PlanActivationAdminForm
    list_display = ['user', 'plan', 'activation_label', 'status', 'starts_at', 'ends_at']
    list_filter = ['activation_type', 'status', 'plan']
    search_fields = ['user__email', 'plan__code', 'plan__name']

    def activation_label(self, obj):
        return obj.get_activation_type_display()
    activation_label.short_description = 'Activation type'

    def grant_reason(self, obj):
        return obj.grant.reason if obj.grant_id else ''
    grant_reason.short_description = 'Complimentary grant reason'

    def get_fields(self, request, obj=None):
        if obj is None:
            return ['user', 'plan', 'activation_type', 'starts_at', 'duration_days', 'reason', 'idempotency_key']
        return [
            'user', 'plan', 'activation_type', 'status', 'starts_at', 'ends_at',
            'ledger_journal', 'grant', 'grant_reason', 'created_at',
        ]

    def get_readonly_fields(self, request, obj=None):
        if obj is not None:
            return self.get_fields(request, obj)
        return ['status', 'ends_at', 'ledger_journal', 'grant', 'created_at']

    def has_module_permission(self, request):
        return request.user.has_perm('plans.manage_plan_activations')

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm('plans.manage_plan_activations')

    def has_add_permission(self, request):
        return request.user.has_perm('plans.manage_plan_activations')

    def has_change_permission(self, request, obj=None):
        return request.user.has_perm('plans.manage_plan_activations')

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        if change:
            return
        values = form.cleaned_data
        if values['activation_type'] == PlanSubscription.ActivationType.ADMIN_GRANT:
            grant, subscription = grant_plan(
                user=values['user'],
                plan=values['plan'],
                granted_by=request.user,
                starts_at=values['starts_at'],
                duration_days=values['duration_days'],
                reason=values.get('reason') or '',
                request=request,
            )
            subscription.grant = grant
        else:
            result, _ = subscribe(
                user=values['user'],
                plan=values['plan'],
                idempotency_key=values['idempotency_key'],
                request=request,
            )
            subscription = PlanSubscription.objects.get(pk=result['id'])
            record_event(
                action='admin.plan.paid_activation',
                actor=request.user,
                resource=subscription,
                request=request,
                metadata={
                    'user_id': str(subscription.user_id),
                    'plan_id': str(subscription.plan_id),
                    'plan_code': subscription.plan.code,
                    'subscription_id': str(subscription.pk),
                },
            )
        for field in self.model._meta.concrete_fields:
            setattr(obj, field.attname, getattr(subscription, field.attname))
        obj._state = subscription._state


class PlanGrantAdminForm(forms.ModelForm):
    revoke = forms.BooleanField(
        required=False,
        label='لغو پلن هدیه‌شده',
        help_text='در صورت تأیید، اعتبار پلن هدیه‌شده لغو می‌شود و دلیل آن باید ثبت شود.',
    )

    class Meta:
        model = PlanGrant
        fields = ('user', 'plan', 'starts_at', 'duration_days', 'reason', 'revoke_reason')

    def clean(self):
        cleaned_data = super().clean()
        if self.instance.pk and cleaned_data.get('revoke') and self.instance.status != PlanGrant.Status.ACTIVE:
            self.add_error('revoke', 'This grant has already been revoked.')
        return cleaned_data


class PlanGrantAdmin(PersianModelAdmin):
    form = PlanGrantAdminForm
    list_display = ['user', 'plan', 'status', 'starts_at', 'ends_at', 'granted_by', 'created_at']
    list_filter = ['status', 'plan']
    search_fields = ['user__email', 'plan__code', 'plan__name', 'granted_by__email']

    def get_fields(self, request, obj=None):
        if obj is None:
            return ['user', 'plan', 'starts_at', 'duration_days', 'reason']
        return [
            'user', 'plan', 'starts_at', 'duration_days', 'ends_at', 'reason',
            'granted_by', 'status', 'created_at', 'revoke', 'revoke_reason',
            'revoked_at', 'revoked_by',
        ]

    def get_readonly_fields(self, request, obj=None):
        if obj is not None:
            return [
                'user', 'plan', 'starts_at', 'duration_days', 'ends_at', 'reason',
                'granted_by', 'status', 'created_at', 'revoked_at', 'revoked_by',
            ]
        return ['ends_at', 'granted_by', 'status', 'created_at', 'revoked_at', 'revoked_by']

    def has_module_permission(self, request):
        return request.user.has_perm('plans.manage_plan_activations')

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm('plans.manage_plan_activations')

    def has_add_permission(self, request):
        return request.user.has_perm('plans.manage_plan_activations')

    def has_change_permission(self, request, obj=None):
        return request.user.has_perm('plans.manage_plan_activations')

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        if not change:
            grant, _ = grant_plan(
                user=form.cleaned_data['user'],
                plan=form.cleaned_data['plan'],
                granted_by=request.user,
                starts_at=form.cleaned_data['starts_at'],
                duration_days=form.cleaned_data['duration_days'],
                reason=form.cleaned_data.get('reason') or '',
                request=request,
            )
        elif form.cleaned_data.get('revoke'):
            grant = revoke_plan_grant(
                grant_id=obj.pk,
                revoked_by=request.user,
                reason=form.cleaned_data.get('revoke_reason') or '',
                request=request,
            )
        else:
            return
        for field in self.model._meta.concrete_fields:
            setattr(obj, field.attname, getattr(grant, field.attname))
        obj._state = grant._state

    @admin.action(description='Revoke selected complimentary grants')
    def revoke_selected(self, request, queryset):
        grants = queryset.filter(status=PlanGrant.Status.ACTIVE)
        count = 0
        for grant in grants:
            revoke_plan_grant(
                grant_id=grant.pk,
                revoked_by=request.user,
                reason='Revoked from Django Admin.',
                request=request,
            )
            count += 1
        self.message_user(request, f'{count} complimentary grant(s) revoked.')

    actions = ['revoke_selected']


class CouponAdmin(PersianModelAdmin):
    list_display = ['code', 'discount_type', 'discount_value', 'currency', 'is_active', 'usage_count', 'max_uses', 'starts_at', 'ends_at']
    list_filter = ['discount_type', 'currency', 'is_active']
    search_fields = ['code']
    readonly_fields = ['created_at', 'updated_at']

    @admin.display(description='تعداد استفاده')
    def usage_count(self, obj):
        return obj.redemptions.count()

    def save_model(self, request, obj, form, change):
        obj.full_clean()
        super().save_model(request, obj, form, change)

    def has_module_permission(self, request):
        return request.user.has_perm('plans.manage_plans')

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm('plans.manage_plans')

    def has_add_permission(self, request):
        return request.user.has_perm('plans.manage_plans')

    def has_change_permission(self, request, obj=None):
        return request.user.has_perm('plans.manage_plans')


class BlogPostAdmin(PersianModelAdmin):
    list_display = ['title', 'slug', 'status', 'published_at']
    list_filter = ['status', 'category']
    search_fields = ['title', 'slug']
    readonly_fields = ['created_at', 'updated_at']


admin_classes = {
    User: CustomUserAdmin,
    Group: PersianGroupAdmin,
    PaymentProvider: PaymentProviderAdmin,
    Plan: PlanAdmin,
    PlanSubscription: PlanSubscriptionAdmin,
    PlanGrant: PlanGrantAdmin,
    Coupon: CouponAdmin,
    BlogPost: BlogPostAdmin,
    AuditEvent: AddOnlyAdmin,
    PolicyRevision: AddOnlyAdmin,
    RuleVersion: AddOnlyAdmin,
    LedgerJournal: LedgerJournalAdmin,
    LedgerEntry: LedgerEntryAdmin,
}

admin.site.site_header = 'پنل مدیریت سامانه'
admin.site.site_title = 'مدیریت سامانه'
admin.site.index_title = 'مدیریت اطلاعات و تنظیمات'

for app_config in apps.get_app_configs():
    if app_config.name.startswith('apps.'):
        for model in app_config.get_models():
            localize_admin_metadata(app_config, model)
            admin.site.register(model, admin_classes.get(model, PersianModelAdmin))
