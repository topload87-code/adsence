from django.urls import path

from apps.plans.views import CouponQuoteView, PlanDetailView, PlanListView, SubscriptionListCreateView

urlpatterns = [
    path('plans/', PlanListView.as_view(), name='plan-list'),
    path('plans/coupons/validate/', CouponQuoteView.as_view(), name='coupon-quote'),
    path('plans/<slug:code>/', PlanDetailView.as_view(), name='plan-detail'),
    path('subscriptions/', SubscriptionListCreateView.as_view(), name='subscription-list-create'),
]
