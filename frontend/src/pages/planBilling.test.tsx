import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactElement } from 'react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DashboardLayout, PublicLayout } from '../components/Layouts';
import { ApiError } from '../lib/api';
import { DashboardPage, DepositPage, ProfilePage, PtcAdsPage } from './AccountPages';
import { HomePage, PlansPage } from './PublicPages';

const mocks = vi.hoisted(() => ({
  apiRequest: vi.fn(),
  useAuth: vi.fn(),
  useCurrentSubscription: vi.fn(),
}));

vi.mock('../lib/api', () => ({
  ApiError: class ApiError extends Error {
    code = '';
    fieldErrors?: Record<string, unknown>;

    constructor(message: string, _status: number, payload?: { error?: { code?: string; fields?: Record<string, unknown> } }) {
      super(message);
      this.code = payload?.error?.code ?? '';
      this.fieldErrors = payload?.error?.fields;
    }
  },
  apiRequest: mocks.apiRequest,
  getApiErrorMessage: (error: unknown) => error instanceof Error ? error.message : 'Request failed',
  getApiFieldError: (error: unknown, field: string) => {
    if (!(error instanceof Error) || !('fieldErrors' in error)) return undefined;
    const value = (error as Error & { fieldErrors?: Record<string, unknown> }).fieldErrors?.[field];
    return typeof value === 'string' ? value : undefined;
  },
  withQuery: (path: string, params: Record<string, string | number | undefined>) => {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined) query.set(key, String(value));
    });
    return `${path}?${query.toString()}`;
  },
}));

vi.mock('../lib/auth', () => ({
  authQueryKey: ['auth'],
  useAuth: mocks.useAuth,
}));

vi.mock('../lib/subscriptions', () => ({
  useCurrentSubscription: mocks.useCurrentSubscription,
}));

const authenticatedUser = {
  id: 'user-1',
  first_name: 'Plan',
  last_name: 'Tester',
  email: 'plan-tester@example.com',
  is_staff: false,
};

const billingPeriods = [
  { billing_period: 'monthly', billing_period_label: 'Monthly', billing_period_months: 1, duration_days: 30, monthly_price: '99', original_price: '99', billing_discount_percent: '0', billing_discount_amount: '0', period_price: '99', currency: 'USD' },
  { billing_period: 'quarterly', billing_period_label: 'Quarterly', billing_period_months: 3, duration_days: 90, monthly_price: '99', original_price: '297', billing_discount_percent: '10', billing_discount_amount: '29.7', period_price: '267.3', currency: 'USD' },
  { billing_period: 'semi_annual', billing_period_label: 'Semi-Annual', billing_period_months: 6, duration_days: 180, monthly_price: '99', original_price: '594', billing_discount_percent: '20', billing_discount_amount: '118.8', period_price: '475.2', currency: 'USD' },
  { billing_period: 'annual', billing_period_label: 'Annual', billing_period_months: 12, duration_days: 360, monthly_price: '99', original_price: '1188', billing_discount_percent: '30', billing_discount_amount: '356.4', period_price: '831.6', currency: 'USD' },
];

const plans = [
  { id: 'plan-pro', code: 'google-pro', name: 'Google Pro', description: 'Pro access', price: '99', currency: 'USD', version: 1, features: { daily_limit: 42, duration_days: 30, billing_mode: 'one_time', referral_levels: 3 }, referral_bonus_rates: [{ level: 1, percentage: '5' }, { level: 2, percentage: '3' }, { level: 3, percentage: '2' }], billing_options: billingPeriods },
  { id: 'plan-master', code: 'google-master', name: 'Google Master', description: 'Master access', price: '149', currency: 'USD', version: 1, features: { daily_limit: 84, duration_days: 30, billing_mode: 'one_time', referral_levels: 3 }, referral_bonus_rates: [{ level: 1, percentage: '5' }, { level: 2, percentage: '3' }, { level: 3, percentage: '2' }], billing_options: billingPeriods.map((option) => ({ ...option, monthly_price: '149', original_price: String(Number(option.original_price) * 149 / 99), period_price: String(Number(option.period_price) * 149 / 99) })) },
  { id: 'plan-partner', code: 'google-partner', name: 'Google Partner', description: 'Partner access', price: '499', currency: 'USD', version: 1, features: { daily_limit: 168, duration_days: 30, billing_mode: 'one_time', referral_levels: 3 }, referral_bonus_rates: [{ level: 1, percentage: '5' }, { level: 2, percentage: '3' }, { level: 3, percentage: '2' }], billing_options: billingPeriods.map((option) => ({ ...option, monthly_price: '499', original_price: String(Number(option.original_price) * 499 / 99), period_price: String(Number(option.period_price) * 499 / 99) })) },
];

