# Adsenze

پلتفرم تبلیغات و پرداخت به‌ازای مشاهده (PTC) با صفحات عمومی، حساب کاربری، کیف پول، کمپین‌های تبلیغاتی و پشتیبانی. منطق حساب، دسترسی‌ها و عملیات مالی در Backend اجرا می‌شوند؛ Frontend فقط از API نسخه‌بندی‌شده استفاده می‌کند.

> **وضعیت انتشار:** زیرساخت اجرا و تنظیمات Production فراهم شده، اما انتشار عمومی/مالی تا تنظیم Secretهای واقعی، دامنه و TLS، ایمیل خروجی، قوانین کسب‌وکار و مدارک/اعتبارنامه‌های درگاه پرداخت آماده نیست. اتصال خودکار به پرداخت Provider فعال نشده و `SANDBOX_ONLY=1` را حفظ کنید. Deposit کریپتو فقط به‌صورت درخواست در صف بررسی دستی ثبت می‌شود؛ ادمین باید تراکنش، شبکه، آدرس مقصد، مبلغ و تأییدهای لازم را مستقل روی Explorer بررسی کند و سپس آن را تأیید کند. سیستم خودش زنجیره را بررسی نمی‌کند.

## فناوری‌ها

- **Frontend:** React، TypeScript، Vite، Tailwind CSS، React Router، TanStack Query، React Hook Form، Zod
- **Backend:** Python، Django، Django REST Framework
- **داده و زیرساخت:** PostgreSQL، Redis، Docker Compose، Nginx، Gunicorn، WhiteNoise
- **API:** مسیر `/api/v1/`، نشست مبتنی بر Cookie و محافظت CSRF

## پیش‌نیازها

- Python 3.10 یا جدیدتر (برای استقرار پیشنهادی Python 3.12)
- Node.js نسخه 22.12 یا جدیدتر و npm
- PostgreSQL 17 و Redis 7 برای اجرای محلی خارج از Docker
- Docker Desktop با Docker Compose v2 برای اجرای یکپارچه

تمام دستورهای PowerShell زیر از ریشه پروژه اجرا می‌شوند، مگر آن‌که `Set-Location` مشخص شده باشد.

## تنظیم Environment Variables

قالب ریشه مخزن را به فایل محلیِ نادیده‌گرفته‌شده توسط Git کپی کنید:

```powershell
Copy-Item .env.example .env
```

`.env.example` فقط مقادیر نمونه/محلی دارد و محل قرار دادن Secret واقعی نیست. فایل `.env` را برای تنظیمات محلی و استقرار با مقادیر مخصوص محیط خود ویرایش کنید. `manage.py` فایل ریشه `.env` را فقط برای دستورات محلی می‌خواند؛ در Production متغیرها را از Secret Manager یا محیط Container تزریق کنید.

متغیرهای اصلی:

| متغیر | کاربرد |
|---|---|
| `DJANGO_SETTINGS_MODULE` | `config.settings.development` یا `config.settings.production` |
| `DJANGO_DEBUG` | در Development برابر `1` و در Production برابر `0` |
| `DJANGO_SECRET_KEY` | کلید محرمانه Django؛ در Production حداقل ۵۰ نویسه تصادفی |
| `DJANGO_ALLOWED_HOSTS` | فهرست hostnameهای صریح، جداشده با کاما |
| `SECURE_HSTS_INCLUDE_SUBDOMAINS`, `SECURE_HSTS_PRELOAD` | فقط پس از اطمینان از HTTPS دائمی برای همه زیردامنه‌ها فعال شوند |
| `DATABASE_URL` | URL اتصال PostgreSQL؛ TLS در تنظیمات Production اجباری است. رمز دارای نویسه‌های رزروشده باید URL-encode شود |
| `REDIS_URL` | Redis برای cache و وضعیت مشترک محدودسازی درخواست‌ها |
| `CORS_ALLOWED_ORIGINS` | Originهای صریح Frontend؛ از `*` استفاده نکنید |
| `CSRF_TRUSTED_ORIGINS` | Originهای مورداعتماد CSRF، با scheme مانند `https://` |
| `FRONTEND_BASE_URL` | آدرس عمومی HTTPS برای لینک‌های ایمیل در Production |
| `VITE_SITE_URL` | دامنهٔ canonical در metadata صفحات و Open Graph هنگام build؛ در Production برابر `https://www.adsenze.site` باشد |
| `TOTP_ENCRYPTION_KEY`, `DATA_ENCRYPTION_KEY` | کلیدهای مستقل و معتبر Fernet |
| `EMAIL_*` | تنظیم SMTP و فرستنده ایمیل در Production |
| `POSTGRES_*` | ساخت کاربر/دیتابیس Compose؛ رمز نمونه را در استقرار عوض کنید |
| `CRYPTO_DEPOSIT_WALLETS` | آدرس‌های دریافت عمومی برای درخواست Deposit با بررسی دستی ادمین؛ فقط شبکه و آدرس‌هایی را فعال کنید که مالکیت و امکان بررسی آن‌ها را دارید |
| `SANDBOX_ONLY` | تا زمان تأیید قوانین و اتصال درگاه، `1` بماند |

