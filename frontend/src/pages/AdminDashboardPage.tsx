import { useRef, useState, type FormEvent } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ArrowDownToLine,
  ArrowUpFromLine,
  BadgeDollarSign,
  FileDown,
  FileCheck2,
  Globe2,
  Headset,
  RefreshCw,
  ShieldCheck,
  Upload,
  UsersRound,
} from 'lucide-react';
import { Button, EmptyState, Modal, Notice } from '../components/Primitives';
import { apiRequest, getApiErrorMessage, withQuery, type ApiPage } from '../lib/api';
import { formatCurrency } from '../lib/money';

type AdminOverview = {
  users_total: number;
  users_active: number;
  users_joined_today: number;
  subscriptions_active: number;
  deposits_pending: number;
  withdrawals_pending: number;
  advertisements_pending: number;
  tickets_open: number;
  commissions_pending: number;
};

type AdminUser = {
  id: string;
  email: string;
  first_name: string;
  last_name: string;
  status: 'active' | 'suspended' | 'closed';
  status_reason: string;
  withdrawal_wait_days_override: number | null;
  withdrawal_restriction_exempt: boolean;
  email_verified: boolean;
  is_staff: boolean;
  date_joined: string;
  has_active_plan: boolean;
  balances: { currency: string; available: string }[];
};

type WithdrawalPolicyForm = {
  mode: 'default' | 'custom' | 'unrestricted';
  days: string;
};

type AdminWallet = {
  currency: string;
  status: string;
  available: string;
  reserved: string;
};

type AdminFinancialUser = Pick<AdminUser, 'id' | 'email' | 'first_name' | 'last_name'>;
type AdminFinancialOperation = 'deposit' | 'withdrawal' | 'adjustment';
type AdminFinancialTransaction = {
  id: string;
  type: string;
  side: string;
  amount: string;
  currency: string;
  created_at: string;
  admin_operation: string | null;
  admin_manual: boolean;
  description: string;
  reference: string;
  withdrawal_status: string | null;
  external_payment: boolean | null;
};

type AdminTicket = {
  id: string;
  subject: string;
  status: 'open' | 'in_progress' | 'waiting' | 'resolved' | 'closed';
  priority: 'low' | 'normal' | 'high';
  updated_at: string;
};

type AdminTicketDetail = AdminTicket & {
  user_email: string;
  messages: {
    id: string;
    sender_id: string;
    sender_email: string;
    sender_is_staff: boolean;
    message: string;
    created_at: string;
  }[];
};

type AdminDeposit = {
  id: string;
  user_id: string;
  user_email: string;
  provider: string;
  reference: string;
  amount: string;
  currency: string;
  asset: string;
  network: string;
  wallet_address: string;
  transaction_hash: string;
  status: string;
  rejection_reason: string;
  created_at: string;
};

type AdminWithdrawal = {
  id: string;
  user_id: string;
  user_email: string;
  amount: string;
  fee_amount: string;
  net_amount: string;
  currency: string;
  network: string;
  payout_currency: string;
  payout_amount: string;
  status: string;
  rejection_reason: string;
  payout_reference: string;
  payout_destination: string;
  submitted_at: string;
};

type Plan = {
  id: string;
  code: string;
  name: string;
  description: string;
  price: string;
  currency: string;
  version: number;
  features: Record<string, unknown>;
};

type AdminCoupon = {
  id: string;
  code: string;
  discount_type: 'percentage' | 'fixed';
  discount_value: string;
  currency: string;
  is_active: boolean;
  starts_at: string | null;
  ends_at: string | null;
  max_uses: number | null;
  usage_count: number;
  created_at: string;
};

type AdminPlanGrant = {
  id: string;
  user_id: string;
  user_email: string;
  plan_id: string;
  plan_code: string;
  status: 'active' | 'revoked';
  starts_at: string;
  ends_at: string;
  duration_days: number;
  reason: string;
  granted_by: string;
  created_at: string;
};

type PlatformAdvertisement = {
  id: string;
  title: string;
  destination_url: string;
  duration_seconds: number;
  budget: string;
  reward_per_view: string;
  max_impressions: number;
  completed_impressions: number;
  amount_spent: string;
  status: string;
  created_at: string;
};

type CustomerAdvertisement = {
  id: string;
  owner_email: string;
  title: string;
  description: string;
  destination_url: string;
  duration_seconds: number;
  budget: string;
  currency: string;
  reward_per_view: string | null;
  max_impressions: number | null;
  completed_impressions: number;
  amount_spent: string;
  funding_status: string;
  created_at: string;
};

type PtcFinancialSummary = {
  currencies: {
    currency: string;
    customer_ad_views: number;
    customer_advertiser_paid: string;
    customer_ad_viewer_rewards: string;
    platform_ad_views: number;
    platform_ad_viewer_rewards: string;
    customer_ad_referral_cost: string;
    platform_ad_referral_cost: string;
    total_referral_cost: string;
    platform_ptc_cost: string;
  }[];
};

type AdminTab = 'overview' | 'users' | 'financial' | 'tickets' | 'plans' | 'ptc';

const tabs: { id: AdminTab; label: string }[] = [
  { id: 'overview', label: 'Overview' },
  { id: 'users', label: 'Users' },
  { id: 'financial', label: 'Financial requests' },
  { id: 'tickets', label: 'Support tickets' },
  { id: 'plans', label: 'Plans & pricing' },
  { id: 'ptc', label: 'PTC advertisements' },
];

const metrics = [
  { key: 'users_total', label: 'Total users', detail: 'Registered accounts', icon: UsersRound },
  { key: 'users_active', label: 'Active users', detail: 'Accounts in good standing', icon: ShieldCheck },
  { key: 'users_joined_today', label: 'Joined today', detail: 'New accounts today', icon: UsersRound },
  { key: 'subscriptions_active', label: 'Active plans', detail: 'Current subscriptions', icon: BadgeDollarSign },
  { key: 'deposits_pending', label: 'Pending deposits', detail: 'Awaiting review', icon: ArrowDownToLine, attention: true },
  { key: 'withdrawals_pending', label: 'Pending withdrawals', detail: 'Awaiting review or payout', icon: ArrowUpFromLine, attention: true },
  { key: 'advertisements_pending', label: 'Ads to review', detail: 'Awaiting approval', icon: FileCheck2, attention: true },
  { key: 'tickets_open', label: 'Open support tickets', detail: 'Need a staff response', icon: Headset, attention: true },
  { key: 'commissions_pending', label: 'Pending commissions', detail: 'Awaiting approval', icon: BadgeDollarSign, attention: true },
] as const;

const apiOrigin = (import.meta.env.VITE_API_BASE_URL ?? (import.meta.env.DEV ? 'http://localhost:8000' : '')).replace(/\/$/, '');
const djangoAdminUrl = `${apiOrigin}/admin/`;

function formatDate(value: string) {
  return new Date(value).toLocaleString();
}

function addDecimalAmounts(left: string, right: string, subtract = false): string {
  const parse = (value: string) => {
    const match = /^(\d+)(?:\.(\d+))?$/.exec(value);
    if (!match) return null;
    return { whole: match[1], fraction: match[2] ?? '' };
  };
  const first = parse(left);
  const second = parse(right);
  if (!first || !second) return '—';
  const precision = Math.max(first.fraction.length, second.fraction.length);
  const scale = 10n ** BigInt(precision);
  const toUnits = (value: { whole: string; fraction: string }) => (
    BigInt(value.whole) * scale + BigInt(value.fraction.padEnd(precision, '0') || '0')
  );
  const result = toUnits(first) + (subtract ? -toUnits(second) : toUnits(second));
  const whole = (result / scale).toString();
  const fraction = (result % scale).toString().padStart(precision, '0').replace(/0+$/, '');
  return fraction ? `${whole}.${fraction}` : whole;
}

function compareDecimalAmounts(left: string, right: string): number | null {
  const parse = (value: string) => {
    const match = /^(\d+)(?:\.(\d+))?$/.exec(value);
    if (!match) return null;
    return { whole: match[1], fraction: match[2] ?? '' };
  };
  const first = parse(left);
  const second = parse(right);
  if (!first || !second) return null;
  const precision = Math.max(first.fraction.length, second.fraction.length);
  const scale = 10n ** BigInt(precision);
  const toUnits = (value: { whole: string; fraction: string }) => (
    BigInt(value.whole) * scale + BigInt(value.fraction.padEnd(precision, '0') || '0')
  );
  const firstUnits = toUnits(first);
  const secondUnits = toUnits(second);
  return firstUnits === secondUnits ? 0 : firstUnits < secondUnits ? -1 : 1;
}

