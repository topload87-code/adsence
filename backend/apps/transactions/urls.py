from django.urls import path

from apps.transactions.views import TransactionDetailView, TransactionListView

urlpatterns = [
    path('transactions/', TransactionListView.as_view(), name='transaction-list'),
    path('transactions/<uuid:entry_id>/', TransactionDetailView.as_view(), name='transaction-detail'),
]
