import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { useForm } from 'react-hook-form';
import type { FieldValues, Path, UseFormRegister } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { Eye, EyeOff } from 'lucide-react';
import { z } from 'zod';
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { Button, Modal, Notice } from '../components/Primitives';
import { apiRequest, getApiErrorMessage } from '../lib/api';
import { authQueryKey, useAuth, type CurrentUser } from '../lib/auth';

declare global {
  interface Window {
    google?: {
      accounts: {
        id: {
          initialize: (options: {
            client_id: string;
            nonce: string;
            callback: (response: { credential?: string }) => void;
          }) => void;
          renderButton: (element: HTMLElement, options: { theme: string; size: string; text: string; width: number }) => void;
        };
      };
    };
  }
}

const googleClientId = import.meta.env.VITE_GOOGLE_OAUTH_CLIENT_ID?.trim() ?? '';

function GoogleSignIn({
  onCredential,
  onError,
}: {
  onCredential: (credential: string) => void;
  onError: (message: string) => void;
}) {
  const buttonRef = useRef<HTMLDivElement>(null);
  const onCredentialRef = useRef(onCredential);
  const onErrorRef = useRef(onError);
  const [initializing, setInitializing] = useState(Boolean(googleClientId));
  onCredentialRef.current = onCredential;
  onErrorRef.current = onError;

  useEffect(() => {
    if (!googleClientId) return undefined;
    let active = true;
    const initialize = async () => {
      try {
        const { nonce } = await apiRequest<{ nonce: string }>('/auth/google/nonce/');
        if (!window.google) {
          await new Promise<void>((resolve, reject) => {
            const script = document.createElement('script');
            script.src = 'https://accounts.google.com/gsi/client';
            script.async = true;
            script.defer = true;
            script.onload = () => resolve();
            script.onerror = () => reject(new Error('Google sign-in could not be loaded. Please try again later.'));
            document.head.appendChild(script);
          });
        }
        if (!active || !window.google || !buttonRef.current) return;
        window.google.accounts.id.initialize({
          client_id: googleClientId,
          nonce,
          callback: (response) => {
            if (response.credential) onCredentialRef.current(response.credential);
            else onErrorRef.current('Google did not return a sign-in credential. Please try again.');
          },
        });
        window.google.accounts.id.renderButton(buttonRef.current, {
          theme: 'outline',
          size: 'large',
          text: 'continue_with',
          width: 320,
        });
      } catch (error) {
        if (active) onErrorRef.current(getApiErrorMessage(error));
      } finally {
        if (active) setInitializing(false);
      }
    };
    void initialize();
    return () => { active = false; };
  }, []);

  if (!googleClientId) {
    return (
      <Button
        type="button"
        variant="outline"
        className="google-signin-button"
        onClick={() => onError('Google sign-in is not configured. Use your email and password instead.')}
      >
        Continue with Google
      </Button>
    );
  }

  return (
    <div className="google-signin-wrap" aria-busy={initializing}>
      {initializing ? <p role="status">Preparing Google sign-in…</p> : null}
      <div ref={buttonRef} className="google-signin-button" />
    </div>
  );
}

function PasswordInput<TFieldValues extends FieldValues>({
  id,
  register,
}: {
  id: Path<TFieldValues>;
  register: UseFormRegister<TFieldValues>;
}) {
  const [visible, setVisible] = useState(false);
  return (
    <div className="password-input">
      <input id={id} type={visible ? 'text' : 'password'} autoComplete={id === 'password' ? 'current-password' : 'new-password'} {...register(id)} />
      <button type="button" aria-label={visible ? 'Hide password' : 'Show password'} onClick={() => setVisible((value) => !value)}>
        {visible ? <EyeOff size={19} /> : <Eye size={19} />}
      </button>
    </div>
  );
}

function FormFeedback({ feedback }: { feedback: { kind: 'error' | 'success'; message: string } | null }) {
  return feedback ? <Notice kind={feedback.kind}>{feedback.message}</Notice> : null;
}

