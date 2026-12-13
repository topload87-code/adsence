from django.urls import path

from apps.deposits.views import (
    DepositDetailView,
    DepositListCreateView,
    DepositOptionsView,
    DepositQuoteView,
    DepositProviderCheckoutView,
)

urlpatterns = [
    path('deposits/options/', DepositOptionsView.as_view(), name='deposit-options'),
    path('deposits/quote/', DepositQuoteView.as_view(), name='deposit-quote'),
    path('deposits/provider-checkout/', DepositProviderCheckoutView.as_view(), name='deposit-provider-checkout'),
    path('deposits/', DepositListCreateView.as_view(), name='deposit-list-create'),
    path('deposits/<uuid:deposit_id>/', DepositDetailView.as_view(), name='deposit-detail'),
]
