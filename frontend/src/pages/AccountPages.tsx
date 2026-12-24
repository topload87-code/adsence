import { useCallback, useEffect, useRef, useState } from 'react';
import type { FormEvent, ReactNode } from 'react';
import { useInfiniteQuery, useQuery, useQueryClient } from '@tanstack/react-query';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import {
  ArrowDownToLine,
  ArrowUpFromLine,
  BadgeDollarSign,
  BellRing,
  CalendarDays,
  Copy,
  CreditCard,
  FileChartColumn,
  Filter,
  Hand,
  MousePointer2,
  Plus,
  UsersRound,
} from 'lucide-react';
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { ApiTable } from '../components/ApiTable';
import type { ApiColumn } from '../components/ApiTable';
import { Button, EmptyState, Modal, Notice, PageTitle } from '../components/Primitives';
import { ApiError, apiRequest, getApiErrorMessage, withQuery, type ApiPage } from '../lib/api';
import { authQueryKey, useAuth } from '../lib/auth';
import { formatCurrency } from '../lib/money';
import { useCurrentSubscription, type PlanSubscription } from '../lib/subscriptions';
import { QRCodeSVG } from 'qrcode.react';

type Feedback = { kind: 'error' | 'success'; message: string } | null;
type Wallet = { id: string; currency: string; available: string; reserved: string; status: string };
type Deposit = { id: string; reference: string; provider: string; amount: string; currency: string; asset: string; network: string; wallet_address: string; transaction_hash: string; rejection_reason: string; status: string; created_at: string; settled_at: string | null };
type CryptoDepositOption = { asset: string; network: string; address: string; currency: string };
type CryptoDepositQuote = { asset: string; network: string; amount_usd: string; price_usd: string; crypto_amount: string; provider: string; quoted_at: string; expires_at: string };
type Withdrawal = { id: string; amount: string; fee_amount: string; net_amount: string; currency: string; network: string; payout_currency: string; payout_amount: string; status: string; rejection_reason: string; payout_reference: string; submitted_at: string; paid_at: string | null };
type Transaction = {
  id: string;
  journal_id: string;
  type: string;
  side: string;
  amount: string;
  currency: string;
  created_at: string;
  source_type: string;
  source_id: string;
  description: string;
  reference: string;
  admin_operation: string | null;
  admin_manual: boolean;
  external_payment: boolean | null;
  withdrawal_status: string | null;
};
type Commission = { id: string; source_type: string; commission_type: string; amount: string; currency: string; status: string; created_at: string; paid_at: string | null };
type Referral = { id: string; user_id: string; status: string; created_at: string };
type Advertisement = { id: string; title: string; description: string; destination_url: string; duration_seconds: number; budget: string; currency: string; is_platform_campaign: boolean; reward_per_view: string | null; max_impressions: number | null; max_spend?: string | null; unallocated_budget?: string | null; completed_impressions?: number; active_impressions?: number; remaining_impressions?: number | null; amount_spent?: string; remaining_budget?: string; review_reason?: string; status: string; created_at: string };
type AdvertisementBudgetQuote = { currency: string; requested_budget: string; reward_per_view: string; max_impressions: number; max_spend: string; unallocated_budget: string; quote_token: string };
type PtcAccess = { mode: 'free' | 'plan' | 'plan_required'; daily_limit: number | null; completed_today: number; remaining_today: number; free_views_remaining: number; requires_plan: boolean; active_view: boolean };
type PtcClick = { id: string; advertisement_id: string; advertisement_title: string; status: string; reward_amount: string | null; currency: string; started_at: string; completed_at: string | null };
type Ticket = { id: string; subject: string; status: string; priority: string; created_at: string; updated_at: string; closed_at: string | null; messages?: TicketMessage[] };
type TicketMessage = { id: string; sender_id: string; message: string; created_at: string; attachments: unknown[] };
type ClickSession = { id: string; advertisement_id: string; claim_token: string; started_at: string; duration_seconds: number };

const PAGE_SIZE = 10;
const PTC_RETURN_GRACE_SECONDS = 10;

function getClickSecondsRemaining(session: ClickSession, elapsedViewingMs: number): number {
  const remainingMs = session.duration_seconds * 1000 - elapsedViewingMs;
  return Math.max(0, Math.ceil(remainingMs / 1000));
}

function useApiPage<T>(
  key: string,
  path: string,
  page: number,
  params: Record<string, string | number | undefined> = {},
  options: { refetchInterval?: number } = {},
) {
  return useQuery<ApiPage<T>, Error>({
    queryKey: [key, page, params],
    queryFn: () => apiRequest<ApiPage<T>>(withQuery(path, { page, page_size: PAGE_SIZE, ...params })),
    ...options,
  });
}

function FeedbackMessage({ feedback }: { feedback: Feedback }) {
  return feedback ? <Notice kind={feedback.kind}>{feedback.message}</Notice> : null;
}

function QueryError({ error }: { error: unknown }) {
  return <Notice kind="error">{getApiErrorMessage(error)}</Notice>;
}

function DateLabel({ value }: { value: string | null | undefined }) {
  return <time dateTime={value ?? undefined}>{value ? new Date(value).toLocaleString() : '—'}</time>;
}

function FilterPanel({ children, onSubmit, className = '' }: { children: ReactNode; onSubmit?: () => void; className?: string }) {
  return <form className={`filter-panel ${className}`} onSubmit={(event) => { event.preventDefault(); onSubmit?.(); }}>{children}</form>;
}

function useWallets() {
  return useQuery({ queryKey: ['wallets', 'me'], queryFn: () => apiRequest<Wallet[]>('/wallets/') });
}

function decimalShortfall(required: string, available: string): string | undefined {
  const amounts = [required, available].map((amount) => {
    const [whole, fraction = ''] = amount.split('.');
    return /^\d+$/.test(whole) && /^\d*$/.test(fraction) ? { whole, fraction } : null;
  });
  if (!amounts[0] || !amounts[1]) return undefined;

  const precision = Math.max(amounts[0].fraction.length, amounts[1].fraction.length);
  const scale = 10n ** BigInt(precision);
  const toUnits = ({ whole, fraction }: { whole: string; fraction: string }) => (
    BigInt(whole) * scale + BigInt(fraction.padEnd(precision, '0') || '0')
  );
  const difference = toUnits(amounts[0]) - toUnits(amounts[1]);
  if (difference <= 0n) return '0';

  const whole = (difference / scale).toString();
  const fraction = (difference % scale).toString().padStart(precision, '0').replace(/0+$/, '');
  return fraction ? `${whole}.${fraction}` : whole;
}

function advertisementSubmitError(
  error: unknown,
  values: { budget: string; currency: string },
  wallets: Wallet[] | undefined,
): string {
  if (!(error instanceof ApiError) || error.code !== 'insufficient_funds') {
    return getApiErrorMessage(error);
  }

  const wallet = wallets?.find((item) => item.currency === values.currency);
  const available = wallet?.available ?? (wallets ? '0' : undefined);
  const shortfall = available === undefined ? undefined : decimalShortfall(values.budget, available);
  const details = available === undefined
    ? ' The current available balance could not be loaded.'
    : ` Available: ${formatCurrency(available, values.currency)}.${shortfall ? ` Shortfall: ${formatCurrency(shortfall, values.currency)}.` : ''}`;
  return `Insufficient available balance to reserve this campaign. Required: ${formatCurrency(values.budget, values.currency)}.${details} Add funds or lower the budget.`;
}

export function DashboardPage() {
  const { user } = useAuth();
  const wallets = useWallets();
  const currentSubscriptionQuery = useCurrentSubscription(user?.id);
  const clicks = useApiPage<PtcClick>('ptc-clicks', '/ptc/clicks/', 1);
  const completedClicks = useApiPage<PtcClick>('ptc-clicks-completed', '/ptc/clicks/', 1, { status: 'completed' });
  const clicksToday = useApiPage<PtcClick>('ptc-clicks-today', '/ptc/clicks/', 1, { completed_today: 'true' });
  const ads = useApiPage<Advertisement>('my-ads', '/ptc/advertisements/mine/', 1);
  const referrals = useApiPage<Referral>('referrals', '/referrals/', 1);
  const pendingCommissions = useApiPage<Commission>('pending-commissions', '/commissions/', 1, { status: 'pending' });
  const planHistory = useApiPage<PlanSubscription>(
    'subscription-history',
    '/subscriptions/',
    1,
    {},
    { refetchInterval: 60_000 },
  );
  const error = wallets.error ?? clicks.error ?? completedClicks.error ?? clicksToday.error ?? ads.error ?? referrals.error ?? pendingCommissions.error ?? currentSubscriptionQuery.error ?? planHistory.error;
  const loading = wallets.isLoading || clicks.isLoading || completedClicks.isLoading || clicksToday.isLoading || ads.isLoading || referrals.isLoading || pendingCommissions.isLoading || currentSubscriptionQuery.isLoading || planHistory.isLoading;
  const currentSubscription = currentSubscriptionQuery.data
    ?? planHistory.data?.results[0];
  const stats = [
    { title: 'Available Balance', value: wallets.data?.length ? wallets.data.map((wallet) => formatCurrency(wallet.available, wallet.currency)).join(' · ') : '—', icon: CreditCard, className: 'stat-credit' },
    { title: 'Reserved Balance', value: wallets.data?.length ? wallets.data.map((wallet) => formatCurrency(wallet.reserved, wallet.currency)).join(' · ') : '—', icon: ArrowDownToLine, className: 'stat-withdraw' },
    { title: 'My Plan', value: currentSubscriptionQuery.data?.plan.name ?? currentSubscriptionQuery.data?.plan.code ?? 'No active plan', icon: FileChartColumn, className: 'stat-plan' },
    { title: 'Completed Clicks', value: completedClicks.data?.count.toLocaleString() ?? '—', icon: MousePointer2, className: 'stat-clicks' },
    { title: 'Clicks Today', value: clicksToday.data?.count.toLocaleString() ?? '—', icon: Hand, className: 'stat-today' },
    { title: 'Ads Owned', value: ads.data?.count.toLocaleString() ?? '—', icon: BadgeDollarSign, className: 'stat-ads' },
    { title: 'Referral Members', value: referrals.data?.count.toLocaleString() ?? '—', icon: UsersRound, className: 'stat-referral' },
    { title: 'Pending Commissions', value: pendingCommissions.data?.count.toLocaleString() ?? '—', icon: BellRing, className: 'stat-remain' },
    { title: 'Next Reminder', value: '—', icon: CalendarDays, className: 'stat-reminder' },
  ];
  return (
    <div className="account-page dashboard-page">
      <PageTitle subtitle={user ? `Welcome back, ${user.first_name}. Account information below is loaded from your secure session.` : undefined}>Your account overview</PageTitle>
      {loading ? <p role="status">Loading your account data…</p> : null}
      {error ? <QueryError error={error} /> : null}
      <div className="dashboard-stat-grid">
        {stats.map(({ title, value, icon: Icon, className }) => (
          <article className={`dashboard-stat-card ${className}`} key={title}>
            <Icon aria-hidden size={42} strokeWidth={1.7} />
            <div><p>{title}</p><strong>{value}</strong></div>
          </article>
        ))}
      </div>
      {!loading && wallets.data?.length === 0 ? <EmptyState title="No wallets yet" description="A wallet is created when a supported currency operation is completed." /> : null}
      <section className="chart-card my-plan-card" id="my-plan">
        <div className="my-plan-heading">
          <div>
            <p className="eyebrow">Subscription</p>
            <h2>My Plan</h2>
          </div>
          {currentSubscription ? (
            <span className={`plan-status plan-status--${currentSubscription.status}`}>
              {currentSubscription.status === 'active'
                ? 'Active'
                : currentSubscription.status === 'pending'
                  ? 'Pending activation'
                  : currentSubscription.status === 'expired'
                    ? 'Expired'
                    : 'Cancelled'}
            </span>
          ) : null}
        </div>
        {currentSubscription ? (
          <>
            <h3 className="my-plan-name">{currentSubscription.plan.name ?? currentSubscription.plan.code ?? 'Plan'}</h3>
            <dl className="my-plan-dates">
              <div><dt>Purchased</dt><dd><DateLabel value={currentSubscription.purchased_at} /></dd></div>
              <div><dt>Billing period</dt><dd>{currentSubscription.billing_period_label ?? 'Existing subscription'}</dd></div>
              <div><dt>Starts</dt><dd><DateLabel value={currentSubscription.starts_at} /></dd></div>
              <div><dt>Expires</dt><dd><DateLabel value={currentSubscription.ends_at} /></dd></div>
              <div><dt>Days remaining</dt><dd>{currentSubscription.days_remaining ?? 'No expiry'}</dd></div>
            </dl>
            {currentSubscription.validity_remaining_percent != null ? (
              <div className="my-plan-progress">
                <div><span>Validity remaining</span><strong>{currentSubscription.validity_remaining_percent}%</strong></div>
                <progress value={currentSubscription.validity_remaining_percent} max={100} aria-label="Subscription validity remaining" />
              </div>
            ) : null}
            {currentSubscription.daily_usage ? (
              <p className="my-plan-usage">
                Daily views: {currentSubscription.daily_usage.used} of {currentSubscription.daily_usage.allowed} used
                ({currentSubscription.daily_usage.remaining} remaining).
              </p>
            ) : null}
            {currentSubscription.status === 'expired' || currentSubscription.status === 'cancelled' ? (
              <Link className="button button--solid" to="/plans">View available plans</Link>
            ) : null}
            {currentSubscription.plan.features && Object.keys(currentSubscription.plan.features).length ? (
              <ul className="my-plan-features">
                {Object.entries(currentSubscription.plan.features)
                  .filter(([key]) => key !== 'billing_mode' && key !== 'duration_days')
                  .map(([key, value]) => (
                    <li key={key}>
                      <strong>{key.replaceAll('_', ' ')}:</strong> {String(value)}
                    </li>
                  ))}
              </ul>
            ) : null}
          </>
        ) : !loading && !error ? (
          <div className="my-plan-empty">
            <EmptyState title="No active plan" description="Choose a plan to unlock plan benefits and view its progress here." />
            <Link className="button button--solid" to="/plans">View available plans</Link>
          </div>
        ) : null}
      </section>
      <section className="chart-card">
        <h2>Recent PTC clicks</h2>
        {clicks.data?.results.length ? (
          <div className="table-scroll"><table className="data-table">
            <thead><tr><th>Advertisement</th><th>Status</th><th>Reward</th><th>Started</th></tr></thead>
            <tbody>{clicks.data.results.slice(0, 5).map((click) => <tr key={click.id}><td>{click.advertisement_title}</td><td>{click.status}</td><td>{click.reward_amount ? formatCurrency(click.reward_amount, click.currency) : '—'}</td><td><DateLabel value={click.started_at} /></td></tr>)}</tbody>
          </table></div>
        ) : !loading && !error ? <EmptyState title="No click activity" description="Completed advertisement views will appear here." /> : null}
      </section>
      <section className="chart-card">
        <h2>Plan history</h2>
        {planHistory.data?.results.length ? (
          <div className="table-scroll"><table className="data-table">
            <thead><tr><th>Plan</th><th>Activation</th><th>Status</th><th>Starts</th><th>Ends</th><th>Reason</th></tr></thead>
            <tbody>{planHistory.data.results.map((item) => (
              <tr key={item.id}>
                <td>{item.plan.name ?? item.plan.code ?? '—'}</td>
                <td>{item.activation_type === 'admin_grant' ? 'Gifted by Admin' : item.activation_type === 'purchased' ? 'Purchased' : 'Legacy activation'}</td>
                <td>{item.status === 'active' ? 'Active' : item.status === 'pending' ? 'Pending activation' : item.status === 'expired' ? 'Expired' : 'Cancelled'}</td>
                <td><DateLabel value={item.starts_at} /></td>
                <td><DateLabel value={item.ends_at} /></td>
                <td>{item.grant_reason || '—'}</td>
              </tr>
            ))}</tbody>
          </table></div>
        ) : !loading && !error ? <EmptyState title="No plan history" /> : null}
      </section>
    </div>
  );
}

