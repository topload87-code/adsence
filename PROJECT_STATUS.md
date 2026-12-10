# گزارش وضعیت فعلی پروژه Adsenze

این گزارش بر اساس کد، تنظیمات، مستندات و نتایج بررسی‌های ثبت‌شده در workspace تهیه شده است. هنگام تهیه نسخه اولیه گزارش، فایل‌های کد تغییر داده نشدند. فایل محلی `.env` در workspace وجود دارد، اما هیچ مقدار محرمانه‌ای از آن در این گزارش نقل نشده است.

## 1. فناوری‌های استفاده‌شده

### Frontend

- React `19.2` و TypeScript `~7`
- Vite `8` برای توسعه و build
- React Router `7` برای مسیرها و دسترسی صفحه‌ها
- TanStack Query برای دریافت و cache داده API
- React Hook Form و Zod برای فرم‌ها و اعتبارسنجی سمت رابط
- Tailwind CSS `4` در وابستگی‌ها؛ بخش عمده استایل فعلی در CSS اختصاصی پروژه است.
- Lucide React برای آیکن‌ها

### Backend و زیرساخت

- Python `3.10+`، Django `5.2` و Django REST Framework `3.16`
- PostgreSQL برای محیط Production؛ SQLite برای توسعه/تست در صورت نبودن `DATABASE_URL`
- Redis برای cache و throttling مشترک در Production؛ در حالت Development از cache محلی استفاده می‌شود.
- `django-axes` برای محدودسازی تلاش‌های ورود، `django-filter`، `drf-spectacular`، `django-cors-headers`
- `psycopg`، `cryptography`، `pyotp`، WhiteNoise
- Docker Compose، Gunicorn و Nginx برای استقرار

منابع اصلی: [frontend/package.json](./frontend/package.json)، [backend/requirements.txt](./backend/requirements.txt)، [docker-compose.yml](./docker-compose.yml).

## 2. ساختار فعلی پوشه‌ها

```text
adsence/
├── backend/
│   ├── apps/                 # اپ‌های Django و منطق دامنه
│   ├── config/               # تنظیمات، URLها و API مدیریت
│   ├── manage.py
│   ├── requirements.txt
│   ├── requirements-production.txt
│   ├── api-schema.yaml       # OpenAPI ذخیره‌شده
│   └── db.sqlite3            # پایگاه محلی توسعه
├── frontend/
│   ├── src/
│   │   ├── components/       # Layout و اجزای مشترک
│   │   ├── lib/              # API client، احراز هویت و ابزارها
│   │   ├── pages/            # صفحات عمومی، حساب و مدیریت
│   │   ├── App.tsx
│   │   └── styles.css
│   ├── package.json
│   └── vite.config.ts
├── docs/                     # معماری، QA، قواعد، API و دارایی‌های طراحی
├── site_k/                   # منابع طراحی و تصاویر مرجع
├── deploy/                   # پیکربندی Nginx
├── Dockerfile.backend
├── Dockerfile.frontend
├── docker-compose.yml
├── README.md
├── .env.example
└── .env                      # محلی؛ محتوا محرمانه است و نباید منتشر شود
```

اپ‌های Backend عبارت‌اند از: `accounts`, `authentication`, `profiles`, `wallet`, `deposits`, `withdrawals`, `transactions`, `payment_providers`, `plans`, `ptc`, `referrals`, `commissions`, `tickets`, `blog`, `contact`, `policies`, `notifications`, `audit`, `business_rules` و `common`.

## 3. صفحات پیاده‌سازی‌شده

مسیرهای Frontend در [frontend/src/App.tsx](./frontend/src/App.tsx) تعریف شده‌اند. در مجموع ۲۸ مسیر صریح وجود دارد؛ مسیرهای ناشناخته به صفحه 404 هدایت می‌شوند.

| گروه | مسیرها |
|---|---|
| عمومی | `/`, `/about`, `/blog`, `/contact`, `/plans` |
| سیاست‌ها | `/policy/payment-policy`, `/policy/privacy-policy`, `/policy/support-policy` |
| ورود | `/user/login`, `/user/register`, `/not-found` |
| حساب کاربری | `/user/dashboard`, `/user/deposit`, `/user/deposit/history`, `/user/withdraw`, `/user/withdraw/history`, `/user/transactions` |
| PTC و معرفی | `/user/ptc`, `/user/ptc/clicks`, `/user/ptc/my-ads`, `/user/referred-users`, `/user/commissions` |
| پروفایل و امنیت | `/user/profile-setting`, `/user/change-password`, `/user/twofactor` |
| پشتیبانی | `/ticket`, `/ticket/new` |
| مدیریت | `/admin/dashboard` |

