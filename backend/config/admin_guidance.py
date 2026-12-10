from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


FIELD_LABELS = {
    'accounts.user.email': 'ایمیل کاربر',
    'accounts.user.password': 'رمز عبور',
    'accounts.user.first_name': 'نام',
    'accounts.user.last_name': 'نام خانوادگی',
    'accounts.user.last_login': 'آخرین ورود',
    'accounts.user.status_reason': 'دلیل تغییر وضعیت حساب',
    'accounts.user.email_verified': 'تأیید شدن ایمیل',
    'accounts.user.is_active': 'فعال بودن حساب',
    'accounts.user.is_staff': 'دسترسی به پنل مدیریت',
    'accounts.user.is_superuser': 'دسترسی مدیرکل',
    'accounts.user.user_permissions': 'مجوزهای اختصاصی کاربر',
    'accounts.roleassignment.user': 'کاربری که نقش می‌گیرد',
    'accounts.roleassignment.group': 'نقش واگذارشده',
    'accounts.roleassignment.granted_by': 'کاربر واگذارکنندهٔ نقش',
    'accounts.roleassignment.granted_at': 'زمان واگذاری نقش',
    'accounts.roleassignment.expires_at': 'زمان پایان اعتبار نقش',
    'accounts.roleassignment.revoked_at': 'زمان لغو نقش',
    'authentication.loginevent.email_hash': 'هش ایمیل هنگام ورود',
    'authentication.loginevent.ip_hash': 'هش نشانی IP هنگام ورود',
    'authentication.loginevent.outcome': 'نتیجهٔ تلاش ورود',
    'authentication.recoverycode.credential': 'اعتبارنامهٔ احراز دومرحله‌ای',
    'authentication.twofactorcredential.encrypted_secret': 'کلید رمزگذاری‌شدهٔ ورود دومرحله‌ای',
    'authentication.twofactorcredential.last_used_step': 'آخرین گام استفاده‌شده',
    'authentication.recoverycode.code_hash': 'هش کد بازیابی',
    'authentication.recoverycode.consumed_at': 'زمان مصرف کد بازیابی',
    'authentication.googleoauthidentity.subject': 'شناسهٔ کاربر در Google',
    'profiles.userprofile.mobile': 'شمارهٔ تلفن همراه',
    'profiles.userprofile.time_zone': 'منطقهٔ زمانی',
    'wallet.wallet.user': 'مالک کیف پول',
    'wallet.wallet.currency': 'واحد پول کیف پول',
    'wallet.ledgeraccount.code': 'کد حساب دفترکل',
    'wallet.ledgeraccount.account_type': 'نوع حساب دفترکل',
    'wallet.ledgeraccount.wallet': 'کیف پول مرتبط',
    'wallet.idempotencyrecord.scope': 'محدودهٔ یکتایی درخواست',
    'wallet.idempotencyrecord.key': 'کلید یکتای درخواست',
    'wallet.idempotencyrecord.request_hash': 'هش محتوای درخواست',
    'wallet.idempotencyrecord.result_body': 'پاسخ ذخیره‌شدهٔ درخواست',
    'wallet.ledgerjournal.journal_type': 'نوع سند حسابداری',
    'wallet.ledgerjournal.source_type': 'نوع منبع سند',
    'wallet.ledgerjournal.source_id': 'شناسهٔ منبع سند',
    'wallet.ledgerjournal.state': 'وضعیت سند حسابداری',
    'wallet.ledgerjournal.idempotency': 'سابقهٔ یکتایی درخواست',
    'wallet.ledgerjournal.posted_at': 'زمان ثبت سند حسابداری',
    'wallet.ledgerjournal.reversal_of': 'سندی که این مورد برمی‌گرداند',
    'wallet.ledgerentry.journal': 'سند حسابداری',
    'wallet.ledgerentry.account': 'حساب دفترکل',
    'wallet.ledgerentry.side': 'سمت ثبت',
    'wallet.ledgerentry.amount': 'مبلغ ثبت',
    'deposits.depositrequest.public_reference': 'شناسهٔ عمومی واریز',
    'deposits.depositrequest.rejection_reason': 'دلیل رد درخواست واریز',
    'deposits.depositrequest.provider_reference': 'شناسهٔ واریز نزد درگاه',
    'deposits.depositrequest.wallet_address': 'نشانی کیف پول مقصد',
    'deposits.depositrequest.transaction_hash': 'هش تراکنش واریز',
    'deposits.depositrequest.rule_snapshot': 'تصویر تنظیمات زمان ثبت واریز',
    'deposits.depositrequest.ledger_journal': 'سند حسابداری واریز',
    'withdrawals.withdrawalrequest.payout_destination_encrypted': 'مقصد پرداخت رمزگذاری‌شده',
    'withdrawals.withdrawalrequest.fee_rule_snapshot': 'تصویر قاعدهٔ کارمزد',
    'withdrawals.withdrawalrequest.reservation_journal': 'سند رزرو مبلغ برداشت',
    'withdrawals.withdrawalrequest.treasury_reservation_journal': 'سند رزرو خزانه',
    'withdrawals.withdrawalrequest.settlement_journal': 'سند تسویهٔ برداشت',
    'withdrawals.withdrawalrequest.payout_reference': 'شناسهٔ پرداخت به گیرنده',
    'withdrawals.withdrawalrequest.idempotency': 'سابقهٔ یکتایی درخواست',
    'withdrawals.withdrawalrequest.rejection_reason': 'دلیل رد درخواست برداشت',
    'payment_providers.paymentprovider.code': 'کد درگاه پرداخت',
    'payment_providers.paymentprovider.mode': 'حالت فعالیت درگاه',
    'payment_providers.paymentprovider.display_name': 'نام نمایشی درگاه',
    'payment_providers.paymentprovider.supported_currencies': 'واحدهای پول پشتیبانی‌شده',
    'payment_providers.paymentprovider.public_configuration': 'تنظیمات عمومی درگاه',
    'payment_providers.paymentattempt.provider_reference': 'شناسهٔ تراکنش نزد درگاه',
    'payment_providers.paymentattempt.deposit': 'درخواست واریز مرتبط',
    'payment_providers.paymentattempt.withdrawal': 'درخواست برداشت مرتبط',
    'payment_providers.webhookevent.event_id': 'شناسهٔ رویداد درگاه',
    'payment_providers.webhookevent.payload_hash': 'هش محتوای رویداد',
    'payment_providers.webhookevent.redacted_payload': 'محتوای پالایش‌شدهٔ رویداد',
    'plans.coupon.code': 'کد تخفیف',
    'plans.coupon.discount_type': 'نوع تخفیف',
    'plans.coupon.discount_value': 'مقدار تخفیف',
    'plans.coupon.max_uses': 'حداکثر دفعات استفاده',
    'plans.plan.code': 'کد طرح',
    'plans.plan.price': 'قیمت طرح',
    'plans.plan.name': 'نام طرح',
    'plans.plan.features': 'امکانات طرح (JSON)',
    'plans.plan.active_from': 'شروع فعال بودن طرح',
    'plans.plan.active_to': 'پایان فعال بودن طرح',
    'plans.plansubscription.plan_snapshot': 'مشخصات طرح هنگام خرید',
    'plans.plansubscription.ledger_journal': 'سند حسابداری اشتراک',
    'plans.couponredemption.discount_amount': 'مقدار تخفیف اعمال‌شده',
    'plans.couponredemption.coupon': 'کد تخفیف استفاده‌شده',
    'plans.plansubscription.activation_type': 'روش فعال‌سازی پلن',
    'plans.plansubscription.grant': 'رکورد هدیهٔ مدیر',
    'plans.plansubscription.duration_days': 'مدت اعتبار (روز)',
    'plans.plansubscription.reason': 'دلیل اعطای پلن رایگان',
    'plans.plansubscription.idempotency_key': 'کلید یکتای فعال‌سازی',
    'plans.plangrant.user': 'کاربر دریافت‌کننده',
    'plans.plangrant.plan': 'پلن هدیه‌شده',
    'plans.plangrant.granted_by': 'مدیر اعطاکننده',
    'plans.plangrant.revoked_by': 'مدیر لغوکننده',
    'plans.plangrant.duration_days': 'مدت اعتبار (روز)',
    'plans.plangrant.reason': 'دلیل اعطای هدیه',
    'plans.plangrant.revoke_reason': 'دلیل لغو هدیه',
    'ptc.advertisement.destination_url': 'نشانی کامل مقصد آگهی',
    'ptc.advertisement.owner': 'مالک آگهی',
    'ptc.advertisement.duration_seconds': 'مدت مشاهده (ثانیه)',
    'ptc.advertisement.reward_per_view': 'پاداش هر بازدید',
    'ptc.advertisement.max_impressions': 'حداکثر تعداد نمایش',
    'ptc.advertisement.is_platform_campaign': 'آگهی متعلق به سامانه',
    'ptc.advertisement.funding_journal': 'سند تأمین بودجهٔ آگهی',
    'ptc.advertisement.rule_snapshot': 'تصویر قواعد زمان ثبت آگهی',
    'ptc.ptcclick.claim_token_hash': 'هش توکن کلیک',
    'ptc.ptcclick.ledger_journal': 'سند حسابداری کلیک',
    'ptc.ptcclick.advertiser_charge': 'هزینهٔ کسرشده از آگهی‌دهنده',
    'ptc.ptcclick.rule_snapshot': 'تصویر قواعد زمان ثبت کلیک',
    'referrals.referralcode.code': 'کد دعوت',
    'referrals.referral.referral_code_snapshot': 'کد دعوت ثبت‌شده برای ارجاع',
    'commissions.commission.beneficiary': 'دریافت‌کنندهٔ کمیسیون',
    'commissions.commission.source_user': 'کاربر مبدأ کمیسیون',
    'commissions.commission.source_type': 'نوع رویداد مبدأ',
    'commissions.commission.source_id': 'شناسهٔ رویداد مبدأ',
    'commissions.commission.commission_type': 'نوع کمیسیون',
    'commissions.commission.rule_version': 'نسخهٔ قاعدهٔ محاسبه',
    'commissions.commission.rate_snapshot': 'نرخ ثبت‌شده هنگام محاسبه',
    'commissions.commission.rule_snapshot': 'جزئیات قاعده هنگام محاسبه',
    'commissions.commission.ledger_journal': 'سند حسابداری کمیسیون',
    'tickets.ticket.assigned_to': 'کارشناس مسئول تیکت',
    'tickets.ticket.closed_at': 'زمان بسته‌شدن تیکت',
    'tickets.ticketmessage.is_internal': 'پیام فقط برای کارکنان',
    'tickets.ticketattachment.original_name': 'نام اصلی فایل',
    'tickets.ticketattachment.content_type': 'نوع فایل',
    'tickets.ticketattachment.size_bytes': 'حجم فایل (بایت)',
    'blog.blogpost.published_at': 'زمان انتشار مطلب',
    'blog.blogpost.slug': 'شناسهٔ کوتاه نشانی مطلب',
    'blog.blogcategory.slug': 'شناسهٔ کوتاه نشانی دسته‌بندی',
    'contact.contactmessage.ip_hash': 'هش نشانی IP فرستنده',
    'policies.policy.code': 'کد سیاست',
    'policies.policyrevision.version': 'شمارهٔ نسخهٔ سیاست',
    'policies.policyrevision.effective_at': 'زمان لازم‌الاجرا شدن نسخه',
    'policies.policyrevision.created_by': 'ثبت‌کنندهٔ نسخه',
    'policies.policyacceptance.request_id': 'شناسهٔ درخواست پذیرش',
    'notifications.notification.code': 'کد اعلان',
    'notifications.notification.data': 'داده‌های تکمیلی اعلان (JSON)',
    'audit.auditevent.actor': 'کاربر انجام‌دهندهٔ رویداد',
    'audit.auditevent.action': 'شرح کوتاه رویداد',
    'audit.auditevent.resource_type': 'نوع مورد تغییرکرده',
    'audit.auditevent.resource_id': 'شناسهٔ مورد تغییرکرده',
    'audit.auditevent.request_id': 'شناسهٔ درخواست',
    'audit.auditevent.metadata': 'اطلاعات تکمیلی رویداد (JSON)',
    'business_rules.ruleversion.key': 'کلید قاعده',
    'business_rules.ruleversion.scope': 'محدودهٔ اعمال قاعده',
    'business_rules.ruleversion.version': 'شمارهٔ نسخهٔ قاعده',
    'business_rules.ruleversion.value': 'مقدار قاعده (JSON)',
    'business_rules.ruleversion.effective_from': 'زمان شروع اعتبار قاعده',
    'business_rules.ruleversion.effective_to': 'زمان پایان اعتبار قاعده',
    'business_rules.ruleversion.changed_by': 'کاربر تغییر‌دهنده',
    'business_rules.ruleversion.change_reason': 'دلیل ایجاد نسخهٔ جدید',
    'business_rules.ruleversion.currency': 'واحد پول قاعده',
}