export function DepositPage() {
  const [step, setStep] = useState<'amount' | 'address' | 'transaction'>('amount');
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const planPurchaseState = location.state && typeof location.state === 'object'
    ? (location.state as { planPurchase?: unknown }).planPurchase
    : null;
  const planPurchase = planPurchaseState && typeof planPurchaseState === 'object'
    ? planPurchaseState as Record<string, unknown>
    : null;
  const planPurchaseRequired = typeof planPurchase?.requiredAmount === 'string'
    ? planPurchase.requiredAmount
    : '';
  const planPurchaseAvailable = typeof planPurchase?.availableAmount === 'string'
    ? planPurchase.availableAmount
    : '';
  const planPurchaseDeposit = typeof planPurchase?.depositAmount === 'string'
    ? planPurchase.depositAmount
    : '';
  const planPurchaseCurrency = typeof planPurchase?.currency === 'string'
    ? planPurchase.currency
    : 'USD';
  const useDepositedBalance = planPurchase?.useDepositedBalance === true;
  const requestedDepositAmount = searchParams.get('amount') ?? '';
  const [amount, setAmount] = useState(
    /^\d+(\.\d{1,2})?$/.test(requestedDepositAmount) && !/^0*\.?0*$/.test(requestedDepositAmount)
      ? requestedDepositAmount
      : '',
  );
  const [debouncedAmount, setDebouncedAmount] = useState(amount);
  const [selectedOptionKey, setSelectedOptionKey] = useState('');
  const [transactionHash, setTransactionHash] = useState('');
  const [quoteNow, setQuoteNow] = useState(Date.now());
  const [frozenQuote, setFrozenQuote] = useState<CryptoDepositQuote | null>(null);
  const [feedback, setFeedback] = useState<Feedback>(null);
  const feedbackRef = useRef<HTMLDivElement>(null);
  const [submitting, setSubmitting] = useState(false);
  const [depositResult, setDepositResult] = useState<{ id: string; reference: string; status: string } | null>(null);
  const options = useQuery({
    queryKey: ['deposit-options'],
    queryFn: () => apiRequest<{ results: CryptoDepositOption[] }>('/deposits/options/'),
  });
  const queryClient = useQueryClient();
  const availableOptions = options.data?.results ?? [];
  const selectedOption = availableOptions.find((item) => `${item.asset}:${item.network}` === selectedOptionKey) ?? availableOptions[0];
  const amountIsValid = /^\d+(\.\d{1,2})?$/.test(amount) && !/^0*\.?0*$/.test(amount);
  const quoteQuery = useQuery({
    queryKey: ['deposit-quote', selectedOption?.asset ?? '', selectedOption?.network ?? '', debouncedAmount],
    queryFn: () => {
      if (!selectedOption) throw new Error('Choose a cryptocurrency network to request a quote.');
      return apiRequest<CryptoDepositQuote>(withQuery('/deposits/quote/', {
        asset: selectedOption.asset,
        network: selectedOption.network,
        amount: debouncedAmount,
      }));
    },
    enabled: step !== 'transaction' && amountIsValid && amount === debouncedAmount && Boolean(selectedOption),
    staleTime: 10 * 60 * 1000,
    refetchOnWindowFocus: false,
    refetchInterval: (query) => {
      if (step === 'transaction') return false;
      const expiresAt = query.state.data?.expires_at;
      if (!expiresAt) return false;
      const remaining = Date.parse(expiresAt) - Date.now();
      return remaining > 0 ? Math.max(1000, remaining) : 60 * 1000;
    },
    refetchIntervalInBackground: true,
  });
  const quoteMatchesCurrentInput = amount === debouncedAmount && amountIsValid;
  const currentQuote = quoteMatchesCurrentInput ? quoteQuery.data : undefined;
  const quoteIsCurrent = Boolean(currentQuote && Date.parse(currentQuote.expires_at) > quoteNow);
  const quoteLoading = step === 'amount'
    && amountIsValid
    && Boolean(selectedOption)
    && !quoteQuery.isError
    && (!quoteMatchesCurrentInput || quoteQuery.isFetching || !quoteIsCurrent);
  const displayedQuote = frozenQuote ?? currentQuote;
  const quoteSecondsRemaining = currentQuote
    ? Math.max(0, Math.ceil((Date.parse(currentQuote.expires_at) - quoteNow) / 1000))
    : 0;
  const quoteCountdown = `${Math.floor(quoteSecondsRemaining / 60)}:${String(quoteSecondsRemaining % 60).padStart(2, '0')}`;

  useEffect(() => {
    if (!feedback) return;
    feedbackRef.current?.scrollIntoView({
      behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
      block: 'center',
    });
  }, [feedback]);

  useEffect(() => {
    if (!selectedOptionKey && availableOptions.length) {
      setSelectedOptionKey(`${availableOptions[0].asset}:${availableOptions[0].network}`);
    }
  }, [availableOptions, selectedOptionKey]);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedAmount(amount), 350);
    return () => window.clearTimeout(timer);
  }, [amount]);

  useEffect(() => {
    if (step === 'transaction') return;
    const timer = window.setInterval(() => setQuoteNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [step]);

  const copyAddress = async () => {
    if (!selectedOption) return;
    try {
      await navigator.clipboard.writeText(selectedOption.address);
      setFeedback({ kind: 'success', message: `${selectedOption.asset} address copied.` });
    } catch {
      setFeedback({ kind: 'error', message: 'Could not copy the address. Please select and copy it manually.' });
    }
  };

  const submitCryptoDeposit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedOption) return;
    setFeedback(null);
    setSubmitting(true);
    try {
      const response = await apiRequest<{ id: string; reference: string; status: string }>('/deposits/', {
        method: 'POST',
        headers: { 'Idempotency-Key': crypto.randomUUID() },
        body: JSON.stringify({
          method: 'crypto',
          amount,
          currency: 'USD',
          asset: selectedOption.asset,
          network: selectedOption.network,
          transaction_hash: transactionHash.trim(),
        }),
      });
      setDepositResult(response);
      setFeedback({ kind: 'success', message: 'Deposit request submitted for manual review. Your balance has not changed.' });
      await queryClient.invalidateQueries({ queryKey: ['deposits'] });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="account-page financial-page">
      <PageTitle
        subtitle="Choose an enabled cryptocurrency, send it to the displayed address, then submit the transaction for review."
        action={<Link className="button button--outline" to="/user/deposit/history"><FileChartColumn size={17} /> Deposit history</Link>}
      >
        Deposit funds
      </PageTitle>
      {planPurchaseRequired && planPurchaseAvailable && planPurchaseDeposit ? (
        <Notice kind="info">
          {useDepositedBalance
            ? `This plan costs ${formatCurrency(planPurchaseRequired, planPurchaseCurrency)}. Your deposited wallet balance of ${formatCurrency(planPurchaseAvailable, planPurchaseCurrency)} will be applied after the full payment is available; please deposit the remaining ${formatCurrency(planPurchaseDeposit, planPurchaseCurrency)}.`
            : `You chose not to use your deposited wallet balance. Please deposit the full plan price of ${formatCurrency(planPurchaseDeposit, planPurchaseCurrency)}.`}
          {' '}Earnings and rewards will not be used. After your deposit is approved, return to Plans to confirm the purchase.
        </Notice>
      ) : null}
      <section className="deposit-workflow" aria-label="Cryptocurrency deposit">
        <ol className="deposit-progress" aria-label="Deposit steps">
          <li className={step === 'amount' ? 'is-current' : 'is-complete'}><span>1</span><strong>Amount &amp; network</strong></li>
          <li className={step === 'address' ? 'is-current' : step === 'transaction' || depositResult ? 'is-complete' : ''}><span>2</span><strong>Send crypto</strong></li>
          <li className={step === 'transaction' || depositResult ? 'is-current' : ''}><span>3</span><strong>Submit transaction</strong></li>
        </ol>
        {amountIsValid && selectedOption ? (
          <section className="deposit-quote-summary" aria-label="Live crypto estimate" aria-live="polite">
            <div className="deposit-quote-heading">
              <div>
                <h2>Estimated amount to send</h2>
                {displayedQuote ? (
                  <p><strong>{displayedQuote.crypto_amount} {displayedQuote.asset}</strong><span> for {formatCurrency(displayedQuote.amount_usd, 'USD')}</span></p>
                ) : (
                  <p>{amount === debouncedAmount ? 'Loading current estimate…' : 'Updating estimate…'}</p>
                )}
              </div>
              {currentQuote && step !== 'transaction' ? (
                <span className={`deposit-quote-countdown ${quoteSecondsRemaining === 0 ? 'is-expired' : ''}`}>
                  {quoteSecondsRemaining === 0
                    ? quoteQuery.isError ? 'Rate expired' : 'Refreshing rate'
                    : `${quoteCountdown} remaining`}
                </span>
              ) : frozenQuote ? <span className="deposit-quote-countdown">Estimate captured</span> : null}
            </div>
            {displayedQuote ? (
              <p className="deposit-quote-rate">
                1 {displayedQuote.asset} ≈ {formatCurrency(displayedQuote.price_usd, 'USD')} · Estimate only; the rate is not locked.
              </p>
            ) : null}
            {quoteQuery.isError && quoteMatchesCurrentInput ? (
              <div className="deposit-quote-error">
                <QueryError error={quoteQuery.error} />
                <Button type="button" variant="outline" onClick={() => { void quoteQuery.refetch(); }}>Retry estimate</Button>
              </div>
            ) : null}
            <small>
              {step === 'transaction'
                ? 'This estimate was captured when you confirmed the transfer. It is not a locked rate; staff must verify the transaction before your balance is credited.'
                : 'Send the displayed amount before the 10-minute timer expires. This is only an estimate; staff must verify the transaction before your balance is credited.'}
            </small>
          </section>
        ) : null}
        {step === 'amount' ? (
          <form className="crypto-deposit-start" onSubmit={(event) => { event.preventDefault(); setFeedback(null); setStep('address'); }}>
            <div className="deposit-section-heading">
              <div>
                <h2>Start a deposit</h2>
                <p>Choose an amount and one of the configured wallet networks.</p>
              </div>
              <span className="deposit-currency-tag">Credit currency · USD</span>
            </div>
            {amount === requestedDepositAmount && requestedDepositAmount && !planPurchaseRequired ? (
              <Notice>
                Your plan purchase is short by {formatCurrency(requestedDepositAmount, 'USD')}. Request a deposit for this amount; after staff review credits it, return to Plans and confirm the purchase.
              </Notice>
            ) : null}
            <label htmlFor="deposit-amount">Deposit amount (USD)</label>
            <div className="deposit-amount-field">
              <span aria-hidden="true">$</span>
              <input id="deposit-amount" inputMode="decimal" value={amount} onChange={(event) => setAmount(event.target.value)} placeholder="0.00" required aria-describedby="deposit-amount-hint" />
            </div>
            <small id="deposit-amount-hint">Enter the USD value you want credited, up to 2 decimal places.</small>
            {amount && !amountIsValid ? <small className="field-error">Enter a positive amount with up to 2 decimal places.</small> : null}
            {quoteLoading ? <small className="deposit-quote-loading-hint" role="status">Getting the latest exchange rate. This can take a few seconds while the price provider responds.</small> : null}
            <fieldset className="deposit-network-fieldset" disabled={options.isLoading || options.isError || !availableOptions.length}>
              <legend>Choose a coin and network</legend>
              {options.isLoading ? <p role="status">Loading available networks…</p> : null}
              {options.isError ? <QueryError error={options.error} /> : null}
              {!options.isLoading && !options.isError && !availableOptions.length ? (
                <Notice kind="error">No cryptocurrency deposit networks are configured. Do not send funds until a network and receiving address are available.</Notice>
              ) : null}
              {availableOptions.length ? (
                <div className="deposit-network-options">
                  {availableOptions.map((option) => {
                    const optionKey = `${option.asset}:${option.network}`;
                    const isSelected = selectedOption?.asset === option.asset && selectedOption.network === option.network;
                    return (
                      <button
                        key={optionKey}
                        type="button"
                        className={`deposit-network-option ${isSelected ? 'is-selected' : ''}`}
                        aria-pressed={isSelected}
                        onClick={() => setSelectedOptionKey(optionKey)}
                      >
                        <span className={`deposit-asset-mark deposit-asset-mark--${option.asset.toLowerCase()}`}>{option.asset}</span>
                        <span className="deposit-network-copy"><strong>{option.asset}</strong><small>{option.network}</small></span>
                        <span className="deposit-network-credit">USD credit</span>
                      </button>
                    );
                  })}
                </div>
              ) : null}
            </fieldset>
            <Notice>Deposits are credited in USD only after staff review. Your balance does not change when you submit a request.</Notice>
            <div className="deposit-form-actions">
              <Button
                type="submit"
                busy={quoteLoading}
                aria-busy={quoteLoading}
                className={quoteLoading ? 'deposit-quote-loading' : ''}
                disabled={!amountIsValid || !selectedOption || !quoteIsCurrent || options.isLoading || options.isError}
              >
                {quoteLoading ? 'Getting rate…' : 'Continue'}
              </Button>
            </div>
            <div ref={feedbackRef}><FeedbackMessage feedback={feedback} /></div>
          </form>
        ) : selectedOption ? (
          <div className="crypto-deposit-details">
            <div className="crypto-qr">
              <QRCodeSVG value={selectedOption.address} size={192} title={`${selectedOption.asset} ${selectedOption.network} deposit address`} />
              <span>Scan to copy the wallet address</span>
            </div>
            <div className="crypto-address-panel">
              <div className="crypto-heading">
                <div>
                  <p className="deposit-step-label">{step === 'address' ? 'STEP 2 · SEND CRYPTO' : 'STEP 3 · VERIFY PAYMENT'}</p>
                  <h2>Send {selectedOption.asset} on {selectedOption.network}</h2>
                  <p>Requested credit: <strong>{formatCurrency(amount, 'USD')}</strong></p>
                </div>
                <span className="deposit-method-status">Manual review</span>
              </div>
              <div className="deposit-address-block">
                <label className="crypto-address-label" htmlFor="deposit-wallet-address">Deposit address</label>
                <code className="crypto-address" id="deposit-wallet-address">{selectedOption.address}</code>
                <Button type="button" variant="outline" className="crypto-copy-button" onClick={() => { void copyAddress(); }}>
                  <Copy size={17} /> Copy address
                </Button>
              </div>
              <Notice kind="error" className="crypto-warning">
                Send only {selectedOption.asset} over {selectedOption.network}. Sending another asset or using the wrong network may permanently lose your funds.
              </Notice>
              <div className="deposit-action-row">
                <Button type="button" variant="outline" disabled={submitting} onClick={() => { setFeedback(null); if (step === 'transaction') setFrozenQuote(null); setStep(step === 'address' ? 'amount' : 'address'); }}>
                  Back
                </Button>
                {step === 'address' ? (
                  <Button
                    type="button"
                    disabled={!quoteIsCurrent}
                    onClick={() => {
                      if (!currentQuote || !quoteIsCurrent) return;
                      setFeedback(null);
                      setFrozenQuote(currentQuote);
                      setStep('transaction');
                    }}
                  >
                    I have sent it
                  </Button>
                ) : null}
              </div>
              {step === 'transaction' ? (
                <form className="crypto-tx-form" onSubmit={submitCryptoDeposit}>
                  <label htmlFor="deposit-transaction-hash">Transaction ID / TxHash</label>
                  <input id="deposit-transaction-hash" value={transactionHash} onChange={(event) => setTransactionHash(event.target.value)} autoComplete="off" minLength={16} maxLength={200} required />
                  <p>Paste the transaction ID from your wallet. Our team will verify it before USD is added to your balance.</p>
                  <Button type="submit" className="wide-button" busy={submitting}>Submit for review</Button>
                </form>
              ) : null}
              <div ref={feedbackRef}><FeedbackMessage feedback={feedback} /></div>
              {depositResult ? <Notice kind="success">Request {depositResult.reference} · Status: {depositResult.status}. <Link to="/user/deposit/history">View deposit history</Link></Notice> : null}
            </div>
          </div>
        ) : (
          <div className="crypto-deposit-start">
            <Notice kind="error">The selected deposit network is no longer available. Go back and choose a configured network.</Notice>
            <Button type="button" variant="outline" onClick={() => setStep('amount')}>Back to deposit options</Button>
          </div>
        )}
      </section>
    </div>
  );
}