صفحات در چند فایل گروه‌بندی شده‌اند: [PublicPages.tsx](./frontend/src/pages/PublicPages.tsx)، [AuthPages.tsx](./frontend/src/pages/AuthPages.tsx)، [AccountPages.tsx](./frontend/src/pages/AccountPages.tsx) و [AdminDashboardPage.tsx](./frontend/src/pages/AdminDashboardPage.tsx).

## 4. صفحات ناقص یا قابلیت‌های پیاده‌سازی‌نشده

- **واریز کریپتو به‌صورت بررسی دستی ادمین است.** درخواست پس از ثبت موجودی را تغییر نمی‌دهد؛ ادمین باید روی شبکه درست، موفق‌بودن تراکنش، آدرس مقصد، دارایی، مبلغ و تعداد تأییدها را بررسی و صریحاً تأیید کند. TxHash تکراری رد می‌شود. Backend تأیید خودکار on-chain انجام نمی‌دهد و Webhookهای Provider بدون adapter معتبر رد می‌شوند.
- **PayPal و Visa فقط گزینه نمایشی غیرفعال‌اند** و صفحه صراحتاً نوشته پردازش پرداخت فعال نیست.
- **برداشت زنده وجود ندارد.** درخواست برداشت، رزرو موجودی و بررسی/تسویه آزمایشی در Backend وجود دارد؛ پرداخت واقعی به مقصد انجام نمی‌شود.
- پنل اختصاصی ادمین فقط تب‌های Overview، Users، Support tickets، Plans & pricing و PTC advertisements را دارد. مدیریت درخواست‌های واریز/برداشت، کمیسیون‌ها، business rules، نقش‌ها، پیام‌های تماس، محتوای وبلاگ و سیاست‌ها در این داشبورد اختصاصی کامل نیست؛ بعضی APIها و صفحات Django Admin برای این کارها وجود دارند.
- پیوست تیکت تا زمان تعیین سیاست فایل، Storage و اسکن بدافزار fail-closed است.
- محتوای منتشرشده وبلاگ و Policyها به داده واقعی نیاز دارد؛ در نبود داده، صفحه‌ها empty state نشان می‌دهند یا API سیاست 404 می‌دهد.
- بعضی artworkها و محتواهای بازاریابی موقت/نمونه‌اند. ادعاهای صفحه اصلی، لوگوهای شریک، اطلاعات تماس و نام‌گذاری پلن‌های Google باید تأیید شوند؛ خود صفحه پلن‌ها اعلام می‌کند محصول وابسته به Google نیست.
- ثبت‌نام فعلاً ایمیل تأیید را اجباری نمی‌کند و ایمیل تأیید خودکار هم نمی‌فرستد؛ جزئیات بیشتر در بخش 11 آمده است.
- تنظیم Business rules برای ارزهای غیر USD و مقادیر مالی خارج از قواعد پیش‌فرض نیازمند پیکربندی است.

## 5. وضعیت Responsive

- در [frontend/src/styles.css](./frontend/src/styles.css) breakpointهای اصلی در `760px`، `900px`، `1180px` و `1600px` دیده می‌شوند؛ منوی موبایل، سایدبار داشبورد، چیدمان کارت‌ها و فرم‌ها تغییر حالت دارند.
- [docs/qa-report.md](./docs/qa-report.md) ثبت می‌کند که ۲۶ مسیر در موبایل `390×844`، تبلت `768×1024` و دسکتاپ `1440×900` آزمایش شده‌اند؛ ۷۸ تصویر ثبت شده و در آن مرور overflow افقی یا خطای JavaScript گزارش نشده است.
- این شواهد مربوط به مجموعه مسیرهای آن QA است: مسیر `/admin/dashboard` و `/not-found` در فهرست ۲۶تایی آن نیستند. همچنین QA گزارش‌شده قدیمی‌تر از تغییرات اخیر PTC است؛ بنابراین ظاهر نسخه فعلی، به‌خصوص داشبورد مدیریت و فرم جدید تبلیغ، نیاز به مرور مجدد در مرورگر دارد.
- QA قبلی ادعای pixel-perfect ندارد و تفاوت تصاویر/محتوای نمونه را ثبت کرده است.

## 6. API و ارتباط Frontend/Backend