endpoint تخمین رمزارز از نرخ Coinbase استفاده می‌کند. ثبت درخواست به‌تنهایی موجودی را تغییر نمی‌دهد؛ اعتباردهی فقط پس از تأیید صریح ادمین انجام می‌شود. در حال حاضر تأیید خودکار on-chain وجود ندارد و صحت پرداخت وابسته به بررسی دستی ادمین است؛ quote به‌تنهایی اثبات پرداخت نیست.

برای تولید کلیدها در PowerShell (پس از نصب وابستگی‌های Backend):

```powershell
python -c "import secrets; print(secrets.token_urlsafe(64))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

خروجی اول را فقط در `DJANGO_SECRET_KEY`، خروجی‌های بعدی را جداگانه در `TOTP_ENCRYPTION_KEY` و `DATA_ENCRYPTION_KEY` قرار دهید. کلیدهای رمزگذاری را بعد از ذخیره‌شدن داده رمز‌شده عوض نکنید، مگر آن‌که فرایند رمزگشایی/مهاجرت داشته باشید.

## راه‌اندازی سریع با Docker Compose

1. Docker Desktop را اجرا کنید و فایل `.env` را طبق بخش قبل بسازید.
2. ابتدا Migration و کاربر مدیر را اجرا کنید، سپس سرویس‌ها را بالا بیاورید:

```powershell
docker compose up -d db redis
docker compose run --rm backend python manage.py migrate --noinput
docker compose run --rm backend python manage.py createsuperuser
docker compose up --build -d
```

وب‌سایت در `http://localhost:8080/`، داشبورد مدیریتی کاربران staff در `http://localhost:8080/site/dashboard` و پنل Django در `http://localhost:8080/admin/` در دسترس‌اند. مسیر قدیمی `/admin/dashboard` به داشبورد جدید هدایت می‌شود. داشبورد مدیریت امکان جست‌وجوی کاربران، مشاهدهٔ موجودی و پلن فعال، تغییر وضعیت حساب و تعیین مهلت اختصاصی برداشت، پاسخ به تیکت‌ها و انتشار نسخهٔ تازهٔ قیمت پلن را می‌دهد؛ تغییر قیمت، نسخهٔ منتشرشدهٔ قبلی را بازنویسی نمی‌کند. این امکانات با مجوزهای Backend کنترل می‌شوند. Nginx درخواست‌های `/api/`، `/admin/` و `/static/` را به Backend هدایت می‌کند. فایل‌های media در Volume خصوصی نگهداری می‌شوند و عمداً به‌صورت عمومی سرو نمی‌شوند.

فرمان‌های مفید:

```powershell
docker compose ps
docker compose logs -f backend
docker compose logs -f frontend
docker compose down
```

`docker compose down` داده‌های Volume را حذف نمی‌کند. برای حذف Volumeها از `docker compose down -v` استفاده نکنید، مگر این‌که عمداً قصد پاک‌کردن دیتابیس و Redis را داشته باشید.

## نصب و اجرای Backend به‌صورت محلی

نمونه زیر PostgreSQL و Redis را در Docker اجرا می‌کند و کد Django را خارج از Docker اجرا می‌کند:

```powershell
Copy-Item .env.example .env
docker compose up -d db redis
py -3.12 -m venv backend\.venv
.\backend\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r backend\requirements.txt
Set-Location backend
python manage.py check
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 127.0.0.1:8000
```