export function DepositHistoryPage() {
  const [page, setPage] = useState(1);
  const query = useApiPage<Deposit>('deposits', '/deposits/', page);
  const columns: ApiColumn<Deposit>[] = [
    { key: 'reference', label: 'Reference', render: (item) => item.reference },
    { key: 'provider', label: 'Provider', render: (item) => item.provider },
    { key: 'asset', label: 'Asset / network', render: (item) => item.asset ? `${item.asset} · ${item.network}` : '—' },
    { key: 'date', label: 'Initiated', render: (item) => <DateLabel value={item.created_at} /> },
    { key: 'amount', label: 'Amount', render: (item) => formatCurrency(item.amount, item.currency) },
    { key: 'transaction', label: 'Transaction ID', render: (item) => item.transaction_hash || '—' },
    { key: 'status', label: 'Status', render: (item) => item.status },
    { key: 'rejection', label: 'Review note', render: (item) => item.rejection_reason || '—' },
    { key: 'settled', label: 'Settled', render: (item) => <DateLabel value={item.settled_at} /> },
  ];
  return <div className="account-page"><PageTitle>Deposit history</PageTitle><ApiTable query={query} columns={columns} page={page} onPageChange={setPage} rowKey={(item) => item.id} emptyTitle="No deposit requests" /></div>;
}

export function WithdrawPage() {
  const schema = z.object({
    amount: z.string().regex(/^\d+(\.\d{1,2})?$/, 'Enter a positive USD amount with up to 2 decimal places.').refine((value) => /^0*\.?0*$/.test(value) === false, 'Amount must be greater than zero.'),
    method: z.string().min(1, 'Choose a withdrawal method.'),
    payout_destination: z.string().trim().min(1, 'Enter your payout destination.').max(500),
  });
  type Values = z.infer<typeof schema>;
  type WithdrawalMethod = { code: string; label: string; asset: string; network: string; destination_label: string };
  type WithdrawalQuote = {
    method: string;
    amount: string;
    fee_amount: string;
    net_amount: string;
    minimum: string;
    maximum: string;
    payout_currency: string;
    payout_amount: string;
    exchange_rate: string;
    units_per_usd: string;
    network: string;
    destination_label: string;
  };
  const { register, handleSubmit, watch, setValue, formState: { errors, isSubmitting } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { amount: '', method: 'paypal', payout_destination: '' },
  });
  const { user } = useAuth();
  const wallets = useWallets();
  const options = useQuery({
    queryKey: ['withdrawal-options'],
    queryFn: () => apiRequest<{ currencies: { code: string; network: string }[]; methods: WithdrawalMethod[] }>('/withdrawals/options/'),
  });
  const selectedMethodCode = watch('method');
  const amount = watch('amount') ?? '';
  const amountIsValid = /^\d+(\.\d{1,2})?$/.test(amount) && !/^0*\.?0*$/.test(amount);
  const methods = options.data?.methods ?? [];
  const selectedMethod = methods.find((item) => item.code === selectedMethodCode) ?? methods[0];
  const [debouncedAmount, setDebouncedAmount] = useState(amount);
  const quoteQuery = useQuery({
    queryKey: ['withdrawal-quote', selectedMethod?.code ?? '', debouncedAmount],
    queryFn: () => apiRequest<WithdrawalQuote>(withQuery('/withdrawals/quote/', {
      method: selectedMethod?.code,
      amount: debouncedAmount,
    })),
    enabled: Boolean(selectedMethod) && amountIsValid && amount === debouncedAmount,
    staleTime: 30 * 1000,
    refetchOnWindowFocus: false,
  });
  const quoteIsCurrent = amountIsValid && amount === debouncedAmount && Boolean(quoteQuery.data);
  const quoteLoading = Boolean(selectedMethod && amountIsValid && (!quoteIsCurrent || quoteQuery.isFetching) && !quoteQuery.isError);
  const usdWallet = wallets.data?.find((wallet) => wallet.currency === 'USD');
  const queryClient = useQueryClient();
  const [feedback, setFeedback] = useState<Feedback>(null);
  const [result, setResult] = useState<{
    id: string;
    status: string;
    amount: string;
    fee_amount: string;
    net_amount: string;
    currency: string;
    network: string;
    payout_currency: string;
    payout_amount: string;
  } | null>(null);
  const [resendingVerification, setResendingVerification] = useState(false);
  const [verificationRequired, setVerificationRequired] = useState(false);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedAmount(amount), 350);
    return () => window.clearTimeout(timer);
  }, [amount]);

  useEffect(() => {
    if (methods.length && !methods.some((item) => item.code === selectedMethodCode)) {
      setValue('method', methods[0].code);
    }
  }, [methods, selectedMethodCode, setValue]);

  const resendVerification = async () => {
    if (!user) return;
    setFeedback(null);
    setResendingVerification(true);
    try {
      await apiRequest('/auth/email-verification/', {
        method: 'POST',
        body: JSON.stringify({ email: user.email }),
      });
      setFeedback({ kind: 'success', message: 'If your account needs verification, a verification link has been sent to your email.' });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setResendingVerification(false);
    }
  };
  const submit = async (values: Values) => {
    setFeedback(null);
    setResult(null);
    setVerificationRequired(false);
    try {
      const response = await apiRequest<NonNullable<typeof result>>('/withdrawals/', {
        method: 'POST',
        headers: { 'Idempotency-Key': crypto.randomUUID() },
        body: JSON.stringify({ ...values, method: selectedMethod?.code }),
      });
      setResult(response);
      setFeedback({ kind: 'success', message: 'Withdrawal request recorded for manual review. No payout was sent automatically.' });
      await wallets.refetch();
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
      if (error instanceof ApiError && error.status === 403 && error.code === 'permission_denied') {
        try {
          const response = await apiRequest<{ user: NonNullable<typeof user> }>('/auth/me/');
          queryClient.setQueryData(authQueryKey, response.user);
          setVerificationRequired(!response.user.email_verified);
        } catch (refreshError) {
          setFeedback({ kind: 'error', message: getApiErrorMessage(refreshError) });
        }
      }
    }
  };
  return (
    <div className="account-page financial-page">
      <div className="financial-banner">Withdraw</div>
      <p className="policy-footnote">To withdraw, verify your email, have enough available balance for the requested amount, buy at least one plan, wait 20 full days after your first successful plan purchase, and request at least $100 USD equivalent. Funds are reserved only after all checks pass; payouts are processed manually.</p>
      {wallets.isError ? <QueryError error={wallets.error} /> : null}
      <form className="financial-grid withdrawal-grid" onSubmit={handleSubmit(submit)} noValidate>
        <section className="method-card withdrawal-method" aria-label="Withdrawal methods">
          {options.isLoading ? <p role="status">Loading withdrawal methods…</p> : null}
          {options.isError ? <QueryError error={options.error} /> : null}
          {methods.map((method) => (
            <label className={`method-option ${selectedMethod?.code === method.code ? 'is-selected' : ''}`} key={method.code}>
              <input type="radio" value={method.code} {...register('method')} />
              <span>{method.label}</span>
              <strong className={`method-mark method-mark--${method.code.split('-')[0]}`}>{method.asset === 'USD' ? method.label.toUpperCase() : method.asset}</strong>
            </label>
          ))}
          {!options.isLoading && !options.isError && !methods.length ? <Notice kind="error">No payout methods are available. Please contact support.</Notice> : null}
          <div className="withdrawal-balance">
            <span>Available USD balance</span>
            <strong>{usdWallet ? formatCurrency(usdWallet.available, 'USD') : wallets.isLoading ? 'Loading…' : formatCurrency('0', 'USD')}</strong>
          </div>
          {wallets.data && !usdWallet ? <p className="withdrawal-helper">A USD wallet balance is required for these payout methods.</p> : null}
        </section>
        <section className="financial-summary withdrawal-summary">
          <label className="amount-field">Amount
            <span className="amount-input"><span>$</span><input inputMode="decimal" placeholder="0.00" {...register('amount')} /></span>
          </label>
          {errors.amount ? <small className="field-error">{errors.amount.message}</small> : null}
          {quoteLoading ? <p className="withdrawal-quote-loading" role="status">Calculating live conversion and fees…</p> : null}
          {quoteQuery.isError && amount === debouncedAmount && amountIsValid ? <Notice kind="error">{getApiErrorMessage(quoteQuery.error)}</Notice> : null}
          <dl className="summary-list withdrawal-quote-list">
            <div><dt>Limit</dt><dd>{quoteQuery.data ? `${formatCurrency(quoteQuery.data.minimum, 'USD')} – ${formatCurrency(quoteQuery.data.maximum, 'USD')}` : 'From $100 USD'}</dd></div>
            <div><dt>Processing charge</dt><dd>{quoteQuery.data ? formatCurrency(quoteQuery.data.fee_amount, 'USD') : '—'}</dd></div>
            <div><dt>Receivable</dt><dd>{quoteQuery.data ? formatCurrency(quoteQuery.data.net_amount, 'USD') : '—'}</dd></div>
            <div><dt>Conversion</dt><dd>{quoteQuery.data && selectedMethod ? `1 USD = ${quoteQuery.data.units_per_usd} ${selectedMethod.asset}` : '—'}</dd></div>
            <div><dt>In {selectedMethod?.asset ?? '—'}</dt><dd>{quoteQuery.data ? quoteQuery.data.payout_amount : '—'}</dd></div>
          </dl>
          <label>{selectedMethod?.destination_label ?? 'Payout destination'}<input autoComplete="off" placeholder="Destination details" {...register('payout_destination')} /></label>
          {errors.payout_destination ? <small className="field-error">{errors.payout_destination.message}</small> : null}
          <p className="withdrawal-helper">The USD amount and fee are reserved from your wallet. Live conversion is an estimate; staff manually review and send payout outside Adsenze. Visa and PayPal are not connected to automatic payout services. Never enter a full card number; use only a provider-issued payout reference for Visa.</p>
          <Button
            type="submit"
            className={`wide-button ${quoteLoading ? 'withdrawal-quote-loading-button' : ''}`}
            busy={isSubmitting || quoteLoading}
            disabled={!selectedMethod || !amountIsValid || !quoteIsCurrent || options.isLoading}
          >
            {quoteLoading ? 'Calculating withdrawal…' : 'Confirm withdrawal'}
          </Button>
          <FeedbackMessage feedback={feedback} />
          {verificationRequired && !user?.email_verified ? <Button type="button" variant="outline" busy={resendingVerification} onClick={() => void resendVerification()}>Resend verification email</Button> : null}
          {result ? <Notice kind="info">Request {result.id}: {result.status} · Reserved {formatCurrency(result.amount, result.currency)} · Fee {formatCurrency(result.fee_amount, result.currency)} · Payout estimate {result.payout_amount} {result.payout_currency} · {result.network}</Notice> : null}
        </section>
      </form>
    </div>
  );
}