export function LoginPage() {
  const location = useLocation();
  const navigationState = location.state as { email?: string; verificationNotice?: boolean; from?: string } | null;
  const schema = z.object({
    username: z.string().min(1, 'Enter your username or email.'),
    password: z.string().min(1, 'Enter your password.'),
  });
  type LoginValues = z.infer<typeof schema>;
  const { register, handleSubmit, getValues, formState: { errors, isSubmitting } } = useForm<LoginValues>({
    resolver: zodResolver(schema),
    defaultValues: { username: navigationState?.email ?? '', password: '' },
  });
  const challengeForm = useForm<{ otp: string }>({ resolver: zodResolver(z.object({ otp: z.string().min(1, 'Enter your authenticator code.') })) });
  const [feedback, setFeedback] = useState<{ kind: 'error' | 'success'; message: string } | null>(() => (
    navigationState?.verificationNotice
      ? { kind: 'success', message: 'Account created. You can sign in now; verify your email before requesting a withdrawal.' }
      : null
  ));
  const [forgotOpen, setForgotOpen] = useState(false);
  const [forgotFeedback, setForgotFeedback] = useState<{ kind: 'error' | 'success'; message: string } | null>(null);
  const [forgotBusy, setForgotBusy] = useState(false);
  const [challengeRequired, setChallengeRequired] = useState(false);
  const showResendVerification = Boolean(navigationState?.verificationNotice);
  const [resendingVerification, setResendingVerification] = useState(false);
  const auth = useAuth();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const resetUid = searchParams.get('uid');
  const resetToken = searchParams.get('token');

  const submit = async (values: LoginValues) => {
    setFeedback(null);
    try {
      const response = await apiRequest<{ user?: CurrentUser; two_factor_required: boolean }>('/auth/login/', {
        method: 'POST',
        body: JSON.stringify(values),
      });
      if (response.two_factor_required) {
        setChallengeRequired(true);
        setFeedback({ kind: 'success', message: 'Enter the code from your authenticator app to finish signing in.' });
        return;
      }
      if (!response.user) throw new Error('The API did not return the signed-in account.');
      auth.setUser(response.user);
      await queryClient.invalidateQueries({ queryKey: authQueryKey });
      const from = (location.state as { from?: string } | null)?.from ?? '/user/dashboard';
      navigate(from, { replace: true });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    }
  };

  const resendVerification = async () => {
    setResendingVerification(true);
    try {
      await apiRequest('/auth/email-verification/', {
        method: 'POST',
        body: JSON.stringify({ email: getValues('username') }),
      });
      setFeedback({ kind: 'success', message: 'If this address belongs to an unverified account, a verification link has been sent.' });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setResendingVerification(false);
    }
  };

  const submitGoogle = async (credential: string) => {
    setFeedback(null);
    try {
      const response = await apiRequest<{ user?: CurrentUser; two_factor_required: boolean }>('/auth/google/', {
        method: 'POST',
        body: JSON.stringify({ credential }),
      });
      if (response.two_factor_required) {
        setChallengeRequired(true);
        setFeedback({ kind: 'success', message: 'Enter the code from your authenticator app to finish signing in.' });
        return;
      }
      if (!response.user) throw new Error('The API did not return the signed-in account.');
      auth.setUser(response.user);
      await queryClient.invalidateQueries({ queryKey: authQueryKey });
      const from = (location.state as { from?: string } | null)?.from ?? '/user/dashboard';
      navigate(from, { replace: true });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    }
  };

  const submitChallenge = async ({ otp }: { otp: string }) => {
    setFeedback(null);
    try {
      const response = await apiRequest<{ user: CurrentUser }>('/auth/2fa/challenge/', {
        method: 'POST',
        body: JSON.stringify({ otp }),
      });
      auth.setUser(response.user);
      await queryClient.invalidateQueries({ queryKey: authQueryKey });
      navigate('/user/dashboard', { replace: true });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    }
  };

  const submitResetConfirmation = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const formData = new FormData(event.currentTarget);
    const password = String(formData.get('password') ?? '');
    const confirmPassword = String(formData.get('confirm_password') ?? '');
    setFeedback(null);
    if (password.length < 8 || password !== confirmPassword) {
      setFeedback({ kind: 'error', message: password !== confirmPassword ? 'Passwords do not match.' : 'Use at least 8 characters.' });
      return;
    }
    try {
      await apiRequest('/auth/password-reset/confirm/', {
        method: 'POST',
        body: JSON.stringify({ uid: resetUid, token: resetToken, password, confirm_password: confirmPassword }),
      });
      setFeedback({ kind: 'success', message: 'Password reset. You can now sign in.' });
      navigate('/user/login', { replace: true });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    }
  };

  const requestReset = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const formData = new FormData(event.currentTarget);
    const email = String(formData.get('email') ?? '');
    setForgotBusy(true);
    setForgotFeedback(null);
    try {
      await apiRequest('/auth/password-reset/', { method: 'POST', body: JSON.stringify({ email }) });
      setForgotFeedback({ kind: 'success', message: 'If this address is registered, reset instructions will be sent.' });
    } catch (error) {
      setForgotFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setForgotBusy(false);
    }
  };

  return (
    <>
      <section className="auth-page">
        {resetUid && resetToken ? (
          <form key="password-reset" className="auth-card" onSubmit={submitResetConfirmation} noValidate>
            <h1>Choose a new password</h1>
            <p>This reset link is validated by the account service.</p>
            <FormFeedback feedback={feedback} />
            <label><span>New password <em>*</em></span><input name="password" type="password" autoComplete="new-password" minLength={8} required /></label>
            <label><span>Confirm password <em>*</em></span><input name="confirm_password" type="password" autoComplete="new-password" minLength={8} required /></label>
            <Button type="submit" className="auth-submit">Reset password</Button>
          </form>
        ) : challengeRequired ? (
          <form key="two-factor-challenge" className="auth-card" onSubmit={challengeForm.handleSubmit(submitChallenge)} noValidate>
            <h1>Two-factor verification</h1>
            <p>Enter an authenticator code or a recovery code.</p>
            <FormFeedback feedback={feedback} />
            <label><span>Authentication code <em>*</em></span><input autoComplete="one-time-code" {...challengeForm.register('otp')} /></label>
            {challengeForm.formState.errors.otp ? <small className="field-error">{challengeForm.formState.errors.otp.message}</small> : null}
            <Button type="submit" className="auth-submit" busy={challengeForm.formState.isSubmitting}>Verify and sign in</Button>
          </form>
        ) : (
          <form key="sign-in" className="auth-card" onSubmit={handleSubmit(submit)} noValidate>
            <h1>Sign In</h1>
            <p>Signin and explore your PTC world</p>
            <FormFeedback feedback={feedback} />
            <label><span>Username or Email <em>*</em></span>
              <input autoComplete="username" {...register('username')} />
              {errors.username ? <small className="field-error">{errors.username.message}</small> : null}
            </label>
            <label><span>Password <em>*</em></span>
              <PasswordInput id="password" register={register} />
              {errors.password ? <small className="field-error">{errors.password.message}</small> : null}
            </label>
            <Button type="submit" className="auth-submit" busy={isSubmitting}>Sign In</Button>
            <div className="auth-divider"><span>or</span></div>
            <GoogleSignIn
              onCredential={(credential) => void submitGoogle(credential)}
              onError={(message) => setFeedback({ kind: 'error', message })}
            />
            {showResendVerification ? (
              <Button type="button" variant="outline" busy={resendingVerification} onClick={() => void resendVerification()}>
                Resend verification email
              </Button>
            ) : null}
            <button className="auth-inline-link" type="button" onClick={() => { setForgotOpen(true); setForgotFeedback(null); }}>
              Forgot your password?
            </button>
            <p className="auth-switch">Don't have an account <Link to="/user/register">Sign Up</Link></p>
          </form>
        )}
      </section>
      {forgotOpen ? (
        <Modal title="Reset password" onClose={() => setForgotOpen(false)}>
          <form className="stack-form" onSubmit={requestReset}>
            <p>Enter your email address to request password reset instructions.</p>
            <label><span>Email <em>*</em></span><input type="email" name="email" required autoComplete="email" /></label>
            <FormFeedback feedback={forgotFeedback} />
            <Button type="submit" busy={forgotBusy}>Request reset</Button>
          </form>
        </Modal>
      ) : null}
    </>
  );
}