FIELD_WORDS = {
    'id': 'شناسه',
    'email': 'ایمیل',
    'password': 'رمز عبور',
    'first': 'اول',
    'name': 'نام',
    'last': 'خانوادگی',
    'login': 'ورود',
    'status': 'وضعیت',
    'reason': 'دلیل',
    'verified': 'تأییدشده',
    'active': 'فعال',
    'staff': 'کارمند',
    'superuser': 'مدیرکل',
    'permission': 'مجوز',
    'user': 'کاربر',
    'group': 'گروه',
    'role': 'نقش',
    'grant': 'واگذاری',
    'granted': 'واگذارشده',
    'by': 'توسط',
    'at': 'زمان',
    'expires': 'انقضا',
    'revoked': 'لغوشده',
    'hash': 'هش',
    'ip': 'IP',
    'outcome': 'نتیجه',
    'secret': 'کلید محرمانه',
    'encrypted': 'رمزشده',
    'used': 'استفاده‌شده',
    'step': 'گام',
    'credential': 'اعتبارنامه',
    'consumed': 'مصرف‌شده',
    'posted': 'ثبت‌شده',
    'rejection': 'رد',
    'mode': 'حالت',
    'price': 'قیمت',
    'coupon': 'کد تخفیف',
    'owner': 'مالک',
    'slug': 'شناسهٔ نشانی',
    'idempotency': 'یکتایی درخواست',
    'ledger': 'دفترکل',
    'code': 'کد',
    'subject': 'موضوع',
    'mobile': 'همراه',
    'address': 'نشانی',
    'state': 'وضعیت',
    'postal': 'پستی',
    'city': 'شهر',
    'country': 'کشور',
    'locale': 'زبان و منطقه',
    'time': 'زمان',
    'zone': 'منطقه',
    'wallet': 'کیف پول',
    'currency': 'واحد پول',
    'account': 'حساب',
    'type': 'نوع',
    'enabled': 'فعال',
    'scope': 'محدوده',
    'key': 'کلید',
    'request': 'درخواست',
    'result': 'نتیجه',
    'body': 'محتوا',
    'completed': 'تکمیل‌شده',
    'journal': 'سند حسابداری',
    'source': 'مبدأ',
    'reversal': 'برگشت',
    'entry': 'ثبت',
    'side': 'سمت',
    'amount': 'مبلغ',
    'provider': 'درگاه پرداخت',
    'deposit': 'واریز',
    'withdrawal': 'برداشت',
    'reference': 'شناسهٔ پیگیری',
    'asset': 'دارایی',
    'network': 'شبکه',
    'transaction': 'تراکنش',
    'reviewer': 'بازبین',
    'reviewed': 'بازبینی‌شده',
    'settled': 'تسویه‌شده',
    'fee': 'کارمزد',
    'net': 'خالص',
    'payout': 'پرداخت',
    'destination': 'مقصد',
    'reservation': 'رزرو',
    'treasury': 'خزانه',
    'settlement': 'تسویه',
    'display': 'نمایشی',
    'supported': 'پشتیبانی‌شده',
    'configuration': 'تنظیمات',
    'attempt': 'تلاش',
    'event': 'رویداد',
    'payload': 'محتوا',
    'redacted': 'پالایش‌شده',
    'discount': 'تخفیف',
    'uses': 'دفعات استفاده',
    'plan': 'طرح',
    'features': 'امکانات',
    'subscription': 'اشتراک',
    'redemption': 'استفاده',
    'advertisement': 'آگهی',
    'title': 'عنوان',
    'description': 'توضیحات',
    'url': 'نشانی اینترنتی',
    'duration': 'مدت',
    'seconds': 'ثانیه',
    'budget': 'بودجه',
    'reward': 'پاداش',
    'impressions': 'نمایش',
    'platform': 'سامانه',
    'campaign': 'کارزار تبلیغاتی',
    'funding': 'تأمین بودجه',
    'click': 'کلیک',
    'charge': 'هزینه',
    'started': 'شروع',
    'referral': 'ارجاع',
    'referrer': 'دعوت‌کننده',
    'referred': 'دعوت‌شده',
    'commission': 'کمیسیون',
    'beneficiary': 'ذی‌نفع',
    'rate': 'نرخ',
    'snapshot': 'تصویر زمان ثبت',
    'approved': 'تأییدشده',
    'paid': 'پرداخت‌شده',
    'ticket': 'تیکت',
    'assigned': 'واگذارشده',
    'subject': 'موضوع',
    'priority': 'اولویت',
    'closed': 'بسته‌شده',
    'message': 'پیام',
    'sender': 'فرستنده',
    'internal': 'داخلی',
    'attachment': 'پیوست',
    'file': 'فایل',
    'original': 'اصلی',
    'content': 'محتوا',
    'size': 'اندازه',
    'bytes': 'بایت',
    'category': 'دسته‌بندی',
    'author': 'نویسنده',
    'excerpt': 'خلاصه',
    'published': 'منتشرشده',
    'person': 'شخص',
    'policy': 'سیاست',
    'revision': 'نسخه',
    'acceptance': 'پذیرش',
    'notification': 'اعلان',
    'data': 'داده',
    'read': 'خوانده‌شده',
    'actor': 'عامل',
    'action': 'عمل',
    'resource': 'منبع',
    'metadata': 'فراداده',
    'rule': 'قاعده',
    'version': 'نسخه',
    'value': 'مقدار',
    'effective': 'اعتبار',
    'changed': 'تغییر',
    'failure': 'ناموفق',
    'success': 'موفق',
    'created': 'ایجاد',
    'updated': 'به‌روزرسانی',
    'starts': 'شروع',
    'ends': 'پایان',
    'max': 'حداکثر',
    'count': 'تعداد',
    'is': 'وضعیت',
    'has': 'دارای',
    'public': 'عمومی',
    'private': 'خصوصی',
    'name': 'نام',
}