export function WithdrawHistoryPage() {
  const [page, setPage] = useState(1);
  const client = useQueryClient();
  const query = useApiPage<Withdrawal>('withdrawals', '/withdrawals/', page);
  const [feedback, setFeedback] = useState<Feedback>(null);
  const cancel = async (id: string) => {
    setFeedback(null);
    try {
      await apiRequest(`/withdrawals/${id}/cancel/`, { method: 'POST', headers: { 'Idempotency-Key': crypto.randomUUID() } });
      setFeedback({ kind: 'success', message: 'Withdrawal request cancelled.' });
      await client.invalidateQueries({ queryKey: ['withdrawals'] });
      await client.invalidateQueries({ queryKey: ['wallets'] });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    }
  };
  const columns: ApiColumn<Withdrawal>[] = [
    { key: 'date', label: 'Submitted', render: (item) => <DateLabel value={item.submitted_at} /> },
    { key: 'currency', label: 'Method / network', render: (item) => `${item.network || item.currency} · ${item.payout_currency || item.currency}` },
    { key: 'amount', label: 'Amount', render: (item) => formatCurrency(item.amount, item.currency) },
    { key: 'fee', label: 'Fee', render: (item) => formatCurrency(item.fee_amount, item.currency) },
    { key: 'net', label: 'Payout estimate', render: (item) => `${item.payout_amount} ${item.payout_currency || item.currency}` },
    { key: 'status', label: 'Status', render: (item) => item.status },
    { key: 'paid', label: 'Payment reference', render: (item) => item.payout_reference || '—' },
    { key: 'action', label: 'Action', render: (item) => item.status === 'pending' ? <Button type="button" variant="outline" onClick={() => void cancel(item.id)}>Cancel</Button> : item.rejection_reason || '—' },
  ];
  return <div className="account-page"><PageTitle>Withdrawal history</PageTitle><FeedbackMessage feedback={feedback} /><ApiTable query={query} columns={columns} page={page} onPageChange={setPage} rowKey={(item) => item.id} emptyTitle="No withdrawal requests" /></div>;
}

export function TransactionsPage() {
  const [page, setPage] = useState(1);
  const [filters, setFilters] = useState({ type: '', currency: '' });
  const [type, setType] = useState('');
  const [currency, setCurrency] = useState('');
  const [filterOpen, setFilterOpen] = useState(true);
  const query = useApiPage<Transaction>('transactions', '/transactions/', page, { type: filters.type || undefined, currency: filters.currency || undefined });
  const apply = () => { setFilters({ type, currency: currency.toUpperCase() }); setPage(1); };
  const transactionLabel = (item: Transaction) => {
    if (item.admin_operation === 'deposit') return 'Admin Deposit';
    if (item.admin_operation === 'withdrawal') return 'Admin Withdrawal';
    if (item.admin_operation === 'balance_credit' || item.admin_operation === 'balance_debit') return 'Admin Balance Adjustment';
    return item.type;
  };
  const columns: ApiColumn<Transaction>[] = [
    { key: 'date', label: 'Transacted', render: (item) => <DateLabel value={item.created_at} /> },
    { key: 'type', label: 'Type', render: transactionLabel },
    { key: 'amount', label: 'Amount', render: (item) => formatCurrency(item.amount, item.currency) },
    { key: 'side', label: 'Entry side', render: (item) => item.side },
    { key: 'status', label: 'Status', render: (item) => item.withdrawal_status ?? (
      item.admin_operation === 'deposit' && item.external_payment === false ? 'Manual · no external payment' : 'Posted'
    ) },
    { key: 'details', label: 'Description / reference', render: (item) => [item.description, item.reference].filter(Boolean).join(' · ') || '—' },
  ];
  return (
    <div className="account-page">
      <FilterPanel className={`filter-panel--collapsible ${filterOpen ? 'is-filter-open' : ''}`} onSubmit={apply}>
        <label>Type<select value={type} onChange={(event) => setType(event.target.value)}><option value="">All types</option><option value="admin_deposit">Admin Deposit</option><option value="admin_balance_adjustment">Admin Balance Adjustment</option><option value="admin_withdrawal_reservation">Admin Withdrawal</option><option value="withdrawal_settlement">Withdrawal</option><option value="ptc_click_reward">PTC reward</option><option value="commission_payout">Commission</option></select></label>
        <label>Currency<input value={currency} maxLength={3} onChange={(event) => setCurrency(event.target.value)} placeholder="Any" /></label>
        <Button type="submit"><Filter size={17} /> Filter</Button>
      </FilterPanel>
      <div className="mobile-filter-toggle"><Button type="button" onClick={() => setFilterOpen((value) => !value)}><Filter size={16} /> Filter</Button></div>
      <ApiTable query={query} columns={columns} page={page} onPageChange={setPage} rowKey={(item) => item.id} emptyTitle="No ledger transactions" />
    </div>
  );
}

export function CommissionsPage() {
  const [page, setPage] = useState(1);
  const query = useApiPage<Commission>('commissions', '/commissions/', page);
  const columns: ApiColumn<Commission>[] = [
    { key: 'id', label: 'Transaction', render: (item) => item.id },
    { key: 'from', label: 'Source', render: (item) => `${item.source_type} · ${item.commission_type}` },
    { key: 'date', label: 'Date', render: (item) => <DateLabel value={item.created_at} /> },
    { key: 'amount', label: 'Amount', render: (item) => formatCurrency(item.amount, item.currency) },
    { key: 'status', label: 'Status', render: (item) => item.status },
    { key: 'paid', label: 'Paid at', render: (item) => <DateLabel value={item.paid_at} /> },
  ];
  return <div className="account-page"><ApiTable query={query} columns={columns} page={page} onPageChange={setPage} rowKey={(item) => item.id} emptyTitle="No commissions recorded" /></div>;
}

export function ReferredUsersPage() {
  const [page, setPage] = useState(1);
  const [feedback, setFeedback] = useState<Feedback>(null);
  const query = useApiPage<Referral>('referrals', '/referrals/', page);
  const referral = useQuery({ queryKey: ['referral-link'], queryFn: () => apiRequest<{ code: string; url: string }>('/referrals/') });
  const copy = async () => {
    if (!referral.data?.url) return;
    try {
      await navigator.clipboard.writeText(referral.data.url);
      setFeedback({ kind: 'success', message: 'Referral link copied.' });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    }
  };
  const columns: ApiColumn<Referral>[] = [
    { key: 'id', label: 'Referral record', render: (item) => item.id },
    { key: 'user', label: 'Member ID', render: (item) => item.user_id },
    { key: 'status', label: 'Status', render: (item) => item.status },
    { key: 'date', label: 'Joined', render: (item) => <DateLabel value={item.created_at} /> },
  ];
  return (
    <div className="account-page">
      <label className="referral-label">Referral link</label>
      {referral.isLoading ? <p role="status">Loading referral link…</p> : null}
      {referral.isError ? <QueryError error={referral.error} /> : null}
      {referral.data ? <div className="referral-copy"><input readOnly value={referral.data.url} aria-label="Referral link" /><Button type="button" aria-label="Copy referral link" onClick={() => void copy()}><Copy size={18} /></Button></div> : null}
      {referral.data ? <p>Referral code: <strong>{referral.data.code}</strong></p> : null}
      <FeedbackMessage feedback={feedback} />
      <ApiTable query={query} columns={columns} page={page} onPageChange={setPage} rowKey={(item) => item.id} emptyTitle="No referred users" />
    </div>
  );
}

export function PtcClicksPage() {
  const [page, setPage] = useState(1);
  const query = useApiPage<PtcClick>('ptc-clicks', '/ptc/clicks/', page);
  const columns: ApiColumn<PtcClick>[] = [
    { key: 'title', label: 'Advertisement', render: (item) => item.advertisement_title },
    { key: 'date', label: 'Started', render: (item) => <DateLabel value={item.started_at} /> },
    { key: 'completed', label: 'Completed', render: (item) => <DateLabel value={item.completed_at} /> },
    { key: 'status', label: 'Status', render: (item) => item.status },
    { key: 'reward', label: 'Reward', render: (item) => item.reward_amount ? formatCurrency(item.reward_amount, item.currency) : '—' },
  ];
  return <div className="account-page"><ApiTable query={query} columns={columns} page={page} onPageChange={setPage} rowKey={(item) => item.id} emptyTitle="No PTC clicks" /></div>;
}