- ریشه API برابر `/api/v1/` است. در Development آدرس پیش‌فرض Frontend برابر `http://localhost:8000` است؛ `VITE_API_BASE_URL` برای تغییر آن قابل استفاده است.
- [frontend/src/lib/api.ts](./frontend/src/lib/api.ts) درخواست‌ها را با `credentials: include` می‌فرستد، برای درخواست‌های تغییردهنده ابتدا CSRF می‌گیرد و خطاهای استاندارد API را به پیام قابل نمایش تبدیل می‌کند.
- احراز هویت مرورگر با Django Session و CSRF است؛ Frontend از session cookie استفاده می‌کند.
- APIها شامل auth/profile، wallet/ledger، deposits، withdrawals، transactions، payment providers، plans/subscriptions، PTC، referrals/commissions، tickets، blog/contact/policies، notifications و admin هستند.
- مسیرهای مهم PTC: quote امضاشده بودجه `/ptc/advertisements/quote/`، ثبت و فهرست تبلیغ `/ptc/advertisements/`، آگهی‌های کاربر `/ptc/advertisements/mine/`، توقف/فعال‌سازی آگهی مالک، شروع بازدید `/ptc/click-sessions/` و تکمیل آن `/ptc/click-sessions/{id}/complete/`.
- صف بررسی مدیر در `/admin/ptc/review-queue/` و اقدام بررسی در `/admin/ptc/advertisements/{id}/review/` است؛ گزارش مالی و آگهی‌های پلتفرم نیز مسیرهای جداگانه دارند.
- مسیرهای مدیریتی در [backend/config/admin_urls.py](./backend/config/admin_urls.py) تعریف شده‌اند؛ از جمله کاربران، نقش‌ها، business rules، audit، deposits/withdrawals، تبلیغ PTC، گزارش مالی PTC، commissions و tickets.
- مستندات زنده schema و Swagger در `/api/schema/` و `/api/docs/` تعریف شده‌اند. فایل ثابت [backend/api-schema.yaml](./backend/api-schema.yaml) و [docs/api-specification.md](./docs/api-specification.md) باید با آخرین endpointهای quote و تغییرات جاری تطبیق داده شوند.

## 7. مدل‌های دیتابیس و Migrationها

پروژه ۳۴ migration اختصاصی اپ‌ها (بدون شمردن `__init__.py`) دارد. مدل‌های مهم فعلی:

| اپ | مدل‌ها/داده‌های اصلی |
|---|---|
| `accounts` | `User` سفارشی با UUID، ایمیل، وضعیت و دلیل تعلیق؛ `RoleAssignment` |
| `authentication` | `LoginEvent`, `TwoFactorCredential`, `RecoveryCode` |
| `profiles` | `UserProfile` |
| `wallet` | `Wallet`, `LedgerAccount`, `LedgerJournal`, `LedgerEntry`, `IdempotencyRecord` |
| `deposits` / `withdrawals` | `DepositRequest`, `WithdrawalRequest` |
| `payment_providers` | `PaymentProvider`, `PaymentAttempt`, `WebhookEvent` |
| `plans` | `Plan`, `PlanSubscription` |
| `ptc` | `Advertisement`, `PTCClick`؛ session بازدید deadline انقضا دارد و DB برای هر کاربر/آگهی فقط یک بازدید تکمیل‌شده می‌پذیرد. |
| `referrals` / `commissions` | `ReferralCode`, `Referral`, `Commission` |
| `tickets` | `Ticket`, `TicketMessage`, `TicketAttachment` |
| محتوا | `BlogCategory`, `BlogPost`, `ContactMessage`, `Policy`, `PolicyRevision`, `PolicyAcceptance` |
| پشتیبانی سیستمی | `Notification`, `AuditEvent`, `RuleVersion` |

مبالغ به شکل Decimal نگهداری می‌شوند؛ ledger دوطرفه، journalهای ثبت‌شده immutable و عملیات مالی idempotent طراحی شده‌اند. `transactions` جدول مالی مستقل ندارد و history از داده‌های ledger/دامنه ساخته می‌شود.

Migrationهای مهم:

- `plans.0002_seed_fixed_plans.py`: سه پلن Published را seed می‌کند.
- `business_rules.0003_seed_default_ptc_rules.py`: قواعد پیش‌فرض PTC برای USD را seed می‌کند.
- Migrationهای بعدی PTC و referrals/withdrawals، وضعیت‌های جدید و اطلاعات لازم برای محاسبه و گزارش را نگه می‌دارند.
- `ptc.0004_click_expiry_and_once_reward`: deadline بازدید و قید یکتای پاداش یک‌باره را اضافه می‌کند؛ پیش‌بررسی دیتابیس محلی duplicate completed نداشت و Migration روی SQLite توسعه اعمال شد.