FIELD_NAME_LABELS = {
    'created_at': 'زمان ایجاد',
    'updated_at': 'زمان آخرین به‌روزرسانی',
    'date_joined': 'تاریخ عضویت',
    'last_login': 'آخرین زمان ورود',
    'published_at': 'زمان انتشار',
    'reviewed_at': 'زمان بازبینی',
    'approved_at': 'زمان تأیید',
    'paid_at': 'زمان پرداخت',
    'settled_at': 'زمان تسویه',
    'effective_at': 'زمان لازم‌الاجرا شدن',
    'effective_from': 'شروع اعتبار',
    'effective_to': 'پایان اعتبار',
    'starts_at': 'زمان شروع',
    'ends_at': 'زمان پایان',
    'expires_at': 'زمان انقضا',
    'revoked_at': 'زمان لغو',
    'completed_at': 'زمان تکمیل',
    'received_at': 'زمان دریافت',
    'verified_at': 'زمان تأیید',
    'consumed_at': 'زمان مصرف',
}


CHOICE_LABELS = {
    'active': 'فعال',
    'suspended': 'تعلیق‌شده',
    'closed': 'بسته',
    'frozen': 'مسدود',
    'pending': 'در انتظار',
    'approved': 'تأییدشده',
    'rejected': 'ردشده',
    'confirmed': 'تأیید نهایی',
    'failed': 'ناموفق',
    'cancelled': 'لغوشده',
    'expired': 'منقضی',
    'success': 'موفق',
    'failure': 'ناموفق',
    'challenge': 'نیازمند بررسی امنیتی',
    'locked': 'قفل‌شده',
    'available': 'قابل‌استفاده',
    'reserved': 'رزروشده',
    'asset': 'دارایی',
    'liability': 'بدهی',
    'revenue': 'درآمد',
    'expense': 'هزینه',
    'equity': 'حقوق صاحبان سهام',
    'processing': 'در حال پردازش',
    'created': 'ایجادشده',
    'succeeded': 'موفق',
    'received': 'دریافت‌شده',
    'verified': 'تأییدشده',
    'processed': 'پردازش‌شده',
    'void': 'باطل',
    'paid': 'پرداخت‌شده',
    'published': 'منتشرشده',
    'draft': 'پیش‌نویس',
    'archived': 'بایگانی‌شده',
    'posted': 'ثبت‌شده',
    'reversed': 'برگشت‌خورده',
    'debit': 'بدهکار',
    'credit': 'بستانکار',
    'started': 'آغازشده',
    'completed': 'تکمیل‌شده',
    'invalid': 'نامعتبر',
    'paused': 'متوقف',
    'ended': 'پایان‌یافته',
    'open': 'باز',
    'in_progress': 'در حال پیگیری',
    'waiting': 'در انتظار پاسخ',
    'resolved': 'حل‌شده',
    'blocked': 'مسدود',
    'denied': 'ردشده',
    'low': 'کم',
    'normal': 'معمولی',
    'high': 'زیاد',
    'new': 'جدید',
    'percentage': 'درصدی',
    'fixed': 'مبلغ ثابت',
    'purchased': 'خریداری‌شده',
    'admin_grant': 'هدیهٔ مدیر',
    'legacy': 'فعال‌سازی قدیمی',
    'sandbox': 'آزمایشی',
    'live': 'عملیاتی',
}