export function MyAdsPage() {
  const [page, setPage] = useState(1);
  const [createOpen, setCreateOpen] = useState(false);
  const [feedback, setFeedback] = useState<Feedback>(null);
  const [savingAdId, setSavingAdId] = useState<string | null>(null);
  const feedbackRef = useRef<HTMLDivElement>(null);
  const scrollToFeedback = useRef(false);
  const query = useApiPage<Advertisement>('my-ads', '/ptc/advertisements/mine/', page);
  const handleFeedback = (next: NonNullable<Feedback>) => {
    setFeedback(next);
    if (next.kind === 'success') {
      scrollToFeedback.current = true;
      void query.refetch();
    }
  };
  useEffect(() => {
    if (createOpen || !feedback || !scrollToFeedback.current) return;
    scrollToFeedback.current = false;
    const frame = requestAnimationFrame(() => {
      const target = feedbackRef.current;
      if (!target) return;
      target.focus({ preventScroll: true });
      target.scrollIntoView({
        behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
        block: 'center',
      });
    });
    return () => cancelAnimationFrame(frame);
  }, [createOpen, feedback]);
  const changeAdStatus = async (ad: Advertisement, action: 'pause' | 'activate') => {
    setFeedback(null);
    setSavingAdId(ad.id);
    try {
      await apiRequest(`/ptc/advertisements/${ad.id}/${action === 'pause' ? 'pause' : 'activate'}/`, {
        method: 'POST',
      });
      setFeedback({ kind: 'success', message: `Advertisement ${action === 'pause' ? 'paused' : 'activated'}.` });
      await query.refetch();
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setSavingAdId(null);
    }
  };
  const columns: ApiColumn<Advertisement>[] = [
    { key: 'title', label: 'Title', render: (item) => item.title },
    { key: 'budget', label: 'Budget', render: (item) => formatCurrency(item.budget, item.currency) },
    { key: 'spent', label: 'Spent / remaining', render: (item) => `${formatCurrency(item.amount_spent ?? '0', item.currency)} / ${formatCurrency(item.remaining_budget ?? item.budget, item.currency)}` },
    { key: 'reward', label: 'Reward / view', render: (item) => item.reward_per_view ? formatCurrency(item.reward_per_view, item.currency) : '—' },
    { key: 'views', label: 'Completed / maximum', render: (item) => `${item.completed_impressions ?? 0} / ${item.max_impressions ?? '—'}` },
    { key: 'duration', label: 'Duration', render: (item) => `${item.duration_seconds}s` },
    { key: 'status', label: 'Status', render: (item) => <>{item.status}{item.review_reason ? <small>{item.review_reason}</small> : null}</> },
    { key: 'date', label: 'Created', render: (item) => <DateLabel value={item.created_at} /> },
    { key: 'action', label: 'Campaign action', render: (item) => !item.is_platform_campaign && item.status === 'active'
      ? <Button type="button" variant="outline" busy={savingAdId === item.id} disabled={savingAdId !== null} onClick={() => void changeAdStatus(item, 'pause')}>Pause</Button>
      : !item.is_platform_campaign && item.status === 'paused'
        ? <Button type="button" variant="outline" busy={savingAdId === item.id} disabled={savingAdId !== null} onClick={() => void changeAdStatus(item, 'activate')}>Activate</Button>
        : '—' },
  ];
  return (
    <div className="account-page">
      <PageTitle action={<Button variant="outline" type="button" onClick={() => { setFeedback(null); scrollToFeedback.current = false; setCreateOpen(true); }}><Plus size={18} /> Create Advertisement</Button>}>My advertisements</PageTitle>
      <div ref={feedbackRef} className="ptc-page-feedback" tabIndex={-1}>
        <FeedbackMessage feedback={feedback} />
      </div>
      <ApiTable query={query} columns={columns} page={page} onPageChange={setPage} rowKey={(item) => item.id} emptyTitle="No advertisements submitted" />
      {createOpen ? <CreateAdModal onClose={() => setCreateOpen(false)} onFeedback={handleFeedback} /> : null}
    </div>
  );
}

function CreateAdModal({ onClose, onFeedback }: { onClose: () => void; onFeedback: (feedback: NonNullable<Feedback>) => void }) {
  const schema = z.object({
    title: z.string().min(3, 'Enter at least 3 characters.').max(160),
    destination_url: z.string().url('Enter a valid URL.').refine((value) => {
      try {
        const url = new URL(value);
        return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password;
      } catch {
        return false;
      }
    }, 'Enter an HTTP or HTTPS URL without embedded credentials.'),
    description: z.string().max(2000).optional(),
    duration_seconds: z.string().regex(/^\d+$/, 'Enter a whole number.').transform(Number).pipe(z.number().int().positive()),
    budget: z.string().regex(/^\d+(\.\d{1,8})?$/, 'Enter a decimal budget.').refine((value) => /^0*\.?0*$/.test(value) === false, 'Budget must be positive.'),
    reward_per_view: z.string().regex(/^\d+(\.\d{1,8})?$/, 'Enter a decimal reward.').refine((value) => /^0*\.?0*$/.test(value) === false, 'Reward must be positive.'),
    currency: z.string().length(3, 'Enter a three-letter currency.').transform((value) => value.toUpperCase()),
  });
  type Input = z.input<typeof schema>;
  type Values = z.output<typeof schema>;
  const wallets = useWallets();
  const [quote, setQuote] = useState<AdvertisementBudgetQuote | null>(null);
  const [quotedSignature, setQuotedSignature] = useState('');
  const [formFeedback, setFormFeedback] = useState<Feedback>(null);
  const [formFeedbackField, setFormFeedbackField] = useState<'budget' | null>(null);
  const [pendingAction, setPendingAction] = useState<'quote' | 'submit' | null>(null);
  const operationLock = useRef(false);
  const formFeedbackRef = useRef<HTMLDivElement>(null);
  const submissionKey = useRef<string | null>(null);
  const { register, handleSubmit, watch, formState: { errors, isSubmitting } } = useForm<Input, unknown, Values>({
    resolver: zodResolver(schema),
    defaultValues: { duration_seconds: '15', reward_per_view: '0.70', currency: 'USD' },
  });
  const currentValues = watch();
  const currentSignature = JSON.stringify([
    currentValues.title,
    currentValues.destination_url,
    currentValues.description,
    currentValues.duration_seconds,
    currentValues.budget,
    currentValues.reward_per_view,
    currentValues.currency?.toUpperCase(),
  ]);
  const quoteIsCurrent = Boolean(quote && quotedSignature === currentSignature);
  useEffect(() => {
    if (!formFeedback) return;
    const frame = requestAnimationFrame(() => {
      const target = formFeedbackRef.current;
      if (!target) return;
      target.focus({ preventScroll: true });
      target.scrollIntoView({
        behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
        block: 'center',
      });
    });
    return () => cancelAnimationFrame(frame);
  }, [formFeedback]);
  const calculateQuote = async (values: Values) => {
    if (operationLock.current) return;
    operationLock.current = true;
    setPendingAction('quote');
    setFormFeedback(null);
    setFormFeedbackField(null);
    try {
      const nextQuote = await apiRequest<AdvertisementBudgetQuote>('/ptc/advertisements/quote/', {
        method: 'POST',
        body: JSON.stringify(values),
      });
      setQuote(nextQuote);
      setQuotedSignature(currentSignature);
      submissionKey.current = null;
    } catch (error) {
      setQuote(null);
      setQuotedSignature('');
      const nextFeedback = {
        kind: 'error' as const,
        message: advertisementSubmitError(error, values, wallets.data),
      };
      setFormFeedback(nextFeedback);
      setFormFeedbackField(
        error instanceof ApiError && error.code === 'insufficient_funds' ? 'budget' : null,
      );
    } finally {
      operationLock.current = false;
      setPendingAction(null);
    }
  };
  const submit = async (values: Values) => {
    if (operationLock.current || !quoteIsCurrent || !quote) return;
    operationLock.current = true;
    setPendingAction('submit');
    setFormFeedback(null);
    setFormFeedbackField(null);
    let shouldClose = false;
    try {
      if (!submissionKey.current) submissionKey.current = crypto.randomUUID();
      await apiRequest('/ptc/advertisements/', {
        method: 'POST',
        headers: { 'Idempotency-Key': submissionKey.current },
        body: JSON.stringify({ ...values, quote_token: quote.quote_token }),
      });
      submissionKey.current = null;
      onFeedback({ kind: 'success', message: 'Advertisement submitted for review.' });
      shouldClose = true;
    } catch (error) {
      const nextFeedback = {
        kind: 'error' as const,
        message: advertisementSubmitError(error, values, wallets.data),
      };
      setFormFeedback(nextFeedback);
      setFormFeedbackField(
        error instanceof ApiError && error.code === 'insufficient_funds' ? 'budget' : null,
      );
    } finally {
      operationLock.current = false;
      setPendingAction(null);
    }
    if (shouldClose) onClose();
  };
  const actionPending = isSubmitting || pendingAction !== null;
  const budgetFeedback = formFeedback && formFeedbackField === 'budget';
  return (
    <Modal title="Create advertisement" onClose={onClose}>
      <form className="stack-form" onSubmit={handleSubmit(calculateQuote)} noValidate>
        {formFeedback && formFeedbackField !== 'budget' ? (
          <div ref={formFeedbackRef} className="ptc-form-feedback" tabIndex={-1}>
            <FeedbackMessage feedback={formFeedback} />
          </div>
        ) : null}
        {pendingAction ? (
          <p className="ptc-operation-status" role="status">
            {pendingAction === 'quote' ? 'Calculating campaign budget…' : 'Submitting advertisement for review…'}
          </p>
        ) : null}
        <label>Title<input {...register('title')} />{errors.title ? <small className="field-error">{errors.title.message}</small> : null}</label>
        <label>Destination URL<input type="url" {...register('destination_url')} />{errors.destination_url ? <small className="field-error">{errors.destination_url.message}</small> : null}</label>
        <label>Description<textarea rows={3} {...register('description')} /></label>
        <label>Duration (seconds)<input type="number" {...register('duration_seconds')} />{errors.duration_seconds ? <small className="field-error">{errors.duration_seconds.message}</small> : null}</label>
        <label>
          Campaign budget
          <input
            inputMode="decimal"
            aria-invalid={Boolean(errors.budget || budgetFeedback)}
            aria-describedby={budgetFeedback ? 'ptc-budget-feedback' : undefined}
            {...register('budget')}
          />
          {errors.budget ? <small className="field-error">{errors.budget.message}</small> : null}
        </label>
        {budgetFeedback ? (
          <div id="ptc-budget-feedback" ref={formFeedbackRef} className="ptc-form-feedback" tabIndex={-1}>
            <FeedbackMessage feedback={formFeedback} />
          </div>
        ) : null}
        <label>Reward per completed view<input inputMode="decimal" {...register('reward_per_view')} />{errors.reward_per_view ? <small className="field-error">{errors.reward_per_view.message}</small> : null}</label>
        <label>Currency<input maxLength={3} {...register('currency')} />{errors.currency ? <small className="field-error">{errors.currency.message}</small> : null}</label>
        <p>The estimate uses the exact campaign reward. The full budget is reserved when submitted; any amount not used is returned when the campaign ends. The campaign must pass staff review.</p>
        <Button type="submit" busy={pendingAction === 'quote'} disabled={actionPending}>
          {pendingAction === 'quote' ? 'Calculating budget…' : 'Calculate campaign budget'}
        </Button>
        {quoteIsCurrent && quote ? (
          <div className="notice notice--info" role="status">
            <p>At {formatCurrency(quote.reward_per_view, quote.currency)} per completed view, this budget allows up to {quote.max_impressions} views.</p>
            <p>Budget reserved: {formatCurrency(quote.requested_budget, quote.currency)}. Maximum view rewards: {formatCurrency(quote.max_spend, quote.currency)}. Unused amount returned after the campaign ends: {formatCurrency(quote.unallocated_budget, quote.currency)}.</p>
            <Button
              type="button"
              busy={pendingAction === 'submit'}
              disabled={actionPending}
              onClick={() => void handleSubmit(submit)()}
            >
              {pendingAction === 'submit' ? 'Submitting…' : 'Confirm and submit for review'}
            </Button>
          </div>
        ) : quote ? <Notice kind="info">The form changed. Recalculate the campaign budget before confirming.</Notice> : null}
      </form>
    </Modal>
  );
}