function downloadPlatformAdvertisementTemplate() {
  const content = '\uFEFFtitle,destination_url,description,duration_seconds,reward_per_view,budget,max_impressions\r\n';
  const url = URL.createObjectURL(new Blob([content], { type: 'text/csv;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = 'platform-advertisements-template.csv';
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

export function AdminDashboardPage() {
  const [tab, setTab] = useState<AdminTab>('overview');
  const [feedback, setFeedback] = useState<{ kind: 'error' | 'success'; message: string } | null>(null);
  const [userSearch, setUserSearch] = useState('');
  const [submittedUserSearch, setSubmittedUserSearch] = useState('');
  const [userPage, setUserPage] = useState(1);
  const [ticketPage, setTicketPage] = useState(1);
  const [userStatuses, setUserStatuses] = useState<Record<string, AdminUser['status']>>({});
  const [userReasons, setUserReasons] = useState<Record<string, string>>({});
  const [userWithdrawalPolicies, setUserWithdrawalPolicies] = useState<Record<string, WithdrawalPolicyForm>>({});
  const [savingUserId, setSavingUserId] = useState<string | null>(null);
  const [financialOperation, setFinancialOperation] = useState<AdminFinancialOperation>('deposit');
  const [financialUserSearch, setFinancialUserSearch] = useState('');
  const [submittedFinancialUserSearch, setSubmittedFinancialUserSearch] = useState('');
  const [financialUser, setFinancialUser] = useState<AdminFinancialUser | null>(null);
  const [financialForm, setFinancialForm] = useState({
    amount: '',
    currency: 'USD',
    adjustment: 'add' as 'add' | 'deduct',
    reason: '',
    reference: '',
    destination: '',
    payoutStatus: 'pending' as 'pending' | 'paid',
  });
  const [financialIdempotencyKey, setFinancialIdempotencyKey] = useState('');
  const [financialSubmitting, setFinancialSubmitting] = useState(false);
  const [financialConfirmationOpen, setFinancialConfirmationOpen] = useState(false);
  const [financialFeedback, setFinancialFeedback] = useState<{ kind: 'error' | 'success'; message: string } | null>(null);
  const [selectedTicketId, setSelectedTicketId] = useState<string | null>(null);
  const [ticketStatus, setTicketStatus] = useState<AdminTicket['status']>('open');
  const [ticketReply, setTicketReply] = useState('');
  const [ticketBusy, setTicketBusy] = useState(false);
  const [planPrices, setPlanPrices] = useState<Record<string, { price: string; reason: string }>>({});
  const [savingPlanId, setSavingPlanId] = useState<string | null>(null);
  const [couponValues, setCouponValues] = useState({
    code: '',
    discount_type: 'percentage' as AdminCoupon['discount_type'],
    discount_value: '',
    currency: 'USD',
    max_uses: '',
    starts_at: '',
    ends_at: '',
    is_active: true,
  });
  const [savingCoupon, setSavingCoupon] = useState(false);
  const [planGrantValues, setPlanGrantValues] = useState({
    user_id: '',
    plan_id: '',
    starts_at: '',
    duration_days: '30',
    reason: '',
  });
  const [savingPlanGrant, setSavingPlanGrant] = useState(false);
  const [reviewingFinancialId, setReviewingFinancialId] = useState<string | null>(null);
  const [depositReasons, setDepositReasons] = useState<Record<string, string>>({});
  const [verifiedDeposits, setVerifiedDeposits] = useState<Record<string, boolean>>({});
  const [withdrawalReasons, setWithdrawalReasons] = useState<Record<string, string>>({});
  const [withdrawalReferences, setWithdrawalReferences] = useState<Record<string, string>>({});
  const [withdrawalEvidence, setWithdrawalEvidence] = useState<Record<string, { destination_mask: string; executed_at: string; supporting_reference: string; confirmed: boolean }>>({});
  const [platformAdValues, setPlatformAdValues] = useState({
    title: '',
    destination_url: '',
    description: '',
    duration_seconds: '15',
    reward_per_view: '1.00',
    budget: '',
    max_impressions: '',
  });
  const [savingPlatformAd, setSavingPlatformAd] = useState(false);
  const [platformAdBulkFile, setPlatformAdBulkFile] = useState<File | null>(null);
  const [savingPlatformAdBulk, setSavingPlatformAdBulk] = useState(false);
  const platformAdBulkFileInput = useRef<HTMLInputElement>(null);
  const [reviewReasons, setReviewReasons] = useState<Record<string, string>>({});
  const [reviewingAdId, setReviewingAdId] = useState<string | null>(null);
  const client = useQueryClient();

  const overview = useQuery({
    queryKey: ['admin-dashboard'],
    queryFn: () => apiRequest<AdminOverview>('/admin/dashboard/'),
    enabled: tab === 'overview',
  });
  const users = useQuery({
    queryKey: ['admin-users', submittedUserSearch, userPage],
    queryFn: () => apiRequest<ApiPage<AdminUser>>(withQuery('/admin/users/', {
      q: submittedUserSearch,
      page: userPage,
      page_size: 25,
    })),
    enabled: tab === 'users',
  });
  const financialUsers = useQuery({
    queryKey: ['admin-financial-users', submittedFinancialUserSearch],
    queryFn: () => apiRequest<{ results: AdminFinancialUser[] }>(withQuery('/admin/financial/users/', { q: submittedFinancialUserSearch })),
    enabled: tab === 'financial' && submittedFinancialUserSearch.length > 0,
  });
  const financialWallets = useQuery({
    queryKey: ['admin-user-wallets', financialUser?.id],
    queryFn: () => apiRequest<AdminWallet[]>(`/admin/users/${financialUser?.id}/wallets/`),
    enabled: Boolean(financialUser),
  });
  const financialTransactions = useQuery({
    queryKey: ['admin-financial-user-transactions', financialUser?.id],
    queryFn: () => apiRequest<AdminFinancialTransaction[]>(`/admin/financial/users/${financialUser?.id}/transactions/`),
    enabled: Boolean(financialUser),
  });
  const tickets = useQuery({
    queryKey: ['admin-tickets', ticketPage],
    queryFn: () => apiRequest<ApiPage<AdminTicket>>(withQuery('/admin/tickets/', { page: ticketPage, page_size: 25 })),
    enabled: tab === 'tickets',
  });
  const ticketDetail = useQuery({
    queryKey: ['admin-ticket', selectedTicketId],
    queryFn: () => apiRequest<AdminTicketDetail>(`/admin/tickets/${selectedTicketId}/`),
    enabled: Boolean(selectedTicketId),
  });
  const plans = useQuery({
    queryKey: ['plans'],
    queryFn: () => apiRequest<ApiPage<Plan>>('/plans/?page_size=50'),
    enabled: tab === 'plans',
  });
  const coupons = useQuery({
    queryKey: ['admin-coupons'],
    queryFn: () => apiRequest<ApiPage<AdminCoupon>>('/admin/coupons/?page_size=50'),
    enabled: tab === 'plans',
  });
  const planGrants = useQuery({
    queryKey: ['admin-plan-grants'],
    queryFn: () => apiRequest<ApiPage<AdminPlanGrant>>('/admin/plan-grants/?page_size=50'),
    enabled: tab === 'plans',
  });
  const deposits = useQuery({
    queryKey: ['admin-deposits'],
    queryFn: () => apiRequest<ApiPage<AdminDeposit>>('/admin/deposits/?page_size=50'),
    enabled: tab === 'financial',
  });
  const withdrawals = useQuery({
    queryKey: ['admin-withdrawals'],
    queryFn: () => apiRequest<ApiPage<AdminWithdrawal>>('/admin/withdrawals/?page_size=50'),
    enabled: tab === 'financial',
  });
  const platformAds = useQuery({
    queryKey: ['admin-platform-ads'],
    queryFn: () => apiRequest<ApiPage<PlatformAdvertisement>>('/admin/ptc/advertisements/?page_size=50'),
    enabled: tab === 'ptc',
  });
  const customerAds = useQuery({
    queryKey: ['admin-ptc-review-queue'],
    queryFn: () => apiRequest<ApiPage<CustomerAdvertisement>>('/admin/ptc/review-queue/?page_size=50'),
    enabled: tab === 'ptc',
  });
  const ptcFinancialSummary = useQuery({
    queryKey: ['admin-ptc-financial-summary'],
    queryFn: () => apiRequest<PtcFinancialSummary>('/admin/ptc/financial-summary/'),
    enabled: tab === 'ptc',
  });

  const saveUserStatus = async (user: AdminUser) => {
    setFeedback(null);
    setSavingUserId(user.id);
    const policy: WithdrawalPolicyForm = userWithdrawalPolicies[user.id] ?? {
      mode: user.withdrawal_restriction_exempt
        ? 'unrestricted'
        : user.withdrawal_wait_days_override === null ? 'default' : 'custom',
      days: user.withdrawal_wait_days_override?.toString() ?? '',
    };
    try {
      const updated = await apiRequest<AdminUser>(`/admin/users/${user.id}/`, {
        method: 'PATCH',
        body: JSON.stringify({
          status: userStatuses[user.id] ?? user.status,
          reason: userReasons[user.id] ?? user.status_reason,
          withdrawal_wait_days_override: policy.mode === 'custom' ? Number(policy.days) : null,
          withdrawal_restriction_exempt: policy.mode === 'unrestricted',
        }),
      });
      setUserReasons((current) => ({ ...current, [user.id]: updated.status_reason }));
      setFeedback({ kind: 'success', message: `Account settings updated for ${user.email}.` });
      await client.invalidateQueries({ queryKey: ['admin-users'] });
      await client.invalidateQueries({ queryKey: ['admin-dashboard'] });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setSavingUserId(null);
    }
  };

  const updateFinancialForm = (patch: Partial<typeof financialForm>) => {
    setFinancialForm((current) => ({ ...current, ...patch }));
    setFinancialIdempotencyKey(crypto.randomUUID());
  };

  const chooseFinancialUser = (user: AdminFinancialUser) => {
    setFinancialUser(user);
    setFinancialForm({
      amount: '',
      currency: 'USD',
      adjustment: 'add',
      reason: '',
      reference: '',
      destination: '',
      payoutStatus: 'pending',
    });
    setFinancialIdempotencyKey(crypto.randomUUID());
    setFinancialFeedback(null);
  };

  const requestFinancialConfirmation = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!financialUser) return;
    if (financialOperation === 'adjustment' && !financialForm.reason.trim()) {
      setFinancialFeedback({ kind: 'error', message: 'A reason is required for balance adjustments.' });
      return;
    }
    if (financialOperation === 'withdrawal' && financialForm.payoutStatus === 'paid' && !financialForm.reference.trim()) {
      setFinancialFeedback({ kind: 'error', message: 'Add the external payment reference before confirming a paid withdrawal.' });
      return;
    }
    setFinancialFeedback(null);
    setFinancialConfirmationOpen(true);
  };

  const createFinancialTransaction = async () => {
    if (!financialUser) return;
    setFinancialSubmitting(true);
    try {
      const result = await apiRequest<{
        operation: string;
        amount: string;
        currency: string;
        available_balance: string;
        status: string;
      }>('/admin/wallet-transactions/', {
        method: 'POST',
        headers: { 'Idempotency-Key': financialIdempotencyKey },
        body: JSON.stringify({
          user_id: financialUser.id,
          operation: financialOperation === 'adjustment'
            ? financialForm.adjustment === 'add' ? 'balance_credit' : 'balance_debit'
            : financialOperation,
          amount: financialForm.amount,
          currency: financialOperation === 'deposit' ? 'USD' : financialForm.currency,
          reason: financialForm.reason.trim(),
          reference: financialForm.reference.trim(),
          payout_destination: financialForm.destination.trim(),
          payout_status: financialOperation === 'withdrawal' ? financialForm.payoutStatus : 'pending',
        }),
      });
      const operationLabel = financialOperation === 'deposit'
        ? 'Manual deposit recorded'
        : financialOperation === 'withdrawal'
          ? `Manual withdrawal recorded as ${result.status}`
          : `Balance ${financialForm.adjustment === 'add' ? 'increased' : 'reduced'}`;
      setFinancialFeedback({
        kind: 'success',
        message: `${operationLabel} for ${financialUser.email}. Available balance: ${formatCurrency(result.available_balance, result.currency)}.`,
      });
      setFinancialConfirmationOpen(false);
      setFinancialForm((current) => ({ ...current, amount: '', reason: '', reference: '', destination: '' }));
      setFinancialIdempotencyKey(crypto.randomUUID());
      await Promise.all([
        client.invalidateQueries({ queryKey: ['admin-user-wallets', financialUser.id] }),
        client.invalidateQueries({ queryKey: ['admin-financial-user-transactions', financialUser.id] }),
        client.invalidateQueries({ queryKey: ['admin-withdrawals'] }),
        client.invalidateQueries({ queryKey: ['transactions'] }),
        client.invalidateQueries({ queryKey: ['wallets'] }),
        client.invalidateQueries({ queryKey: ['withdrawals'] }),
      ]);
    } catch (error) {
      setFinancialFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setFinancialSubmitting(false);
    }
  };

  const updateTicketStatus = async () => {
    if (!selectedTicketId) return;
    setFeedback(null);
    setTicketBusy(true);
    try {
      await apiRequest(`/admin/tickets/${selectedTicketId}/`, {
        method: 'PATCH',
        body: JSON.stringify({ status: ticketStatus }),
      });
      setFeedback({ kind: 'success', message: 'Ticket status updated.' });
      await client.invalidateQueries({ queryKey: ['admin-ticket', selectedTicketId] });
      await client.invalidateQueries({ queryKey: ['admin-tickets'] });
      await client.invalidateQueries({ queryKey: ['admin-dashboard'] });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setTicketBusy(false);
    }
  };

  const replyToTicket = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedTicketId || !ticketReply.trim()) return;
    setFeedback(null);
    setTicketBusy(true);
    try {
      await apiRequest(`/admin/tickets/${selectedTicketId}/messages/`, {
        method: 'POST',
        body: JSON.stringify({ message: ticketReply.trim() }),
      });
      setTicketReply('');
      setFeedback({ kind: 'success', message: 'Your reply was sent to the ticket owner.' });
      await client.invalidateQueries({ queryKey: ['admin-ticket', selectedTicketId] });
      await client.invalidateQueries({ queryKey: ['admin-tickets'] });
      await client.invalidateQueries({ queryKey: ['admin-dashboard'] });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setTicketBusy(false);
    }
  };

  const publishPlanPrice = async (event: FormEvent<HTMLFormElement>, plan: Plan) => {
    event.preventDefault();
    const values = planPrices[plan.id] ?? { price: plan.price, reason: '' };
    setFeedback(null);
    setSavingPlanId(plan.id);
    try {
      await apiRequest(`/admin/plans/${plan.id}/price/`, {
        method: 'POST',
        body: JSON.stringify(values),
      });
      setFeedback({ kind: 'success', message: `${plan.name} price updated. A new plan version is now active.` });
      await client.invalidateQueries({ queryKey: ['plans'] });
      await client.invalidateQueries({ queryKey: ['admin-dashboard'] });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setSavingPlanId(null);
    }
  };

  const grantPlan = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFeedback(null);
    setSavingPlanGrant(true);
    try {
      await apiRequest('/admin/plan-grants/', {
        method: 'POST',
        body: JSON.stringify({
          ...planGrantValues,
          starts_at: planGrantValues.starts_at || null,
          duration_days: Number(planGrantValues.duration_days),
        }),
      });
      setPlanGrantValues({ user_id: '', plan_id: '', starts_at: '', duration_days: '30', reason: '' });
      setFeedback({ kind: 'success', message: 'Complimentary plan granted without a wallet deduction.' });
      await client.invalidateQueries({ queryKey: ['admin-plan-grants'] });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setSavingPlanGrant(false);
    }
  };

  const revokePlanGrant = async (grant: AdminPlanGrant) => {
    setFeedback(null);
    try {
      await apiRequest(`/admin/plan-grants/${grant.id}/revoke/`, {
        method: 'POST',
        body: JSON.stringify({ reason: 'Revoked by administrator' }),
      });
      setFeedback({ kind: 'success', message: 'Complimentary plan revoked with an audit record.' });
      await client.invalidateQueries({ queryKey: ['admin-plan-grants'] });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    }
  };

  const createCoupon = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFeedback(null);
    setSavingCoupon(true);
    try {
      await apiRequest('/admin/coupons/', {
        method: 'POST',
        body: JSON.stringify({
          ...couponValues,
          max_uses: couponValues.max_uses ? Number(couponValues.max_uses) : null,
          starts_at: couponValues.starts_at || null,
          ends_at: couponValues.ends_at || null,
        }),
      });
      setCouponValues({
        code: '',
        discount_type: 'percentage',
        discount_value: '',
        currency: 'USD',
        max_uses: '',
        starts_at: '',
        ends_at: '',
        is_active: true,
      });
      setFeedback({ kind: 'success', message: 'Discount coupon created. You can edit its values in Django Admin.' });
      await client.invalidateQueries({ queryKey: ['admin-coupons'] });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setSavingCoupon(false);
    }
  };

  const createPlatformAd = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFeedback(null);
    setSavingPlatformAd(true);
    try {
      await apiRequest('/admin/ptc/advertisements/', {
        method: 'POST',
        body: JSON.stringify({
          ...platformAdValues,
          duration_seconds: Number(platformAdValues.duration_seconds),
          budget: platformAdValues.budget,
          max_impressions: Number(platformAdValues.max_impressions),
        }),
      });
      setFeedback({ kind: 'success', message: 'Platform advertisement published.' });
      setPlatformAdValues({
        title: '',
        destination_url: '',
        description: '',
        duration_seconds: '15',
        reward_per_view: '1.00',
        budget: '',
        max_impressions: '',
      });
      await client.invalidateQueries({ queryKey: ['admin-platform-ads'] });
      await client.invalidateQueries({ queryKey: ['admin-dashboard'] });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setSavingPlatformAd(false);
    }
  };

  const createPlatformAdsFromFile = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFeedback(null);
    if (!platformAdBulkFile) {
      setFeedback({ kind: 'error', message: 'Choose an Excel or CSV file first.' });
      return;
    }

    setSavingPlatformAdBulk(true);
    try {
      const formData = new FormData();
      formData.append('file', platformAdBulkFile);
      const response = await apiRequest<{ created_count: number }>('/admin/ptc/advertisements/bulk/', {
        method: 'POST',
        body: formData,
      });
      setFeedback({ kind: 'success', message: `${response.created_count} platform advertisements published.` });
      setPlatformAdBulkFile(null);
      if (platformAdBulkFileInput.current) platformAdBulkFileInput.current.value = '';
      await client.invalidateQueries({ queryKey: ['admin-platform-ads'] });
      await client.invalidateQueries({ queryKey: ['admin-dashboard'] });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setSavingPlatformAdBulk(false);
    }
  };

  const reviewCustomerAd = async (ad: CustomerAdvertisement, approved: boolean) => {
    setFeedback(null);
    setReviewingAdId(ad.id);
    try {
      await apiRequest(`/admin/ptc/advertisements/${ad.id}/review/`, {
        method: 'POST',
        body: JSON.stringify({
          approved,
          reason: reviewReasons[ad.id] ?? '',
        }),
      });
      setFeedback({ kind: 'success', message: approved ? 'Advertisement approved and activated.' : 'Advertisement rejected and its reserve returned.' });
      await client.invalidateQueries({ queryKey: ['admin-ptc-review-queue'] });
      await client.invalidateQueries({ queryKey: ['admin-dashboard'] });
      await client.invalidateQueries({ queryKey: ['admin-ptc-financial-summary'] });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setReviewingAdId(null);
    }
  };

  const changePlatformAdStatus = async (ad: PlatformAdvertisement, action: 'pause' | 'activate') => {
    setFeedback(null);
    setReviewingAdId(ad.id);
    try {
      await apiRequest(`/admin/ptc/advertisements/${ad.id}/status/`, {
        method: 'POST',
        body: JSON.stringify({ action }),
      });
      setFeedback({ kind: 'success', message: `Platform advertisement ${action === 'pause' ? 'paused' : 'activated'}.` });
      await client.invalidateQueries({ queryKey: ['admin-platform-ads'] });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setReviewingAdId(null);
    }
  };

  const reviewDeposit = async (deposit: AdminDeposit, action: 'approve' | 'reject') => {
    setFeedback(null);
    setReviewingFinancialId(deposit.id);
    try {
      await apiRequest(`/admin/deposits/${deposit.id}/review/`, {
        method: 'POST',
        body: JSON.stringify({
          action,
          reason: depositReasons[deposit.id] ?? '',
          manual_verification_confirmed: action === 'approve' && verifiedDeposits[deposit.id] === true,
        }),
      });
      setFeedback({ kind: 'success', message: action === 'reject' ? 'Deposit request rejected without crediting the wallet.' : 'Deposit manually verified and credited.' });
      setVerifiedDeposits((current) => {
        const remaining = { ...current };
        delete remaining[deposit.id];
        return remaining;
      });
      await client.invalidateQueries({ queryKey: ['admin-deposits'] });
      await client.invalidateQueries({ queryKey: ['admin-dashboard'] });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setReviewingFinancialId(null);
    }
  };

  const reviewWithdrawal = async (withdrawal: AdminWithdrawal, action: 'approve' | 'reject') => {
    setFeedback(null);
    setReviewingFinancialId(withdrawal.id);
    try {
      await apiRequest(`/admin/withdrawals/${withdrawal.id}/review/`, {
        method: 'POST',
        body: JSON.stringify({
          action,
          reason: withdrawalReasons[withdrawal.id] ?? '',
        }),
      });
      setFeedback({ kind: 'success', message: action === 'approve' ? 'Withdrawal approved and remains reserved for manual processing.' : 'Withdrawal rejected; reserved user and treasury balances were released.' });
      await client.invalidateQueries({ queryKey: ['admin-withdrawals'] });
      await client.invalidateQueries({ queryKey: ['admin-dashboard'] });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setReviewingFinancialId(null);
    }
  };

  const recordWithdrawalPayment = async (withdrawal: AdminWithdrawal) => {
    setFeedback(null);
    setReviewingFinancialId(withdrawal.id);
    try {
      const evidence = withdrawalEvidence[withdrawal.id] ?? { destination_mask: '', executed_at: '', supporting_reference: '', confirmed: false };
      await apiRequest(`/admin/withdrawals/${withdrawal.id}/mark-paid/`, {
        method: 'POST',
        body: JSON.stringify({
          payout_reference: withdrawalReferences[withdrawal.id] ?? '',
          paid_amount: withdrawal.payout_amount,
          currency: withdrawal.payout_currency,
          destination_mask: evidence.destination_mask,
          executed_at: evidence.executed_at,
          external_execution_confirmed: evidence.confirmed,
          supporting_reference: evidence.supporting_reference,
        }),
      });
      setFeedback({ kind: 'success', message: 'Payment reference recorded. No payment was sent by Adsenze.' });
      await client.invalidateQueries({ queryKey: ['admin-withdrawals'] });
      await client.invalidateQueries({ queryKey: ['admin-dashboard'] });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setReviewingFinancialId(null);
    }
  };

  const openTicket = (ticket: AdminTicket) => {
    setSelectedTicketId(ticket.id);
    setTicketStatus(ticket.status);
    setTicketReply('');
    setFeedback(null);
  };

  const activeFinancialWallet = financialWallets.data?.find((wallet) => wallet.currency === financialForm.currency);
  const currentAvailable = activeFinancialWallet?.available ?? '0';
  const requestedAmountIsValid = /^\d+(?:\.\d+)?$/.test(financialForm.amount) && compareDecimalAmounts(financialForm.amount, '0') === 1;
  const amountFitsBalance = requestedAmountIsValid && compareDecimalAmounts(currentAvailable, financialForm.amount) !== -1;
  const debitsBalance = financialOperation === 'withdrawal' || (
    financialOperation === 'adjustment' && financialForm.adjustment === 'deduct'
  );
  const resultingAvailable = requestedAmountIsValid
    ? addDecimalAmounts(currentAvailable, financialForm.amount, debitsBalance)
    : '—';
  const resultingReserved = financialOperation === 'withdrawal' && financialForm.payoutStatus === 'pending' && requestedAmountIsValid
    ? addDecimalAmounts(activeFinancialWallet?.reserved ?? '0', financialForm.amount)
    : activeFinancialWallet?.reserved ?? '0';

  return (
    <section className="account-page admin-dashboard-page">
      <header className="admin-dashboard-heading">
        <div>
          <p className="eyebrow">Adsenze administration</p>
          <h2>Management dashboard</h2>
          <p>Review activity, respond to customers, and manage account and plan settings.</p>
        </div>
        <a className="button button--outline" href={djangoAdminUrl}>Django Admin</a>
      </header>

      <nav className="admin-tabs" aria-label="Management sections">
        {tabs.map((item) => (
          <button
            type="button"
            className={tab === item.id ? 'is-selected' : ''}
            aria-current={tab === item.id ? 'page' : undefined}
            key={item.id}
            onClick={() => { setTab(item.id); setFeedback(null); }}
          >
            {item.label}
          </button>
        ))}
      </nav>

      {feedback && !selectedTicketId ? <Notice kind={feedback.kind}>{feedback.message}</Notice> : null}

      {tab === 'overview' ? (
        <>
          <div className="admin-section-heading">
            <div><h3>Platform overview</h3><p>Current counts from the live service.</p></div>
            <Button type="button" variant="outline" disabled={overview.isFetching} onClick={() => void overview.refetch()}>
              <RefreshCw size={17} className={overview.isFetching ? 'spin' : ''} /> Refresh
            </Button>
          </div>
          {overview.isLoading ? (
            <div className="admin-metric-grid admin-metric-grid--loading" role="status" aria-label="Loading management overview">
              {Array.from({ length: 9 }).map((_, index) => (
                <div className="admin-metric-skeleton" key={index} />
              ))}
            </div>
          ) : null}
          {overview.isError ? <Notice kind="error">{getApiErrorMessage(overview.error)}</Notice> : null}
          {overview.data ? (
            <div className="admin-metric-grid">
              {metrics.map((metric) => {
                const Icon = metric.icon;
                const value = overview.data[metric.key];
                return (
                  <article className={`admin-metric-card ${'attention' in metric && metric.attention && value > 0 ? 'admin-metric-card--attention' : ''}`} key={metric.key}>
                    <span className="admin-metric-icon"><Icon size={20} /></span>
                    <span className="admin-metric-value">{value.toLocaleString()}</span>
                    <strong>{metric.label}</strong>
                    <small>{metric.detail}</small>
                  </article>
                );
              })}
            </div>
          ) : null}
          <p className="admin-dashboard-footnote">Each operation is validated and permission-checked by the backend.</p>
        </>
      ) : null}

      {tab === 'users' ? (
        <section className="admin-management-section">
          <div className="admin-section-heading"><div><h3>User management</h3><p>Search accounts and update their access status.</p></div></div>
          <form className="admin-search-form" onSubmit={(event) => { event.preventDefault(); setUserPage(1); setSubmittedUserSearch(userSearch.trim()); }}>
            <label htmlFor="admin-user-search">Search by name or email</label>
            <input id="admin-user-search" value={userSearch} onChange={(event) => setUserSearch(event.target.value)} />
            <Button type="submit" busy={users.isFetching}>Search</Button>
          </form>
          {users.isError ? <Notice kind="error">{getApiErrorMessage(users.error)}</Notice> : null}
          {users.isLoading ? <p role="status">Loading users…</p> : null}
          {users.data?.results.length === 0 ? <EmptyState title="No users found" /> : null}
          {users.data?.results.length ? (
            <div className="table-scroll"><table className="data-table admin-data-table">
              <thead><tr><th>User</th><th>Balance</th><th>Plan</th><th>Joined</th><th>Verification</th><th>Staff</th><th>Status</th><th>Withdrawal access</th><th>Save</th></tr></thead>
              <tbody>{users.data.results.map((user) => {
                const status = userStatuses[user.id] ?? user.status;
                const reason = userReasons[user.id] ?? user.status_reason;
                const policy: WithdrawalPolicyForm = userWithdrawalPolicies[user.id] ?? {
                  mode: user.withdrawal_restriction_exempt
                    ? 'unrestricted'
                    : user.withdrawal_wait_days_override === null ? 'default' : 'custom',
                  days: user.withdrawal_wait_days_override?.toString() ?? '',
                };
                const customDays = Number(policy.days);
                const policyValid = policy.mode !== 'custom'
                  || (policy.days.trim() !== '' && Number.isInteger(customDays) && customDays >= 0 && customDays <= 3650);
                const policyChanged = policy.mode === 'unrestricted'
                  ? !user.withdrawal_restriction_exempt || user.withdrawal_wait_days_override !== null
                  : policy.mode === 'custom'
                    ? user.withdrawal_restriction_exempt || user.withdrawal_wait_days_override !== customDays
                    : user.withdrawal_restriction_exempt || user.withdrawal_wait_days_override !== null;
                return <tr key={user.id}>
                  <td><strong>{user.first_name} {user.last_name}</strong><small>{user.email}</small></td>
                  <td>{user.balances.length
                    ? <div className="admin-user-balances">{user.balances.map((balance) => <span key={balance.currency}>{formatCurrency(balance.available, balance.currency)}</span>)}</div>
                    : <small>No wallet</small>}</td>
                  <td><span className={`admin-status ${user.has_active_plan ? 'admin-status--active' : ''}`}>{user.has_active_plan ? 'Active' : 'No plan'}</span></td>
                  <td>{new Date(user.date_joined).toLocaleDateString()}</td>
                  <td>{user.email_verified ? 'Verified' : 'Not verified'}</td>
                  <td>{user.is_staff ? 'Staff' : 'Member'}</td>
                  <td><select aria-label={`Status for ${user.email}`} value={status} onChange={(event) => setUserStatuses((current) => ({ ...current, [user.id]: event.target.value as AdminUser['status'] }))}>
                    <option value="active">Active</option><option value="suspended">Banned</option><option value="closed">Closed</option>
                  </select>
                    <input
                      aria-label={`Ban reason for ${user.email}`}
                      placeholder="Reason required for a ban"
                      value={reason}
                      disabled={status !== 'suspended'}
                      required={status === 'suspended'}
                      maxLength={500}
                      onChange={(event) => setUserReasons((current) => ({ ...current, [user.id]: event.target.value }))}
                    />
                  </td>
                  <td className="admin-user-withdrawal-policy">
                    <select
                      aria-label={`Withdrawal access for ${user.email}`}
                      value={policy.mode}
                      onChange={(event) => setUserWithdrawalPolicies((current) => ({
                        ...current,
                        [user.id]: { ...policy, mode: event.target.value as WithdrawalPolicyForm['mode'] },
                      }))}
                    >
                      <option value="default">Default · 20 days</option>
                      <option value="custom">Custom wait</option>
                      <option value="unrestricted">No restrictions</option>
                    </select>
                    {policy.mode === 'custom' ? (
                      <label className="admin-user-wait-days">
                        Days after first plan
                        <input
                          aria-label={`Withdrawal wait days for ${user.email}`}
                          type="number"
                          min="0"
                          max="3650"
                          step="1"
                          value={policy.days}
                          onChange={(event) => setUserWithdrawalPolicies((current) => ({
                            ...current,
                            [user.id]: { ...policy, days: event.target.value },
                          }))}
                        />
                      </label>
                    ) : null}
                    {policy.mode === 'unrestricted' ? <small>Plan and waiting period are waived.</small> : null}
                  </td>
                  <td><Button type="button" variant="outline" busy={savingUserId === user.id} disabled={savingUserId !== null || !policyValid || (status === 'suspended' && !reason.trim()) || (status === user.status && reason === user.status_reason && !policyChanged)} onClick={() => void saveUserStatus(user)}>Save</Button></td>
                </tr>;
              })}</tbody>
            </table></div>
          ) : null}
          {users.data ? <div className="admin-pagination">
            <span>{users.data.count.toLocaleString()} matching accounts</span>
            <div><Button type="button" variant="outline" disabled={!users.data.previous || users.isFetching} onClick={() => setUserPage((page) => Math.max(1, page - 1))}>Previous</Button>
              <span>Page {userPage}</span>
              <Button type="button" variant="outline" disabled={!users.data.next || users.isFetching} onClick={() => setUserPage((page) => page + 1)}>Next</Button></div>
          </div> : null}
        </section>
      ) : null}

      {tab === 'financial' ? (
        <section className="admin-management-section">
          <div className="admin-section-heading">
            <div><h3>Financial Management</h3><p>Create audited wallet transactions using the platform ledger. All amounts are validated and posted by the server.</p></div>
          </div>
          <div className="admin-financial-operation-tabs" role="tablist" aria-label="Manual financial operations">
            {([
              ['deposit', 'Manual Deposit'],
              ['withdrawal', 'Manual Withdrawal'],
              ['adjustment', 'Balance Adjustment'],
            ] as const).map(([operation, label]) => (
              <button
                type="button"
                role="tab"
                aria-selected={financialOperation === operation}
                className={financialOperation === operation ? 'is-selected' : ''}
                key={operation}
                onClick={() => {
                  setFinancialOperation(operation);
                  setFinancialForm((current) => ({
                    ...current,
                    amount: '',
                    currency: operation === 'deposit' ? 'USD' : current.currency,
                    reason: '',
                    reference: '',
                    destination: '',
                  }));
                  setFinancialIdempotencyKey(crypto.randomUUID());
                  setFinancialFeedback(null);
                }}
              >
                {label}
              </button>
            ))}
          </div>
          <section className="admin-financial-operation-card" aria-label={`${financialOperation} form`}>
            {financialFeedback ? <Notice kind={financialFeedback.kind}>{financialFeedback.message}</Notice> : null}
            <form className="admin-financial-operation-form" onSubmit={(event) => {
              event.preventDefault();
              if (!financialUser) {
                setFinancialFeedback({ kind: 'error', message: 'Search for and select a user before continuing.' });
                return;
              }
              if (debitsBalance && !amountFitsBalance) {
                setFinancialFeedback({ kind: 'error', message: `Amount exceeds the ${financialForm.currency} available balance.` });
                return;
              }
              requestFinancialConfirmation(event);
            }}>
              <label htmlFor="admin-financial-user-search">Find user by email, name, or ID
                <input
                  id="admin-financial-user-search"
                  value={financialUserSearch}
                  onChange={(event) => setFinancialUserSearch(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') {
                      event.preventDefault();
                      setFinancialUser(null);
                      setSubmittedFinancialUserSearch(financialUserSearch.trim());
                    }
                  }}
                  placeholder="Email, first/last name, or user ID"
                  maxLength={150}
                />
              </label>
              <Button
                type="button"
                variant="outline"
                busy={financialUsers.isFetching}
                disabled={!financialUserSearch.trim()}
                onClick={() => {
                  setFinancialUser(null);
                  setSubmittedFinancialUserSearch(financialUserSearch.trim());
                  setFinancialFeedback(null);
                }}
              >
                Search users
              </Button>
              {financialUsers.isError ? <Notice kind="error">{getApiErrorMessage(financialUsers.error)}</Notice> : null}
              {financialUsers.isLoading ? <p role="status">Searching users…</p> : null}
              {!financialUser && financialUsers.data?.results.length === 0 ? <p className="admin-financial-helper">No matching users. Try an email, name, or exact user ID.</p> : null}
              {!financialUser && financialUsers.data?.results.length ? (
                <div className="admin-financial-user-results" aria-label="Matching users">
                  {financialUsers.data.results.map((user) => (
                    <button type="button" key={user.id} onClick={() => chooseFinancialUser(user)}>
                      <strong>{user.first_name} {user.last_name}</strong>
                      <span>{user.email}</span>
                      <code>{user.id}</code>
                    </button>
                  ))}
                </div>
              ) : null}
              {financialUser ? (
                <>
                  <div className="admin-financial-selected-user">
                    <div><strong>{financialUser.first_name} {financialUser.last_name}</strong><span>{financialUser.email}</span><code>{financialUser.id}</code></div>
                    <Button type="button" variant="text" disabled={financialSubmitting} onClick={() => {
                      setFinancialUser(null);
                      setFinancialFeedback(null);
                    }}>Change user</Button>
                  </div>
                  {financialWallets.isLoading ? <p role="status">Loading wallet balances…</p> : null}
                  {financialWallets.isError ? <Notice kind="error">{getApiErrorMessage(financialWallets.error)}</Notice> : null}
                  {financialWallets.data?.length ? (
                    <div className="admin-financial-balances">
                      {financialWallets.data.map((wallet) => (
                        <article key={wallet.currency}>
                          <span>{wallet.currency} available</span><strong>{wallet.currency} {wallet.available}</strong>
                          <small>Reserved: {wallet.currency} {wallet.reserved}</small>
                        </article>
                      ))}
                    </div>
                  ) : !financialWallets.isLoading && !financialWallets.isError ? (
                    <p className="admin-financial-helper">This user has no wallet yet. A supported wallet is created when the operation is posted.</p>
                  ) : null}
                  {financialOperation !== 'deposit' ? (
                    <label htmlFor="admin-financial-currency">Currency
                      <select id="admin-financial-currency" value={financialForm.currency} onChange={(event) => updateFinancialForm({ currency: event.target.value })}>
                        <option value="USD">USD</option><option value="BTC">BTC</option><option value="TON">TON</option>
                      </select>
                    </label>
                  ) : (
                    <p className="admin-financial-helper">Currency: USD</p>
                  )}
                  {financialOperation === 'adjustment' ? (
                    <label htmlFor="admin-financial-adjustment">Operation
                      <select id="admin-financial-adjustment" value={financialForm.adjustment} onChange={(event) => updateFinancialForm({ adjustment: event.target.value as 'add' | 'deduct' })}>
                        <option value="add">Add Balance</option><option value="deduct">Deduct Balance</option>
                      </select>
                    </label>
                  ) : null}
                  <label htmlFor="admin-financial-amount">Amount ({financialOperation === 'deposit' ? 'USD' : financialForm.currency})
                    <input
                      id="admin-financial-amount"
                      type="number"
                      min={financialForm.currency === 'TON' ? '0.000000001' : '0.00000001'}
                      step={financialForm.currency === 'TON' ? '0.000000001' : '0.00000001'}
                      value={financialForm.amount}
                      onChange={(event) => updateFinancialForm({ amount: event.target.value })}
                      required
                    />
                  </label>
                  {financialOperation === 'withdrawal' ? (
                    <>
                      <label htmlFor="admin-financial-payout-status">Payout status
                        <select id="admin-financial-payout-status" value={financialForm.payoutStatus} onChange={(event) => updateFinancialForm({ payoutStatus: event.target.value as 'pending' | 'paid' })}>
                          <option value="pending">Pending — payout not confirmed</option>
                          <option value="paid">Paid — external payout already completed</option>
                        </select>
                      </label>
                      <Notice>
                        {financialForm.payoutStatus === 'pending'
                          ? 'The amount is reserved from the user’s available balance. No external payout is sent or marked paid.'
                          : 'Use Paid only after the external payout is complete. A payment reference is required.'}
                      </Notice>
                      <label htmlFor="admin-financial-destination">Destination address (optional)
                        <input id="admin-financial-destination" value={financialForm.destination} onChange={(event) => updateFinancialForm({ destination: event.target.value })} maxLength={500} />
                      </label>
                    </>
                  ) : null}
                  {financialOperation === 'adjustment' ? (
                    <label htmlFor="admin-financial-reason">Reason <em>*</em>
                      <textarea id="admin-financial-reason" rows={3} value={financialForm.reason} onChange={(event) => updateFinancialForm({ reason: event.target.value })} maxLength={500} required />
                    </label>
                  ) : (
                    <label htmlFor="admin-financial-reason">Description (optional)
                      <textarea id="admin-financial-reason" rows={3} value={financialForm.reason} onChange={(event) => updateFinancialForm({ reason: event.target.value })} maxLength={500} />
                    </label>
                  )}
                  <label htmlFor="admin-financial-reference">
                    {financialOperation === 'withdrawal' && financialForm.payoutStatus === 'paid' ? 'External payment reference *' : 'Reference (optional)'}
                    <input
                      id="admin-financial-reference"
                      value={financialForm.reference}
                      onChange={(event) => updateFinancialForm({ reference: event.target.value })}
                      maxLength={200}
                      required={financialOperation === 'withdrawal' && financialForm.payoutStatus === 'paid'}
                    />
                  </label>
                  {debitsBalance && requestedAmountIsValid && !amountFitsBalance ? (
                    <Notice kind="error">This amount is greater than the available {financialForm.currency} balance.</Notice>
                  ) : null}
                  {financialOperation === 'deposit' ? (
                    <Notice>Credits the USD wallet using the administrative deposit-clearing ledger account. This is not an external payment.</Notice>
                  ) : financialOperation === 'adjustment' ? (
                    <Notice>The balance change is posted as an audited Admin Balance Adjustment, not as income or an external deposit.</Notice>
                  ) : null}
                  <Button
                    type="submit"
                    busy={financialSubmitting}
                    disabled={financialWallets.isLoading || !requestedAmountIsValid || (debitsBalance && !amountFitsBalance)}
                  >
                    {financialOperation === 'deposit' ? 'Confirm Deposit' : financialOperation === 'withdrawal' ? 'Review Withdrawal' : 'Review Adjustment'}
                  </Button>
                </>
              ) : null}
            </form>
          </section>
          {financialUser ? (
            <section className="admin-financial-history">
              <div className="admin-section-heading"><div><h4>Recent user transactions</h4><p>Posted ledger entries for {financialUser.email}.</p></div></div>
              {financialTransactions.isError ? <Notice kind="error">{getApiErrorMessage(financialTransactions.error)}</Notice> : null}
              {financialTransactions.isLoading ? <p role="status">Loading transaction history…</p> : null}
              {financialTransactions.data?.length ? (
                <div className="table-scroll"><table className="data-table admin-data-table">
                  <thead><tr><th>Type</th><th>Amount</th><th>Entry</th><th>Status</th><th>Description / reference</th><th>Date</th></tr></thead>
                  <tbody>{financialTransactions.data.map((entry) => (
                    <tr key={entry.id}>
                      <td>{entry.admin_operation === 'deposit'
                        ? 'Admin Deposit'
                        : entry.admin_operation === 'withdrawal'
                          ? 'Admin Withdrawal'
                          : entry.admin_operation === 'balance_credit' || entry.admin_operation === 'balance_debit'
                            ? 'Admin Balance Adjustment'
                            : entry.type}</td>
                      <td>{entry.currency} {entry.amount}</td><td>{entry.side}</td>
                      <td>{entry.withdrawal_status ?? (entry.external_payment === false ? 'Manual · no external payment' : 'Posted')}</td>
                      <td>{entry.description || '—'}{entry.reference ? <small>{entry.reference}</small> : null}</td>
                      <td>{formatDate(entry.created_at)}</td>
                    </tr>
                  ))}</tbody>
                </table></div>
              ) : null}
            </section>
          ) : null}

          <div className="admin-section-heading"><div><h3>Deposit requests</h3><p>Verify the transaction on the correct network before approving: confirm success, recipient address, asset, amount, and required confirmations.</p></div>
            <Button type="button" variant="outline" disabled={deposits.isFetching || withdrawals.isFetching} onClick={() => { void deposits.refetch(); void withdrawals.refetch(); }}><RefreshCw size={17} /> Refresh</Button>
          </div>
          {deposits.isError ? <Notice kind="error">{getApiErrorMessage(deposits.error)}</Notice> : null}
          {deposits.isLoading ? <p role="status">Loading pending deposits…</p> : null}
          {deposits.data?.results.length === 0 ? <EmptyState title="No pending deposits" /> : null}
          {deposits.data?.results.length ? (
            <div className="table-scroll"><table className="data-table admin-data-table">
              <thead><tr><th>User / reference</th><th>Requested credit</th><th>Asset / network</th><th>Destination / TxHash</th><th>Review</th></tr></thead>
              <tbody>{deposits.data.results.map((deposit) => {
                const cryptoDeposit = deposit.provider === 'crypto_manual_review';
                return <tr key={deposit.id}>
                  <td><strong>{deposit.user_email}</strong><small>{deposit.reference}</small><small>{formatDate(deposit.created_at)}</small></td>
                  <td>{formatCurrency(deposit.amount, deposit.currency)}</td>
                  <td>{cryptoDeposit ? `${deposit.asset} · ${deposit.network}` : deposit.provider}</td>
                  <td>{cryptoDeposit ? <><code className="admin-financial-code">{deposit.wallet_address}</code><code className="admin-financial-code">{deposit.transaction_hash}</code></> : <span>Legacy provider request — payment cannot be verified</span>}</td>
                  <td className="admin-action-cell">
                    <input aria-label={`Deposit rejection reason for ${deposit.user_email}`} maxLength={500} placeholder="Required to reject" value={depositReasons[deposit.id] ?? ''} onChange={(event) => setDepositReasons((current) => ({ ...current, [deposit.id]: event.target.value }))} />
                    {cryptoDeposit ? <>
                      <label className="admin-deposit-verification">
                        <input
                          type="checkbox"
                          checked={verifiedDeposits[deposit.id] ?? false}
                          disabled={reviewingFinancialId !== null}
                          onChange={(event) => setVerifiedDeposits((current) => ({ ...current, [deposit.id]: event.target.checked }))}
                        />
                        <span>I verified this transaction on-chain, including recipient, amount, and confirmations.</span>
                      </label>
                      <Button
                        type="button"
                        busy={reviewingFinancialId === deposit.id}
                        disabled={reviewingFinancialId !== null || verifiedDeposits[deposit.id] !== true}
                        onClick={() => void reviewDeposit(deposit, 'approve')}
                      >
                        Verify & credit
                      </Button>
                      <Button type="button" variant="outline" busy={reviewingFinancialId === deposit.id} disabled={reviewingFinancialId !== null || !(depositReasons[deposit.id] ?? '').trim()} onClick={() => void reviewDeposit(deposit, 'reject')}>Reject</Button>
                    </> : <Button type="button" variant="outline" busy={reviewingFinancialId === deposit.id} disabled={reviewingFinancialId !== null || !(depositReasons[deposit.id] ?? '').trim()} onClick={() => void reviewDeposit(deposit, 'reject')}>Reject unverified request</Button>}
                  </td>
                </tr>;
              })}</tbody>
            </table></div>
          ) : null}

          <div className="admin-section-heading"><div><h3>Withdrawal requests</h3><p>Approval does not send money. Verify any external payment independently before recording its transaction reference.</p></div></div>
          {withdrawals.isError ? <Notice kind="error">{getApiErrorMessage(withdrawals.error)}</Notice> : null}
          {withdrawals.isLoading ? <p role="status">Loading pending withdrawals…</p> : null}
          {withdrawals.data?.results.length === 0 ? <EmptyState title="No pending withdrawals" /> : null}
          {withdrawals.data?.results.length ? (
            <div className="table-scroll"><table className="data-table admin-data-table">
              <thead><tr><th>User / destination</th><th>Amount / fee / net</th><th>Currency / network</th><th>Review / payout reference</th><th>Action</th></tr></thead>
              <tbody>{withdrawals.data.results.map((withdrawal) => (
                <tr key={withdrawal.id}>
                  <td><strong>{withdrawal.user_email}</strong><small>{withdrawal.payout_destination}</small><small>{formatDate(withdrawal.submitted_at)}</small></td>
                  <td>{formatCurrency(withdrawal.amount, withdrawal.currency)}<small>Fee {formatCurrency(withdrawal.fee_amount, withdrawal.currency)}</small><small>Payout: {withdrawal.payout_amount} {withdrawal.payout_currency}</small></td>
                  <td>{withdrawal.network} · {withdrawal.currency}</td>
                  <td>
                    {withdrawal.status === 'approved' ? (
                      <>
                        <input aria-label={`Payment reference for ${withdrawal.user_email}`} maxLength={200} placeholder="Verified payout reference" value={withdrawalReferences[withdrawal.id] ?? ''} onChange={(event) => setWithdrawalReferences((current) => ({ ...current, [withdrawal.id]: event.target.value }))} />
                        <input aria-label={`Masked destination for ${withdrawal.user_email}`} maxLength={500} placeholder="Masked payout destination" value={withdrawalEvidence[withdrawal.id]?.destination_mask ?? ''} onChange={(event) => setWithdrawalEvidence((current) => ({ ...current, [withdrawal.id]: { destination_mask: event.target.value, executed_at: current[withdrawal.id]?.executed_at ?? '', supporting_reference: current[withdrawal.id]?.supporting_reference ?? '', confirmed: current[withdrawal.id]?.confirmed ?? false } }))} />
                        <input aria-label={`Execution date for ${withdrawal.user_email}`} type="datetime-local" value={withdrawalEvidence[withdrawal.id]?.executed_at ?? ''} onChange={(event) => setWithdrawalEvidence((current) => ({ ...current, [withdrawal.id]: { destination_mask: current[withdrawal.id]?.destination_mask ?? '', executed_at: event.target.value, supporting_reference: current[withdrawal.id]?.supporting_reference ?? '', confirmed: current[withdrawal.id]?.confirmed ?? false } }))} />
                        <input aria-label={`Supporting evidence for ${withdrawal.user_email}`} maxLength={500} placeholder="Receipt or operator batch reference" value={withdrawalEvidence[withdrawal.id]?.supporting_reference ?? ''} onChange={(event) => setWithdrawalEvidence((current) => ({ ...current, [withdrawal.id]: { destination_mask: current[withdrawal.id]?.destination_mask ?? '', executed_at: current[withdrawal.id]?.executed_at ?? '', supporting_reference: event.target.value, confirmed: current[withdrawal.id]?.confirmed ?? false } }))} />
                        <label><input type="checkbox" checked={withdrawalEvidence[withdrawal.id]?.confirmed ?? false} onChange={(event) => setWithdrawalEvidence((current) => ({ ...current, [withdrawal.id]: { destination_mask: current[withdrawal.id]?.destination_mask ?? '', executed_at: current[withdrawal.id]?.executed_at ?? '', supporting_reference: current[withdrawal.id]?.supporting_reference ?? '', confirmed: event.target.checked } }))} /> I confirm the external payout was executed</label>
                        <small>No payout is sent by this action.</small>
                      </>
                    ) : null}
                    <input aria-label={`Withdrawal rejection reason for ${withdrawal.user_email}`} maxLength={500} placeholder="Required to reject" value={withdrawalReasons[withdrawal.id] ?? ''} onChange={(event) => setWithdrawalReasons((current) => ({ ...current, [withdrawal.id]: event.target.value }))} />
                    {withdrawal.rejection_reason ? <small>{withdrawal.rejection_reason}</small> : null}
                  </td>
                  <td className="admin-action-cell">
                    {withdrawal.status === 'pending' ? <>
                      <Button type="button" busy={reviewingFinancialId === withdrawal.id} disabled={reviewingFinancialId !== null} onClick={() => void reviewWithdrawal(withdrawal, 'approve')}>Approve</Button>
                      <Button type="button" variant="outline" busy={reviewingFinancialId === withdrawal.id} disabled={reviewingFinancialId !== null || !(withdrawalReasons[withdrawal.id] ?? '').trim()} onClick={() => void reviewWithdrawal(withdrawal, 'reject')}>Reject</Button>
                    </> : <>
                      <Button type="button" busy={reviewingFinancialId === withdrawal.id} disabled={
                        reviewingFinancialId !== null ||
                        !(withdrawalReferences[withdrawal.id] ?? '').trim() ||
                        !(withdrawalEvidence[withdrawal.id]?.destination_mask ?? '').trim() ||
                        !(withdrawalEvidence[withdrawal.id]?.executed_at ?? '').trim() ||
                        !(withdrawalEvidence[withdrawal.id]?.supporting_reference ?? '').trim() ||
                        !(withdrawalEvidence[withdrawal.id]?.confirmed ?? false)
                      } onClick={() => void recordWithdrawalPayment(withdrawal)}>Record paid</Button>
                      <Button type="button" variant="outline" busy={reviewingFinancialId === withdrawal.id} disabled={reviewingFinancialId !== null || !(withdrawalReasons[withdrawal.id] ?? '').trim()} onClick={() => void reviewWithdrawal(withdrawal, 'reject')}>Reject</Button>
                    </>}
                  </td>
                </tr>
              ))}</tbody>
            </table></div>
          ) : null}
        </section>
      ) : null}

      {tab === 'tickets' ? (
        <section className="admin-management-section">
          <div className="admin-section-heading"><div><h3>Support tickets</h3><p>Open a ticket to read the conversation, reply, or update its status.</p></div>
            <Button type="button" variant="outline" disabled={tickets.isFetching} onClick={() => void tickets.refetch()}><RefreshCw size={17} /> Refresh</Button>
          </div>
          {tickets.isError ? <Notice kind="error">{getApiErrorMessage(tickets.error)}</Notice> : null}
          {tickets.isLoading ? <p role="status">Loading support tickets…</p> : null}
          {tickets.data?.results.length === 0 ? <EmptyState title="No support tickets" /> : null}
          {tickets.data?.results.length ? (
            <div className="table-scroll"><table className="data-table admin-data-table">
              <thead><tr><th>Subject</th><th>Priority</th><th>Status</th><th>Updated</th><th>Action</th></tr></thead>
              <tbody>{tickets.data.results.map((ticket) => <tr key={ticket.id}>
                <td>{ticket.subject}</td><td>{ticket.priority}</td><td><span className={`admin-status admin-status--${ticket.status}`}>{ticket.status.replaceAll('_', ' ')}</span></td>
                <td>{formatDate(ticket.updated_at)}</td><td><Button type="button" variant="outline" onClick={() => openTicket(ticket)}>Open</Button></td>
              </tr>)}</tbody>
            </table></div>
          ) : null}
          {tickets.data ? <div className="admin-pagination">
            <span>{tickets.data.count.toLocaleString()} tickets</span>
            <div><Button type="button" variant="outline" disabled={!tickets.data.previous || tickets.isFetching} onClick={() => setTicketPage((page) => Math.max(1, page - 1))}>Previous</Button>
              <span>Page {ticketPage}</span>
              <Button type="button" variant="outline" disabled={!tickets.data.next || tickets.isFetching} onClick={() => setTicketPage((page) => page + 1)}>Next</Button></div>
          </div> : null}
        </section>
      ) : null}

      {tab === 'plans' ? (
        <section className="admin-management-section">
          <div className="admin-section-heading"><div><h3>Plans & pricing</h3><p>Changing a published price creates a new version; existing subscriptions keep their original terms.</p></div></div>
          {feedback ? <Notice kind={feedback.kind}>{feedback.message}</Notice> : null}
          {plans.isError ? <Notice kind="error">{getApiErrorMessage(plans.error)}</Notice> : null}
          {plans.isLoading ? <p role="status">Loading published plans…</p> : null}
          {plans.data?.results.length === 0 ? <EmptyState title="No published plans" /> : null}
          <div className="admin-plan-list">{plans.data?.results.map((plan) => {
            const values = planPrices[plan.id] ?? { price: plan.price.replace(/\.0+$/, ''), reason: '' };
            return <form className="admin-plan-row" key={plan.id} onSubmit={(event) => void publishPlanPrice(event, plan)}>
              <div className="admin-plan-summary"><strong>{plan.name}</strong><span>Version {plan.version} · Current: {formatCurrency(plan.price, plan.currency)}</span></div>
              <label>New price ({plan.currency})<input type="number" min="0" step="0.01" value={values.price} onChange={(event) => setPlanPrices((current) => ({ ...current, [plan.id]: { ...values, price: event.target.value } }))} required /></label>
              <label>Reason for change<input value={values.reason} onChange={(event) => setPlanPrices((current) => ({ ...current, [plan.id]: { ...values, reason: event.target.value } }))} maxLength={500} required /></label>
              <Button type="submit" busy={savingPlanId === plan.id} disabled={savingPlanId !== null}>Publish new version</Button>
            </form>;
          })}</div>
          <div className="admin-section-heading admin-coupon-heading">
            <div><h3>Gift complimentary plans</h3><p>No wallet balance is deducted and no sales revenue is created.</p></div>
          </div>
          {planGrants.isError ? <Notice kind="error">{getApiErrorMessage(planGrants.error)}</Notice> : null}
          {planGrants.data?.results.length ? (
            <div className="table-scroll"><table className="data-table admin-data-table">
              <thead><tr><th>User</th><th>Plan</th><th>Dates</th><th>Status</th><th>Administrator</th><th>Action</th></tr></thead>
              <tbody>{planGrants.data.results.map((grant) => (
                <tr key={grant.id}>
                  <td>{grant.user_email}</td>
                  <td>{grant.plan_code}</td>
                  <td>{formatDate(grant.starts_at)} – {formatDate(grant.ends_at)}</td>
                  <td>{grant.status}</td>
                  <td>{grant.granted_by}</td>
                  <td>{grant.status === 'active' ? <Button type="button" variant="outline" onClick={() => void revokePlanGrant(grant)}>Revoke</Button> : '—'}</td>
                </tr>
              ))}</tbody>
            </table></div>
          ) : <EmptyState title="No plan grants yet" />}
          <form className="admin-coupon-form" onSubmit={(event) => void grantPlan(event)}>
            <label>User ID<input required value={planGrantValues.user_id} onChange={(event) => setPlanGrantValues((values) => ({ ...values, user_id: event.target.value }))} /></label>
            <label>Plan<select required value={planGrantValues.plan_id} onChange={(event) => setPlanGrantValues((values) => ({ ...values, plan_id: event.target.value }))}>
              <option value="">Select a plan</option>
              {plans.data?.results.map((plan) => <option key={plan.id} value={plan.id}>{plan.name} ({plan.code})</option>)}
            </select></label>
            <label>Starts at (optional)<input type="datetime-local" value={planGrantValues.starts_at} onChange={(event) => setPlanGrantValues((values) => ({ ...values, starts_at: event.target.value }))} /></label>
            <label>Duration (days)<input type="number" min="1" max="3650" required value={planGrantValues.duration_days} onChange={(event) => setPlanGrantValues((values) => ({ ...values, duration_days: event.target.value }))} /></label>
            <label>Grant reason<input required maxLength={500} value={planGrantValues.reason} onChange={(event) => setPlanGrantValues((values) => ({ ...values, reason: event.target.value }))} /></label>
            <Button type="submit" busy={savingPlanGrant} disabled={savingPlanGrant}>Grant complimentary plan</Button>
          </form>
          <div className="admin-section-heading admin-coupon-heading">
            <div><h3>Discount coupons</h3><p>Create a percentage or fixed-amount discount. You can edit every coupon value later in Django Admin.</p></div>
            <a className="button button--outline" href={`${djangoAdminUrl}plans/coupon/`} target="_blank" rel="noopener noreferrer">Manage in Django Admin</a>
          </div>
          {coupons.isError ? <Notice kind="error">{getApiErrorMessage(coupons.error)}</Notice> : null}
          {coupons.isLoading ? <p role="status">Loading discount coupons…</p> : null}
          {coupons.data?.results.length === 0 ? <EmptyState title="No discount coupons yet" /> : null}
          {coupons.data?.results.length ? (
            <div className="table-scroll"><table className="data-table admin-data-table">
              <thead><tr><th>Code</th><th>Discount</th><th>Status</th><th>Uses</th><th>Valid from</th><th>Valid until</th></tr></thead>
              <tbody>{coupons.data.results.map((coupon) => (
                <tr key={coupon.id}>
                  <td>{coupon.code}</td>
                  <td>{coupon.discount_type === 'percentage' ? `${coupon.discount_value}%` : formatCurrency(coupon.discount_value, coupon.currency)}</td>
                  <td><span className={`admin-status ${coupon.is_active ? 'admin-status--resolved' : 'admin-status--closed'}`}>{coupon.is_active ? 'Active' : 'Inactive'}</span></td>
                  <td>{coupon.usage_count}{coupon.max_uses === null ? ' / unlimited' : ` / ${coupon.max_uses}`}</td>
                  <td>{coupon.starts_at ? formatDate(coupon.starts_at) : '—'}</td>
                  <td>{coupon.ends_at ? formatDate(coupon.ends_at) : '—'}</td>
                </tr>
              ))}</tbody>
            </table></div>
          ) : null}
          <form className="admin-coupon-form" onSubmit={(event) => void createCoupon(event)}>
            <label>Coupon code<input required maxLength={32} pattern="[A-Za-z0-9][A-Za-z0-9_-]*" value={couponValues.code} onChange={(event) => setCouponValues((values) => ({ ...values, code: event.target.value.toUpperCase() }))} /></label>
            <label>Discount type<select value={couponValues.discount_type} onChange={(event) => setCouponValues((values) => ({ ...values, discount_type: event.target.value as AdminCoupon['discount_type'] }))}><option value="percentage">Percentage</option><option value="fixed">Fixed amount</option></select></label>
            <label>Discount value<input type="number" min="0.01" max={couponValues.discount_type === 'percentage' ? '100' : undefined} step="0.01" required value={couponValues.discount_value} onChange={(event) => setCouponValues((values) => ({ ...values, discount_value: event.target.value }))} /></label>
            {couponValues.discount_type === 'fixed' ? <label>Currency<input required maxLength={3} minLength={3} pattern="[A-Za-z]{3}" value={couponValues.currency} onChange={(event) => setCouponValues((values) => ({ ...values, currency: event.target.value.toUpperCase() }))} /></label> : null}
            <label>Maximum uses (optional)<input type="number" min="1" step="1" value={couponValues.max_uses} onChange={(event) => setCouponValues((values) => ({ ...values, max_uses: event.target.value }))} /></label>
            <label>Starts at (optional)<input type="datetime-local" value={couponValues.starts_at} onChange={(event) => setCouponValues((values) => ({ ...values, starts_at: event.target.value }))} /></label>
            <label>Ends at (optional)<input type="datetime-local" value={couponValues.ends_at} onChange={(event) => setCouponValues((values) => ({ ...values, ends_at: event.target.value }))} /></label>
            <label className="admin-coupon-active"><input type="checkbox" checked={couponValues.is_active} onChange={(event) => setCouponValues((values) => ({ ...values, is_active: event.target.checked }))} /> Coupon is active</label>
            <Button type="submit" busy={savingCoupon} disabled={savingCoupon}>Create coupon</Button>
          </form>
        </section>
      ) : null}

      {tab === 'ptc' ? (
        <section className="admin-management-section">
          <div className="admin-section-heading">
            <div><h3>Platform PTC advertisements</h3><p>Each completed view earns the listed amount. A campaign stops at its budget or view cap.</p></div>
            <Button type="button" variant="outline" disabled={platformAds.isFetching || ptcFinancialSummary.isFetching} onClick={() => {
              void platformAds.refetch();
              void ptcFinancialSummary.refetch();
            }}><RefreshCw size={17} /> Refresh</Button>
          </div>
          {feedback ? <Notice kind={feedback.kind}>{feedback.message}</Notice> : null}
          <div className="admin-section-heading"><div><h3>Customer advertisements awaiting review</h3><p>Approving makes a funded campaign eligible for user views. Rejecting returns its reserved budget.</p></div>
            <Button type="button" variant="outline" disabled={customerAds.isFetching} onClick={() => void customerAds.refetch()}><RefreshCw size={17} /> Refresh queue</Button>
          </div>
          {customerAds.isError ? <Notice kind="error">{getApiErrorMessage(customerAds.error)}</Notice> : null}
          {customerAds.isLoading ? <p role="status">Loading advertisements for review…</p> : null}
          {customerAds.data?.results.length === 0 ? <EmptyState title="No customer advertisements awaiting review" /> : null}
          {customerAds.data?.results.length ? (
            <div className="table-scroll"><table className="data-table admin-data-table">
              <thead><tr><th>Advertisement</th><th>Advertiser</th><th>Budget / reward</th><th>Max views</th><th>Funding</th><th>Rejection reason</th><th>Review</th></tr></thead>
              <tbody>{customerAds.data.results.map((ad) => (
                <tr key={ad.id}>
                  <td><a href={ad.destination_url} target="_blank" rel="noopener noreferrer">{ad.title}</a><small>{ad.description || 'No description'}</small><small>{ad.duration_seconds}s per view · {formatDate(ad.created_at)}</small></td>
                  <td>{ad.owner_email}</td>
                  <td>{formatCurrency(ad.budget, ad.currency)}<small>{ad.reward_per_view ? `${formatCurrency(ad.reward_per_view, ad.currency)} / completed view` : '—'}</small></td>
                  <td>{ad.max_impressions ?? '—'}</td>
                  <td>{ad.funding_status}</td>
                  <td><input aria-label={`Rejection reason for ${ad.title}`} maxLength={500} placeholder="Required to reject" value={reviewReasons[ad.id] ?? ''} onChange={(event) => setReviewReasons((current) => ({ ...current, [ad.id]: event.target.value }))} /></td>
                  <td className="admin-action-cell">
                    <Button type="button" busy={reviewingAdId === ad.id} disabled={reviewingAdId !== null || ad.funding_status !== 'posted'} onClick={() => void reviewCustomerAd(ad, true)}>Approve</Button>
                    <Button type="button" variant="outline" busy={reviewingAdId === ad.id} disabled={reviewingAdId !== null || !(reviewReasons[ad.id] ?? '').trim()} onClick={() => void reviewCustomerAd(ad, false)}>Reject</Button>
                  </td>
                </tr>
              ))}</tbody>
            </table></div>
          ) : null}
          <div className="admin-section-heading"><div><h3>PTC financial summary</h3><p>Customers see one combined wallet balance; this private report separates advertiser-funded rewards from platform-funded rewards and referral costs.</p></div></div>
          {ptcFinancialSummary.isError ? <Notice kind="error">{getApiErrorMessage(ptcFinancialSummary.error)}</Notice> : null}
          {ptcFinancialSummary.isLoading ? <p role="status">Loading PTC financial totals…</p> : null}
          {ptcFinancialSummary.data?.currencies.length === 0 ? <EmptyState title="No completed PTC views yet" /> : null}
          {ptcFinancialSummary.data?.currencies.length ? (
            <div className="table-scroll"><table className="data-table admin-data-table">
              <thead><tr><th>Currency</th><th>Customer ad views</th><th>Paid by advertisers</th><th>Rewards from customer ads</th><th>Admin ad rewards</th><th>Referral cost</th><th>Total platform PTC cost</th></tr></thead>
              <tbody>{ptcFinancialSummary.data.currencies.map((summary) => (
                <tr key={summary.currency}>
                  <td>{summary.currency}</td>
                  <td>{summary.customer_ad_views}</td>
                  <td>{formatCurrency(summary.customer_advertiser_paid, summary.currency)}</td>
                  <td>{formatCurrency(summary.customer_ad_viewer_rewards, summary.currency)}</td>
                  <td>{formatCurrency(summary.platform_ad_viewer_rewards, summary.currency)}</td>
                  <td>{formatCurrency(summary.total_referral_cost, summary.currency)}</td>
                  <td>{formatCurrency(summary.platform_ptc_cost, summary.currency)}</td>
                </tr>
              ))}</tbody>
            </table></div>
          ) : null}
          <form className="admin-platform-ad-form" onSubmit={(event) => void createPlatformAd(event)}>
            <label>Advertisement title<input required maxLength={160} value={platformAdValues.title} onChange={(event) => setPlatformAdValues((values) => ({ ...values, title: event.target.value }))} /></label>
            <label>Website URL<input type="url" required maxLength={2048} placeholder="https://example.com" value={platformAdValues.destination_url} onChange={(event) => setPlatformAdValues((values) => ({ ...values, destination_url: event.target.value }))} /></label>
            <label>Description<textarea rows={2} maxLength={10000} value={platformAdValues.description} onChange={(event) => setPlatformAdValues((values) => ({ ...values, description: event.target.value }))} /></label>
            <label>View time (seconds)<input type="number" min="1" max="3600" step="1" required value={platformAdValues.duration_seconds} onChange={(event) => setPlatformAdValues((values) => ({ ...values, duration_seconds: event.target.value }))} /></label>
            <label>Reward per view (USD)<input type="number" min="0.00000001" step="0.00000001" required value={platformAdValues.reward_per_view} onChange={(event) => setPlatformAdValues((values) => ({ ...values, reward_per_view: event.target.value }))} /></label>
            <label>Total campaign budget (USD)<input type="number" min="0.00000001" step="0.00000001" required value={platformAdValues.budget} onChange={(event) => setPlatformAdValues((values) => ({ ...values, budget: event.target.value }))} /></label>
            <label>Maximum completed views<input type="number" min="1" max="1000000" step="1" required value={platformAdValues.max_impressions} onChange={(event) => setPlatformAdValues((values) => ({ ...values, max_impressions: event.target.value }))} /></label>
            <Button type="submit" busy={savingPlatformAd}><Globe2 size={17} /> Publish advertisement</Button>
          </form>
          <form className="admin-platform-ad-bulk" onSubmit={(event) => void createPlatformAdsFromFile(event)}>
            <div className="admin-platform-ad-bulk-copy">
              <h4>Bulk upload advertisements</h4>
              <p>Upload an .xlsx Excel file or .csv exported from Excel (up to 500 rows, 5 MB). Each row creates one active ad with its own budget and reward; all rows must be valid before anything is published.</p>
              <small>Required columns: title, destination_url, description, duration_seconds, reward_per_view, budget, max_impressions.</small>
            </div>
            <div className="admin-platform-ad-bulk-actions">
              <Button type="button" variant="outline" onClick={downloadPlatformAdvertisementTemplate}><FileDown size={17} /> Download CSV template</Button>
              <label className="admin-platform-ad-file">
                <span>{platformAdBulkFile?.name ?? 'Choose .xlsx or .csv file'}</span>
                <input
                  ref={platformAdBulkFileInput}
                  className="sr-only"
                  type="file"
                  accept=".xlsx,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv"
                  onChange={(event) => setPlatformAdBulkFile(event.target.files?.[0] ?? null)}
                />
              </label>
              <Button type="submit" busy={savingPlatformAdBulk} disabled={!platformAdBulkFile}><Upload size={17} /> Publish from file</Button>
            </div>
          </form>
          {platformAds.isError ? <Notice kind="error">{getApiErrorMessage(platformAds.error)}</Notice> : null}
          {platformAds.isLoading ? <p role="status">Loading platform advertisements…</p> : null}
          {platformAds.data?.results.length === 0 ? <EmptyState title="No platform advertisements yet" /> : null}
          {platformAds.data?.results.length ? (
            <div className="table-scroll"><table className="data-table admin-data-table">
              <thead><tr><th>Advertisement</th><th>View reward</th><th>Spent / budget</th><th>Views</th><th>Duration</th><th>Status</th><th>Action</th></tr></thead>
              <tbody>{platformAds.data.results.map((ad) => <tr key={ad.id}>
                <td><a href={ad.destination_url} target="_blank" rel="noopener noreferrer">{ad.title}</a></td>
                <td>{formatCurrency(ad.reward_per_view, 'USD')}</td><td>{formatCurrency(ad.amount_spent, 'USD')} / {formatCurrency(ad.budget, 'USD')}</td><td>{ad.completed_impressions} / {ad.max_impressions}</td><td>{ad.duration_seconds}s</td><td>{ad.status}</td>
                <td>{ad.status === 'active'
                  ? <Button type="button" variant="outline" busy={reviewingAdId === ad.id} disabled={reviewingAdId !== null} onClick={() => void changePlatformAdStatus(ad, 'pause')}>Pause</Button>
                  : ad.status === 'paused'
                    ? <Button type="button" variant="outline" busy={reviewingAdId === ad.id} disabled={reviewingAdId !== null} onClick={() => void changePlatformAdStatus(ad, 'activate')}>Activate</Button>
                    : '—'}</td>
              </tr>)}</tbody>
            </table></div>
          ) : null}
        </section>
      ) : null}

      {selectedTicketId ? (
        <Modal title={ticketDetail.data?.subject ?? 'Support ticket'} onClose={() => {
          if (!ticketBusy) {
            setSelectedTicketId(null);
            setFeedback(null);
          }
        }}>
          {ticketDetail.isLoading ? <p role="status">Loading conversation…</p> : null}
          {ticketDetail.isError ? <Notice kind="error">{getApiErrorMessage(ticketDetail.error)}</Notice> : null}
          {ticketDetail.data ? <>
            <p className="admin-ticket-owner">Customer: <strong>{ticketDetail.data.user_email}</strong></p>
            <div className="admin-ticket-messages">
              {ticketDetail.data.messages.map((message) => <article className={message.sender_is_staff ? 'is-staff' : ''} key={message.id}>
                <div><strong>{message.sender_is_staff ? 'Staff' : message.sender_email}</strong><time>{formatDate(message.created_at)}</time></div>
                <p>{message.message}</p>
              </article>)}
            </div>
            {feedback ? <Notice kind={feedback.kind}>{feedback.message}</Notice> : null}
            <div className="admin-ticket-status-row">
              <label>Status<select value={ticketStatus} onChange={(event) => setTicketStatus(event.target.value as AdminTicket['status'])}>
                <option value="open">Open</option><option value="in_progress">In progress</option><option value="waiting">Waiting</option><option value="resolved">Resolved</option><option value="closed">Closed</option>
              </select></label>
              <Button type="button" variant="outline" busy={ticketBusy} onClick={() => void updateTicketStatus()}>Update status</Button>
            </div>
            {ticketDetail.data.status === 'closed' || ticketDetail.data.status === 'resolved' ? (
              <Notice>Reopen this ticket before sending a reply.</Notice>
            ) : (
              <form className="admin-ticket-reply" onSubmit={(event) => void replyToTicket(event)}>
                <label htmlFor="admin-ticket-reply">Reply to customer</label>
                <textarea id="admin-ticket-reply" rows={4} maxLength={10000} value={ticketReply} onChange={(event) => setTicketReply(event.target.value)} required />
                <Button type="submit" busy={ticketBusy} disabled={!ticketReply.trim()}>Send reply</Button>
              </form>
            )}
          </> : null}
        </Modal>
      ) : null}
      {financialConfirmationOpen && financialUser ? (
        <Modal
          title="Confirm financial operation"
          onClose={() => {
            if (!financialSubmitting) setFinancialConfirmationOpen(false);
          }}
        >
          <p>Review this operation before it is permanently recorded in the ledger.</p>
          <dl className="admin-financial-confirmation">
            <div><dt>User</dt><dd>{financialUser.first_name} {financialUser.last_name} · {financialUser.email}</dd></div>
            <div><dt>Operation</dt><dd>{financialOperation === 'deposit' ? 'Manual Deposit' : financialOperation === 'withdrawal' ? 'Manual Withdrawal' : `Balance Adjustment · ${financialForm.adjustment === 'add' ? 'Add' : 'Deduct'}`}</dd></div>
            <div><dt>Amount</dt><dd>{financialOperation === 'deposit' ? 'USD' : financialForm.currency} {financialForm.amount}</dd></div>
            <div><dt>Available before</dt><dd>{financialForm.currency} {currentAvailable}</dd></div>
            <div><dt>Available after</dt><dd>{financialForm.currency} {resultingAvailable}</dd></div>
            {financialOperation === 'withdrawal' ? <div><dt>Reserved after</dt><dd>{financialForm.currency} {resultingReserved}</dd></div> : null}
            {financialOperation === 'withdrawal' ? <div><dt>Payout status</dt><dd>{financialForm.payoutStatus === 'paid' ? 'Paid — external payment already completed' : 'Pending — not yet paid'}</dd></div> : null}
            {financialForm.reason.trim() ? <div><dt>Reason / description</dt><dd>{financialForm.reason.trim()}</dd></div> : null}
            {financialForm.reference.trim() ? <div><dt>Reference</dt><dd>{financialForm.reference.trim()}</dd></div> : null}
          </dl>
          {financialOperation === 'withdrawal' && financialForm.payoutStatus === 'pending' ? (
            <Notice>Confirming creates a pending withdrawal request and reserves available funds. It does not record an external payout.</Notice>
          ) : null}
          <div className="admin-financial-confirmation-actions">
            <Button type="button" variant="outline" disabled={financialSubmitting} onClick={() => setFinancialConfirmationOpen(false)}>Back</Button>
            <Button type="button" busy={financialSubmitting} onClick={() => void createFinancialTransaction()}>
              {financialOperation === 'deposit' ? 'Confirm Deposit' : financialOperation === 'withdrawal' ? 'Confirm Withdrawal' : 'Confirm Adjustment'}
            </Button>
          </div>
        </Modal>
      ) : null}
    </section>
  );
}
