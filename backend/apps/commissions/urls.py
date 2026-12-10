from django.urls import path

from apps.commissions.views import CommissionListView

urlpatterns = [
    path('commissions/', CommissionListView.as_view(), name='commission-list'),
]