مقادیر فعلی seedشده برای PTC شامل حداقل بودجه USD برابر `$1`، حداکثر `$1,000`، مدت‌های مجاز ۱۵/۳۰/۶۰ ثانیه و سیاست `reserve_on_submission` است. این Migration چند مقدار پیش‌فرض PTC دیگر، از جمله reward برابر `$0.25` و advertiser charge برابر `$0.50` را هم تعریف می‌کند؛ پیش از استفاده تجاری باید این مقادیر با سیاست موردتأیید مالک محصول تطبیق داده شوند.

آخرین وضعیت ثبت‌شده: دیتابیس توسعه SQLite در `backend/db.sqlite3` موجود است و Migrationهای پیش‌فرض PTC و `ptc.0004_click_expiry_and_once_reward` روی آن اعمال شده‌اند. برای Production باید PostgreSQL استفاده شود؛ رفتار هم‌زمانی مالی با SQLite اثبات نشده است.

## 8. ورود، ثبت‌نام و احراز هویت

- ورود و ثبت‌نام با ایمیل و session انجام می‌شود؛ حداقل طول رمز ۱۲ کاراکتر است و Django password validators فعال‌اند.
- CSRF برای عملیات تغییردهنده، rate-limit برای login/register/reset و Django Axes با محدودیت تلاش ناموفق فعال‌اند.
- 2FA مبتنی بر TOTP، رمزنگاری secret، recovery codeهای hashشده، challenge موقت، فهرست sessionها و revoke کردن session پشتیبانی می‌شوند.
- تغییر/بازیابی رمز و درخواست تأیید ایمیل endpoint دارند. ایمیل محلی به‌صورت پیش‌فرض در console ثبت می‌شود؛ ارسال واقعی به SMTP نیاز دارد.
- نقش staff در UI جلوی نمایش صفحه ادمین را می‌گیرد؛ مجوز نهایی باید در Backend بررسی شود.
- حساب `suspended` یا `closed` هنگام ورود رد می‌شود و دلیل تعلیق در پیام به کاربر داده می‌شود.

## 9. امکاناتی که واقعاً کار می‌کنند

«واقعاً کار می‌کنند» در این بخش یعنی منطق Frontend/Backend و دیتابیس محلی وجود دارد؛ به معنی آماده بودن برای پرداخت واقعی یا انتشار عمومی نیست.