const activeSubscription = {
  id: 'subscription-1',
  plan: {
    code: 'google-pro',
    name: 'Google Pro',
    version: 1,
    currency: 'USD',
    features: { daily_limit: 84, billing_mode: 'one_time', duration_days: 30 },
    referral_bonus_rates: [{ level: 1, percentage: '5' }, { level: 2, percentage: '3' }, { level: 3, percentage: '2' }],
  },
  status: 'active',
  purchased_at: '2026-03-01T10:00:00Z',
  starts_at: '2026-03-01T10:00:00Z',
  ends_at: '2026-05-30T10:00:00Z',
  billing_period: 'quarterly',
  billing_period_label: 'Quarterly',
  billing_period_months: 3,
  duration_days: 90,
  monthly_price: '99.00000000',
  charged_price: '267.30000000',
  billing_discount_percent: '10',
  billing_discount_amount: '29.70000000',
  days_remaining: 10,
  progress_percent: 88.89,
  validity_remaining_percent: 11.11,
  daily_usage: { allowed: 84, used: 7, remaining: 77 },
  activation_type: 'purchased',
  grant_reason: null,
};

function renderWithProviders(element: ReactElement, initialEntries = ['/']) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={initialEntries}>{element}</MemoryRouter>
    </QueryClientProvider>,
  );
}

function setSubscription(subscription: typeof activeSubscription | null, loading = false) {
  mocks.useCurrentSubscription.mockReturnValue({
    data: subscription,
    error: null,
    isError: false,
    isFetching: loading,
    isLoading: loading,
    isSuccess: !loading,
  });
}

