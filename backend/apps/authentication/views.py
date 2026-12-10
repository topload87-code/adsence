import base64
import hashlib
import hmac
import logging
import logging
import secrets
import time
from datetime import timedelta

logger = logging.getLogger(__name__)

import pyotp
from cryptography.fernet import Fernet
from cryptography.fernet import InvalidToken
from django.conf import settings
from django.contrib.auth import authenticate, get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.contrib.sessions.models import Session
from django.core.mail import send_mail
from django.contrib.auth.password_validation import validate_password
from django.db import IntegrityError, transaction
from django.http import Http404, JsonResponse
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from google.auth.exceptions import GoogleAuthError, TransportError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from apps.common.throttling import FailClosedScopedRateThrottle
from rest_framework.views import APIView

from apps.audit.services import record_event
from apps.authentication.models import GoogleOAuthIdentity, LoginEvent, RecoveryCode, TwoFactorCredential
from apps.authentication.serializers import (
    EmailSerializer,
    GoogleLoginSerializer,
    LoginSerializer,
    OTPSerializer,
    PasswordChangeSerializer,
    PasswordOnlySerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    RegisterSerializer,
)
from apps.common.exceptions import (
    AuthenticationRequired,
    ConfigurationUnavailable,
    StateConflict,
)
from apps.profiles.models import UserProfile
from apps.referrals.models import Referral, ReferralCode
from apps.referrals.services import award_signup_bonus

User = get_user_model()
TWO_FACTOR_TTL_SECONDS = 300
GOOGLE_NONCE_TTL_SECONDS = 300


class EmailVerificationTokenGenerator(PasswordResetTokenGenerator):
    key_salt = 'apps.authentication.email-verification'

    def _make_hash_value(self, user, timestamp):
        return f'{user.pk}{user.password}{user.last_login}{timestamp}{user.email}{user.email_verified}'


email_verification_token_generator = EmailVerificationTokenGenerator()


def _digest(value):
    return hmac.new(settings.SECRET_KEY.encode(), value.encode(), hashlib.sha256).hexdigest()


def _fernet():
    key = settings.TOTP_ENCRYPTION_KEY
    if not key:
        if not (settings.DEBUG or settings.TESTING):
            raise ConfigurationUnavailable('TOTP encryption is not configured.')
        key = base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.encode()).digest()).decode()
    try:
        return Fernet(key.encode())
    except (TypeError, ValueError):
        raise ConfigurationUnavailable('TOTP encryption key is invalid.')


def _encrypt_secret(secret):
    return _fernet().encrypt(secret.encode()).decode()


def _decrypt_secret(credential):
    try:
        return _fernet().decrypt(credential.encrypted_secret.encode()).decode()
    except (InvalidToken, ValueError, TypeError):
        raise ConfigurationUnavailable('Stored TOTP credential could not be decrypted.')