export function PtcAdsPage() {
  const [filters, setFilters] = useState({ q: '', currency: '' });
  const [searchText, setSearchText] = useState('');
  const [searchCurrency, setSearchCurrency] = useState('');
  const [activeAd, setActiveAd] = useState<Advertisement | null>(null);
  const [clickSession, setClickSession] = useState<ClickSession | null>(null);
  const [seconds, setSeconds] = useState(0);
  const [starting, setStarting] = useState(false);
  const [returnedEarly, setReturnedEarly] = useState(false);
  const [cancelCountdown, setCancelCountdown] = useState(PTC_RETURN_GRACE_SECONDS);
  const [isViewingAd, setIsViewingAd] = useState(false);
  const [viewCancelled, setViewCancelled] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [cancelFailed, setCancelFailed] = useState(false);
  const [feedback, setFeedback] = useState<Feedback>(null);
  const [result, setResult] = useState<{ reward_amount: string; currency: string; referral_commission?: string | null } | null>(null);
  const [completing, setCompleting] = useState(false);
  const completedRef = useRef(false);
  const startKeyRef = useRef<string | null>(null);
  const completeKeyRef = useRef<string | null>(null);
  const didLeavePageRef = useRef(false);
  const sessionStartedRef = useRef(false);
  const cancelWhenStartedRef = useRef(false);
  const closeAfterCancellationRef = useRef(false);
  const cancelInProgressRef = useRef(false);
  const elapsedViewingMsRef = useRef(0);
  const viewingStartedAtRef = useRef<number | null>(null);
  const advertiserWindowRef = useRef<Window | null>(null);
  const cancelReasonRef = useRef('');
  const loadMoreRef = useRef<HTMLDivElement>(null);
  const client = useQueryClient();
  const query = useInfiniteQuery({
    queryKey: ['ptc-ads', filters],
    initialPageParam: 1,
    queryFn: ({ pageParam }) => apiRequest<ApiPage<Advertisement>>(withQuery('/ptc/advertisements/', {
      page: pageParam,
      page_size: PAGE_SIZE,
      q: filters.q,
      currency: filters.currency,
    })),
    getNextPageParam: (lastPage, pages) => lastPage.next ? pages.length + 1 : undefined,
  });
  const advertisements = Array.from(new Map(
    (query.data?.pages.flatMap((page) => page.results) ?? []).map((ad) => [ad.id, ad]),
  ).values());
  const access = useQuery({
    queryKey: ['ptc-access'],
    queryFn: () => apiRequest<PtcAccess>('/ptc/access/'),
  });
  const openAd = (ad: Advertisement) => {
    startKeyRef.current = null;
    completeKeyRef.current = null;
    didLeavePageRef.current = false;
    sessionStartedRef.current = false;
    cancelWhenStartedRef.current = false;
    closeAfterCancellationRef.current = false;
    elapsedViewingMsRef.current = 0;
    viewingStartedAtRef.current = null;
    cancelReasonRef.current = '';
    setFeedback(null);
    setResult(null);
    setClickSession(null);
    setSeconds(0);
    setStarting(false);
    setReturnedEarly(false);
    setCancelCountdown(PTC_RETURN_GRACE_SECONDS);
    setIsViewingAd(false);
    setViewCancelled(false);
    setCancelling(false);
    setCancelFailed(false);
    setCompleting(false);
    completedRef.current = false;
    setActiveAd(ad);
  };
  const reset = () => {
    const advertiserWindow = advertiserWindowRef.current;
    if (advertiserWindow && !advertiserWindow.closed) advertiserWindow.close();
    advertiserWindowRef.current = null;
    setActiveAd(null);
    setClickSession(null);
    setSeconds(0);
    setResult(null);
    setFeedback(null);
    setCompleting(false);
    setStarting(false);
    setReturnedEarly(false);
    setCancelCountdown(PTC_RETURN_GRACE_SECONDS);
    setIsViewingAd(false);
    setViewCancelled(false);
    setCancelling(false);
    setCancelFailed(false);
    didLeavePageRef.current = false;
    sessionStartedRef.current = false;
    cancelWhenStartedRef.current = false;
    closeAfterCancellationRef.current = false;
    cancelInProgressRef.current = false;
    elapsedViewingMsRef.current = 0;
    viewingStartedAtRef.current = null;
    cancelReasonRef.current = '';
    startKeyRef.current = null;
    completeKeyRef.current = null;
    completedRef.current = true;
  };
  const cancelClickSession = useCallback(async (
    session: ClickSession,
    reason: string,
    closeModal = false,
  ) => {
    if (cancelInProgressRef.current || result || completing) return;
    cancelReasonRef.current = reason;
    cancelInProgressRef.current = true;
    setCancelling(true);
    setCancelFailed(false);
    try {
      await apiRequest(`/ptc/click-sessions/${session.id}/cancel/`, {
        method: 'POST',
        body: JSON.stringify({ claim_token: session.claim_token }),
      });
      const advertiserWindow = advertiserWindowRef.current;
      if (advertiserWindow && !advertiserWindow.closed) advertiserWindow.close();
      advertiserWindowRef.current = null;
      sessionStartedRef.current = false;
      viewingStartedAtRef.current = null;
      setIsViewingAd(false);
      setClickSession(null);
      setSeconds(0);
      setReturnedEarly(false);
      setViewCancelled(!closeModal);
      setFeedback(closeModal ? null : { kind: 'error', message: reason });
      void client.invalidateQueries({ queryKey: ['ptc-access'] });
      if (closeModal || closeAfterCancellationRef.current) {
        setActiveAd(null);
        setViewCancelled(false);
        setFeedback(null);
        closeAfterCancellationRef.current = false;
      }
    } catch (error) {
      setCancelFailed(true);
      setFeedback({ kind: 'error', message: `Could not cancel this view session. ${getApiErrorMessage(error)}` });
    } finally {
      cancelInProgressRef.current = false;
      setCancelling(false);
    }
  }, [client, completing, result]);
  const start = async (ad: Advertisement) => {
    if (starting || clickSession) return;
    if (!startKeyRef.current) startKeyRef.current = crypto.randomUUID();
    setFeedback(null);
    setStarting(true);
    try {
      const response = await apiRequest<ClickSession>('/ptc/click-sessions/', {
        method: 'POST',
        headers: { 'Idempotency-Key': startKeyRef.current },
        body: JSON.stringify({ advertisement_id: ad.id }),
      });
      startKeyRef.current = null;
      setClickSession(response);
      const elapsedViewingMs = elapsedViewingMsRef.current
        + (viewingStartedAtRef.current === null ? 0 : Date.now() - viewingStartedAtRef.current);
      const remaining = getClickSecondsRemaining(response, elapsedViewingMs);
      setSeconds(remaining);
      if (didLeavePageRef.current && viewingStartedAtRef.current === null && remaining > 0) {
        setReturnedEarly(true);
        setCancelCountdown(PTC_RETURN_GRACE_SECONDS);
      }
      void client.invalidateQueries({ queryKey: ['ptc-access'] });
      if (cancelWhenStartedRef.current || advertiserWindowRef.current?.closed) {
        await cancelClickSession(
          response,
          'The advertiser window was closed, so this view was cancelled.',
          closeAfterCancellationRef.current,
        );
      }
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setStarting(false);
    }
  };
  const openAdvertiser = (ad: Advertisement) => {
    if (starting || clickSession) return;
    const advertiserWindow = window.open(ad.destination_url, '_blank');
    if (!advertiserWindow) {
      setFeedback({ kind: 'error', message: 'Allow pop-ups to open the advertiser page and start this view.' });
      return;
    }
    advertiserWindow.opener = null;
    advertiserWindowRef.current = advertiserWindow;
    sessionStartedRef.current = true;
    didLeavePageRef.current = false;
    cancelWhenStartedRef.current = false;
    elapsedViewingMsRef.current = 0;
    viewingStartedAtRef.current = null;
    setFeedback(null);
    setReturnedEarly(false);
    void start(ad);
  };
  const returnToAdvertiser = (session: ClickSession) => {
    const advertiserWindow = advertiserWindowRef.current;
    if (!advertiserWindow || advertiserWindow.closed) {
      void cancelClickSession(session, 'The advertiser window was closed, so this view was cancelled.');
      return;
    }
    advertiserWindow.focus();
  };
  const dismissAd = () => {
    if (cancelling) return;
    if (clickSession && !result && !viewCancelled) {
      closeAfterCancellationRef.current = true;
      void cancelClickSession(clickSession, 'This view was cancelled.', true);
      return;
    }
    if (starting) {
      cancelWhenStartedRef.current = true;
      closeAfterCancellationRef.current = true;
      setFeedback({ kind: 'error', message: 'Cancelling this view session…' });
      return;
    }
    reset();
  };
  const completeView = useCallback(async () => {
    if (!clickSession || !completeKeyRef.current && !completedRef.current) return;
    if (!completeKeyRef.current) completeKeyRef.current = crypto.randomUUID();
    completedRef.current = true;
    setCompleting(true);
    setFeedback(null);
    try {
      const response = await apiRequest<{ reward_amount: string; currency: string; referral_commission?: string | null }>(
        `/ptc/click-sessions/${clickSession.id}/complete/`,
        {
          method: 'POST',
          headers: { 'Idempotency-Key': completeKeyRef.current },
          body: JSON.stringify({ claim_token: clickSession.claim_token }),
        },
      );
      setResult(response);
      setFeedback({ kind: 'success', message: 'Your view was completed and the server recorded its reward.' });
      void client.invalidateQueries({ queryKey: ['ptc-clicks'] });
      void client.invalidateQueries({ queryKey: ['transactions'] });
      void client.invalidateQueries({ queryKey: ['wallets'] });
      void client.invalidateQueries({ queryKey: ['ptc-access'] });
      void client.invalidateQueries({ queryKey: ['ptc-ads'] });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setCompleting(false);
    }
  }, [clickSession, client]);
  useEffect(() => {
    if (!clickSession || result || feedback?.kind === 'error') return undefined;
    if (seconds <= 0) {
      setReturnedEarly(false);
      if (completedRef.current) return undefined;
      completedRef.current = true;
      void completeView();
      return undefined;
    }
    return undefined;
  }, [clickSession, completeView, feedback?.kind, result, seconds]);
  useEffect(() => {
    if (!clickSession || result || feedback?.kind === 'error' || !isViewingAd) return undefined;
    const updateTimer = () => {
      const elapsedViewingMs = elapsedViewingMsRef.current
        + (viewingStartedAtRef.current === null ? 0 : Date.now() - viewingStartedAtRef.current);
      setSeconds(getClickSecondsRemaining(clickSession, elapsedViewingMs));
    };
    const timer = window.setInterval(updateTimer, 1000);
    updateTimer();
    return () => window.clearInterval(timer);
  }, [clickSession, feedback?.kind, isViewingAd, result]);
  useEffect(() => {
    if (!activeAd) return undefined;
    const elapsedViewingMs = () => elapsedViewingMsRef.current
      + (viewingStartedAtRef.current === null ? 0 : Date.now() - viewingStartedAtRef.current);
    const handleAdWindowClosed = () => {
      const advertiserWindow = advertiserWindowRef.current;
      if (!advertiserWindow?.closed) return false;
      if (clickSession) {
        void cancelClickSession(clickSession, 'The advertiser window was closed, so this view was cancelled.');
      } else if (starting) {
        cancelWhenStartedRef.current = true;
      }
      return true;
    };
    const startViewing = () => {
      if (!sessionStartedRef.current || handleAdWindowClosed()) return;
      didLeavePageRef.current = true;
      if (viewingStartedAtRef.current === null) {
        viewingStartedAtRef.current = Date.now();
        setIsViewingAd(true);
        setReturnedEarly(false);
      }
    };
    const pauseViewing = () => {
      if (viewingStartedAtRef.current === null) return;
      elapsedViewingMsRef.current += Date.now() - viewingStartedAtRef.current;
      viewingStartedAtRef.current = null;
      setIsViewingAd(false);
      if (!clickSession) return;
      const remaining = getClickSecondsRemaining(clickSession, elapsedViewingMs());
      setSeconds(remaining);
      if (remaining > 0) {
        setReturnedEarly(true);
        setCancelCountdown(PTC_RETURN_GRACE_SECONDS);
      }
    };
    const handleVisibilityChange = () => {
      if (document.visibilityState === 'hidden') {
        startViewing();
      } else if (!handleAdWindowClosed()) {
        pauseViewing();
      }
    };
    const handlePageBlur = () => {
      startViewing();
    };
    const handlePageFocus = () => {
      if (!handleAdWindowClosed()) pauseViewing();
    };
    document.addEventListener('visibilitychange', handleVisibilityChange);
    window.addEventListener('pageshow', handlePageFocus);
    window.addEventListener('focus', handlePageFocus);
    window.addEventListener('blur', handlePageBlur);
    window.addEventListener('pagehide', handlePageBlur);
    if (document.visibilityState === 'hidden') startViewing();
    return () => {
      document.removeEventListener('visibilitychange', handleVisibilityChange);
      window.removeEventListener('pageshow', handlePageFocus);
      window.removeEventListener('focus', handlePageFocus);
      window.removeEventListener('blur', handlePageBlur);
      window.removeEventListener('pagehide', handlePageBlur);
    };
  }, [activeAd, cancelClickSession, clickSession, starting]);
  useEffect(() => {
    if (!activeAd || !advertiserWindowRef.current || cancelFailed) return undefined;
    const checkAdvertiserWindow = () => {
      if (!advertiserWindowRef.current?.closed) return;
      if (clickSession) {
        void cancelClickSession(clickSession, 'The advertiser window was closed, so this view was cancelled.');
      } else if (starting) {
        cancelWhenStartedRef.current = true;
      }
    };
    const interval = window.setInterval(checkAdvertiserWindow, 500);
    return () => window.clearInterval(interval);
  }, [activeAd, cancelClickSession, cancelFailed, clickSession, starting]);
  useEffect(() => {
    if (!returnedEarly || !clickSession || result || viewCancelled || cancelFailed) return undefined;
    const deadline = Date.now() + PTC_RETURN_GRACE_SECONDS * 1000;
    const updateCountdown = () => {
      if (advertiserWindowRef.current?.closed) {
        void cancelClickSession(clickSession, 'The advertiser window was closed, so this view was cancelled.');
        return;
      }
      const remaining = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
      setCancelCountdown(remaining);
      if (remaining === 0) {
        void cancelClickSession(
          clickSession,
          'You did not return to the advertiser page in time, so this view was cancelled.',
        );
      }
    };
    const interval = window.setInterval(updateCountdown, 250);
    return () => window.clearInterval(interval);
  }, [cancelFailed, cancelClickSession, clickSession, result, returnedEarly, viewCancelled]);
  useEffect(() => {
    const sentinel = loadMoreRef.current;
    if (!sentinel || !query.hasNextPage || query.isFetchingNextPage || typeof IntersectionObserver === 'undefined') return undefined;
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting) && !query.isFetchingNextPage) {
        void query.fetchNextPage();
      }
    }, { rootMargin: '400px' });
    observer.observe(sentinel);
    return () => observer.disconnect();
  }, [query.fetchNextPage, query.hasNextPage, query.isFetchingNextPage]);
  return (
    <div className="account-page ptc-page">
      <PageTitle>Available advertisements</PageTitle>
      <form className="ptc-ad-filters" onSubmit={(event) => {
        event.preventDefault();
        setFilters({ q: searchText.trim(), currency: searchCurrency.trim().toUpperCase() });
      }}>
        <label>Search advertisements<input value={searchText} onChange={(event) => setSearchText(event.target.value)} placeholder="Title or description" /></label>
        <label>Currency<input value={searchCurrency} onChange={(event) => setSearchCurrency(event.target.value)} maxLength={3} placeholder="Any" /></label>
        <Button type="submit">Apply filters</Button>
      </form>
      {access.isError ? <QueryError error={access.error} /> : null}
      {access.data?.mode === 'free' ? <Notice kind="info">Free views remaining: {access.data.free_views_remaining} of 42. Each advertisement can be rewarded once; a plan is required after the free views are used.</Notice> : null}
      {access.data?.mode === 'plan' ? <Notice kind="info">Plan views remaining today: {access.data.remaining_today} of {access.data.daily_limit}.</Notice> : null}
      {access.data?.requires_plan ? <Notice kind="info">Your free advertisement views are used. <Link to="/plans">Purchase a plan</Link> to continue.</Notice> : null}
      {access.data?.mode === 'plan' && access.data.remaining_today === 0 ? <Notice kind="info">Your daily plan limit is used. Return tomorrow or upgrade your plan.</Notice> : null}
      {access.data?.active_view && !activeAd ? <Notice kind="info">A viewing session is already active. Return to its open window to finish it, or wait for it to expire before starting another.</Notice> : null}
      {query.isLoading ? <p role="status">Loading available advertisements…</p> : null}
      {query.isError && !query.data ? <div className="ptc-load-state"><QueryError error={query.error} /><Button type="button" variant="outline" onClick={() => void query.refetch()}>Retry</Button></div> : null}
      {!query.isLoading && !query.isError && advertisements.length === 0 ? <EmptyState title="No eligible advertisements" description="Try changing the filters or check again later." /> : null}
      {advertisements.length ? (
        <div className="ptc-task-grid">
          {advertisements.map((ad) => (
            <article className="ptc-task-card" key={ad.id}>
              <div className="ptc-task-card-heading"><h2>{ad.title}</h2><span>{ad.duration_seconds}s</span></div>
              <p>{ad.description || 'Visit this advertiser page and complete the timed view to earn the displayed reward.'}</p>
              <div className="ptc-task-card-reward"><span>Reward</span><strong>{ad.reward_per_view ? formatCurrency(ad.reward_per_view, ad.currency) : 'Standard reward'}</strong></div>
              <Button type="button" variant="outline" disabled={access.data?.requires_plan || access.data?.remaining_today === 0 || Boolean(access.data?.active_view)} onClick={() => openAd(ad)}>View advertisement</Button>
            </article>
          ))}
        </div>
      ) : null}
      <div ref={loadMoreRef} className="ptc-load-more" aria-hidden="true" />
      {query.isFetchingNextPage ? <p className="ptc-load-state" role="status">Loading more advertisements…</p> : null}
      {query.isFetchNextPageError ? <div className="ptc-load-state"><QueryError error={query.error} /><Button type="button" variant="outline" onClick={() => void query.fetchNextPage()}>Retry loading more</Button></div> : null}
      {query.data && !query.hasNextPage ? <p className="ptc-load-state">You’ve reached the end of the available advertisements.</p> : null}
      {activeAd ? (
        <Modal title={activeAd.title} onClose={dismissAd}>
          <p>{activeAd.description}</p>
          {feedback && !viewCancelled ? <FeedbackMessage feedback={feedback} /> : null}
          {viewCancelled ? (
            <>
              <Notice kind="error">{feedback?.message ?? 'This view was cancelled.'}</Notice>
              <Button type="button" onClick={reset}>Close</Button>
            </>
          ) : null}
          {!clickSession && !viewCancelled ? (
            <>
              <p>Open the advertiser page and keep it active. The timer only runs while that page is open.</p>
              <Button type="button" variant="outline" disabled={starting} onClick={() => openAdvertiser(activeAd)}>
                {starting ? 'Starting view session…' : feedback?.kind === 'error' ? 'Retry and open advertisement' : 'Open advertisement and start timer'}
              </Button>
            </>
          ) : null}
          {clickSession && !result && !viewCancelled ? (
            <>
              <p>{isViewingAd ? 'Keep the advertiser page open. Viewing time is being counted.' : 'The timer is paused while you are on this page.'}</p>
              <Button
                type="button"
                variant="outline"
                disabled={cancelling}
                onClick={() => cancelFailed
                  ? void cancelClickSession(clickSession, cancelReasonRef.current || 'This view was cancelled.')
                  : returnToAdvertiser(clickSession)}
              >
                {cancelFailed ? 'Retry cancellation' : 'Return to advertiser page'}
              </Button>
              <p className={returnedEarly ? 'ptc-viewing-timer ptc-viewing-timer--warning' : 'ptc-viewing-timer'} role="status" aria-live="polite">
                Time remaining: {seconds}s
              </p>
              {returnedEarly ? <Notice kind="error">
                The timer is paused. Return to the advertiser page within {cancelCountdown}s or this view will be cancelled.
              </Notice> : null}
              {completing ? <p role="status">Verifying the completed view…</p> : null}
              {cancelling ? <p role="status">Cancelling this view session…</p> : null}
            </>
          ) : null}
          {clickSession && feedback?.kind === 'error' && !cancelFailed && !viewCancelled ? <Button type="button" busy={completing} onClick={() => { completedRef.current = true; void completeView(); }}>Retry reward confirmation</Button> : null}
          {result ? <Notice kind="success">Reward recorded: {formatCurrency(result.reward_amount, result.currency)}{result.referral_commission ? ` · Your referrer earned ${formatCurrency(result.referral_commission, 'USD')}` : ''}</Notice> : null}
        </Modal>
      ) : null}
    </div>
  );
}