APP_LABELS = {
    'apps.accounts': 'حساب‌های کاربری',
    'apps.authentication': 'احراز هویت',
    'apps.profiles': 'پروفایل‌ها',
    'apps.wallet': 'کیف پول و حسابداری',
    'apps.deposits': 'واریزها',
    'apps.withdrawals': 'برداشت‌ها',
    'apps.payment_providers': 'درگاه‌های پرداخت',
    'apps.plans': 'طرح‌ها و تخفیف‌ها',
    'apps.ptc': 'تبلیغات',
    'apps.referrals': 'دعوت‌ها',
    'apps.commissions': 'کمیسیون‌ها',
    'apps.tickets': 'پشتیبانی',
    'apps.blog': 'مطالب وبلاگ',
    'apps.contact': 'پیام‌های تماس',
    'apps.policies': 'سیاست‌ها',
    'apps.notifications': 'اعلان‌ها',
    'apps.audit': 'سوابق ممیزی',
    'apps.business_rules': 'قواعد کسب‌وکار',
    'apps.common': 'ابزارهای عمومی',
}

MODEL_LABELS = {
    'auth.group': ('گروه دسترسی', 'گروه‌های دسترسی'),
    'accounts.user': ('کاربر', 'کاربران'),
    'accounts.roleassignment': ('تخصیص نقش', 'تخصیص نقش‌ها'),
    'authentication.loginevent': ('رویداد ورود', 'رویدادهای ورود'),
    'authentication.twofactorcredential': ('تنظیم احراز دومرحله‌ای', 'تنظیمات احراز دومرحله‌ای'),
    'authentication.recoverycode': ('کد بازیابی', 'کدهای بازیابی'),
    'authentication.googleoauthidentity': ('حساب متصل Google', 'حساب‌های متصل Google'),
    'profiles.userprofile': ('پروفایل کاربر', 'پروفایل‌های کاربران'),
    'wallet.wallet': ('کیف پول', 'کیف پول‌ها'),
    'wallet.ledgeraccount': ('حساب دفترکل', 'حساب‌های دفترکل'),
    'wallet.idempotencyrecord': ('سابقهٔ یکتایی درخواست', 'سوابق یکتایی درخواست'),
    'wallet.ledgerjournal': ('سند حسابداری', 'اسناد حسابداری'),
    'wallet.ledgerentry': ('ردیف سند حسابداری', 'ردیف‌های اسناد حسابداری'),
    'deposits.depositrequest': ('درخواست واریز', 'درخواست‌های واریز'),
    'withdrawals.withdrawalrequest': ('درخواست برداشت', 'درخواست‌های برداشت'),
    'payment_providers.paymentprovider': ('درگاه پرداخت', 'درگاه‌های پرداخت'),
    'payment_providers.paymentattempt': ('تلاش پرداخت', 'تلاش‌های پرداخت'),
    'payment_providers.webhookevent': ('رویداد دریافتی درگاه', 'رویدادهای دریافتی درگاه'),
    'plans.coupon': ('کد تخفیف', 'کدهای تخفیف'),
    'plans.plan': ('طرح اشتراک', 'طرح‌های اشتراک'),
    'plans.plansubscription': ('اشتراک کاربر', 'اشتراک‌های کاربران'),
    'plans.plangrant': ('هدیهٔ پلن', 'هدیه‌های پلن'),
    'plans.couponredemption': ('استفاده از کد تخفیف', 'استفاده‌های کد تخفیف'),
    'ptc.advertisement': ('آگهی تبلیغاتی', 'آگهی‌های تبلیغاتی'),
    'ptc.ptcclick': ('کلیک تبلیغاتی', 'کلیک‌های تبلیغاتی'),
    'referrals.referralcode': ('کد دعوت', 'کدهای دعوت'),
    'referrals.referral': ('ارجاع کاربر', 'ارجاع‌های کاربران'),
    'commissions.commission': ('کمیسیون', 'کمیسیون‌ها'),
    'tickets.ticket': ('تیکت پشتیبانی', 'تیکت‌های پشتیبانی'),
    'tickets.ticketmessage': ('پیام تیکت', 'پیام‌های تیکت'),
    'tickets.ticketattachment': ('فایل پیوست تیکت', 'فایل‌های پیوست تیکت'),
    'blog.blogcategory': ('دسته‌بندی مطلب', 'دسته‌بندی‌های مطالب'),
    'blog.blogpost': ('مطلب وبلاگ', 'مطالب وبلاگ'),
    'contact.contactmessage': ('پیام تماس', 'پیام‌های تماس'),
    'policies.policy': ('سیاست', 'سیاست‌ها'),
    'policies.policyrevision': ('نسخهٔ سیاست', 'نسخه‌های سیاست'),
    'policies.policyacceptance': ('پذیرش سیاست', 'پذیرش‌های سیاست'),
    'notifications.notification': ('اعلان', 'اعلان‌ها'),
    'audit.auditevent': ('رویداد ممیزی', 'رویدادهای ممیزی'),
    'business_rules.ruleversion': ('نسخهٔ قاعده', 'نسخه‌های قواعد'),
}

