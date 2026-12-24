from django.urls import path

from apps.ptc.views import (
    AdvertisementActivateView,
    AdvertisementBudgetQuoteView,
    AdvertisementDetailView,
    AdvertisementListCreateView,
    AdvertisementPauseView,
    ClickCancelView,
    ClickCompleteView,
    ClickListView,
    ClickSessionView,
    MyAdvertisementsView,
    PtcAccessView,
)

urlpatterns = [
    path('ptc/access/', PtcAccessView.as_view(), name='ptc-access'),
    path('ptc/advertisements/quote/', AdvertisementBudgetQuoteView.as_view(), name='ptc-advertisement-quote'),
    path('ptc/advertisements/', AdvertisementListCreateView.as_view(), name='ptc-advertisement-list-create'),
    path('ptc/advertisements/mine/', MyAdvertisementsView.as_view(), name='ptc-advertisement-mine'),
    path('ptc/advertisements/<uuid:ad_id>/', AdvertisementDetailView.as_view(), name='ptc-advertisement-detail'),
    path('ptc/advertisements/<uuid:ad_id>/activate/', AdvertisementActivateView.as_view(), name='ptc-advertisement-activate'),
    path('ptc/advertisements/<uuid:ad_id>/pause/', AdvertisementPauseView.as_view(), name='ptc-advertisement-pause'),
    path('ptc/click-sessions/', ClickSessionView.as_view(), name='ptc-click-session'),
    path('ptc/click-sessions/<uuid:click_id>/complete/', ClickCompleteView.as_view(), name='ptc-click-complete'),
    path('ptc/click-sessions/<uuid:click_id>/cancel/', ClickCancelView.as_view(), name='ptc-click-cancel'),
    path('ptc/clicks/', ClickListView.as_view(), name='ptc-click-list'),
]