beforeEach(() => {
  mocks.useAuth.mockReturnValue({
    user: authenticatedUser,
    isLoading: false,
    error: null,
    clear: vi.fn(),
  });
  setSubscription(null);
  mocks.apiRequest.mockImplementation(async (path: string) => {
    if (path.startsWith('/plans/')) return { count: plans.length, next: null, previous: null, results: plans };
    if (path === '/wallets/') return [];
    if (path.startsWith('/subscriptions/')) {
      return { count: 0, next: null, previous: null, results: [] };
    }
    return { count: 0, next: null, previous: null, results: [] };
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe('plan billing and current subscription UI', () => {
  it('updates prices for each selected billing period and shows original discounted price', async () => {
    renderWithProviders(<PlansPage />);
    const planCard = (await screen.findByRole('heading', { name: 'Google Pro' })).closest('article');
    expect(planCard).not.toBeNull();
    const card = within(planCard as HTMLElement);

    expect(card.getByText('$99')).toBeInTheDocument();
    expect(card.getByText(/Plan referral bonus: Level 1: 5%, Level 2: 3%, Level 3: 2% \(pending admin approval\)/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Quarterly.*Save 10%/ }));
    expect(card.getByText('$297')).toBeInTheDocument();
    expect(card.getByText('$267.3')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Semi-Annual.*Save 20%/ }));
    expect(card.getByText('$594')).toBeInTheDocument();
    expect(card.getByText('$475.2')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Annual.*Save 30%/ }));
    expect(card.getByText('$1188')).toBeInTheDocument();
    expect(card.getByText('$831.6')).toBeInTheDocument();
  });

  it('highlights an active plan and locks other plans', async () => {
    setSubscription(activeSubscription);
    renderWithProviders(<PlansPage />);

    const proCard = (await screen.findByRole('heading', { name: 'Google Pro' })).closest('article');
    expect(proCard).not.toBeNull();
    expect(within(proCard as HTMLElement).getByText('CURRENT PLAN')).toBeInTheDocument();
    expect(within(proCard as HTMLElement).getByText('Quarterly · Active')).toBeInTheDocument();
    expect(within(proCard as HTMLElement).getByText('Validity: 90 Days')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Quarterly.*Save 10%/ })).toHaveAttribute('aria-pressed', 'true');
    expect(await screen.findByText(/Another plan cannot be purchased until it expires/)).toBeInTheDocument();
    const lockedButtons = screen.getAllByRole('button', { name: 'Purchase locked' });
    expect(lockedButtons).toHaveLength(2);
    lockedButtons.forEach((button) => expect(button).toBeDisabled());
  });

  it('allows available purchase options when no subscription is active', async () => {
    renderWithProviders(<PlansPage />);

    const purchaseButtons = await screen.findAllByRole('button', { name: 'Buy plan' });
    expect(purchaseButtons).toHaveLength(3);
    purchaseButtons.forEach((button) => expect(button).toBeEnabled());
    expect(screen.queryByText('CURRENT PLAN')).not.toBeInTheDocument();
  });

  it('submits the selected period without sending client-calculated prices', async () => {
    vi.stubGlobal('crypto', { randomUUID: () => 'purchase-request-key' });
    let purchasePayload: Record<string, unknown> | undefined;
    mocks.apiRequest.mockImplementation(async (path: string, options?: { method?: string; body?: string }) => {
      if (path.startsWith('/plans/')) return { count: plans.length, next: null, previous: null, results: plans };
      if (path === '/subscriptions/' && options?.method === 'POST') {
        purchasePayload = JSON.parse(options.body ?? '{}') as Record<string, unknown>;
        return {
          charged_price: '267.30000000',
          discount_amount: '0.00000000',
          total_discount_amount: '29.70000000',
          billing_period_label: 'Quarterly',
        };
      }
      return { count: 0, next: null, previous: null, results: [] };
    });
    renderWithProviders(<PlansPage />);

    await screen.findByRole('heading', { name: 'Google Pro' });
    fireEvent.click(screen.getByRole('button', { name: /Quarterly.*Save 10%/ }));
    fireEvent.click(screen.getAllByRole('button', { name: 'Buy plan' })[0]);
    fireEvent.click(screen.getByRole('checkbox', { name: /Use my deposited wallet balance/ }));
    fireEvent.click(await screen.findByRole('button', { name: 'Confirm and pay' }));

    await waitFor(() => expect(purchasePayload).toBeDefined());
    expect(purchasePayload).toEqual({
      plan_id: 'plan-pro',
      coupon_code: '',
      billing_period: 'quarterly',
      use_deposited_balance: true,
    });
    expect(screen.getByText(/Google Pro Quarterly plan purchased/)).toBeInTheDocument();
  });

  it('explains the deposited-balance portion and prefills only the remaining deposit amount', async () => {
    vi.stubGlobal('crypto', { randomUUID: () => 'purchase-request-key' });
    mocks.apiRequest.mockImplementation(async (path: string, options?: { method?: string }) => {
      if (path.startsWith('/plans/')) return { count: plans.length, next: null, previous: null, results: plans };
      if (path === '/subscriptions/' && options?.method === 'POST') {
        throw new ApiError('Insufficient deposited balance', 409, {
          error: {
            code: 'insufficient_funds',
            fields: {
              required_amount: '99.00000000',
              available_amount: '20.00000000',
              deposit_amount: '79.00',
              currency: 'USD',
            },
          },
        });
      }
      if (path === '/deposits/options/') return { results: [] };
      return { count: 0, next: null, previous: null, results: [] };
    });
    renderWithProviders(
      <Routes>
        <Route path="/" element={<PlansPage />} />
        <Route path="/user/deposit" element={<DepositPage />} />
      </Routes>,
    );

    await screen.findByRole('heading', { name: 'Google Pro' });
    fireEvent.click(screen.getAllByRole('button', { name: 'Buy plan' })[0]);
    fireEvent.click(screen.getByRole('checkbox', { name: /Use my deposited wallet balance/ }));
    fireEvent.click(await screen.findByRole('button', { name: 'Confirm and pay' }));

    expect(await screen.findByRole('heading', { name: 'Deposit funds' })).toBeInTheDocument();
    expect(screen.getByText(/Your deposited wallet balance of \$20 will be applied.*remaining \$79.*Earnings and rewards will not be used/)).toBeInTheDocument();
    expect(screen.getByLabelText('Deposit amount (USD)')).toHaveValue('79.00');
  });

  it('requests the full plan price when the user declines wallet-balance use', async () => {
    vi.stubGlobal('crypto', { randomUUID: () => 'purchase-request-key' });
    let purchasePayload: Record<string, unknown> | undefined;
    mocks.apiRequest.mockImplementation(async (path: string, options?: { method?: string; body?: string }) => {
      if (path.startsWith('/plans/')) return { count: plans.length, next: null, previous: null, results: plans };
      if (path === '/subscriptions/' && options?.method === 'POST') {
        purchasePayload = JSON.parse(options.body ?? '{}') as Record<string, unknown>;
        throw new ApiError('Insufficient deposited balance', 409, {
          error: {
            code: 'insufficient_funds',
            fields: {
              required_amount: '99.00000000',
              available_amount: '0',
              deposit_amount: '99.00',
              currency: 'USD',
            },
          },
        });
      }
      if (path === '/deposits/options/') return { results: [] };
      return { count: 0, next: null, previous: null, results: [] };
    });
    renderWithProviders(
      <Routes>
        <Route path="/" element={<PlansPage />} />
        <Route path="/user/deposit" element={<DepositPage />} />
      </Routes>,
    );

    await screen.findByRole('heading', { name: 'Google Pro' });
    fireEvent.click(screen.getAllByRole('button', { name: 'Buy plan' })[0]);
    fireEvent.click(await screen.findByRole('button', { name: 'Confirm and pay' }));

    expect(await screen.findByRole('heading', { name: 'Deposit funds' })).toBeInTheDocument();
    expect(purchasePayload?.use_deposited_balance).toBe(false);
    expect(screen.getByText(/You chose not to use your deposited wallet balance.*full plan price of \$99/)).toBeInTheDocument();
    expect(screen.getByLabelText('Deposit amount (USD)')).toHaveValue('99.00');
  });

  it('shows billing period, remaining validity, and daily usage on the dashboard', async () => {
    setSubscription(activeSubscription);
    mocks.apiRequest.mockImplementation(async (path: string) => {
      if (path === '/wallets/') return [];
      if (path.startsWith('/subscriptions/')) {
        return { count: 1, next: null, previous: null, results: [activeSubscription] };
      }
      return { count: 0, next: null, previous: null, results: [] };
    });
    renderWithProviders(<DashboardPage />);

    const planSection = await screen.findByRole('heading', { name: 'My Plan' });
    const section = planSection.closest('section');
    expect(section).not.toBeNull();
    expect(within(section as HTMLElement).getByText('Quarterly')).toBeInTheDocument();
    expect(within(section as HTMLElement).getByText('Validity remaining')).toBeInTheDocument();
    expect(within(section as HTMLElement).getByText('Daily views: 7 of 84 used (77 remaining).')).toBeInTheDocument();
    expect(within(section as HTMLElement).getByRole('progressbar', { name: 'Subscription validity remaining' })).toHaveAttribute('value', '11.11');
  });

  it('shows a plans link in the dashboard empty state without a current subscription', async () => {
    mocks.apiRequest.mockImplementation(async (path: string) => {
      if (path === '/wallets/') return [];
      return { count: 0, next: null, previous: null, results: [] };
    });
    renderWithProviders(<DashboardPage />);

    expect(await screen.findByText('No active plan')).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: 'View available plans' })).toBeInTheDocument();
  });

  it('removes the New Plan dashboard action while an active subscription exists', async () => {
    setSubscription(activeSubscription);
    renderWithProviders(
      <Routes>
        <Route element={<DashboardLayout />}>
          <Route path="/" element={<div>Dashboard content</div>} />
        </Route>
      </Routes>,
    );

    await screen.findByText('Dashboard content');
    await waitFor(() => {
      expect(screen.queryByRole('link', { name: /New Plan/ })).not.toBeInTheDocument();
    });
  });

  it('shows the New Plan dashboard action when no active or pending subscription exists', async () => {
    renderWithProviders(
      <Routes>
        <Route element={<DashboardLayout />}>
          <Route path="/" element={<div>Dashboard content</div>} />
        </Route>
      </Routes>,
    );

    expect(await screen.findByRole('link', { name: /New Plan/ })).toBeInTheDocument();
  });
});