- سه پلن منتشرشده: Google Pro برابر `$99`، Google Master برابر `$149` و Google Partner برابر `$499`؛ هرکدام ۳۰ روزه و خریدشان یک‌باره از موجودی USD کیف پول است. سقف روزانه‌شان به‌ترتیب ۴۲، ۸۴ و ۱۶۸ بازدید است. صفحه `/plans` مسیر خرید، ثبت کد تخفیف و تأیید دارد؛ کدها از پنل ادمین ساخته و از Django Admin ویرایش می‌شوند. در کمبود موجودی، کاربر به واریز هدایت و مبلغ کمبود تا سنت به‌صورت خودکار وارد می‌شود؛ واریز پس از بررسی دستی ادمین به کیف پول اضافه خواهد شد.
- Wallet و ledger، موجودی قابل برداشت/رزروشده، history تراکنش‌ها و idempotency برای عملیات مالی.
- ساخت تبلیغ PTC توسط کاربر با اعتبارسنجی URL و فیلدهای مالی؛ quote سمت سرور با امضای محدودزمان و نسخه قواعد به ایجاد آگهی متصل است. بودجه با idempotency رزرو می‌شود و آگهی تا تأیید مدیر قابل نمایش نیست.
- برای نمونه، بودجه `$100` و پاداش `$0.70` در هر مشاهده برابر ۱۴۲ مشاهده، حداکثر خرج `$99.40` و مانده `$0.60` است. سقف بازدید و تسویه در Backend اعمال می‌شود.
- صف تأیید/رد تبلیغ مشتری در پنل ادمین موجود است؛ رد آگهی با دلیل ثبت می‌شود و بودجه رزروشده به کیف پول برمی‌گردد. مالک می‌تواند آگهی فعال را متوقف و آگهی متوقف را دوباره فعال کند.
- بازدید با session، claim token، deadline انقضا، idempotency و قید یکتای دیتابیس ثبت می‌شود؛ پرداخت پاداش، referral و هزینه تبلیغ در تراکنش ledger اتمیک انجام می‌شوند. فهرست تبلیغ، سقف تعداد/بودجه و بازدید تکمیل‌شده کاربر را در نظر می‌گیرد.
- مانده بودجه استفاده‌نشده هنگام پایان کمپین، پس از کنترل journalهای funding، click و release، به موجودی آزاد برمی‌گردد. ۴۲ بازدید رایگان و سقف روزانه پلن‌ها در Backend اعمال می‌شود.
- ثبت‌نام با referral به هر دو طرف `$0.50` پاداش می‌دهد؛ معرف بابت مشاهده تکمیل‌شده کاربر معرفی‌شده `$0.001` می‌گیرد.
- صفحه برداشت با روش‌های PayPal، Visa، BTC، USDT (TRC20/ERC20)، USDC (ERC20/Polygon) و GRAM (TON) و برآورد زنده نرخ/کارمزد اضافه شده است. برای GRAM از CoinGecko با شناسه `the-open-network` استفاده می‌شود. برداشت‌ها از موجودی USD رزرو می‌شوند و payout estimate/network در درخواست ذخیره می‌شود؛ مقصد رمزنگاری‌شده است. PayPal/Visa و انتقال رمزارز خودکار وصل نیستند؛ پرداخت خارجی را ادمین دستی انجام و مرجع پرداخت را ثبت می‌کند. شماره کارت خام Visa پذیرفته نمی‌شود. ترتیب شروط Backend: ایمیل تأییدشده، موجودی کافی برای مبلغ درخواستی، خرید موفق پلن، گذشت ۲۰ روز کامل از زمان ثبت Ledger اولین خرید و حداقل `$100` معادل USD.
- پنل اختصاصی ادمین: وضعیت کاربران و دلیل تعلیق/بستن حساب، پاسخ/وضعیت تیکت، نسخه جدید قیمت پلن، مدیریت تبلیغات پلتفرم و گزارش تفکیکی هزینه‌های PTC.
- اطلاعات مالی مشتری برای نمایش کاربر یک موجودی wallet تجمیعی است؛ گزارش PTC ادمین تفکیک می‌کند چه مقدار از تبلیغ مشتریان و تبلیغ‌های پلتفرم پرداخت شده است.
- فرم تماس عمومی، وبلاگ/سیاست‌ها از API، تنظیم پروفایل، تغییر/بازیابی رمز، 2FA و ticket CRUD در Backend پیاده‌سازی شده‌اند؛ تجربه کامل به SMTP و محتوای واقعی وابسته است.

## 10. امکاناتی که صرفاً ظاهر یا حالت آزمایشی دارند

- PayPal و Visa: کاشی غیرفعال «Coming soon»؛ هیچ تراکنش کارتی انجام نمی‌شود.
- گزینه‌های رمزارز از `CRYPTO_DEPOSIT_WALLETS` می‌آیند؛ ثبت درخواست واریز فقط آن را در صف بررسی دستی می‌گذارد و ادمین باید پیش از اعتباردهی تراکنش را مستقل بررسی کند.
- Endpoint webhook بدون adapter معتبر پرداخت را رد می‌کند.
- پنل payout فقط درخواست داخلی و تسویه sandbox را پشتیبانی می‌کند؛ ارسال پول واقعی وجود ندارد.
- شاخص‌ها، testimonials، مقالات و policyهای منتشرشده تا وقتی داده واقعی بارگذاری نشود، حالت خالی دارند. تصاویر/illustrationهای CSS موقت و ادعاهای تبلیغاتی نیازمند تأیید هستند.
- فیلد `referral_levels` در snapshot پلن به‌تنهایی به معنای پرداخت چندسطحی نیست؛ محاسبه خودکار چندسطحی در وضعیت فعلی تأیید نشده است.
- مدل‌های PaymentProvider/WebhookEvent زیرساخت‌اند؛ وجود مدل به معنی اتصال Provider یا webhook فعال نیست.

## 11. باگ‌ها و مشکلات/ریسک‌های شناخته‌شده

