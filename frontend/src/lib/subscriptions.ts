import { useQuery } from '@tanstack/react-query';
import { apiRequest, type ApiPage } from './api';

export type SubscriptionStatus = 'active' | 'pending' | 'expired' | 'cancelled';

export type PlanSubscription = {
  id: string;
  plan: {
    name?: string;
    code?: string;
    version?: number;
    currency?: string;
    features?: Record<string, unknown>;
    referral_bonus_rates?: { level: number; percentage: string }[];
  };
  status: SubscriptionStatus;
  purchased_at: string;
  starts_at: string;
  ends_at: string | null;
  billing_period: string | null;
  billing_period_label: string | null;
  billing_period_months: number | null;
  duration_days: number | null;
  monthly_price: string | null;
  charged_price: string | null;
  billing_discount_percent: string;
  billing_discount_amount: string;
  days_remaining: number | null;
  progress_percent: number | null;
  validity_remaining_percent: number | null;
  daily_usage: { allowed: number; used: number; remaining: number } | null;
  activation_type: 'purchased' | 'admin_grant' | 'legacy';
  grant_reason: string | null;
};

export function useCurrentSubscription(userId?: string) {
  return useQuery({
    queryKey: ['subscriptions', 'current', userId],
    queryFn: async () => {
      const [active, pending] = await Promise.all([
        apiRequest<ApiPage<PlanSubscription>>('/subscriptions/?status=active&page_size=1'),
        apiRequest<ApiPage<PlanSubscription>>('/subscriptions/?status=pending&page_size=1'),
      ]);
      return active.results[0] ?? pending.results[0] ?? null;
    },
    enabled: Boolean(userId),
    refetchOnMount: 'always',
    refetchOnWindowFocus: true,
    refetchInterval: 60_000,
  });
}
