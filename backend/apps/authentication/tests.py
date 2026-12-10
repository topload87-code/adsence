from unittest.mock import patch

import pyotp
from google.auth.exceptions import GoogleAuthError
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.authentication.models import GoogleOAuthIdentity, TwoFactorCredential
from apps.authentication.views import _encrypt_secret, email_verification_token_generator
from apps.profiles.models import UserProfile
from apps.referrals.models import Referral, ReferralCode
from apps.wallet.models import LedgerAccount
from apps.wallet.services import account_balance


class AuthenticationApiTests(TestCase):
    def setUp(self):
        cache.clear()

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='test-google-client-id')
    @patch('apps.authentication.views.id_token.verify_oauth2_token')
    def test_google_sign_in_rejects_incorrect_issuer(self, verify_token):
        nonce_response = self.client.get('/api/v1/auth/google/nonce/')
        verify_token.return_value = {
            'nonce': nonce_response.data['nonce'],
            'iss': 'https://evil.example',
            'email': 'issuer@example.com',
            'email_verified': True,
            'sub': 'issuer-subject',
        }

        response = self.client.post(
            '/api/v1/auth/google/',
            {'credential': 'opaque-google-credential'},
            format='json',
        )
        self.assertEqual(response.status_code, 401)
        self.assertFalse(GoogleOAuthIdentity.objects.filter(subject='issuer-subject').exists())

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='test-google-client-id')
    @patch(
        'apps.authentication.views.id_token.verify_oauth2_token',
        side_effect=GoogleAuthError('invalid audience'),
    )
    def test_google_sign_in_rejects_incorrect_audience(self, verify_token):
        nonce_response = self.client.get('/api/v1/auth/google/nonce/')
        response = self.client.post(
            '/api/v1/auth/google/',
            {'credential': 'wrong-audience-credential'},
            format='json',
        )
        self.assertEqual(response.status_code, 401)
        verify_token.assert_called_once()
        self.assertEqual(
            verify_token.call_args.kwargs['audience'],
            'test-google-client-id',
        )

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='test-google-client-id')
    @patch(
        'apps.authentication.views.id_token.verify_oauth2_token',
        side_effect=GoogleAuthError('expired token'),
    )
    def test_google_sign_in_rejects_expired_token(self, verify_token):
        self.client.get('/api/v1/auth/google/nonce/')
        response = self.client.post(
            '/api/v1/auth/google/',
            {'credential': 'expired-token'},
            format='json',
        )
        self.assertEqual(response.status_code, 401)

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='test-google-client-id')
    @patch(
        'apps.authentication.views.id_token.verify_oauth2_token',
        side_effect=GoogleAuthError('invalid signature'),
    )
    def test_google_sign_in_rejects_invalid_signature(self, verify_token):
        self.client.get('/api/v1/auth/google/nonce/')
        response = self.client.post(
            '/api/v1/auth/google/',
            {'credential': 'invalid-signature-token'},
            format='json',
        )
        self.assertEqual(response.status_code, 401)

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='test-google-client-id')
    @patch('apps.authentication.views.id_token.verify_oauth2_token')
    def test_google_sign_in_rejects_invalid_nonce(self, verify_token):
        nonce_response = self.client.get('/api/v1/auth/google/nonce/')
        verify_token.return_value = {
            'nonce': nonce_response.data['nonce'] + '-wrong',
            'iss': 'https://accounts.google.com',
            'email': 'nonce@example.com',
            'email_verified': True,
            'sub': 'nonce-subject',
        }
        response = self.client.post(
            '/api/v1/auth/google/',
            {'credential': 'opaque-google-credential'},
            format='json',
        )
        self.assertEqual(response.status_code, 401)
        self.assertFalse(GoogleOAuthIdentity.objects.filter(subject='nonce-subject').exists())

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='')
    def test_google_sign_in_rejects_unapproved_configuration(self):
        nonce_response = self.client.get('/api/v1/auth/google/nonce/')
        self.assertEqual(nonce_response.status_code, 503)

    def test_registration_creates_user_and_private_profile(self):
        response = self.client.post(
            '/api/v1/auth/register/',
            {
                'email': 'new.user@example.com',
                'first_name': 'New',
                'last_name': 'User',
                'password': 'StrongPassphrase#2026',
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 201)
        user = User.objects.get(email='new.user@example.com')
        self.assertTrue(UserProfile.objects.filter(user=user).exists())
        self.assertFalse(user.email_verified)
        self.assertFalse(response.data['user']['is_staff'])
        self.assertTrue(response.data['email_verification_required'])
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('/user/verify-email?', mail.outbox[0].body)

    def test_password_login_allows_unverified_accounts_and_allows_resending(self):
        user = User.objects.create_user(
            email='unverified@example.com',
            password='StrongPassphrase#2026',
            first_name='Unverified',
            last_name='User',
        )

        response = self.client.post(
            '/api/v1/auth/login/',
            {'username': user.email, 'password': 'StrongPassphrase#2026'},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data['user']['email_verified'])
        current_user = self.client.get('/api/v1/auth/me/')
        self.assertEqual(current_user.status_code, 200, current_user.data)
        self.assertFalse(current_user.data['user']['email_verified'])

        resend = self.client.post(
            '/api/v1/auth/email-verification/',
            {'email': user.email},
            content_type='application/json',
        )
        self.assertEqual(resend.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('/user/verify-email?', mail.outbox[0].body)

    def test_account_status_apis_return_persisted_email_verification_state(self):
        user = User.objects.create_user(
            email='account-status@example.com',
            password='StrongPassphrase#2026',
            first_name='Account',
            last_name='Status',
        )
        client = APIClient()
        login = client.post(
            '/api/v1/auth/login/',
            {'username': user.email, 'password': 'StrongPassphrase#2026'},
            format='json',
        )
        self.assertEqual(login.status_code, 200)
        self.assertFalse(client.get('/api/v1/auth/me/').data['user']['email_verified'])
        self.assertFalse(client.get('/api/v1/profiles/me/').data['email_verified'])

        User.objects.filter(pk=user.pk).update(email_verified=True)

        current_user = client.get('/api/v1/auth/me/')
        profile = client.get('/api/v1/profiles/me/')
        self.assertEqual(current_user.status_code, 200)
        self.assertTrue(current_user.data['user']['email_verified'])
        self.assertEqual(profile.status_code, 200)
        self.assertTrue(profile.data['email_verified'])

        refreshed = client.post('/api/v1/auth/session/refresh/', format='json')
        self.assertEqual(refreshed.status_code, 200)
        self.assertTrue(client.get('/api/v1/auth/me/').data['user']['email_verified'])

        logout = client.post('/api/v1/auth/logout/', format='json')
        self.assertEqual(logout.status_code, 204)
        self.assertEqual(client.get('/api/v1/auth/me/').status_code, 401)

    def test_email_verification_confirmation_is_public_and_idempotent(self):
        user = User.objects.create_user(
            email='confirm@example.com',
            password='StrongPassphrase#2026',
            first_name='Confirm',
            last_name='Email',
        )
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = email_verification_token_generator.make_token(user)

        for _ in range(2):
            response = self.client.post(
                '/api/v1/auth/email-verification/confirm/',
                {'uid': uid, 'token': token},
                content_type='application/json',
            )
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.data['email_verified'])

        user.refresh_from_db()
        self.assertTrue(user.email_verified)
        login = self.client.post(
            '/api/v1/auth/login/',
            {'username': user.email, 'password': 'StrongPassphrase#2026'},
            content_type='application/json',
        )
        self.assertEqual(login.status_code, 200)

    def test_registration_rejects_passwords_shorter_than_eight_characters(self):
        response = self.client.post(
            '/api/v1/auth/register/',
            {
                'email': 'short.password@example.com',
                'first_name': 'Short',
                'last_name': 'Password',
                'password': 'short7!',
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('password', str(response.data))
        self.assertFalse(User.objects.filter(email='short.password@example.com').exists())

    def test_password_change_rejects_passwords_shorter_than_eight_characters(self):
        user = User.objects.create_user(
            email='short-change@example.com',
            password='StrongPassphrase#2026',
            first_name='Short',
            last_name='Change',
        )
        client = APIClient()
        client.force_authenticate(user)

        response = client.post(
            '/api/v1/auth/password/change/',
            {
                'current_password': 'StrongPassphrase#2026',
                'password': 'short7!',
                'confirm_password': 'short7!',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertTrue(user.check_password('StrongPassphrase#2026'))

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='test-google-client-id')
    @patch('apps.authentication.views.id_token.verify_oauth2_token')
    def test_google_sign_in_verifies_nonce_and_links_existing_email(self, verify_token):
        user = User.objects.create_user(
            email='google.link@example.com',
            password='StrongPassphrase#2026',
            first_name='Google',
            last_name='Link',
        )
        nonce_response = self.client.get('/api/v1/auth/google/nonce/')
        self.assertEqual(nonce_response.status_code, 200)
        verify_token.return_value = {
            'nonce': nonce_response.data['nonce'],
            'iss': 'https://accounts.google.com',
            'email': user.email,
            'email_verified': True,
            'sub': 'google-subject-1',
            'name': 'Google Link',
        }

        response = self.client.post(
            '/api/v1/auth/google/',
            {'credential': 'opaque-google-credential'},
            format='json',
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['user']['id'], str(user.pk))
        self.assertTrue(user.__class__.objects.get(pk=user.pk).email_verified)
        self.assertEqual(user.google_identity.subject, 'google-subject-1')

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='test-google-client-id')
    @patch('apps.authentication.views.id_token.verify_oauth2_token')
    def test_google_sign_in_verifies_an_existing_google_linked_account(self, verify_token):
        user = User.objects.create_user(
            email='already.linked@example.com',
            password=None,
            first_name='Already',
            last_name='Linked',
        )
        GoogleOAuthIdentity.objects.create(
            user=user,
            subject='google-subject-linked',
            email=user.email,
        )
        nonce_response = self.client.get('/api/v1/auth/google/nonce/')
        self.assertEqual(nonce_response.status_code, 200)
        verify_token.return_value = {
            'nonce': nonce_response.data['nonce'],
            'iss': 'https://accounts.google.com',
            'email': user.email,
            'email_verified': True,
            'sub': 'google-subject-linked',
            'name': 'Already Linked',
        }

        response = self.client.post(
            '/api/v1/auth/google/',
            {'credential': 'opaque-google-credential'},
            format='json',
        )

        self.assertEqual(response.status_code, 200, response.data)
        user.refresh_from_db()
        self.assertTrue(user.email_verified)
        self.assertTrue(response.data['user']['email_verified'])

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='test-google-client-id')
    @patch('apps.authentication.views.id_token.verify_oauth2_token')
    def test_google_sign_in_does_not_verify_an_email_without_provider_attestation(self, verify_token):
        user = User.objects.create_user(
            email='unattested-google@example.com',
            password='StrongPassphrase#2026',
            first_name='Unattested',
            last_name='Google',
        )
        nonce_response = self.client.get('/api/v1/auth/google/nonce/')
        self.assertEqual(nonce_response.status_code, 200)
        verify_token.return_value = {
            'nonce': nonce_response.data['nonce'],
            'iss': 'https://accounts.google.com',
            'email': user.email,
            'email_verified': False,
            'sub': 'google-subject-unattested',
            'name': 'Unattested Google',
        }

        response = self.client.post(
            '/api/v1/auth/google/',
            {'credential': 'opaque-google-credential'},
            format='json',
        )

        self.assertEqual(response.status_code, 401)
        user.refresh_from_db()
        self.assertFalse(user.email_verified)
        self.assertFalse(GoogleOAuthIdentity.objects.filter(user=user).exists())

    def test_admin_dashboard_is_staff_only_and_returns_platform_totals(self):
        admin = User.objects.create_superuser(
            email='dashboard-admin@example.com',
            password='StrongPassphrase#2026',
            first_name='Dashboard',
            last_name='Admin',
        )
        client = APIClient()
        client.force_authenticate(admin)

        response = client.get('/api/v1/admin/dashboard/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['users_total'], 1)
        self.assertEqual(response.data['users_active'], 1)
        self.assertIn('deposits_pending', response.data)

        regular_user = User.objects.create_user(
            email='dashboard-user@example.com',
            password='StrongPassphrase#2026',
            first_name='Dashboard',
            last_name='User',
        )
        client.force_authenticate(regular_user)
        self.assertEqual(client.get('/api/v1/admin/dashboard/').status_code, 403)

    def test_login_requires_csrf_cookie_and_returns_json_error(self):
        user = User.objects.create_user(
            email='csrf.user@example.com',
            password='StrongPassphrase#2026',
            first_name='CSRF',
            last_name='User',
        )
        client = APIClient(enforce_csrf_checks=True)
        response = client.post(
            '/api/v1/auth/login/',
            {'username': user.email, 'password': 'wrong-password'},
            format='json',
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()['error']['code'], 'csrf_failed')
        bootstrap = client.get('/api/v1/auth/csrf/')
        self.assertEqual(bootstrap.status_code, 200)
        csrf = client.cookies['csrftoken'].value
        response = client.post(
            '/api/v1/auth/login/',
            {'username': user.email, 'password': 'wrong-password'},
            format='json',
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data['error']['code'], 'authentication_required')

    def test_login_lockout_returns_rate_limit_response(self):
        user = User.objects.create_user(
            email='locked.user@example.com',
            password='StrongPassphrase#2026',
            first_name='Locked',
            last_name='User',
        )

        responses = [
            self.client.post(
                '/api/v1/auth/login/',
                {'username': user.email, 'password': 'IncorrectPassphrase#2026'},
                content_type='application/json',
            )
            for _ in range(5)
        ]

        self.assertEqual([response.status_code for response in responses[:4]], [401] * 4)
        self.assertEqual(responses[4].status_code, 429)
        self.assertEqual(responses[4].json()['error']['code'], 'login_rate_limited')

    def test_registration_attaches_an_active_referral_code_atomically(self):
        referrer = User.objects.create_user(
            email='referrer@example.com',
            password='StrongPassphrase#2026',
            first_name='Referring',
            last_name='User',
        )
        code = ReferralCode.objects.create(user=referrer, code='invite-example-1')
        response = self.client.post(
            '/api/v1/auth/register/',
            {
                'email': 'referred@example.com',
                'first_name': 'Referred',
                'last_name': 'User',
                'password': 'StrongPassphrase#2026',
                'referral_code': code.code,
            },
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201)
        referred = User.objects.get(email='referred@example.com')
        referral = Referral.objects.get(referred_user=referred)
        self.assertEqual(referral.referrer, referrer)
        self.assertEqual(referral.referral_code_snapshot, code.code)
        self.assertEqual(referral.status, Referral.Status.ACTIVE)
        referrer_balance = referrer.wallets.get(currency='USD').ledger_accounts.get(
            account_type=LedgerAccount.Type.AVAILABLE,
        )
        referred_balance = referred.wallets.get(currency='USD').ledger_accounts.get(
            account_type=LedgerAccount.Type.AVAILABLE,
        )
        self.assertEqual(account_balance(referrer_balance), 0.50)
        self.assertEqual(account_balance(referred_balance), 0.50)

    def test_suspended_user_sees_admin_reason_only_after_valid_password(self):
        user = User.objects.create_user(
            email='suspended-login@example.com',
            password='StrongPassphrase#2026',
            first_name='Suspended',
            last_name='User',
            status=User.Status.SUSPENDED,
            status_reason='Restricted-country policy review',
        )

        rejected = self.client.post(
            '/api/v1/auth/login/',
            {'username': user.email, 'password': 'WrongPassphrase#2026'},
            content_type='application/json',
        )
        self.assertEqual(rejected.status_code, 401)
        self.assertNotIn('Restricted-country', str(rejected.data))

        blocked = self.client.post(
            '/api/v1/auth/login/',
            {'username': user.email, 'password': 'StrongPassphrase#2026'},
            content_type='application/json',
        )
        self.assertEqual(blocked.status_code, 401)
        self.assertIn('Restricted-country policy review', str(blocked.data))

    def test_login_profile_update_and_password_change_use_the_session(self):
        user = User.objects.create_user(
            email='workflow@example.com',
            password='StrongPassphrase#2026',
            first_name='Original',
            last_name='Name',
            email_verified=True,
        )
        client = APIClient()
        login = client.post(
            '/api/v1/auth/login/',
            {'username': user.email, 'password': 'StrongPassphrase#2026'},
            format='json',
        )
        self.assertEqual(login.status_code, 200)
        self.assertEqual(client.get('/api/v1/auth/me/').data['user']['id'], str(user.pk))
        profile = client.patch(
            '/api/v1/profiles/me/',
            {'first_name': 'Updated', 'last_name': 'Name'},
            format='json',
        )
        self.assertEqual(profile.status_code, 200)
        changed = client.post(
            '/api/v1/auth/password/change/',
            {
                'current_password': 'StrongPassphrase#2026',
                'password': 'AnotherStrongPassphrase#2026',
                'confirm_password': 'AnotherStrongPassphrase#2026',
            },
            format='json',
        )
        self.assertEqual(changed.status_code, 200)
        user.refresh_from_db()
        self.assertTrue(user.check_password('AnotherStrongPassphrase#2026'))

    def test_logout_invalidates_the_authenticated_session(self):
        user = User.objects.create_user(
            email='logout.user@example.com',
            password='StrongPassphrase#2026',
            first_name='Logout',
            last_name='User',
            email_verified=True,
        )
        login = self.client.post(
            '/api/v1/auth/login/',
            {'username': user.email, 'password': 'StrongPassphrase#2026'},
            content_type='application/json',
        )
        self.assertEqual(login.status_code, 200)
        self.assertEqual(self.client.get('/api/v1/auth/me/').status_code, 200)

        logout = self.client.post('/api/v1/auth/logout/', content_type='application/json')

        self.assertEqual(logout.status_code, 204)
        self.assertEqual(self.client.get('/api/v1/auth/me/').status_code, 401)

    def test_two_factor_challenge_logs_in_with_the_authentication_backend(self):
        user = User.objects.create_user(
            email='twofactor@example.com',
            password='StrongPassphrase#2026',
            first_name='Two',
            last_name='Factor',
            email_verified=True,
        )
        secret = pyotp.random_base32()
        TwoFactorCredential.objects.create(
            user=user,
            encrypted_secret=_encrypt_secret(secret),
            enabled_at=timezone.now(),
        )

        login = self.client.post(
            '/api/v1/auth/login/',
            {'username': user.email, 'password': 'StrongPassphrase#2026'},
            content_type='application/json',
        )
        self.assertEqual(login.status_code, 202)

        challenge = self.client.post(
            '/api/v1/auth/2fa/challenge/',
            {'otp': pyotp.TOTP(secret).now()},
            content_type='application/json',
        )
        self.assertEqual(challenge.status_code, 200)
        self.assertEqual(self.client.get('/api/v1/auth/me/').status_code, 200)