export function RegisterPage() {
  const schema = z.object({
    firstName: z.string().min(1, 'Enter your first name.'),
    lastName: z.string().min(1, 'Enter your last name.'),
    email: z.string().email('Enter a valid email address.'),
    password: z.string().min(8, 'Use at least 8 characters.'),
    confirmPassword: z.string().min(1, 'Confirm your password.'),
  }).refine((value) => value.password === value.confirmPassword, {
    message: 'Passwords do not match.',
    path: ['confirmPassword'],
  });
  type RegisterValues = z.infer<typeof schema>;
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<RegisterValues>({
    resolver: zodResolver(schema),
  });
  const [feedback, setFeedback] = useState<{ kind: 'error' | 'success'; message: string } | null>(null);
  const [challengeRequired, setChallengeRequired] = useState(false);
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const auth = useAuth();
  const queryClient = useQueryClient();
  const challengeForm = useForm<{ otp: string }>({
    resolver: zodResolver(z.object({ otp: z.string().min(1, 'Enter your authenticator code.') })),
  });

  const submit = async (values: RegisterValues) => {
    setFeedback(null);
    try {
      await apiRequest('/auth/register/', {
        method: 'POST',
        body: JSON.stringify({
          first_name: values.firstName,
          last_name: values.lastName,
          email: values.email,
          password: values.password,
          referral_code: searchParams.get('ref') ?? '',
        }),
      });
      navigate('/user/login', { replace: true, state: { email: values.email, verificationNotice: true } });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    }
  };

  const submitGoogle = async (credential: string) => {
    setFeedback(null);
    try {
      const response = await apiRequest<{ user?: CurrentUser; two_factor_required: boolean }>('/auth/google/', {
        method: 'POST',
        body: JSON.stringify({ credential }),
      });
      if (response.two_factor_required) {
        setChallengeRequired(true);
        setFeedback({ kind: 'success', message: 'Enter the code from your authenticator app to finish signing in.' });
        return;
      }
      if (!response.user) throw new Error('The API did not return the signed-in account.');
      auth.setUser(response.user);
      await queryClient.invalidateQueries({ queryKey: authQueryKey });
      navigate('/user/dashboard', { replace: true });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    }
  };

  const submitChallenge = async ({ otp }: { otp: string }) => {
    setFeedback(null);
    try {
      const response = await apiRequest<{ user: CurrentUser }>('/auth/2fa/challenge/', {
        method: 'POST',
        body: JSON.stringify({ otp }),
      });
      auth.setUser(response.user);
      await queryClient.invalidateQueries({ queryKey: authQueryKey });
      navigate('/user/dashboard', { replace: true });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    }
  };

  return (
    <section className="auth-page">
      {challengeRequired ? (
        <form className="auth-card" onSubmit={challengeForm.handleSubmit(submitChallenge)} noValidate>
          <h1>Two-factor verification</h1>
          <p>Enter an authenticator code or a recovery code.</p>
          <FormFeedback feedback={feedback} />
          <label><span>Authentication code <em>*</em></span><input autoComplete="one-time-code" {...challengeForm.register('otp')} /></label>
          {challengeForm.formState.errors.otp ? <small className="field-error">{challengeForm.formState.errors.otp.message}</small> : null}
          <Button type="submit" className="auth-submit" busy={challengeForm.formState.isSubmitting}>Verify and sign in</Button>
        </form>
      ) : (
        <form className="auth-card auth-card--register" onSubmit={handleSubmit(submit)} noValidate>
          <h1>Sign Up</h1>
          <p>Signup and unlock your online earning! today</p>
          <FormFeedback feedback={feedback} />
          <div className="auth-fields-grid">
            <label><span>First Name <em>*</em></span><input autoComplete="given-name" {...register('firstName')} />{errors.firstName ? <small className="field-error">{errors.firstName.message}</small> : null}</label>
            <label><span>Last Name <em>*</em></span><input autoComplete="family-name" {...register('lastName')} />{errors.lastName ? <small className="field-error">{errors.lastName.message}</small> : null}</label>
            <label className="auth-field-wide"><span>E-Mail Address <em>*</em></span><input type="email" autoComplete="email" {...register('email')} />{errors.email ? <small className="field-error">{errors.email.message}</small> : null}</label>
            <label><span>Password <em>*</em></span><PasswordInput id="password" register={register} />{errors.password ? <small className="field-error">{errors.password.message}</small> : null}</label>
            <label><span>Confirm Password <em>*</em></span><PasswordInput id="confirmPassword" register={register} />{errors.confirmPassword ? <small className="field-error">{errors.confirmPassword.message}</small> : null}</label>
          </div>
          <Button type="submit" className="auth-submit" busy={isSubmitting}>Sign Up</Button>
          <div className="auth-divider"><span>or</span></div>
          <GoogleSignIn
            onCredential={(credential) => void submitGoogle(credential)}
            onError={(message) => setFeedback({ kind: 'error', message })}
          />
          <p className="auth-switch">Already have an account <Link to="/user/login">Sign In</Link></p>
        </form>
      )}
    </section>
  );
}