FIELD_GUIDANCE = {
    'accounts.user.password': 'برای تعیین یا تغییر رمز، از ابزار امن تغییر رمز همین صفحه استفاده کنید؛ هش رمز را دستی وارد نکنید.',
    'accounts.user.last_login': 'سامانه این زمان را هنگام ورود موفق کاربر به‌روزرسانی می‌کند.',
    'accounts.user.groups': 'گروه‌های دسترسی این کاربر را انتخاب کنید؛ هر گروه مجموعه‌ای از مجوزها دارد.',
    'accounts.roleassignment.expires_at': 'برای نقش بدون تاریخ انقضا، این فیلد را خالی بگذارید.',
    'authentication.loginevent.email_hash': 'هش ناشناس‌ساز ایمیل است؛ ایمیل خام را وارد نکنید.',
    'authentication.loginevent.ip_hash': 'هش ناشناس‌ساز IP است؛ IP خام را وارد نکنید.',
    'authentication.twofactorcredential.encrypted_secret': 'کلید رمزگذاری‌شدهٔ احراز دومرحله‌ای است؛ متن خام یا کلید جدید را دستی وارد نکنید.',
    'authentication.recoverycode.code_hash': 'هش کد بازیابی است؛ خود کد بازیابی را وارد نکنید.',
    'wallet.ledgeraccount.code': 'کد یکتای داخلی حساب دفترکل را وارد کنید؛ نمونه: user:available:USD.',
    'wallet.ledgeraccount.account_type': 'برای کیف پول کاربر، نوع موجودی یا رزروشده را برگزینید؛ حساب‌های سیستمی نباید به کیف پول وصل باشند.',
    'wallet.idempotencyrecord.key': 'کلید یکتای درخواست را عیناً وارد کنید؛ برای درخواست جدید کلید تکراری نسازید.',
    'wallet.idempotencyrecord.request_hash': 'هش درخواست است و معمولاً سامانه آن را می‌سازد؛ مقدار را دستی تغییر ندهید.',
    'wallet.idempotencyrecord.result_body': 'پاسخ ذخیره‌شده به شکل JSON معتبر؛ برای نمونه {"id":"..."}.',
    'wallet.ledgerjournal.state': 'وضعیت سند را سامانهٔ حسابداری کنترل می‌کند؛ ثبت‌شده یا برگشت‌خورده را دستی تغییر ندهید.',
    'wallet.ledgerentry.amount': 'مبلغ باید مثبت باشد و واحد پول آن با حساب انتخاب‌شده یکی باشد.',
    'deposits.depositrequest.amount': 'مبلغ واریز باید بزرگ‌تر از صفر باشد.',
    'withdrawals.withdrawalrequest.amount': 'مبلغ برداشت باید بزرگ‌تر از صفر باشد.',
    'withdrawals.withdrawalrequest.fee_amount': 'کارمزد باید صفر یا بیشتر باشد و مجموع کارمزد و مبلغ خالص باید برابر مبلغ برداشت شود.',
    'withdrawals.withdrawalrequest.net_amount': 'مبلغ خالص باید صفر یا بیشتر باشد و با مبلغ و کارمزد سازگار باشد.',
    'payment_providers.paymentattempt.amount': 'مبلغ تلاش پرداخت باید بزرگ‌تر از صفر باشد.',
    'deposits.depositrequest.public_reference': 'شناسهٔ یکتایی که برای پیگیری واریز نمایش داده می‌شود.',
    'deposits.depositrequest.transaction_hash': 'هش تراکنش روی شبکهٔ بلاک‌چین؛ اگر هنوز تراکنشی ندارید خالی بگذارید.',
    'deposits.depositrequest.rule_snapshot': 'تنظیمات JSON ثبت‌شده هنگام ایجاد درخواست؛ برای حفظ سوابق آن را تغییر ندهید.',
    'withdrawals.withdrawalrequest.payout_destination_encrypted': 'مقصد پرداخت به‌صورت رمزگذاری‌شده است؛ متن خام نشانی یا اطلاعات بانکی را وارد نکنید.',
    'withdrawals.withdrawalrequest.fee_rule_snapshot': 'نسخهٔ JSON قاعدهٔ کارمزد هنگام درخواست؛ برای حفظ محاسبهٔ تاریخی آن را تغییر ندهید.',
    'payment_providers.paymentprovider.supported_currencies': 'فهرست JSON از کدهای سه‌حرفی ارز، مانند ["USD","EUR"].',
    'payment_providers.paymentprovider.public_configuration': 'فقط تنظیمات قابل‌نمایش عمومی را به شکل JSON وارد کنید؛ رمز، توکن و کلید خصوصی اینجا ممنوع است.',
    'payment_providers.webhookevent.payload_hash': 'هش محتوای دریافتی است؛ خود محتوای حساس را اینجا وارد نکنید.',
    'payment_providers.webhookevent.redacted_payload': 'محتوای پالایش‌شدهٔ رویداد به شکل JSON؛ اطلاعات محرمانه را حذف کنید.',
    'plans.coupon.discount_value': 'برای تخفیف درصدی عددی بین 0 تا 100؛ برای مبلغ ثابت، مقدار پولی مثبت وارد کنید.',
    'plans.plan.features': 'امکانات طرح را به شکل شیء JSON وارد کنید؛ نمونه: {"daily_limit":42}.',
    'plans.plan.active_to': 'باید پس از زمان شروع فعال‌بودن باشد؛ برای پایان نامشخص خالی بگذارید.',
    'plans.plansubscription.plan_snapshot': 'مشخصات پلن هنگام فعال‌سازی، چه خریداری‌شده و چه هدیه‌شده.',
    'plans.plangrant.starts_at': 'زمان شروع اعتبار پلن هدیه‌شده را انتخاب کنید.',
    'plans.plangrant.duration_days': 'مدت اعتبار پلن را به تعداد روزهای مثبت وارد کنید.',
    'plans.plangrant.reason': 'دلیل اعطای پلن رایگان را برای پیگیری بنویسید.',
    'plans.plangrant.revoke_reason': 'دلیل لغو پلن رایگان را برای ثبت در سوابق وارد کنید.',
    'ptc.advertisement.destination_url': 'نشانی کامل و معتبر با https:// وارد کنید.',
    'ptc.advertisement.duration_seconds': 'مدت نمایش برحسب ثانیه و عدد صحیح مثبت؛ نمونه: 15.',
    'ptc.advertisement.budget': 'بودجه باید بزرگ‌تر از صفر باشد.',
    'ptc.advertisement.max_impressions': 'برای کارزار سامانه عدد صحیح مثبت وارد کنید.',
    'ptc.advertisement.rule_snapshot': 'قواعد اعمال‌شده بر آگهی به شکل JSON؛ برای حفظ سابقهٔ محاسبه تغییرش ندهید.',
    'ptc.ptcclick.claim_token_hash': 'هش توکن کلیک است؛ توکن خام را وارد نکنید.',
    'ptc.ptcclick.rule_snapshot': 'قواعد ثبت‌شده هنگام کلیک به شکل JSON؛ برای حفظ سابقه تغییرش ندهید.',
    'commissions.commission.rule_snapshot': 'جزئیات JSON قاعده و ورودی‌های محاسبه؛ این سابقه پس از ایجاد تغییرپذیر نیست.',
    'commissions.commission.rate_snapshot': 'نرخ ثبت‌شده هنگام محاسبه؛ مقدار باید صفر یا بیشتر باشد.',
    'commissions.commission.amount': 'مبلغ کمیسیون؛ مقدار باید صفر یا بیشتر باشد.',
    'tickets.ticketmessage.is_internal': 'اگر روشن باشد پیام فقط برای کارکنان است و به کاربر نمایش داده نمی‌شود.',
    'tickets.ticketattachment.content_type': 'نوع MIME فایل، مانند image/png یا application/pdf.',
    'tickets.ticketattachment.size_bytes': 'حجم فایل را به تعداد بایت وارد کنید؛ نمونه: 2048.',
    'audit.auditevent.metadata': 'جزئیات تکمیلی رویداد به شکل JSON معتبر؛ اطلاعات محرمانه را درج نکنید.',
    'business_rules.ruleversion.key': 'کلید قاعده با حروف/عدد لاتین و نقطه یا زیرخط؛ نمونه: withdrawal.fee.percent.',
    'business_rules.ruleversion.value': 'مقدار قاعده به شکل JSON معتبر و مطابق ساختار همان قاعده.',
    'business_rules.ruleversion.change_reason': 'دلیل روشن و قابل‌پیگیری برای ایجاد این نسخهٔ جدید را بنویسید.',
    'business_rules.ruleversion.currency': 'کد سه‌حرفی واحد پول؛ برای همهٔ ارزها خالی بگذارید.',
    'business_rules.ruleversion.effective_to': 'باید بعد از زمان شروع اعتبار باشد؛ برای اعتبار نامحدود خالی بگذارید.',
}