Vite به‌صورت پیش‌فرض به `http://localhost:8000` وصل می‌شود. در صورت استفاده از PostgreSQL/Redis نصب‌شده روی میزبان، `DATABASE_URL` و `REDIS_URL` را در `.env` به آدرس همان سرویس‌ها تغییر دهید. در Development، اگر `DATABASE_URL` تنظیم نشده باشد، SQLite محلی استفاده می‌شود؛ SQLite برای Production یا آزمون هم‌زمانی مالی مناسب نیست.

## نصب و اجرای Frontend به‌صورت محلی

در PowerShell دیگری، از ریشه پروژه:

```powershell
npm --prefix frontend ci
npm --prefix frontend run dev
```

Vite آدرس محلی را در خروجی ترمینال نشان می‌دهد (معمولاً `http://localhost:5173`). در صورت نیاز می‌توان `frontend/.env.example` را به `frontend/.env.local` کپی کرد و `VITE_API_BASE_URL` را برای Backend تغییر داد. متغیرهای `VITE_*` در خروجی مرورگر قابل مشاهده‌اند؛ هرگز Secret، رمز یا کلید API را در آن‌ها قرار ندهید.

## Migration، Admin و بررسی‌های Backend

Migrationهای موجود را روی دیتابیس فعال اجرا کنید:

```powershell
Set-Location backend
python manage.py makemigrations --check --dry-run
python manage.py migrate
python manage.py createsuperuser
```

ایجاد Migration جدید (فقط پس از تغییر مدل‌ها):

```powershell
python manage.py makemigrations
python manage.py migrate
```

از اجرای Migration هم‌زمان از چند Replica در زمان انتشار خودداری کنید؛ آن را یک‌بار به‌عنوان مرحله انتشار اجرا کنید.

## پلن‌ها و خرید اشتراک

Migration پلن‌ها سه پلن Google Pro، Google Master و Google Partner را با قیمت ماهانهٔ ۹۹، ۱۴۹ و ۴۹۹ دلار منتشر می‌کند. گزینه‌های پرداخت ماهانه، سه‌ماهه (۵٪ تخفیف)، شش‌ماهه (۱۱٪) و دوازده‌ماهه (۲۲٪) ارائه می‌شوند؛ قیمت و تخفیف در Backend محاسبه می‌شوند و هزینه و دورهٔ خرید در snapshot همان سابقه ذخیره می‌شوند. برای سازگاری با اشتراک‌های ماهانه، هر ماه ۳۰ روز محاسبه می‌شود؛ دوره‌ها ۳۰، ۹۰، ۱۸۰ و ۳۶۰ روز هستند. سابقه‌های قدیمی ماهانه نمایش داده می‌شوند و Migration دیتابیس لازم نیست. خرید از موجودی قابل‌دسترس USD کیف پول کسر می‌شود، و در هر خرید ردیف کاربر در تراکنش قفل می‌شود تا خریدهای هم‌زمان یا بازپخش درخواست باعث اشتراک یا کسر موجودی تکراری نشوند؛ تضمین این قفل در محیط چنددرخواستی Production به PostgreSQL نیاز دارد. صفحهٔ پلن‌ها قیمت دوره را پویا نشان می‌دهد، پلن فعلی را مشخص می‌کند و در صورت اشتراک فعال یا در انتظار فعال‌سازی، خرید سایر پلن‌ها را قفل می‌کند. داشبورد وضعیت، دورهٔ خریداری‌شده، تاریخ‌ها، روزهای باقی‌مانده، اعتبار باقی‌مانده، امکانات و سقف/استفادهٔ روزانه را از API دریافت می‌کند. سقف روزانهٔ PTC برای پلن فعال، بر اساس بازدیدهای تکمیل‌شده در Backend اعمال می‌شود و هر آگهی برای هر کاربر فقط یک‌بار پاداش دارد. حسابی که پلن نخریده باشد، در مجموع ۴۲ بازدید رایگان دارد؛ پس از خرید اولین پلن، بازدید رایگان دوباره فعال نمی‌شود. پاداش ثبت‌نام با کد دعوت برای هر دو نفر ۰٫۵ دلار است و دعوت‌کننده برای هر بازدید تکمیل‌شدهٔ کاربر دعوت‌شده ۰٫۰۰۱ دلار می‌گیرد. تبلیغ‌دهنده می‌تواند نرخ پاداش هر بازدید را تعیین کند؛ پیش از ثبت، Backend حداکثر تعداد بازدید، بودجهٔ قابل‌مصرف و باقیمانده را محاسبه می‌کند. بودجه با تأیید کاربر رزرو می‌شود، نرخِ همان تبلیغ به بیننده پرداخت و از بودجه کسر می‌شود و باقیمانده پس از پایان کمپین آزاد می‌شود. تبلیغ باید تأیید مدیر را بگیرد. در گزارش مدیریتی PTC، پرداخت تبلیغ‌دهندگان، پاداش آگهی‌های کاربران، پاداش تبلیغ‌های ادمین و هزینهٔ کمیسیون دعوت تفکیک می‌شوند؛ کیف پول قابل‌مشاهدهٔ کاربران همچنان یک موجودی تجمیعی است. تبلیغ‌های ساخته‌شده از داشبورد ادمین به‌ازای هر بازدید مبلغ مشخص دارند و با رسیدن به سقف بودجه یا تعداد بازدید متوقف می‌شوند. برداشت USD حداقل ۱۰۰ دلار است و تا گذشت ۲۰ روز از خرید اولین پلن قابل درخواست نیست؛ این شرط در صفحهٔ پرداخت و فرم برداشت نیز نمایش داده می‌شود. پاداش‌های چندسطحی معرفی همچنان محاسبه نمی‌شوند و پرداخت زنده فعال نیست.

