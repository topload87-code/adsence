from django.urls import path

from apps.withdrawals.views import (
    WithdrawalCancelView,
    WithdrawalDetailView,
    WithdrawalListCreateView,
    WithdrawalOptionsView,
    WithdrawalQuoteView,
)

urlpatterns = [
    path('withdrawals/options/', WithdrawalOptionsView.as_view(), name='withdrawal-options'),
    path('withdrawals/quote/', WithdrawalQuoteView.as_view(), name='withdrawal-quote'),
    path('withdrawals/', WithdrawalListCreateView.as_view(), name='withdrawal-list-create'),
    path('withdrawals/<uuid:withdrawal_id>/cancel/', WithdrawalCancelView.as_view(), name='withdrawal-cancel'),
    path('withdrawals/<uuid:withdrawal_id>/', WithdrawalDetailView.as_view(), name='withdrawal-detail'),
]