describe('authentication and settings navigation', () => {
  it('shows login actions for a logged-out homepage', async () => {
    mocks.useAuth.mockReturnValue({
      user: null,
      isLoading: false,
      isFetching: false,
      error: null,
      clear: vi.fn(),
    });
    renderWithProviders(
      <Routes>
        <Route element={<PublicLayout />}>
          <Route path="/" element={<HomePage />} />
        </Route>
      </Routes>,
    );

    await screen.findByRole('heading', { name: /Advertising and Publisher Tools by Adsenze/ });
    expect(screen.getAllByRole('link', { name: 'Login' })).toHaveLength(2);
    screen.getAllByRole('link', { name: 'Login' }).forEach((link) => {
      expect(link).toHaveAttribute('href', '/user/login');
    });
    expect(screen.getAllByRole('link', { name: 'Get Started' }).some((link) => (
      link.getAttribute('href') === '/plans'
    ))).toBe(true);
  });

  it('replaces the homepage login action with the dashboard for authenticated users', async () => {
    renderWithProviders(
      <Routes>
        <Route element={<PublicLayout />}>
          <Route path="/" element={<HomePage />} />
        </Route>
      </Routes>,
    );

    await screen.findByRole('heading', { name: /Advertising and Publisher Tools by Adsenze/ });
    expect(screen.queryByRole('link', { name: 'Login' })).not.toBeInTheDocument();
    const mainNavigation = within(screen.getByRole('navigation', { name: 'Main navigation' }));
    expect(mainNavigation.getAllByRole('link', { name: /Dashboard/ })).toHaveLength(1);
    expect(mainNavigation.getByRole('link', { name: 'Open Dashboard' })).toHaveAttribute('href', '/user/dashboard');
    expect(screen.getAllByRole('link', { name: 'Dashboard' })).toHaveLength(1);
  });

  it('marks only the exact nested Deposit History sidebar destination active', async () => {
    renderWithProviders(
      <Routes>
        <Route element={<DashboardLayout />}>
          <Route path="/user/deposit/history" element={<div>Deposit history content</div>} />
        </Route>
      </Routes>,
      ['/user/deposit/history'],
    );

    expect(await screen.findByText('Deposit history content')).toBeInTheDocument();
    const depositHistory = screen.getByRole('link', { name: 'Deposit History' });
    expect(depositHistory).toHaveClass('is-active');
    expect(screen.queryByRole('link', { name: 'Deposit Now' })?.className).not.toContain('is-active');

    const depositParent = depositHistory.closest('.sidebar-group')?.querySelector('button.sidebar-link');
    expect(depositParent).not.toHaveClass('is-active');
  });

  it('preserves profile fields and submits the existing identifiers', async () => {
    mocks.apiRequest.mockImplementation(async (path: string, options?: { method?: string; body?: string }) => {
      if (path === '/profiles/me/') {
        if (options?.method === 'PATCH') return {};
        return {
          email: 'profile@example.com',
          email_verified: true,
          first_name: 'Ada',
          last_name: 'Lovelace',
          mobile: '',
          address: '',
          state: '',
          zip: '',
          city: '',
          country: '',
        };
      }
      return {};
    });
    renderWithProviders(<ProfilePage />, ['/user/profile-setting']);

    expect(await screen.findByText('Profile settings')).toBeInTheDocument();
    expect(screen.getByLabelText(/First name/)).toHaveValue('Ada');
    expect(screen.getByLabelText(/Last name/)).toHaveValue('Lovelace');
    expect(screen.getByLabelText('Mobile number')).toBeInTheDocument();
    expect(screen.getByLabelText('Address')).toBeInTheDocument();
    expect(screen.getByLabelText('State')).toBeInTheDocument();
    expect(screen.getByLabelText('Zip code')).toBeInTheDocument();
    expect(screen.getByLabelText('City')).toBeInTheDocument();
    expect(screen.getByLabelText('Country')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/First name/), { target: { value: 'Grace' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save profile' }));
    await waitFor(() => expect(screen.getByText('Profile updated.')).toBeInTheDocument());
  });
});

describe('PTC advertisement viewing timer', () => {
  it('starts on advertiser-link click and recalculates after returning to the tab', async () => {
    const advertisement = {
      id: 'ad-1',
      title: 'Test advertisement',
      description: 'Visit the advertiser.',
      destination_url: 'https://example.com/',
      duration_seconds: 30,
      budget: '10',
      currency: 'USD',
      is_platform_campaign: false,
      reward_per_view: '0.1',
      max_impressions: 100,
      status: 'active',
      created_at: '2026-01-01T00:00:00Z',
    };
    let currentTime = Date.now();
    let advertiserWindowClosed = false;
    const nowSpy = vi.spyOn(Date, 'now').mockImplementation(() => currentTime);
    const advertiserWindow = {
      get closed() { return advertiserWindowClosed; },
      opener: window,
      focus: vi.fn(),
      close: vi.fn(),
    } as unknown as Window;
    const openSpy = vi.spyOn(window, 'open').mockReturnValue(advertiserWindow);
    vi.stubGlobal('crypto', { randomUUID: () => 'ptc-click-session-key' });
    mocks.apiRequest.mockImplementation(async (path: string) => {
      if (path.startsWith('/ptc/advertisements/')) {
        return { count: 1, next: null, previous: null, results: [advertisement] };
      }
      if (path === '/ptc/access/') {
        return { mode: 'free', daily_limit: null, completed_today: 0, remaining_today: 42, free_views_remaining: 42, requires_plan: false, active_view: false };
      }
      if (path === '/ptc/click-sessions/') {
        return {
          id: 'click-1',
          advertisement_id: advertisement.id,
          claim_token: 'claim-token',
          started_at: new Date(currentTime).toISOString(),
          duration_seconds: advertisement.duration_seconds,
        };
      }
      if (path === '/ptc/click-sessions/click-1/cancel/') return { status: 'expired' };
      return {};
    });

    try {
      renderWithProviders(<PtcAdsPage />);
      fireEvent.click(await screen.findByRole('button', { name: 'View advertisement' }));

      expect(mocks.apiRequest).not.toHaveBeenCalledWith('/ptc/click-sessions/', expect.anything());
      fireEvent.click(screen.getByRole('button', { name: 'Open advertisement and start timer' }));
      await waitFor(() => {
        expect(mocks.apiRequest).toHaveBeenCalledWith('/ptc/click-sessions/', expect.objectContaining({ method: 'POST' }));
      });
      expect(screen.getByText('Time remaining: 30s')).toBeInTheDocument();

      fireEvent(window, new Event('blur'));
      currentTime += 5000;
      fireEvent(window, new Event('focus'));

      expect(await screen.findByText('Time remaining: 25s')).toBeInTheDocument();
      expect(screen.getByText(/Return to the advertiser page within/)).toBeInTheDocument();
      fireEvent.click(screen.getByRole('button', { name: 'Return to advertiser page' }));
      currentTime += 5000;
      expect(screen.getByText('Time remaining: 25s')).toBeInTheDocument();
      expect(advertiserWindow.focus).toHaveBeenCalled();

      fireEvent(window, new Event('blur'));
      currentTime += 5000;
      fireEvent(window, new Event('focus'));
      expect(screen.getByText('Time remaining: 20s')).toBeInTheDocument();

      currentTime += 5000;
      fireEvent(window, new Event('focus'));
      expect(screen.getByText('Time remaining: 20s')).toBeInTheDocument();

      advertiserWindowClosed = true;
      await waitFor(() => {
        expect(mocks.apiRequest).toHaveBeenCalledWith(
          '/ptc/click-sessions/click-1/cancel/',
          expect.objectContaining({ method: 'POST' }),
        );
      });
      expect(screen.getByText(/advertiser window was closed/)).toBeInTheDocument();
    } finally {
      nowSpy.mockRestore();
      openSpy.mockRestore();
    }
  });
});