export function ProfilePage() {
  const schema = z.object({
    first_name: z.string().min(1, 'Enter your first name.').max(150),
    last_name: z.string().min(1, 'Enter your last name.').max(150),
    mobile: z.string().max(40).optional(),
    address: z.string().max(255).optional(),
    state: z.string().max(100).optional(),
    zip: z.string().max(24).optional(),
    city: z.string().max(100).optional(),
    country: z.string().max(100).optional(),
  });
  type Values = z.infer<typeof schema>;
  const client = useQueryClient();
  const [feedback, setFeedback] = useState<Feedback>(null);
  const profile = useQuery({
    queryKey: ['profile', 'me'],
    queryFn: () => apiRequest<Values & { email: string; email_verified: boolean }>('/profiles/me/'),
    staleTime: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: 'always',
  });
  const { register, handleSubmit, reset, formState: { errors, isSubmitting } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { first_name: '', last_name: '', mobile: '', address: '', state: '', zip: '', city: '', country: '' },
  });
  const [searchParams] = useSearchParams();
  const uid = searchParams.get('verify_uid');
  const token = searchParams.get('verify_token');
  useEffect(() => {
    if (profile.data) reset(profile.data);
  }, [profile.data, reset]);
  useEffect(() => {
    if (!uid || !token) return;
    void apiRequest('/auth/email-verification/confirm/', { method: 'POST', body: JSON.stringify({ uid, token }) })
      .then(async () => {
        setFeedback({ kind: 'success', message: 'Email address verified.' });
        await Promise.all([
          client.invalidateQueries({ queryKey: authQueryKey }),
          client.invalidateQueries({ queryKey: ['profile', 'me'] }),
        ]);
      })
      .catch((error: unknown) => setFeedback({ kind: 'error', message: getApiErrorMessage(error) }));
  }, [client, token, uid]);
  const submit = async (values: Values) => {
    setFeedback(null);
    try {
      await apiRequest('/profiles/me/', { method: 'PATCH', body: JSON.stringify(values) });
      setFeedback({ kind: 'success', message: 'Profile updated.' });
      await client.invalidateQueries({ queryKey: ['profile', 'me'] });
      await client.invalidateQueries({ queryKey: authQueryKey });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    }
  };
  const requestVerification = async () => {
    try {
      await apiRequest('/auth/email-verification/', { method: 'POST', body: JSON.stringify({ email: profile.data?.email ?? '' }) });
      setFeedback({ kind: 'success', message: 'If verification is needed, instructions have been sent to your account email.' });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    }
  };
  if (profile.isLoading) return <div className="account-page" role="status">Loading profile…</div>;
  if (profile.isError) return <div className="account-page"><QueryError error={profile.error} /></div>;
  return (
    <div className="account-page account-form-page profile-settings-page">
      <PageTitle subtitle="Manage the personal and contact information associated with your account.">Profile settings</PageTitle>
      <FeedbackMessage feedback={feedback} />
      <section className="profile-settings-layout" aria-label="Profile settings form">
        <aside className="profile-account-card" aria-label="Account information">
          <p className="eyebrow">Account</p>
          <h2>Email and verification</h2>
          <div className="profile-email-row">
            <label htmlFor="profile-email">E-mail address
              <input id="profile-email" readOnly value={profile.data?.email ?? ''} />
            </label>
            <p className={profile.data?.email_verified ? 'verification-status is-verified' : 'verification-status'} role="status">
              {profile.data?.email_verified ? 'Email verified' : 'Email not verified'}
            </p>
            {!profile.data?.email_verified ? (
              <Button type="button" variant="outline" onClick={() => void requestVerification()}>
                Send verification email
              </Button>
            ) : null}
          </div>
        </aside>
        <form className="account-form-card profile-form" onSubmit={handleSubmit(submit)} noValidate>
          <section className="profile-form-section" aria-labelledby="profile-personal-heading">
            <div className="profile-form-heading">
              <p className="eyebrow">Personal details</p>
              <h2 id="profile-personal-heading">Name and contact</h2>
            </div>
            <div className="form-grid-two">
              <label><span>First name <em>*</em></span><input autoComplete="given-name" {...register('first_name')} />{errors.first_name ? <small className="field-error">{errors.first_name.message}</small> : null}</label>
              <label><span>Last name <em>*</em></span><input autoComplete="family-name" {...register('last_name')} />{errors.last_name ? <small className="field-error">{errors.last_name.message}</small> : null}</label>
              <label className="profile-country">Mobile number<input autoComplete="tel" {...register('mobile')} /></label>
            </div>
          </section>
          <section className="profile-form-section" aria-labelledby="profile-address-heading">
            <div className="profile-form-heading">
              <p className="eyebrow">Location</p>
              <h2 id="profile-address-heading">Mailing address</h2>
            </div>
            <div className="form-grid-two">
              <label className="profile-address-wide">Address<input autoComplete="street-address" {...register('address')} /></label>
              <label>City<input autoComplete="address-level2" {...register('city')} /></label>
              <label>State<input autoComplete="address-level1" {...register('state')} /></label>
              <label>Zip code<input autoComplete="postal-code" {...register('zip')} /></label>
              <label className="profile-country">Country<input autoComplete="country-name" {...register('country')} /></label>
            </div>
          </section>
          <div className="profile-form-actions">
            <Button type="submit" className="wide-button" busy={isSubmitting}>Save profile</Button>
          </div>
        </form>
      </section>
    </div>
  );
}

export function ChangePasswordPage() {
  const schema = z.object({
    current_password: z.string().min(1, 'Enter your current password.'),
    password: z.string().min(12, 'Use at least 12 characters.'),
    confirm_password: z.string().min(1, 'Confirm your new password.'),
  }).refine((value) => value.password === value.confirm_password, { message: 'Passwords do not match.', path: ['confirm_password'] });
  type Values = z.infer<typeof schema>;
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<Values>({ resolver: zodResolver(schema) });
  const [feedback, setFeedback] = useState<Feedback>(null);
  const submit = async (values: Values) => {
    setFeedback(null);
    try {
      await apiRequest('/auth/password/change/', { method: 'POST', body: JSON.stringify(values) });
      setFeedback({ kind: 'success', message: 'Password changed. Your current session remains active; other sessions were revoked.' });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    }
  };
  return (
    <div className="account-page account-form-page">
      <form className="account-form-card password-form" onSubmit={handleSubmit(submit)} noValidate>
        <label><span>Current password <em>*</em></span><input type="password" autoComplete="current-password" {...register('current_password')} />{errors.current_password ? <small className="field-error">{errors.current_password.message}</small> : null}</label>
        <label><span>New password <em>*</em></span><input type="password" autoComplete="new-password" {...register('password')} />{errors.password ? <small className="field-error">{errors.password.message}</small> : null}</label>
        <label><span>Confirm password <em>*</em></span><input type="password" autoComplete="new-password" {...register('confirm_password')} />{errors.confirm_password ? <small className="field-error">{errors.confirm_password.message}</small> : null}</label>
        <Button type="submit" className="wide-button" busy={isSubmitting}>Change password</Button>
        <FeedbackMessage feedback={feedback} />
      </form>
    </div>
  );
}