1. **تأیید ایمیل برای عملیات مالی:** ورود به حساب تأییدنشده مجاز است، اما API برداشت تا تأیید ایمیل درخواست را رد می‌کند؛ رابط Withdraw نیز پیام و امکان ارسال دوباره لینک تأیید را نشان می‌دهد.
2. **اتصال خودکار درگاه‌ها وجود ندارد:** Deposit کریپتو دستی است؛ PayPal/Visa و payout واقعی آماده نیستند. تأیید دستی وابسته به دقت ادمین است و تا فراهم‌شدن adapter، مستندات معتبر، webhook امضاشده و تست sandbox نباید آن را پرداخت خودکار یا تأییدشده توسط سرور فرض کرد.
3. **پنل مدیریت ناقص نسبت به API:** صفحه اختصاصی مدیریت، صف‌های پرداخت، business rules، commissions و مدیریت محتوا/پیام تماس را کامل پوشش نمی‌دهد؛ بخشی از قابلیت‌ها فقط از API یا Django Admin در دسترس است.
4. **تنظیمات قواعد مالی:** قواعد default در `business_rules.0003` فقط بخشی از نیاز USD را پوشش می‌دهند؛ تراکنش‌های سایر ارزها و برخی قواعد برداشت/واریز باید تعریف و بررسی شوند.
5. **پیوست تیکت غیرفعال:** تا پیکربندی policy/storage/scanning خطای صریح configuration-unavailable مورد انتظار است.
6. **داده و متن واقعی:** صفحه‌های public هنوز نیاز به محتوای تأییدشده دارند؛ empty state به معنی نقص API نیست، ولی سایت آماده عرضه عمومی هم نیست.
7. **آزمون محیط دیتابیس:** تست‌های ثبت‌شده با SQLite هستند؛ قفل‌های واقعی و هم‌زمانی مالی باید در PostgreSQL نیز آزمایش شوند. تست‌های SQLite قید یکتای DB را می‌سنجند اما جایگزین تست هم‌زمانی PostgreSQL نیستند.
8. **مستندات ناسازگار/قدیمی:** `docs/missing-information.md` هنوز پروژه را Frontend-only و PTC را demo توصیف می‌کند؛ این با کد فعلی سازگار نیست. `docs/database-schema.md` و `docs/api-specification.md` در بخش‌هایی schema پیشنهادی/قدیمی دارند. `docs/qa-report.md` نتیجه ۲۳ تست قدیمی را نشان می‌دهد، نه آخرین ۴۵ تست.
9. **اعتبارسنجی واقعی مشاهده:** Backend حداقل زمان server-side را بررسی می‌کند، اما این به‌تنهایی اثبات نمی‌کند تب تبلیغ foreground بوده یا کاربر محتوای آن را دیده است؛ ضدتقلب/heartbeat مقاوم‌تر و پایش عملیاتی برای Production لازم است.
10. **Git در این workspace در دسترس نیست:** مسیر فعلی به‌عنوان Git repository شناسایی نشده؛ بنابراین branch، diff و تاریخچه commit برای این گزارش قابل تأیید نیست.

## 12. کارهایی که اخیراً انجام شده‌اند

طبق آخرین تاریخچه کاری موجود در همین گفتگو:

- پیاده‌سازی Quote و ثبت آگهی کاربر با محاسبه سقف impression، بیشینه خرج و بودجه باقیمانده.
- رزرو بودجه و بازگشت مانده استفاده‌نشده پس از پایان کمپین؛ جلوگیری از پرداخت بیش از سقف آگهی.
- افزودن گزارش مالی PTC مختص ادمین برای تفکیک پرداخت آگهی مشتری، پاداش بازدید، هزینه آگهی‌های پلتفرم و referral.
- اضافه‌کردن default business rules برای USD/PTC در Migration `business_rules.0003_seed_default_ptc_rules`.
- اعمال Migration جدید روی SQLite توسعه.
- به‌روزرسانی فرم‌های Frontend ساخت آگهی و بخش گزارش PTC پنل ادمین.
- به‌روزرسانی README درباره مدل هزینه/پاداش تبلیغ.
- بازسازی چرخه PTC: quote امضاشده، اعتبارسنجی URL، deadline و یکتایی DB برای بازدید، تسویه مانده با تطبیق ledger، صف بررسی ادمین و توقف/فعال‌سازی آگهی.
- افزودن retry idempotent در فرم ثبت و تکمیل بازدید و نمایش هزینه/مانده واقعی آگهی در UI.
- اعمال Migration `ptc.0004_click_expiry_and_once_reward` پس از بررسی محلی: ۱ آگهی، ۰ کلیک و ۰ duplicate completed.
- اجرای تست‌ها و build؛ جزئیات در بخش آخر آمده است.

فایل‌های مرتبط اخیر شامل [backend/apps/ptc/services.py](./backend/apps/ptc/services.py)، [backend/apps/ptc/views.py](./backend/apps/ptc/views.py)، [backend/config/admin_api.py](./backend/config/admin_api.py)، [frontend/src/pages/AccountPages.tsx](./frontend/src/pages/AccountPages.tsx)، [frontend/src/pages/AdminDashboardPage.tsx](./frontend/src/pages/AdminDashboardPage.tsx) و [backend/apps/business_rules/migrations/0003_seed_default_ptc_rules.py](./backend/apps/business_rules/migrations/0003_seed_default_ptc_rules.py) است.