## تست‌ها و Build

```powershell
# Backend
Set-Location backend
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
Set-Location ..

# Frontend: شامل TypeScript check و Vite production build
npm --prefix frontend run build
```

برای آزمون مرورگری با دیتابیس کاملاً جدا، حساب‌های تست محلی و Provider فقط Sandbox، راهنمای [محیط تست ایزوله](docs/local-test-environment.md) را دنبال کنید. این محیط از پورت‌های 8001 و 5174 استفاده می‌کند و دیتابیس/تنظیمات اصلی را لمس نمی‌کند.

## اجرای Production

تنظیمات Production در `backend/config/settings/production.py` جدا از Development هستند. قبل از انتشار:

1. `.env` استقرار را خارج از مخزن و با Secret Manager بسازید؛ مقادیر نمونه را جایگزین کنید.
2. `DJANGO_SETTINGS_MODULE=config.settings.production`، `DJANGO_DEBUG=0`، `DJANGO_SECRET_KEY`، هر دو کلید Fernet، `DATABASE_URL` PostgreSQL با TLS، Redis و `DJANGO_ALLOWED_HOSTS` واقعی را تنظیم کنید.
3. `FRONTEND_BASE_URL` را روی دامنه HTTPS واقعی بگذارید. برای استقرار هم‌مبدأ، `CORS_ALLOWED_ORIGINS` می‌تواند خالی باشد و `CSRF_TRUSTED_ORIGINS` باید Origin وب‌سایت را داشته باشد. اگر API و Frontend جدا هستند، هر دو فهرست را فقط با Origin دقیق و HTTPS تنظیم کنید.
4. SMTP واقعی را در `EMAIL_*` پیکربندی کنید؛ تنظیم Production از ایمیل Console جلوگیری می‌کند.
5. TLS را در Load Balancer یا Reverse Proxy مورداعتماد خاتمه دهید و هدر `X-Forwarded-Proto: https` را حفظ کنید. پورت Compose فقط به loopback میزبان bind می‌شود؛ آن را مستقیم روی اینترنت منتشر نکنید.
6. پس از Build ایمیج، ابتدا Migration را اجرا و سپس سرویس‌ها را منتشر کنید:

```powershell
docker compose build
docker compose up -d db redis
docker compose run --rm backend python manage.py check --deploy
docker compose run --rm backend python manage.py migrate --noinput
docker compose up -d backend frontend
```

Migration `business_rules.0005` seeds the required USD withdrawal rules (minimum `$100`, maximum `$10,000`, fixed fee `$0.25`, and `1%` fee) only when no active rule already exists. Review these starter values against the approved business policy before accepting real withdrawal requests.