def _totp_step(secret, code, last_used_step=0):
    totp = pyotp.TOTP(secret)
    current = int(time.time() // totp.interval)
    for step in range(max(0, current - 1), current + 2):
        if step > last_used_step and hmac.compare_digest(totp.at(step * totp.interval), code):
            return step
    return None


def _record_login(request, email, outcome, user=None):
    remote_ip = request.META.get('REMOTE_ADDR', '')
    LoginEvent.objects.create(
        user=user,
        email_hash=_digest(email.lower()),
        ip_hash=_digest(remote_ip) if remote_ip else '',
        outcome=outcome,
    )
    audit_outcome = 'denied' if outcome == LoginEvent.Outcome.LOCKED else (
        outcome if outcome in {'success', 'failure', 'denied'} else 'failure'
    )
    record_event(
        action=f'auth.login.{outcome}',
        actor=user,
        request=request,
        outcome=audit_outcome,
        metadata={'email_hash': _digest(email.lower())},
    )


def _user_payload(user):
    credential = getattr(user, 'two_factor', None)
    return {
        'id': str(user.pk),
        'email': user.email,
        'first_name': user.first_name,
        'last_name': user.last_name,
        'status': user.status,
        'status_reason': user.status_reason if user.status != User.Status.ACTIVE else '',
        'email_verified': user.email_verified,
        'two_factor_enabled': bool(credential and credential.enabled),
        'is_staff': user.is_staff,
    }


def _verify_totp(credential, code):
    step = _totp_step(_decrypt_secret(credential), code, credential.last_used_step)
    if step is None:
        return False
    credential.last_used_step = step
    credential.save(update_fields=['last_used_step'])
    return True


def _consume_recovery_code(credential, code):
    code_hash = _digest(code.strip().replace('-', '').upper())
    with transaction.atomic():
        recovery = RecoveryCode.objects.select_for_update().filter(
            credential=credential,
            code_hash=code_hash,
            consumed_at__isnull=True,
        ).first()
        if recovery is None:
            return False
        recovery.consumed_at = timezone.now()
        recovery.save(update_fields=['consumed_at'])
        return True


def _send_token_email(user, subject, url, instruction):
    try:
        sent = send_mail(
            subject,
            f'{instruction}\n\n{url}',
            settings.DEFAULT_FROM_EMAIL,
            [user.email],
            fail_silently=False,
        )
        if sent != 1:
            raise RuntimeError('SMTP accepted no recipients.')
    except Exception as exc:
        logger.exception('Authentication email delivery failed for user_id=%s subject=%s', user.pk, subject)
        record_event(
            action='auth.email_delivery.failed',
            actor=user,
            outcome='failure',
            metadata={'subject': subject, 'error_type': exc.__class__.__name__},
        )
        raise ConfigurationUnavailable('Email delivery is temporarily unavailable. Please try again later.') from exc


def _reset_email(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    reset_url = f'{settings.FRONTEND_BASE_URL}/user/login?uid={uid}&token={token}'
    _send_token_email(user, 'Reset your Adsenze password', reset_url, 'Use this link to reset your password. It expires in one hour.')


def _verify_email_mail(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = email_verification_token_generator.make_token(user)
    url = f'{settings.FRONTEND_BASE_URL}/user/verify-email?verify_uid={uid}&verify_token={token}'
    _send_token_email(user, 'Verify your Adsenze email', url, 'Use this link to verify your email.')


@ensure_csrf_cookie
def csrf_bootstrap(request):
    return JsonResponse({'csrf_token': get_token(request)})


@method_decorator(csrf_protect, name='dispatch')
class RegisterView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [FailClosedScopedRateThrottle]
    throttle_scope = 'auth_register'

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            data = dict(serializer.validated_data)
            referral_code = data.pop('referral_code', '')
            code = None
            if referral_code:
                code = ReferralCode.objects.select_for_update().select_related('user').filter(
                    code=referral_code,
                    active=True,
                ).first()
                if code is None or code.user.status != User.Status.ACTIVE:
                    raise StateConflict('This referral code is no longer active.')
            user = User.objects.create_user(**data)
            UserProfile.objects.create(user=user)
            if code:
                referral = Referral(
                    referrer=code.user,
                    referred_user=user,
                    referral_code_snapshot=code.code,
                    status=Referral.Status.ACTIVE,
                )
                referral.full_clean()
                referral.save()
                award_signup_bonus(referral=referral, request=request)
        record_event(action='auth.register', actor=user, request=request)
        _verify_email_mail(user)
        return Response(
            {'user': _user_payload(user), 'email_verification_required': True},
            status=status.HTTP_201_CREATED,
        )


@method_decorator(csrf_protect, name='dispatch')
class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [FailClosedScopedRateThrottle]
    throttle_scope = 'auth_login'

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['username'].strip().lower()
        django_request = request._request
        restricted_user = User.objects.filter(
            email=email,
            status__in=[User.Status.SUSPENDED, User.Status.CLOSED],
        ).first()
        if restricted_user:
            if not restricted_user.check_password(serializer.validated_data['password']):
                _record_login(request, email, LoginEvent.Outcome.FAILURE)
                raise AuthenticationRequired('Invalid username or password.')
            _record_login(request, email, LoginEvent.Outcome.LOCKED, restricted_user)
            if restricted_user.status == User.Status.SUSPENDED:
                reason = restricted_user.status_reason.strip()
                message = f'Your account has been suspended. Reason: {reason}' if reason else 'Your account has been suspended. Contact support for assistance.'
                raise AuthenticationRequired(message)
            raise AuthenticationRequired('This account is closed. Contact support for assistance.')
        user = authenticate(django_request, username=email, password=serializer.validated_data['password'])
        if user is None:
            _record_login(request, email, LoginEvent.Outcome.FAILURE)
            raise AuthenticationRequired('Invalid username or password.')
        if user.status != User.Status.ACTIVE or not user.is_active:
            _record_login(request, email, LoginEvent.Outcome.FAILURE)
            raise AuthenticationRequired('Invalid username or password.')
        credential = getattr(user, 'two_factor', None)
        if credential and credential.enabled:
            request.session.cycle_key()
            request.session['pending_2fa_user_id'] = str(user.pk)
            request.session['pending_2fa_created'] = int(time.time())
            request.session['pending_2fa_backend'] = user.backend
            _record_login(request, email, LoginEvent.Outcome.CHALLENGE, user)
            return Response({'two_factor_required': True}, status=status.HTTP_202_ACCEPTED)
        login(django_request, user)
        request.session.set_expiry(settings.SESSION_COOKIE_AGE)
        _record_login(request, email, LoginEvent.Outcome.SUCCESS, user)
        return Response({'two_factor_required': False, 'user': _user_payload(user)})


class GoogleNonceView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        if not settings.GOOGLE_OAUTH_CLIENT_ID:
            raise ConfigurationUnavailable('Google sign-in is not configured. Use your email and password instead.')
        nonce = secrets.token_urlsafe(32)
        request.session['google_oauth_nonce'] = nonce
        request.session['google_oauth_nonce_created'] = int(time.time())
        return Response({'nonce': nonce})


@method_decorator(csrf_protect, name='dispatch')
class GoogleLoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [FailClosedScopedRateThrottle]
    throttle_scope = 'auth_login'

    def post(self, request):
        if not settings.GOOGLE_OAUTH_CLIENT_ID:
            raise ConfigurationUnavailable('Google sign-in is not configured. Use your email and password instead.')
        serializer = GoogleLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        expected_nonce = request.session.get('google_oauth_nonce')
        nonce_created = request.session.get('google_oauth_nonce_created', 0)
        if not expected_nonce or time.time() - nonce_created > GOOGLE_NONCE_TTL_SECONDS:
            request.session.pop('google_oauth_nonce', None)
            request.session.pop('google_oauth_nonce_created', None)
            raise AuthenticationRequired('Google sign-in expired. Please try again.')

        try:
            claims = id_token.verify_oauth2_token(
                serializer.validated_data['credential'],
                GoogleRequest(),
                audience=settings.GOOGLE_OAUTH_CLIENT_ID,
            )
        except TransportError:
            raise ConfigurationUnavailable('Google sign-in is temporarily unavailable. Please try again later.')
        except (GoogleAuthError, ValueError):
            raise AuthenticationRequired('Google could not verify this sign-in. Please try again.')

        issuer = claims.get('iss')
        if issuer not in {'accounts.google.com', 'https://accounts.google.com'}:
            raise AuthenticationRequired('Google could not verify this sign-in issuer. Please try again.')

        token_nonce = claims.get('nonce')
        if not isinstance(token_nonce, str) or not hmac.compare_digest(token_nonce, expected_nonce):
            raise AuthenticationRequired('Google sign-in could not be verified. Please try again.')
        request.session.pop('google_oauth_nonce', None)
        request.session.pop('google_oauth_nonce_created', None)

        email = str(claims.get('email', '')).strip().lower()
        subject = str(claims.get('sub', '')).strip()
        email_verified = claims.get('email_verified') is True or str(claims.get('email_verified', '')).lower() == 'true'
        if not email or not subject or not email_verified:
            raise AuthenticationRequired('A verified Google email address is required.')

        linked = False
        try:
            with transaction.atomic():
                identity = GoogleOAuthIdentity.objects.select_for_update().select_related('user').filter(
                    subject=subject,
                ).first()
                if identity:
                    user = identity.user
                    identity.email = email
                    identity.save(update_fields=['email'])
                else:
                    user = User.objects.select_for_update().filter(email__iexact=email).first()
                    if user and user.email.lower() != email:
                        raise StateConflict('This Google account conflicts with an existing account email.')
                    if user is None:
                        full_name = str(claims.get('name', '')).strip()
                        first_name = str(claims.get('given_name', '')).strip() or (full_name.split(' ', 1)[0] if full_name else 'Google')
                        last_name = str(claims.get('family_name', '')).strip()
                        if not last_name and ' ' in full_name:
                            last_name = full_name.split(' ', 1)[1]
                        user = User.objects.create_user(
                            email=email,
                            password=None,
                            first_name=first_name[:150],
                            last_name=last_name[:150],
                            email_verified=True,
                        )
                        UserProfile.objects.create(user=user)
                    GoogleOAuthIdentity.objects.create(user=user, subject=subject, email=email)
                    linked = True
                if not user.email_verified:
                    user.email_verified = True
                    user.save(update_fields=['email_verified', 'updated_at'])
        except IntegrityError:
            identity = GoogleOAuthIdentity.objects.select_related('user').filter(subject=subject).first()
            if identity is None or identity.user.email.lower() != email:
                raise StateConflict('This Google account is already linked to another Adsenze account.')
            user = identity.user

        if user.status != User.Status.ACTIVE or not user.is_active:
            _record_login(request, email, LoginEvent.Outcome.FAILURE, user)
            raise AuthenticationRequired('This Adsenze account is not active.')
        if linked:
            record_event(action='auth.google_identity.linked', actor=user, request=request)

        credential = getattr(user, 'two_factor', None)
        if credential and credential.enabled:
            request.session.cycle_key()
            request.session['pending_2fa_user_id'] = str(user.pk)
            request.session['pending_2fa_created'] = int(time.time())
            request.session['pending_2fa_backend'] = (
                'django.contrib.auth.backends.ModelBackend'
                if 'django.contrib.auth.backends.ModelBackend' in settings.AUTHENTICATION_BACKENDS
                else settings.AUTHENTICATION_BACKENDS[0]
            )
            _record_login(request, email, LoginEvent.Outcome.CHALLENGE, user)
            return Response({'two_factor_required': True}, status=status.HTTP_202_ACCEPTED)

        backend = (
            'django.contrib.auth.backends.ModelBackend'
            if 'django.contrib.auth.backends.ModelBackend' in settings.AUTHENTICATION_BACKENDS
            else settings.AUTHENTICATION_BACKENDS[0]
        )
        login(request._request, user, backend=backend)
        request.session.set_expiry(settings.SESSION_COOKIE_AGE)
        _record_login(request, email, LoginEvent.Outcome.SUCCESS, user)
        return Response({'two_factor_required': False, 'user': _user_payload(user)})


@method_decorator(csrf_protect, name='dispatch')
class TwoFactorChallengeView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [FailClosedScopedRateThrottle]
    throttle_scope = 'auth_login'

    def post(self, request):
        pending_id = request.session.get('pending_2fa_user_id')
        created = request.session.get('pending_2fa_created', 0)
        backend = request.session.get('pending_2fa_backend')
        if not pending_id or time.time() - created > TWO_FACTOR_TTL_SECONDS:
            request.session.pop('pending_2fa_user_id', None)
            request.session.pop('pending_2fa_created', None)
            request.session.pop('pending_2fa_backend', None)
            raise AuthenticationRequired('The second-factor challenge has expired.')
        if backend not in settings.AUTHENTICATION_BACKENDS:
            request.session.pop('pending_2fa_user_id', None)
            request.session.pop('pending_2fa_created', None)
            request.session.pop('pending_2fa_backend', None)
            raise AuthenticationRequired('The second-factor challenge is invalid.')
        user = User.objects.filter(
            pk=pending_id,
            is_active=True,
            status=User.Status.ACTIVE,
        ).first()
        credential_relation = getattr(user, 'two_factor', None) if user else None
        if user is None or credential_relation is None or not credential_relation.enabled:
            raise AuthenticationRequired('The second-factor challenge is invalid.')
        code = str(request.data.get('otp', request.data.get('recovery_code', ''))).strip()
        if not code:
            raise AuthenticationRequired('A valid authentication code is required.')
        with transaction.atomic():
            credential = TwoFactorCredential.objects.select_for_update().get(user=user)
            valid = _verify_totp(credential, code) if code.isdigit() else _consume_recovery_code(credential, code)
            if not valid:
                _record_login(request, user.email, LoginEvent.Outcome.FAILURE, user)
                raise AuthenticationRequired('The authentication code is invalid.')
        request.session.pop('pending_2fa_user_id', None)
        request.session.pop('pending_2fa_created', None)
        request.session.pop('pending_2fa_backend', None)
        login(request._request, user, backend=backend)
        request.session.set_expiry(settings.SESSION_COOKIE_AGE)
        _record_login(request, user.email, LoginEvent.Outcome.SUCCESS, user)
        return Response({'user': _user_payload(user)})


class LogoutView(APIView):
    def post(self, request):
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SessionRefreshView(APIView):
    def post(self, request):
        request.session.set_expiry(settings.SESSION_COOKIE_AGE)
        request.session.save()
        return Response({'expires_at': (timezone.now() + timedelta(seconds=settings.SESSION_COOKIE_AGE)).isoformat()})


class MeView(APIView):
    def get(self, request):
        return Response({'user': _user_payload(request.user)})


class SessionListView(APIView):
    def get(self, request):
        sessions = []
        current_key = request.session.session_key
        for session in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
            if session.get_decoded().get('_auth_user_id') != str(request.user.pk):
                continue
            opaque_id = hashlib.sha256(session.session_key.encode()).hexdigest()
            sessions.append({
                'id': opaque_id,
                'current': session.session_key == current_key,
                'expires_at': session.expire_date.isoformat(),
            })
        return Response({'results': sessions})


class SessionRevokeView(APIView):
    def delete(self, request, session_id):
        session = None
        for candidate in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
            candidate_id = hashlib.sha256(candidate.session_key.encode()).hexdigest()
            if hmac.compare_digest(candidate_id, session_id):
                session = candidate
                break
        if session is None or session.get_decoded().get('_auth_user_id') != str(request.user.pk):
            raise Http404
        if session.session_key == request.session.session_key:
            logout(request)
        else:
            session.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


@method_decorator(csrf_protect, name='dispatch')
class PasswordResetRequestView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [FailClosedScopedRateThrottle]
    throttle_scope = 'auth_reset'

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(email__iexact=serializer.validated_data['email']).first()
        if user and user.is_active:
            _reset_email(user)
        return Response({'detail': 'If this address is registered, reset instructions will be sent.'})


@method_decorator(csrf_protect, name='dispatch')
class PasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [FailClosedScopedRateThrottle]
    throttle_scope = 'auth_reset'

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user_id = force_str(urlsafe_base64_decode(serializer.validated_data['uid']))
        except (ValueError, TypeError, UnicodeDecodeError):
            raise AuthenticationRequired('This password reset link is invalid or expired.')
        user = User.objects.filter(pk=user_id, is_active=True).first()
        if user is None or not default_token_generator.check_token(user, serializer.validated_data['token']):
            raise AuthenticationRequired('This password reset link is invalid or expired.')
        validate_password(serializer.validated_data['password'], user=user)
        user.set_password(serializer.validated_data['password'])
        user.save(update_fields=['password'])
        for session in Session.objects.all().iterator():
            if session.get_decoded().get('_auth_user_id') == str(user.pk):
                session.delete()
        record_event(action='auth.password_reset', actor=user, request=request)
        return Response({'detail': 'Password has been reset.'})


class PasswordChangeView(APIView):
    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        if not request.user.check_password(serializer.validated_data['current_password']):
            raise AuthenticationRequired('Current password is incorrect.')
        request.user.set_password(serializer.validated_data['password'])
        request.user.save(update_fields=['password'])
        update_session_auth_hash(request, request.user)
        current_key = request.session.session_key
        for session in Session.objects.all().iterator():
            if session.session_key != current_key and session.get_decoded().get('_auth_user_id') == str(request.user.pk):
                session.delete()
        record_event(action='auth.password_change', actor=request.user, request=request)
        return Response({'detail': 'Password changed.'})


class TwoFactorSetupView(APIView):
    def post(self, request):
        serializer = PasswordOnlySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not request.user.check_password(serializer.validated_data['password']):
            raise AuthenticationRequired('Current password is incorrect.')
        credential = TwoFactorCredential.objects.filter(user=request.user).first()
        if credential and credential.enabled:
            raise StateConflict('Two-factor authentication is already enabled.')
        secret = pyotp.random_base32()
        if credential:
            credential.encrypted_secret = _encrypt_secret(secret)
            credential.last_used_step = 0
            credential.save(update_fields=['encrypted_secret', 'last_used_step'])
        else:
            credential = TwoFactorCredential.objects.create(
                user=request.user,
                encrypted_secret=_encrypt_secret(secret),
            )
        RecoveryCode.objects.filter(credential=credential).delete()
        request.session['reauthenticated_at'] = int(time.time())
        record_event(action='auth.2fa.setup', actor=request.user, request=request)
        return Response({
            'secret': secret,
            'otpauth_uri': pyotp.TOTP(secret).provisioning_uri(
                name=request.user.email,
                issuer_name='Adsenze',
            ),
        })


class TwoFactorEnableView(APIView):
    def post(self, request):
        if time.time() - request.session.get('reauthenticated_at', 0) > TWO_FACTOR_TTL_SECONDS:
            raise AuthenticationRequired('Re-authenticate before enabling two-factor authentication.')
        serializer = OTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            credential = TwoFactorCredential.objects.select_for_update().filter(user=request.user).first()
            if credential is None or credential.enabled or not _verify_totp(credential, serializer.validated_data['otp']):
                raise AuthenticationRequired('The authentication code is invalid or setup has not started.')
            credential.enabled_at = timezone.now()
            credential.save(update_fields=['enabled_at'])
            recovery_codes = []
            for _ in range(10):
                code = f'{secrets.token_hex(4)}-{secrets.token_hex(4)}'.upper()
                RecoveryCode.objects.create(credential=credential, code_hash=_digest(code.replace('-', '')))
                recovery_codes.append(code)
        request.session.pop('reauthenticated_at', None)
        record_event(action='auth.2fa.enabled', actor=request.user, request=request)
        return Response({'enabled': True, 'recovery_codes': recovery_codes})


class TwoFactorDisableView(APIView):
    def post(self, request):
        serializer = PasswordOnlySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not request.user.check_password(serializer.validated_data['password']):
            raise AuthenticationRequired('Current password is incorrect.')
        code = str(request.data.get('otp', '')).strip()
        if not code.isdigit():
            raise AuthenticationRequired('A valid authentication code is required.')
        with transaction.atomic():
            credential = TwoFactorCredential.objects.select_for_update().filter(user=request.user).first()
            if credential is None or not credential.enabled or not _verify_totp(credential, code):
                raise AuthenticationRequired('The authentication code is invalid.')
            credential.delete()
        record_event(action='auth.2fa.disabled', actor=request.user, request=request)
        return Response({'enabled': False})


class TwoFactorRecoveryCodesView(APIView):
    def post(self, request):
        serializer = PasswordOnlySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not request.user.check_password(serializer.validated_data['password']):
            raise AuthenticationRequired('Current password is incorrect.')
        code = str(request.data.get('otp', '')).strip()
        with transaction.atomic():
            credential = TwoFactorCredential.objects.select_for_update().filter(
                user=request.user,
                enabled_at__isnull=False,
            ).first()
            if credential is None or not code.isdigit() or not _verify_totp(credential, code):
                raise AuthenticationRequired('The authentication code is invalid.')
            RecoveryCode.objects.filter(credential=credential).delete()
            recovery_codes = []
            for _ in range(10):
                recovery = f'{secrets.token_hex(4)}-{secrets.token_hex(4)}'.upper()
                RecoveryCode.objects.create(credential=credential, code_hash=_digest(recovery.replace('-', '')))
                recovery_codes.append(recovery)
        record_event(action='auth.2fa.recovery_codes_rotated', actor=request.user, request=request)
        return Response({'recovery_codes': recovery_codes})


@method_decorator(csrf_protect, name='dispatch')
class EmailVerificationRequestView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [FailClosedScopedRateThrottle]
    throttle_scope = 'auth_reset'

    def post(self, request):
        serializer = EmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(
            email__iexact=serializer.validated_data['email'],
            is_active=True,
        ).first()
        if user and not user.email_verified:
            _verify_email_mail(user)
        return Response({'detail': 'If this address belongs to your account, verification instructions will be sent.'})


@method_decorator(csrf_protect, name='dispatch')
class EmailVerificationConfirmView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [FailClosedScopedRateThrottle]
    throttle_scope = 'auth_reset'

    def post(self, request):
        uid = str(request.data.get('uid', ''))
        token = str(request.data.get('token', ''))
        try:
            user_id = force_str(urlsafe_base64_decode(uid))
        except (ValueError, TypeError, UnicodeDecodeError):
            raise AuthenticationRequired('This verification link is invalid or expired.')
        user = User.objects.filter(pk=user_id, is_active=True).first()
        if user is None:
            raise AuthenticationRequired('This verification link is invalid or expired.')
        if user.email_verified:
            return Response({'email_verified': True})
        if not email_verification_token_generator.check_token(user, token):
            raise AuthenticationRequired('This verification link is invalid or expired.')
        user.email_verified = True
        user.save(update_fields=['email_verified'])
        record_event(action='auth.email_verified', actor=user, request=request)
        return Response({'email_verified': True})
