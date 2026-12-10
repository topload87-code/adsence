from django.urls import path

from apps.wallet.views import WalletLedgerView, WalletListView

urlpatterns = [
    path('wallets/', WalletListView.as_view(), name='wallet-list'),
    path('wallets/<uuid:wallet_id>/ledger/', WalletLedgerView.as_view(), name='wallet-ledger'),
]