class PersianAdminMixin:
    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change=change, **kwargs)
        labels = dict(form._meta.labels or {})
        help_texts = dict(form._meta.help_texts or {})
        for db_field in self.model._meta.concrete_fields:
            field_key = f'{self.model._meta.label_lower}.{db_field.name}'
            label = FIELD_LABELS.get(field_key, self._field_label(db_field.name))
            labels[db_field.name] = label
            help_texts[db_field.name] = self._field_help(db_field, field_key, label)
        form._meta.labels = labels
        form._meta.help_texts = help_texts
        return form

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        formfield = super().formfield_for_dbfield(db_field, request, **kwargs)
        if formfield is None:
            return None

        model_key = db_field.model._meta.label_lower
        field_key = f'{model_key}.{db_field.name}'
        formfield.label = FIELD_LABELS.get(field_key, self._field_label(db_field.name))
        formfield.help_text = self._field_help(db_field, field_key, formfield.label)

        if db_field.choices:
            formfield.choices = [
                (value, self._choice_label(model_key, db_field.name, value, label))
                for value, label in db_field.choices
            ]
        return formfield

    @staticmethod
    def _field_label(field_name):
        return FIELD_NAME_LABELS.get(
            field_name,
            ' '.join(FIELD_WORDS.get(part, part.replace('_', ' ')) for part in field_name.split('_')),
        )

    @staticmethod
    def _choice_label(model_key, field_name, value, original_label):
        key = (model_key, field_name, str(value))
        custom = {
            ('wallet.ledgeraccount', 'account_type', 'available'): 'موجودی قابل‌برداشت کاربر',
            ('wallet.ledgeraccount', 'account_type', 'reserved'): 'موجودی رزروشدهٔ کاربر',
            ('wallet.ledgeraccount', 'account_type', 'asset'): 'دارایی یا حساب تسویهٔ سامانه',
            ('wallet.ledgeraccount', 'account_type', 'liability'): 'بدهی سامانه',
            ('wallet.ledgeraccount', 'account_type', 'revenue'): 'درآمد سامانه',
            ('wallet.ledgeraccount', 'account_type', 'expense'): 'هزینهٔ سامانه',
            ('wallet.ledgeraccount', 'account_type', 'equity'): 'حقوق صاحبان سهام سامانه',
        }
        return custom.get(key, CHOICE_LABELS.get(str(value).lower(), str(original_label)))

    @staticmethod
    def _field_help(db_field, field_key, label):
        if getattr(db_field, 'auto_now_add', False):
            return 'سامانه این زمان را خودکار هنگام ایجاد رکورد ثبت می‌کند؛ نیازی به ورود دستی نیست.'
        if getattr(db_field, 'auto_now', False):
            return 'سامانه این زمان را خودکار هنگام هر به‌روزرسانی تغییر می‌دهد؛ نیازی به ورود دستی نیست.'
        if not db_field.editable:
            return 'این مقدار را سامانه تولید می‌کند و در این فرم قابل ویرایش نیست.'

        guidance = FIELD_GUIDANCE.get(field_key, f'مقدار «{label}» را مطابق کاربرد آن وارد کنید.')
        if isinstance(db_field, models.JSONField):
            format_hint = 'قالب باید JSON معتبر باشد؛ نمونه: {"key":"value"}.'
        elif isinstance(db_field, models.DecimalField):
            sample = '1.' + ('0' * max(1, db_field.decimal_places))
            format_hint = (
                f'عدد اعشاری وارد کنید؛ حداکثر {db_field.max_digits} رقم در کل '
                f'و {db_field.decimal_places} رقم اعشار (نمونه: {sample}).'
            )
        elif isinstance(db_field, models.PositiveIntegerField):
            format_hint = 'عدد صحیح صفر یا بزرگ‌تر وارد کنید.'
        elif isinstance(db_field, (models.IntegerField, models.BigIntegerField)):
            format_hint = 'عدد صحیح وارد کنید؛ اعشار نپذیرفته می‌شود.'
        elif isinstance(db_field, models.BooleanField):
            format_hint = 'یکی از حالت‌های روشن یا خاموش را انتخاب کنید.'
        elif isinstance(db_field, models.DateTimeField):
            format_hint = 'تاریخ و زمان را با قالب نمایش‌داده‌شده در فرم وارد کنید.'
        elif isinstance(db_field, models.DateField):
            format_hint = 'تاریخ را با قالب نمایش‌داده‌شده در فرم وارد کنید.'
        elif isinstance(db_field, models.EmailField):
            format_hint = 'یک نشانی ایمیل معتبر مانند name@example.com وارد کنید.'
        elif isinstance(db_field, models.URLField):
            format_hint = 'نشانی کامل و معتبر، ترجیحاً با https:// وارد کنید.'
        elif isinstance(db_field, models.SlugField):
            format_hint = 'از حروف لاتین، عدد، خط تیره یا زیرخط استفاده کنید.'
        elif isinstance(db_field, models.FileField):
            format_hint = 'فایل موردنظر را بارگذاری کنید.'
        elif db_field.choices:
            options = '، '.join(
                PersianAdminMixin._choice_label(
                    db_field.model._meta.label_lower,
                    db_field.name,
                    value,
                    label,
                )
                for value, label in db_field.choices
            )
            format_hint = f'یکی از گزینه‌های مجاز را انتخاب کنید: {options}.'
        elif getattr(db_field, 'many_to_many', False):
            related_name = db_field.remote_field.model._meta.verbose_name_plural
            format_hint = f'یک یا چند مورد از «{related_name}» را از فهرست انتخاب کنید.'
        elif getattr(db_field, 'many_to_one', False) or getattr(db_field, 'one_to_one', False):
            related_name = db_field.remote_field.model._meta.verbose_name
            format_hint = f'یک مورد از «{related_name}» را از فهرست انتخاب کنید.'
        elif isinstance(db_field, models.TextField):
            format_hint = 'متن آزاد وارد کنید.'
        elif isinstance(db_field, models.CharField):
            format_hint = f'متن کوتاه وارد کنید؛ حداکثر {db_field.max_length} نویسه.'
        else:
            format_hint = 'مقدار را مطابق قالب مورد انتظار این فیلد وارد کنید.'

        lower_limits = [
            validator.limit_value
            for validator in db_field.validators
            if isinstance(validator, MinValueValidator) and not callable(validator.limit_value)
        ]
        upper_limits = [
            validator.limit_value
            for validator in db_field.validators
            if isinstance(validator, MaxValueValidator) and not callable(validator.limit_value)
        ]
        if lower_limits and upper_limits:
            format_hint += f' بازهٔ مجاز: {min(lower_limits)} تا {max(upper_limits)}.'
        elif lower_limits:
            format_hint += f' حداقل مقدار مجاز: {min(lower_limits)}.'
        elif upper_limits:
            format_hint += f' حداکثر مقدار مجاز: {max(upper_limits)}.'

        optional_hint = ''
        if db_field.blank or db_field.null:
            optional_hint = ' اگر مقدار ندارد، خالی بگذارید.'
        return f'{guidance} {format_hint}{optional_hint}'


class PersianModelAdmin(PersianAdminMixin, admin.ModelAdmin):
    pass


class PersianGroupAdmin(PersianAdminMixin, GroupAdmin):
    pass


def localize_admin_metadata(app_config, model):
    app_config.verbose_name = APP_LABELS.get(app_config.name, app_config.verbose_name)
    labels = MODEL_LABELS.get(model._meta.label_lower)
    if labels:
        model._meta.verbose_name, model._meta.verbose_name_plural = labels