Production به PostgreSQL، Redis، HTTPS، دامنه مجاز و کلیدهای واقعی نیاز دارد. `check --deploy` در صورت باقی‌ماندن تنظیمات HSTS زیردامنه و Preload روی صفر دو هشدار می‌دهد؛ فقط وقتی همه زیردامنه‌ها دائماً HTTPS هستند آن‌ها را روی `1` بگذارید. نگه‌داشتن `SANDBOX_ONLY=1` تا زمان دریافت و بررسی مستندات/اعتبارنامه‌های Provider الزامی است. مقادیر مالی، حداقل‌ها، کارمزدها، نرخ کمیسیون و درآمد PTC نیز باید توسط مالک محصول تعیین شوند؛ تنظیم زیرساخت به‌تنهایی مجوز فعال‌سازی پرداخت واقعی نیست.

## Backup و Restore دیتابیس

نمونه زیر برای Docker Compose و PowerShell است. ابتدا یک Backup فشرده داخل Container بسازید و با `docker compose cp` (بدون عبور محتوای باینری از pipeline پاورشل) آن را روی میزبان ذخیره کنید:

```powershell
New-Item -ItemType Directory -Force .\backups
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f /tmp/adsenze-backup.dump'
docker compose cp db:/tmp/adsenze-backup.dump .\backups\adsenze-backup.dump
```

فایل Backup را رمزگذاری و در محل خارج از میزبان نگهداری کنید؛ Backup دیتابیس حاوی اطلاعات کاربران است.

برای Restore آزمایشی، ابتدا فایل را به Container کپی و آن را در دیتابیس تازه بازیابی کنید:

```powershell
docker compose cp .\backups\adsenze-backup.dump db:/tmp/adsenze-restore.dump
docker compose exec -T db sh -c 'createdb -U "$POSTGRES_USER" adsenze_restore'
docker compose exec -T db sh -c 'pg_restore --no-owner -U "$POSTGRES_USER" -d adsenze_restore /tmp/adsenze-restore.dump'
```

اتصال برنامه را به دیتابیس Restore‌شده تغییر دهید و صحت آن را بررسی کنید. Restore روی دیتابیس موجود را بدون Backup تازه و تأیید اپراتور انجام ندهید. اگر بعداً ذخیره‌سازی media فعال شد، Volume خصوصی media نیز باید جداگانه Backup و Restore شود.

## مدیریت خطا و فایل‌ها

- Backend خطاهای API را در قالب استاندارد همراه شناسه درخواست برمی‌گرداند؛ Logging به stdout می‌رود تا Docker/سامانه جمع‌آوری Log آن را دریافت کند.
- خطای شبکه/API در رابط کاربری پیام قابل‌نمایش دارد؛ Error Boundary خطاهای render را مهار می‌کند و امکان بارگذاری دوباره می‌دهد.
- WhiteNoise فایل‌های Static جمع‌آوری‌شده را سرو می‌کند. `MEDIA_ROOT` در Volume خصوصی قرار دارد و نباید از Nginx به‌صورت عمومی سرو شود؛ دسترسی فایل باید از endpoint دارای مجوز عبور کند.
- پیوست تیکت تا زمان تعیین محدودیت اندازه/نوع، Storage و Malware scanning غیرفعال می‌ماند.

## یادداشت‌های امنیتی و انتشار

- `.env`، `.env.*` محلی، فایل‌های دیتابیس، `staticfiles` و media در `.gitignore` قرار دارند؛ تنها فایل‌های `.env.example` بدون Secret واقعی قابل نگهداری در مخزن‌اند.
- پیش از انتشار، تاریخچه Git/CI و Secret Manager سازمان را نیز اسکن کنید؛ این پوشه در محیط فعلی به‌عنوان Git repository در دسترس نیست، بنابراین اسکن تاریخچه Git در این مرحله قابل تأیید نیست.
- کلیدهای رمزگذاری را Backup امن کنید؛ گم‌شدن آن‌ها می‌تواند داده رمز‌شده موجود را غیرقابل‌بازیابی کند.
- آزمون‌های PostgreSQL/SQLite، HSTS و خطاهای برنامه جایگزین بازبینی امنیتی، تست بار، سیاست Backup/Retention یا تأیید حقوقی/مالی نیستند.
