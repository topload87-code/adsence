from django.urls import path

from apps.authentication import views

urlpatterns = [
    path('csrf/', views.csrf_bootstrap, name='csrf-bootstrap'),
    path('register/', views.RegisterView.as_view(), name='auth-register'),
    path('login/', views.LoginView.as_view(), name='auth-login'),
    path('google/nonce/', views.GoogleNonceView.as_view(), name='auth-google-nonce'),
    path('google/', views.GoogleLoginView.as_view(), name='auth-google-login'),
    path('logout/', views.LogoutView.as_view(), name='auth-logout'),
    path('session/refresh/', views.SessionRefreshView.as_view(), name='session-refresh'),
    path('me/', views.MeView.as_view(), name='auth-me'),
    path('sessions/', views.SessionListView.as_view(), name='session-list'),
    path('sessions/<str:session_id>/revoke/', views.SessionRevokeView.as_view(), name='session-revoke'),
    path('email-verification/', views.EmailVerificationRequestView.as_view(), name='email-verification-request'),
    path('email-verification/confirm/', views.EmailVerificationConfirmView.as_view(), name='email-verification-confirm'),
    path('password-reset/', views.PasswordResetRequestView.as_view(), name='password-reset'),
    path('password-reset/confirm/', views.PasswordResetConfirmView.as_view(), name='password-reset-confirm'),
    path('password/change/', views.PasswordChangeView.as_view(), name='password-change'),
    path('2fa/challenge/', views.TwoFactorChallengeView.as_view(), name='two-factor-challenge'),
    path('2fa/setup/', views.TwoFactorSetupView.as_view(), name='two-factor-setup'),
    path('2fa/enable/', views.TwoFactorEnableView.as_view(), name='two-factor-enable'),
    path('2fa/disable/', views.TwoFactorDisableView.as_view(), name='two-factor-disable'),
    path('2fa/recovery-codes/rotate/', views.TwoFactorRecoveryCodesView.as_view(), name='two-factor-recovery-codes'),
]