export function EmailVerificationPage() {
  const [searchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const uid = searchParams.get('verify_uid');
  const token = searchParams.get('verify_token');
  const [feedback, setFeedback] = useState<{ kind: 'error' | 'success'; message: string } | null>(null);
  const [verifying, setVerifying] = useState(true);

  useEffect(() => {
    if (!uid || !token) {
      setFeedback({ kind: 'error', message: 'This verification link is incomplete.' });
      setVerifying(false);
      return;
    }
    let active = true;
    void apiRequest('/auth/email-verification/confirm/', {
      method: 'POST',
      body: JSON.stringify({ uid, token }),
    })
      .then(() => {
      return Promise.all([
        queryClient.invalidateQueries({ queryKey: authQueryKey }),
        queryClient.invalidateQueries({ queryKey: ['profile', 'me'] }),
      ]);
      })
      .then(() => {
        if (active) setFeedback({ kind: 'success', message: 'Your email is verified. You can now request a withdrawal.' });
      })
      .catch((error: unknown) => {
        if (active) setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
      })
      .finally(() => {
        if (active) setVerifying(false);
      });
    return () => { active = false; };
  }, [queryClient, token, uid]);

  return (
    <section className="auth-page">
      <div className="auth-card">
        <h1>Verify your email</h1>
        {verifying ? <p role="status">Verifying your email address…</p> : null}
        <FormFeedback feedback={feedback} />
        {!verifying && feedback?.kind === 'success' ? <p className="auth-switch"><Link to="/user/withdraw">Continue to your account</Link></p> : null}
      </div>
    </section>
  );
}