export function TwoFactorPage() {
  const auth = useAuth();
  const client = useQueryClient();
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [recoveryCodes, setRecoveryCodes] = useState<string[]>([]);
  const [feedback, setFeedback] = useState<Feedback>(null);
  const statusQuery = useQuery({ queryKey: authQueryKey, queryFn: async () => (await apiRequest<{ user: typeof auth.user }>('/auth/me/')).user });
  const setupSchema = z.object({ password: z.string().min(1, 'Enter your current password.') });
  const otpSchema = z.object({ otp: z.string().regex(/^\d{6}$/, 'Enter a 6-digit code.') });
  const passwordOtpSchema = z.object({ password: z.string().min(1), otp: z.string().regex(/^\d{6}$/) });
  const setupForm = useForm<{ password: string }>({ resolver: zodResolver(setupSchema) });
  const enableForm = useForm<{ otp: string }>({ resolver: zodResolver(otpSchema) });
  const disableForm = useForm<{ password: string; otp: string }>({ resolver: zodResolver(passwordOtpSchema) });
  const recoveryForm = useForm<{ password: string; otp: string }>({ resolver: zodResolver(passwordOtpSchema) });
  const enabled = statusQuery.data?.two_factor_enabled ?? false;
  const startSetup = async ({ password }: { password: string }) => {
    try {
      const response = await apiRequest<{ secret: string; otpauth_uri: string }>('/auth/2fa/setup/', { method: 'POST', body: JSON.stringify({ password }) });
      setSetup(response);
      setFeedback({ kind: 'success', message: 'Scan or enter the setup key, then verify a current authenticator code.' });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    }
  };
  const enable = async ({ otp }: { otp: string }) => {
    try {
      const response = await apiRequest<{ enabled: boolean; recovery_codes: string[] }>('/auth/2fa/enable/', { method: 'POST', body: JSON.stringify({ otp }) });
      setRecoveryCodes(response.recovery_codes);
      setSetup(null);
      setFeedback({ kind: 'success', message: 'Two-factor authentication enabled. Save these recovery codes now.' });
      await client.invalidateQueries({ queryKey: authQueryKey });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    }
  };
  const disable = async ({ password, otp }: { password: string; otp: string }) => {
    try {
      await apiRequest('/auth/2fa/disable/', { method: 'POST', body: JSON.stringify({ password, otp }) });
      setFeedback({ kind: 'success', message: 'Two-factor authentication disabled.' });
      await client.invalidateQueries({ queryKey: authQueryKey });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    }
  };
  const rotateCodes = async ({ password, otp }: { password: string; otp: string }) => {
    try {
      const response = await apiRequest<{ recovery_codes: string[] }>('/auth/2fa/recovery-codes/rotate/', { method: 'POST', body: JSON.stringify({ password, otp }) });
      setRecoveryCodes(response.recovery_codes);
      setFeedback({ kind: 'success', message: 'Recovery codes rotated. Save the new codes now.' });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    }
  };
  const copySecret = async () => {
    if (!setup?.secret) return;
    try { await navigator.clipboard.writeText(setup.secret); setFeedback({ kind: 'success', message: 'Setup key copied.' }); }
    catch (error) { setFeedback({ kind: 'error', message: getApiErrorMessage(error) }); }
  };
  return (
    <div className="account-page">
      <PageTitle>Two-factor authentication</PageTitle>
      {statusQuery.isError ? <QueryError error={statusQuery.error} /> : null}
      <FeedbackMessage feedback={feedback} />
      {recoveryCodes.length ? <Notice kind="info"><strong>Recovery codes — shown once</strong><p>{recoveryCodes.join(' · ')}</p><Button type="button" variant="outline" onClick={() => void navigator.clipboard.writeText(recoveryCodes.join('\n'))}>Copy codes</Button></Notice> : null}
      <div className="twofactor-grid">
        {!enabled ? (
          <section className="twofactor-card">
            <h2>Set up authenticator</h2>
            {setup ? (
              <div className="twofactor-content">
                <p>Add this account to an authenticator app with the URI or enter the secret manually.</p>
                <label>Setup key<div className="setup-key"><input readOnly value={setup.secret} /><Button variant="outline" type="button" onClick={() => void copySecret()}><Copy size={17} /></Button></div></label>
                <label>Authenticator URI<input readOnly value={setup.otpauth_uri} /></label>
                <form className="stack-form" onSubmit={enableForm.handleSubmit(enable)} noValidate>
                  <label>Current code<input inputMode="numeric" autoComplete="one-time-code" {...enableForm.register('otp')} /></label>
                  {enableForm.formState.errors.otp ? <small className="field-error">{enableForm.formState.errors.otp.message}</small> : null}
                  <Button type="submit" busy={enableForm.formState.isSubmitting}>Enable 2FA</Button>
                </form>
              </div>
            ) : (
              <form className="twofactor-content stack-form" onSubmit={setupForm.handleSubmit(startSetup)} noValidate>
                <p>Re-enter your password to generate a temporary setup secret.</p>
                <label>Current password<input type="password" autoComplete="current-password" {...setupForm.register('password')} /></label>
                {setupForm.formState.errors.password ? <small className="field-error">{setupForm.formState.errors.password.message}</small> : null}
                <Button type="submit" busy={setupForm.formState.isSubmitting}>Start secure setup</Button>
              </form>
            )}
          </section>
        ) : (
          <section className="twofactor-card">
            <h2>2FA is enabled</h2>
            <form className="twofactor-content stack-form" onSubmit={disableForm.handleSubmit(disable)} noValidate>
              <label>Password<input type="password" autoComplete="current-password" {...disableForm.register('password')} /></label>
              <label>Current authenticator code<input inputMode="numeric" {...disableForm.register('otp')} /></label>
              <Button type="submit" variant="outline" busy={disableForm.formState.isSubmitting}>Disable 2FA</Button>
            </form>
            <form className="twofactor-content stack-form" onSubmit={recoveryForm.handleSubmit(rotateCodes)} noValidate>
              <h3>Rotate recovery codes</h3>
              <label>Password<input type="password" {...recoveryForm.register('password')} /></label>
              <label>Current authenticator code<input inputMode="numeric" {...recoveryForm.register('otp')} /></label>
              <Button type="submit" busy={recoveryForm.formState.isSubmitting}>Generate new codes</Button>
            </form>
          </section>
        )}
      </div>
      <SessionList />
    </div>
  );
}

function SessionList() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ['sessions'], queryFn: () => apiRequest<{ results: { id: string; current: boolean; expires_at: string }[] }>('/auth/sessions/') });
  const [feedback, setFeedback] = useState<Feedback>(null);
  const revoke = async (id: string) => {
    try {
      await apiRequest(`/auth/sessions/${id}/revoke/`, { method: 'DELETE' });
      setFeedback({ kind: 'success', message: 'Session revoked.' });
      await client.invalidateQueries({ queryKey: ['sessions'] });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    }
  };
  return (
    <section className="twofactor-card">
      <h2>Active sessions</h2>
      {query.isLoading ? <p role="status">Loading sessions…</p> : null}
      {query.isError ? <QueryError error={query.error} /> : null}
      {query.data?.results.length === 0 ? <EmptyState title="No active sessions found" /> : null}
      {query.data?.results.map((session) => <div className="session-row" key={session.id}><span>{session.current ? 'This session' : 'Other session'} · expires <DateLabel value={session.expires_at} /></span>{!session.current ? <Button type="button" variant="outline" onClick={() => void revoke(session.id)}>Revoke</Button> : null}</div>)}
      <FeedbackMessage feedback={feedback} />
    </section>
  );
}

export function TicketListPage() {
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<string | null>(null);
  const query = useApiPage<Ticket>('tickets', '/tickets/', page);
  const columns: ApiColumn<Ticket>[] = [
    { key: 'subject', label: 'Subject', render: (item) => <button className="text-button" type="button" onClick={() => setSelected(item.id)}>{item.subject}</button> },
    { key: 'status', label: 'Status', render: (item) => item.status },
    { key: 'priority', label: 'Priority', render: (item) => item.priority },
    { key: 'updated', label: 'Last updated', render: (item) => <DateLabel value={item.updated_at} /> },
  ];
  return (
    <div className="account-page">
      <PageTitle action={<Link className="button button--outline" to="/ticket/new"><Plus size={17} /> New ticket</Link>}>Support tickets</PageTitle>
      <ApiTable query={query} columns={columns} page={page} onPageChange={setPage} rowKey={(item) => item.id} emptyTitle="No support tickets" />
      {selected ? <TicketDetail ticketId={selected} onClose={() => setSelected(null)} /> : null}
    </div>
  );
}

function TicketDetail({ ticketId, onClose }: { ticketId: string; onClose: () => void }) {
  const client = useQueryClient();
  const [feedback, setFeedback] = useState<Feedback>(null);
  const ticket = useQuery({ queryKey: ['ticket', ticketId], queryFn: () => apiRequest<Ticket>(`/tickets/${ticketId}/`) });
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const reply = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (message.trim().length < 10) {
      setFeedback({ kind: 'error', message: 'Please enter at least 10 characters.' });
      return;
    }
    setBusy(true);
    setFeedback(null);
    try {
      await apiRequest(`/tickets/${ticketId}/messages/`, { method: 'POST', body: JSON.stringify({ message }) });
      setMessage('');
      setFeedback({ kind: 'success', message: 'Reply saved.' });
      await client.invalidateQueries({ queryKey: ['ticket', ticketId] });
      await client.invalidateQueries({ queryKey: ['tickets'] });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally { setBusy(false); }
  };
  return (
    <Modal title={ticket.data?.subject ?? 'Ticket details'} onClose={onClose}>
      {ticket.isLoading ? <p role="status">Loading conversation…</p> : null}
      {ticket.isError ? <QueryError error={ticket.error} /> : null}
      {ticket.data ? <>
        <p>Status: {ticket.data.status} · Priority: {ticket.data.priority}</p>
        <div className="ticket-conversation">{ticket.data.messages?.map((item) => <article key={item.id}><p>{item.message}</p><small><DateLabel value={item.created_at} /></small></article>)}</div>
        <FeedbackMessage feedback={feedback} />
        {ticket.data.status !== 'closed' && ticket.data.status !== 'resolved' ? <form className="stack-form" onSubmit={reply}><label>Reply<textarea rows={4} value={message} onChange={(event) => setMessage(event.target.value)} /></label><Button type="submit" busy={busy}>Send reply</Button></form> : <EmptyState title="This ticket is closed" />}
      </> : null}
    </Modal>
  );
}

export function NewTicketPage() {
  const schema = z.object({
    subject: z.string().min(3, 'Enter a subject.').max(180),
    priority: z.enum(['low', 'medium', 'high']),
    message: z.string().min(10, 'Please enter at least 10 characters.').max(10000),
  });
  type Values = z.infer<typeof schema>;
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { priority: 'medium' } });
  const [feedback, setFeedback] = useState<Feedback>(null);
  const navigate = useNavigate();
  const client = useQueryClient();
  const submit = async (values: Values) => {
    setFeedback(null);
    try {
      await apiRequest('/tickets/', { method: 'POST', body: JSON.stringify(values) });
      await client.invalidateQueries({ queryKey: ['tickets'] });
      navigate('/ticket', { replace: true });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    }
  };
  return (
    <div className="account-page ticket-form-page">
      <div className="ticket-page-actions"><Link className="button button--outline" to="/ticket">My tickets</Link></div>
      <form className="ticket-form-card" onSubmit={handleSubmit(submit)} noValidate>
        <h2>Open a support ticket</h2>
        <div className="ticket-fields-grid">
          <label><span>Subject <em>*</em></span><input {...register('subject')} />{errors.subject ? <small className="field-error">{errors.subject.message}</small> : null}</label>
          <label><span>Priority <em>*</em></span><select {...register('priority')}><option value="high">High</option><option value="medium">Normal</option><option value="low">Low</option></select></label>
        </div>
        <label><span>Message <em>*</em></span><textarea rows={6} {...register('message')} />{errors.message ? <small className="field-error">{errors.message.message}</small> : null}</label>
        <p>File attachments are currently disabled by the backend until upload limits and malware scanning are configured.</p>
        <div className="ticket-form-actions"><Button type="submit" busy={isSubmitting}><ArrowUpFromLine size={17} /> Submit ticket</Button></div>
        <FeedbackMessage feedback={feedback} />
      </form>
    </div>
  );
}
