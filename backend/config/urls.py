"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.core.cache import caches
from django.db import connection
from django.http import JsonResponse
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

import config.admin_registry
from config.seo import robots, sitemap


def health(request):
    checks = {}
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
        checks['database'] = 'ok'
    except Exception:
        checks['database'] = 'unavailable'
    try:
        caches['default'].set('healthcheck', 'ok', 5)
        checks['redis'] = 'ok' if caches['default'].get('healthcheck') == 'ok' else 'unavailable'
    except Exception:
        checks['redis'] = 'unavailable'
    status = 200 if all(value == 'ok' for value in checks.values()) else 503
    return JsonResponse({'status': 'ok' if status == 200 else 'degraded', 'checks': checks}, status=status)


urlpatterns = [
    path('admin/', admin.site.urls),
    path('health/', health, name='health'),
    path('robots.txt', robots, name='robots'),
    path('sitemap.xml', sitemap, name='sitemap'),
    path('api/v1/auth/', include('apps.authentication.urls')),
    path('api/v1/', include('apps.profiles.urls')),
    path('api/v1/', include('apps.wallet.urls')),
    path('api/v1/', include('apps.deposits.urls')),
    path('api/v1/', include('apps.withdrawals.urls')),
    path('api/v1/', include('apps.transactions.urls')),
    path('api/v1/', include('apps.payment_providers.urls')),
    path('api/v1/', include('apps.plans.urls')),
    path('api/v1/', include('apps.ptc.urls')),
    path('api/v1/', include('apps.referrals.urls')),
    path('api/v1/', include('apps.commissions.urls')),
    path('api/v1/', include('apps.tickets.urls')),
    path('api/v1/', include('apps.blog.urls')),
    path('api/v1/', include('apps.contact.urls')),
    path('api/v1/', include('apps.policies.urls')),
    path('api/v1/', include('apps.notifications.urls')),
    path('api/v1/', include('config.admin_urls')),
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
]