## 13. کارهای باقی‌مانده و اولویت پیشنهادی

### اولویت صفر — پیش از هر استفاده مالی واقعی

1. انتخاب و پیاده‌سازی Provider واقعی فقط پس از دریافت مستندات، credentials و سیاست‌های webhook؛ ابتدا sandbox و reconciliation، سپس ارزیابی Production.
2. تکمیل و تأیید سیاست‌های مالی، محدودیت کشورها، کارمزدها، ارزها، payout، fraud و قوانین تجاری؛ هیچ مقداری را حدس نزنید.
3. تست چرخه کامل deposit/withdrawal/PTC در PostgreSQL با درخواست‌های هم‌زمان، retry و idempotency.
4. تنظیم امن SMTP، کلیدها، دامنه، HTTPS، PostgreSQL و Redis برای Production؛ `SANDBOX_ONLY=1` تا آماده‌شدن Provider باقی بماند.

### اولویت یک — صحت تجربه و عملیات

1. تصمیم‌گیری درباره الزام تأیید ایمیل و هماهنگ‌کردن پاسخ API، ارسال ایمیل و پیام/redirect فرم ثبت‌نام.
2. افزودن رابط‌های مدیریتی برای صف deposit/withdrawal، بررسی commissions، تغییر business rules و مدیریت تماس/محتوا؛ یا مستندسازی روشن استفاده از Django Admin.
3. تکمیل قواعد مالی تمام ارزهای فعال و بررسی default ruleها، به‌ویژه در محیطی که دیتابیس تازه ساخته می‌شود.
4. بازبینی تجربه و Responsive در نسخه فعلی برای `/admin/dashboard`، Quote/confirmation آگهی، صفحه خرید پلن و حالت‌های خطا/empty.
5. تکمیل سیاست پیوست تیکت قبل از فعال‌سازی upload.

### اولویت دو — محتوا و نگهداشت

1. انتشار محتوای واقعی blog و policyها و بررسی حقوقی متن‌های مالی/تبلیغاتی.
2. به‌روزرسانی schema/API/QA docs و مشخص‌کردن تفاوت «قابلیت داخلی»، «sandbox» و «پرداخت واقعی».
3. بازبینی OpenAPI و تولید مجدد [backend/api-schema.yaml](./backend/api-schema.yaml).
4. جایگزینی artwork/لوگو/آدرس‌های نمایشی با منابع تأییدشده.

## 14. دستورات اجرای پروژه

### گزینه پیشنهادی: اجرای کامل با Docker

PowerShell را از ریشه پروژه باز کنید. اگر `.env` ندارید آن را از `.env.example` بسازید؛ چون در workspace فعلی `.env` وجود دارد، بدون پشتیبان‌گیری آن را overwrite نکنید و محتوای آن را منتشر نکنید.

```powershell
docker compose up -d db redis
docker compose run --rm backend python manage.py migrate --noinput
docker compose run --rm backend python manage.py createsuperuser
docker compose up --build -d
```

سایت در `http://localhost:8080/`، داشبورد در `http://localhost:8080/admin/dashboard` و Django Admin در `http://localhost:8080/admin/` خواهد بود.

### اجرای محلی Backend با SQLite

اگر متغیر `DATABASE_URL` در `.env` به PostgreSQL اشاره کند، Django همان دیتابیس را انتخاب می‌کند. برای اجرای محلی مستقل از PostgreSQL، در همان PowerShell متغیر را موقتاً خالی کنید تا تنظیم Development از SQLite استفاده کند:

```powershell
$env:DJANGO_DEBUG = "1"
$env:DJANGO_SETTINGS_MODULE = "config.settings.development"
$env:DATABASE_URL = ""
Set-Location D:\Desktop\project\adsence\backend
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py runserver 127.0.0.1:8000
```

این override فقط در همان پنجره PowerShell فعال است. SQLite برای توسعه محلی مناسب است، نه Production یا اثبات هم‌زمانی مالی.

### اجرای Frontend

در PowerShell دوم، از ریشه پروژه:

```powershell
Set-Location D:\Desktop\project\adsence
npm --prefix frontend ci
npm --prefix frontend run dev
```

Vite معمولاً در `http://localhost:5173` اجرا می‌شود و API توسعه را روی `http://localhost:8000` صدا می‌زند.

### بررسی‌ها و ابزارها

```powershell
Set-Location D:\Desktop\project\adsence\backend
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

در پنجره دیگری:

```powershell
Set-Location D:\Desktop\project\adsence
npm --prefix frontend run build
```

صفحه health برابر `/health/` و مستندات API برابر `/api/docs/` روی Backend است.

## 15. فایل‌ها و مستندات مهم

| فایل/پوشه | کاربرد |
|---|---|
| [README.md](./README.md) | راه‌اندازی، محیط‌ها، سیاست‌های فعلی و دستورات |
| [frontend/src/App.tsx](./frontend/src/App.tsx) | مسیرهای Frontend و route guard |
| [frontend/src/lib/api.ts](./frontend/src/lib/api.ts) | API client، CSRF و مدیریت خطا |
| [frontend/src/lib/auth.tsx](./frontend/src/lib/auth.tsx) | session و محافظت مسیر |
| [frontend/src/styles.css](./frontend/src/styles.css) | استایل‌ها و responsive breakpoints |
| [frontend/src/pages/](./frontend/src/pages) | صفحات عمومی، حساب و داشبورد |
| [backend/config/settings/base.py](./backend/config/settings/base.py) | تنظیمات اصلی DB، Redis، auth و API |
| [backend/config/urls.py](./backend/config/urls.py) | API root و Swagger |
| [backend/config/admin_urls.py](./backend/config/admin_urls.py) | endpointهای مدیریت |
| [backend/apps/](./backend/apps) | مدل‌ها، سرویس‌ها، viewها و migrationهای دامنه |
| [backend/api-schema.yaml](./backend/api-schema.yaml) | schema OpenAPI ذخیره‌شده؛ نیازمند sync با کد جدید |
| [docs/architecture.md](./docs/architecture.md) | معماری کلی؛ بعضی بخش‌ها design-level هستند |
| [docs/api-specification.md](./docs/api-specification.md) | قرارداد پیشنهادی API؛ همه جزئیات آخرین پیاده‌سازی را تضمین نمی‌کند |
| [docs/database-schema.md](./docs/database-schema.md) | طرح دیتابیس؛ بخشی از مدل‌ها با پیاده‌سازی فعلی تفاوت دارند |
| [docs/qa-report.md](./docs/qa-report.md) و [docs/qa-screenshots/](./docs/qa-screenshots) | شواهد مرور Responsive قدیمی‌تر |
| [docs/business-rules-needed.md](./docs/business-rules-needed.md) | فهرست نیازهای تجاری؛ با قواعد اعمال‌شده جدید تطبیق داده شود |
| [docs/design-audit.md](./docs/design-audit.md)، [docs/components-inventory.md](./docs/components-inventory.md)، [docs/asset-manifest.json](./docs/asset-manifest.json) | دارایی‌ها و مرور طراحی |
| [site_k/](./site_k) | منابع طراحی مرجع؛ H2Dها در مستندات به‌عنوان فایل‌های binary غیرقابل‌خواندن ثبت شده‌اند |
| [docker-compose.yml](./docker-compose.yml)، [Dockerfile.backend](./Dockerfile.backend)، [Dockerfile.frontend](./Dockerfile.frontend) | اجرای یکپارچه و ساخت ایمیج |

## جمع‌بندی آخرین وضعیت

پروژه دیگر صرفاً قالب Frontend نیست: مسیرهای اصلی، APIهای Django، مدل‌های مالی و PTC، پنل اولیه مدیریت و منطق خرید پلن/پاداش در Backend وجود دارند. آخرین قابلیت تکمیل‌شده، بازسازی چرخه تبلیغ PTC از quote و رزرو بودجه تا تأیید، مشاهده، پاداش و بازپرداخت مانده است. آخرین اعتبارسنجی شامل **۴۵ تست Backend موفق**، `manage.py check` موفق، `makemigrations --check --dry-run` موفق و build موفق Frontend (TypeScript و Vite) است. Migration `ptc.0004_click_expiry_and_once_reward` روی SQLite محلی اعمال شده است.

در عین حال پروژه برای استفاده عمومی/مالی Production آماده نیست: درگاه و payout واقعی، SMTP واقعی، داده‌های حقوقی/محتوایی، قواعد کامل ارزها، آزمون مالی PostgreSQL و ضدتقلب قوی‌تر برای اثبات مشاهده لازم‌اند. Responsive و رفتار بصری تغییرات جدید در مرورگر نیز دوباره بررسی نشده است. در این workspace Git فعال شناسایی نشده، پس وضعیت branch یا diff از این گزارش قابل استنتاج نیست.
