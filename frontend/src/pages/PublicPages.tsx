import { useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { z } from 'zod';
import {
  ArrowRight,
  BadgeCheck,
  Banknote,
  BarChart3,
  Check,
  Clock3,
  CreditCard,
  Globe2,
  Headphones,
  MapPin,
  MousePointer2,
  Newspaper,
  PhoneCall,
  ShieldCheck,
  UsersRound,
} from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { Button, EmptyState, Modal, Notice } from '../components/Primitives';
import { ApiError, apiRequest, getApiErrorMessage, getApiFieldError, withQuery, type ApiPage } from '../lib/api';
import { useAuth } from '../lib/auth';
import { formatCurrency } from '../lib/money';
import { useCurrentSubscription, type PlanSubscription } from '../lib/subscriptions';
import bosch from '../../../site_k/images/bosch.png';
import cucci from '../../../site_k/images/cucci.png';
import monday from '../../../site_k/images/monday.png';
import nestle from '../../../site_k/images/nestel.png';
import nvidia from '../../../site_k/images/nvidia.png';
import newYorkTimes from '../../../site_k/images/the new hork nimes.png';
import webflow from '../../../site_k/images/webflow.png';
import wix from '../../../site_k/images/wix.png';

const partnerLogos = [
  { src: wix, alt: 'Wix' },
  { src: webflow, alt: 'Webflow' },
  { src: newYorkTimes, alt: 'The New York Times' },
  { src: bosch, alt: 'Bosch' },
  { src: nestle, alt: 'Nestle' },
  { src: nvidia, alt: 'NVIDIA' },
  { src: monday, alt: 'monday.com' },
  { src: cucci, alt: 'Gucci' },
];

const featureItems = [
  { title: 'Payment options', text: 'Use the cryptocurrency networks currently enabled on the deposit page. Each request is manually reviewed before funds are credited.', icon: CreditCard },
  { title: 'Live Analytics', text: 'Stay in control of your financial journey with real-time analytics, giving you clear insights to maximize your earning potential.', icon: BarChart3 },
  { title: 'Google sign-in', text: 'Sign in with Google when OAuth is configured, or continue with your Adsenze email and password.', icon: BadgeCheck },
  { title: 'Ledger-based balances', text: 'Financial activity is recorded in your account ledger. Cryptocurrency deposits affect your balance only after staff approval.', icon: ShieldCheck },
  { title: 'Referral Commissions', text: 'Earn 5%, 3%, or 2% from successful plan purchases across three referral levels. Commissions require admin approval before payout.', icon: UsersRound },
  { title: 'Cryptocurrency requests', text: 'Submit a transaction ID for staff review; no funds are credited automatically and withdrawals are processed manually.', icon: Banknote },
  { title: '24/7 Support', text: 'Our dedicated technical and sales support team is available around the clock, ready to resolve your queries anytime.', icon: Headphones },
  { title: 'Thousands Of Ads Available', text: 'Never wait to earn access to a pool of advertisements with a steady flow of income opportunities.', icon: Globe2 },
];

const faqs = [
  {
    question: 'How can I get started with Adsenze?',
    answer: 'Create an account to explore the platform. Account and plan actions require the connected service.',
  },
  {
    question: 'How do advertisements work?',
    answer: 'Eligible advertisements and their terms are provided by the platform when the PTC service is available.',
  },
  {
    question: 'How are payments handled?',
    answer: 'Available payment methods, fees, and limits are shown by the service and may depend on your account.',
  },
  {
    question: 'Where can I get help?',
    answer: 'Sign in and open a support ticket, or send a message through the contact form.',
  },
  {
    question: 'Can I review my activity?',
    answer: 'The account area is designed to show your own transactions and activity when connected to the API.',
  },
  {
    question: 'How can I protect my account?',
    answer: 'Use a unique password and enable two-factor authentication in your account security settings.',
  },
];

function LogoStrip() {
  return (
    <div className="partner-strip" aria-label="Featured brands">
      {partnerLogos.map((logo) => (
        <img key={logo.alt} src={logo.src} alt={logo.alt} loading="lazy" />
      ))}
    </div>
  );
}

function SectionHeading({ eyebrow, children }: { eyebrow?: string; children: ReactNode }) {
  return (
    <div className="section-heading">
      {eyebrow ? <p className="eyebrow">{eyebrow}</p> : null}
      <h2>{children}</h2>
    </div>
  );
}

function HeroArtwork() {
  return (
    <div className="hero-art" aria-label="Illustration of the Adsenze advertising platform" role="img">
      <div className="hero-art-screen">
        <span className="hero-art-dot" />
        <MousePointer2 className="hero-art-pointer" size={40} />
        <div className="hero-art-ad"><span>AD</span><BarChart3 size={42} /></div>
      </div>
      <div className="hero-art-money hero-art-money--one"><Banknote size={52} /></div>
      <div className="hero-art-money hero-art-money--two"><Banknote size={46} /></div>
      <div className="hero-art-money hero-art-money--three"><Banknote size={42} /></div>
    </div>
  );
}

type BillingOption = {
  billing_period: string;
  billing_period_label: string;
  billing_period_months: number;
  duration_days: number;
  monthly_price: string;
  original_price: string;
  billing_discount_percent: string;
  billing_discount_amount: string;
  period_price: string;
  currency: string;
};
type ReferralBonusRate = {
  level: number;
  percentage: string;
};
type Plan = {
  id: string;
  code: string;
  name: string;
  description: string;
  price: string;
  currency: string;
  version: number;
  features: Record<string, unknown> | string[];
  referral_bonus_rates: ReferralBonusRate[];
  billing_options: BillingOption[];
};
type CouponQuote = {
  code: string;
  discount_type: 'percentage' | 'fixed';
  discount_value: string;
  discount_amount: string;
  total_discount_amount: string;
  period_price: string;
  final_price: string;
  billing_period: string;
  billing_period_label: string;
  billing_period_months: number;
  duration_days: number;
  currency: string;
};

function planFeatureList(
  features: Record<string, unknown> | string[],
  durationDays?: number | null,
  referralBonusRates: ReferralBonusRate[] = [],
): string[] {
  const details = Array.isArray(features)
    ? features.filter((feature) => !/^Validity:\s/i.test(feature))
    : Object.entries(features).flatMap(([key, value]) => {
      if (key === 'billing_mode') return [];
      if (key === 'duration_days') return [];
      if (key === 'daily_limit') return [`Daily Limit: ${String(value)} PTC`];
      if (key === 'referral_levels') return [];
      return [`${key.replaceAll('_', ' ')}: ${String(value)}`];
    });
  if (referralBonusRates.length) {
    details.push(
      `Plan referral bonus: ${referralBonusRates.map((rate) => `Level ${rate.level}: ${rate.percentage}%`).join(', ')} (pending admin approval)`,
    );
  }
  return durationDays ? [`Validity: ${durationDays} Days`, ...details] : details;
}

function CurrentPlanCard({
  subscription,
}: {
  subscription: PlanSubscription;
}) {
  const currency = typeof subscription.plan.currency === 'string' ? subscription.plan.currency : 'USD';
  return (
    <article className={`plan-card plan-card--current ${subscription.status === 'pending' ? 'plan-card--pending' : ''}`}>
      <div className="plan-current-badge">
        {subscription.status === 'active' ? 'CURRENT PLAN' : 'PENDING ACTIVATION'}
      </div>
      <div className="plan-card-top">
        <h3>{subscription.plan.name ?? subscription.plan.code ?? 'Current plan'}</h3>
        <p>{subscription.billing_period_label ?? 'Existing subscription'}</p>
      </div>
      <div className="plan-price">
        <span>{formatCurrency(subscription.charged_price ?? subscription.monthly_price ?? '0', currency)}</span>
        <small>{subscription.charged_price ? 'paid' : 'per month'}</small>
      </div>
      {subscription.status === 'active' ? (
        <p className="plan-current-expiry">
          Expires {subscription.ends_at ? new Date(subscription.ends_at).toLocaleDateString() : 'without an expiry date'}
          {subscription.days_remaining !== null ? ` · ${subscription.days_remaining} days remaining` : ''}
        </p>
      ) : (
        <p className="plan-current-expiry">This plan is waiting for its scheduled start.</p>
      )}
      <Link className="button button--outline plan-cta" to="/user/dashboard#my-plan">View subscription details</Link>
      <ul>
        {planFeatureList(
          subscription.plan.features ?? {},
          subscription.duration_days,
          subscription.plan.referral_bonus_rates,
        ).map((feature, index) => (
          <li key={`${subscription.id}-${index}`}><Check size={16} />{feature}</li>
        ))}
      </ul>
    </article>
  );
}

function PlanCards({ compact = false }: { compact?: boolean }) {
  const plans = useQuery({ queryKey: ['plans'], queryFn: () => apiRequest<ApiPage<Plan>>('/plans/?page_size=25') });
  const { user } = useAuth();
  const subscriptionQuery = useCurrentSubscription(user?.id);
  const client = useQueryClient();
  const navigate = useNavigate();
  const subscription = subscriptionQuery.data ?? null;
  useEffect(() => {
    if (subscription?.billing_period) setBillingPeriod(subscription.billing_period);
  }, [subscription?.billing_period]);
  const [feedback, setFeedback] = useState<{ kind: 'error' | 'success'; message: string } | null>(null);
  const [selectedPlan, setSelectedPlan] = useState<Plan | null>(null);
  const [purchasingPlanId, setPurchasingPlanId] = useState<string | null>(null);
  const [billingPeriod, setBillingPeriod] = useState('monthly');
  const [couponCode, setCouponCode] = useState('');
  const [couponQuote, setCouponQuote] = useState<CouponQuote | null>(null);
  const [couponFeedback, setCouponFeedback] = useState<{ kind: 'error' | 'success'; message: string } | null>(null);
  const [validatingCoupon, setValidatingCoupon] = useState(false);
  const purchaseUnavailable = Boolean(
    user && (
      subscriptionQuery.isLoading
      || subscriptionQuery.isFetching
      || subscriptionQuery.isError
      || subscription
    ),
  );
  const billingOptions = plans.data?.results[0]?.billing_options ?? [];
  const currentPeriod = (plan: Plan) => (
    plan.billing_options.find((option) => option.billing_period === billingPeriod)
    ?? plan.billing_options[0]
  );
  const isCurrentPlan = (plan: Plan) => Boolean(
    subscription
    && subscription.plan.code === plan.code
    && (subscription.plan.version === undefined || subscription.plan.version === plan.version),
  );
  const validateCoupon = async () => {
    if (!selectedPlan || !couponCode.trim()) return;
    setCouponFeedback(null);
    setValidatingCoupon(true);
    try {
      const quote = await apiRequest<CouponQuote>('/plans/coupons/validate/', {
        method: 'POST',
        body: JSON.stringify({
          plan_id: selectedPlan.id,
          code: couponCode.trim(),
          billing_period: billingPeriod,
        }),
      });
      setCouponQuote(quote);
      setCouponFeedback({ kind: 'success', message: `Coupon ${quote.code} applied.` });
    } catch (error) {
      setCouponQuote(null);
      setCouponFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setValidatingCoupon(false);
    }
  };
  const subscribe = async () => {
    if (!selectedPlan) return;
    if (couponCode.trim() && !couponQuote) {
      setCouponFeedback({ kind: 'error', message: 'Apply the coupon code before confirming the purchase.' });
      return;
    }
    const plan = selectedPlan;
    const period = currentPeriod(plan);
    if (!period) {
      setFeedback({ kind: 'error', message: 'Billing information is unavailable. Refresh and try again.' });
      return;
    }
    setFeedback(null);
    setPurchasingPlanId(plan.id);
    try {
      const purchase = await apiRequest<{
        charged_price: string;
        discount_amount: string;
        total_discount_amount: string;
        billing_period_label: string;
      }>('/subscriptions/', {
        method: 'POST',
        headers: { 'Idempotency-Key': crypto.randomUUID() },
        body: JSON.stringify({
          plan_id: plan.id,
          coupon_code: couponQuote?.code ?? '',
          billing_period: billingPeriod,
        }),
      });
      setSelectedPlan(null);
      setCouponCode('');
      setCouponQuote(null);
      setCouponFeedback(null);
      const savings = /^0(?:\.0*)?$/.test(purchase.total_discount_amount)
        ? ''
        : ` You saved ${formatCurrency(purchase.total_discount_amount, plan.currency)}.`;
      setFeedback({
        kind: 'success',
        message: purchase.charged_price === '0'
          ? `${plan.name} ${purchase.billing_period_label} plan activated with no wallet charge.${savings}`
          : `${plan.name} ${purchase.billing_period_label} plan purchased for ${formatCurrency(purchase.charged_price, plan.currency)} from your deposited wallet balance.${savings}`,
      });
      void client.invalidateQueries({ queryKey: ['subscriptions'] });
      void client.invalidateQueries({ queryKey: ['subscription-history'] });
      void client.invalidateQueries({ queryKey: ['wallets'] });
    } catch (error) {
      const depositAmount = getApiFieldError(error, 'deposit_amount');
      if (error instanceof ApiError && error.code === 'insufficient_funds' && depositAmount && /^\d+(\.\d{1,2})?$/.test(depositAmount)) {
        navigate(`/user/deposit?amount=${encodeURIComponent(depositAmount)}`, {
          state: {
            planPurchase: {
              requiredAmount: getApiFieldError(error, 'required_amount') ?? '',
              availableAmount: getApiFieldError(error, 'available_amount') ?? '0',
              depositAmount,
              currency: getApiFieldError(error, 'currency') ?? plan.currency,
            },
          },
        });
        return;
      }
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    } finally {
      setPurchasingPlanId(null);
    }
  };
  if (plans.isLoading) return <p role="status">Loading available plans…</p>;
  if (plans.isError) return <Notice kind="error">{getApiErrorMessage(plans.error)}</Notice>;
  const items = plans.data?.results ?? [];
  if (!items.length) return (
    <>
      {subscription ? <CurrentPlanCard subscription={subscription} /> : null}
      <EmptyState title="No plans are currently published" description="Published plan information will appear here when available from the service." />
      {feedback ? <Notice kind={feedback.kind}>{feedback.message}</Notice> : null}
    </>
  );
  const listedCurrentPlan = items.some(isCurrentPlan);
  return (
    <>
    <Notice className="plan-purchase-note">
      Before buying: withdrawals require a verified email, enough available balance for the requested amount, at least one successfully purchased plan, 20 full days after the first plan purchase, and a minimum withdrawal of $100 USD equivalent. See the <Link to="/policy/payment-policy">Payment Policy</Link>.
    </Notice>
    {user && subscriptionQuery.isError ? <Notice kind="error">{getApiErrorMessage(subscriptionQuery.error)} Plan purchase is disabled until your subscription status can be verified.</Notice> : null}
    {subscription ? (
      <Notice kind="info" className="current-subscription-notice">
        {subscription.status === 'active'
          ? `You have an active ${subscription.billing_period_label ?? ''} subscription. Another plan cannot be purchased until it expires.`
          : 'A plan is waiting for activation. Another plan cannot be purchased while it is scheduled.'}
        {subscription.ends_at ? ` Current plan expires ${new Date(subscription.ends_at).toLocaleDateString()}.` : ''}
        {' '}<Link to="/user/dashboard#my-plan">View current plan</Link>
      </Notice>
    ) : null}
    <fieldset className="billing-period-selector" disabled={purchaseUnavailable}>
      <legend>Billing period</legend>
      <div role="group" aria-label="Billing period">
        {billingOptions.map((option) => (
          <button
            type="button"
            key={option.billing_period}
            aria-pressed={billingPeriod === option.billing_period}
            className={billingPeriod === option.billing_period ? 'is-selected' : ''}
            onClick={() => {
              setBillingPeriod(option.billing_period);
              setCouponQuote(null);
              setCouponFeedback(null);
            }}
          >
            <span>{option.billing_period_label}</span>
            {Number(option.billing_discount_percent) > 0
              ? <small>Save {Number(option.billing_discount_percent)}%</small>
              : <small>Standard price</small>}
          </button>
        ))}
      </div>
    </fieldset>
    {user && subscriptionQuery.isLoading ? <p role="status">Checking your current subscription…</p> : null}
    <div className={`plan-grid ${compact ? 'plan-grid--compact' : ''}`}>
      {items.map((plan, index) => {
        const period = currentPeriod(plan);
        const owned = isCurrentPlan(plan);
        const locked = Boolean(user && subscription && !owned);
        const currentPrice = owned && subscription?.charged_price
          ? subscription.charged_price
          : period?.period_price ?? plan.price;
        return <article
          className={`plan-card ${owned ? 'plan-card--current' : locked ? 'plan-card--locked' : `plan-card--${index % 2 ? 'red' : 'blue'}`}`}
          key={plan.id}
        >
          {owned ? <div className="plan-current-badge">CURRENT PLAN</div> : null}
          <div className="plan-card-top">
            <h3>{plan.name}</h3><p>{plan.description || plan.code}</p>
          </div>
          <div className="plan-price">
            {owned ? (
              <>
                <span>{formatCurrency(currentPrice, plan.currency)}</span>
                <small>{subscription?.charged_price ? 'paid' : subscription?.billing_period_label}</small>
              </>
            ) : (
              <>
                {period && Number(period.billing_discount_percent) > 0
                  ? <del>{formatCurrency(period.original_price, plan.currency)}</del>
                  : null}
                <span>{formatCurrency(period?.period_price ?? plan.price, plan.currency)}</span>
                {period && Number(period.billing_discount_percent) > 0
                  ? <small>Save {Number(period.billing_discount_percent)}%</small>
                  : <small>{period?.billing_period_label ?? 'Monthly'}</small>}
              </>
            )}
          </div>
          {owned && subscription ? (
            <div className="plan-active-notice">
              <p>{subscription.billing_period_label ?? 'Monthly'} · {subscription.status === 'active' ? 'Active' : 'Pending activation'}</p>
              {subscription.status === 'active' && subscription.ends_at
                ? <p>Expires {new Date(subscription.ends_at).toLocaleDateString()} · {subscription.days_remaining ?? 0} days left</p>
                : null}
              <Link to="/user/dashboard#my-plan">View plan details</Link>
            </div>
          ) : locked ? (
            <>
              <Button className="plan-cta" type="button" disabled>Purchase locked</Button>
              <div className="plan-active-notice plan-active-notice--locked">
                <p>Purchase available after your current plan expires.</p>
                <Link to="/user/dashboard#my-plan">View current plan</Link>
              </div>
            </>
          ) : user ? (
            <Button
              className="plan-cta"
              type="button"
              disabled={purchaseUnavailable || !period}
              onClick={() => { setSelectedPlan(plan); setCouponCode(''); setCouponQuote(null); setCouponFeedback(null); setFeedback(null); }}
            >
              {subscriptionQuery.isLoading || subscriptionQuery.isFetching ? 'Checking plan…' : 'Buy plan'}
            </Button>
          ) : <Link className="button button--solid plan-cta" to="/user/register">Get Started</Link>}
          <ul>
            {planFeatureList(plan.features, period?.duration_days, plan.referral_bonus_rates).map((feature, featureIndex) => <li key={`${plan.id}-${featureIndex}`}><Check size={16} />{feature}</li>)}
          </ul>
        </article>;
      })}
      {subscription && !listedCurrentPlan ? <CurrentPlanCard subscription={subscription} /> : null}
    </div>
    {feedback && !selectedPlan ? <Notice kind={feedback.kind}>{feedback.message}</Notice> : null}
    <Notice className="plan-purchase-note">
      Purchases are one-time charges to your deposited USD wallet balance; earnings and rewards are not used toward plan purchases. Plans are provided by Adsenze, are not an official Google product or partnership, and do not guarantee earnings. Referral bonuses are not calculated until commission rates are configured.
    </Notice>
    {selectedPlan ? (
      <Modal title={`Purchase ${selectedPlan.name}`} onClose={() => {
        if (purchasingPlanId === null) {
          setSelectedPlan(null);
          setFeedback(null);
          setCouponCode('');
          setCouponQuote(null);
          setCouponFeedback(null);
        }
      }}>
        <p>
          Your deposited wallet balance will be charged {formatCurrency(couponQuote?.final_price ?? currentPeriod(selectedPlan)?.period_price ?? selectedPlan.price, selectedPlan.currency)}. Earnings and rewards cannot be used toward plan purchases.
          {' '}{couponQuote?.billing_period_label ?? currentPeriod(selectedPlan)?.billing_period_label ?? 'Monthly'} billing
          ({couponQuote?.billing_period_months ?? currentPeriod(selectedPlan)?.billing_period_months ?? 1} months; valid for {couponQuote?.duration_days ?? currentPeriod(selectedPlan)?.duration_days ?? 30} days).
          The billing-period discount is calculated from the monthly plan price; any coupon discount is applied afterward. Plans do not renew automatically.
        </p>
        <div className="plan-coupon-entry">
          <label htmlFor="plan-coupon-code">Discount code</label>
          <div className="plan-coupon-controls">
            <input
              id="plan-coupon-code"
              autoComplete="off"
              maxLength={32}
              value={couponCode}
              onChange={(event) => {
                setCouponCode(event.target.value.toUpperCase());
                setCouponQuote(null);
                setCouponFeedback(null);
              }}
            />
            <Button type="button" variant="outline" busy={validatingCoupon} disabled={!couponCode.trim() || purchasingPlanId !== null} onClick={() => { void validateCoupon(); }}>Apply</Button>
          </div>
          {couponQuote ? <p className="plan-coupon-summary">Coupon discount: {formatCurrency(couponQuote.discount_amount, couponQuote.currency)} · Period price: {formatCurrency(couponQuote.period_price, couponQuote.currency)} · New total: {formatCurrency(couponQuote.final_price, couponQuote.currency)}</p> : null}
          {couponFeedback ? <Notice kind={couponFeedback.kind}>{couponFeedback.message}</Notice> : null}
        </div>
        {feedback ? <Notice kind={feedback.kind}>{feedback.message}</Notice> : null}
        <div className="plan-purchase-actions">
          <Button type="button" variant="outline" disabled={purchasingPlanId !== null} onClick={() => { setSelectedPlan(null); setFeedback(null); setCouponCode(''); setCouponQuote(null); setCouponFeedback(null); }}>Cancel</Button>
          <Button type="button" busy={purchasingPlanId === selectedPlan.id} disabled={purchasingPlanId !== null || purchaseUnavailable} onClick={() => { void subscribe(); }}>Confirm and pay</Button>
        </div>
      </Modal>
    ) : null}
    </>
  );
}

function FaqSection() {
  const [active, setActive] = useState<number | null>(null);
  return (
    <section className="faq-section content-width">
      <div className="faq-heading">
        <div>
          <p className="eyebrow">FAQ's</p>
          <h2>Frequently Asked <mark>Questions</mark></h2>
          <p>Frequently Asked Questions</p>
        </div>
        <p className="faq-contact">Couldn’t find what you were looking for? Write to us at<br />
          <a href="mailto:Adsenze@Google.com">Adsenze@Google.com</a>
        </p>
      </div>
      <div className="faq-list">
        {faqs.map((faq, index) => (
          <details
            key={faq.question}
            open={active === index}
            onToggle={(event) => {
              if ((event.currentTarget as HTMLDetailsElement).open) setActive(index);
              else if (active === index) setActive(null);
            }}
          >
            <summary>{faq.question}<span>{active === index ? '−' : '+'}</span></summary>
            <p>{faq.answer}</p>
          </details>
        ))}
      </div>
    </section>
  );
}

export function HomePage() {
  return (
    <>
      <section className="home-hero content-width">
        <div className="home-hero-copy">
          <p className="eyebrow">You Are <MousePointer2 size={16} /></p>
          <h1>1 Click Away From Making <mark>Money</mark></h1>
          <p className="hero-description">
            Turn your clicks into cash with our trusted PTP website. Experience a reliable and
            transparent system that rewards your engagement and dedication.
          </p>
          <div className="hero-actions">
            <Link className="button button--solid" to="/plans">Get Started</Link>
            <Link className="button button--outline" to="/user/login">Login</Link>
          </div>
        </div>
        <HeroArtwork />
      </section>
      <LogoStrip />
      <section className="home-about content-width">
        <div className="home-about-copy">
          <p className="eyebrow">About Us</p>
          <h2><mark>The Power of Adsenze:</mark> Providing Financial Opportunities at Your Fingertips</h2>
          <p>Welcome to Adsenze, the premier platform that connects users with valuable earning opportunities. With our innovative PTP system, you can effortlessly monetize your time and earn money by simply clicking on ads.</p>
          <div className="mini-feature-grid">
            <div><BadgeCheck /><h3>Trusted Global Partnership</h3><p>Benefit from our exclusive collaborations with worldwide brands.</p></div>
            <div><Globe2 /><h3>Earn With Every Interaction</h3><p>Transform your everyday clicks and views into real cash rewards.</p></div>
            <div><BarChart3 /><h3>High Return Investment Packages</h3><p>Packages are designed to deliver returns over a set period.</p></div>
            <div><ShieldCheck /><h3>Transparent, Secure Payouts</h3><p>Experience a secure payment process for your activity.</p></div>
          </div>
          <Link className="button button--solid" to="/about">Get Started</Link>
        </div>
        <div className="about-art" role="img" aria-label="Temporary illustration for Adsenze advertising">
          <div className="about-art-screen"><MousePointer2 size={40} /><span>Ad</span></div>
          <Banknote className="about-art-note" size={64} />
        </div>
      </section>
      <section className="home-features content-width">
        <div className="features-heading">
          <SectionHeading eyebrow="Our Features">Revolutionary Breaks On<br /> Outsource Incomes Why?</SectionHeading>
          <Link className="button button--solid" to="/user/register">Join Us Now</Link>
        </div>
        <div className="features-grid">
          {featureItems.map(({ title, text, icon: Icon }) => (
            <article className="feature-card" key={title}>
              <span className="feature-icon"><Icon size={22} /></span>
              <h3>{title}</h3><p>{text}</p>
            </article>
          ))}
        </div>
      </section>
      <section className="home-plans content-width">
        <SectionHeading eyebrow="Our Best Plans">Unleash Your Earning Power</SectionHeading>
        <PlanCards compact />
      </section>
      <section className="stats-band">
        <div className="stats-inner content-width">
          <h2>Platform activity</h2>
          <EmptyState title="No public activity metrics are available" description="Published platform statistics will be shown here when supplied by the service." />
        </div>
      </section>
      <section className="testimonials content-width">
        <SectionHeading eyebrow="Our New Players This Week">Checkout</SectionHeading>
        <EmptyState title="No published customer feedback" description="Customer testimonials will appear after they have been reviewed and published." />
      </section>
      <BlogPreview />
      <FaqSection />
    </>
  );
}

export function AboutPage() {
  return (
    <>
      <section className="about-page content-width">
        <div className="about-page-copy">
          <p className="eyebrow">About Us</p>
          <h1><mark>The Power of Adsenze:</mark> Providing Financial Opportunities at Your Fingertips</h1>
          <p>Welcome to Adsenze, the premier platform that connects users with valuable earning opportunities. With our innovative PTP system, you can effortlessly monetize your time and earn money by simply clicking on ads.</p>
          <div className="mini-feature-grid">
            <div><BadgeCheck /><h3>Trusted Global Partnership</h3><p>Benefit from our exclusive collaborations with world-renowned brands.</p></div>
            <div><Globe2 /><h3>Earn With Every Interaction</h3><p>Transform your everyday clicks and views into real cash rewards.</p></div>
            <div><BarChart3 /><h3>High Return Investment Packages</h3><p>Maximize your earning potential with carefully designed packages.</p></div>
            <div><ShieldCheck /><h3>Transparent, Secure Payouts</h3><p>Experience hassle-free transactions and secure payments.</p></div>
          </div>
          <Link to="/user/register" className="button button--solid">Get Started</Link>
        </div>
        <div className="about-art" role="img" aria-label="Temporary advertising illustration">
          <div className="about-art-screen"><MousePointer2 size={40} /><span>Ad</span></div><Banknote className="about-art-note" size={64} />
        </div>
      </section>
      <LogoStrip />
      <FaqSection />
    </>
  );
}

export function PlansPage() {
  return (
    <section className="plans-page">
      <div className="content-width">
        <div className="section-heading">
          <p className="eyebrow">Our Best Plans</p>
          <h1>Unleash Your Earning Power</h1>
          <p className="content-preview-note">Plan details shown here are taken from the supplied design references.</p>
        </div>
        <PlanCards />
      </div>
      <FaqSection />
    </section>
  );
}

export function BlogPage() {
  const [page, setPage] = useState(1);
  const [category, setCategory] = useState('');
  const [search, setSearch] = useState('');
  const [opened, setOpened] = useState<string | null>(null);
  const postsQuery = useQuery({
    queryKey: ['blog-posts', page, category],
    queryFn: () => apiRequest<ApiPage<BlogPost>>(withQuery('/blog/posts/', { page, page_size: 12, category })),
  });
  const posts = (postsQuery.data?.results ?? []).filter((post) => {
    const needle = search.trim().toLocaleLowerCase();
    return !needle || `${post.title} ${post.excerpt} ${post.content} ${post.category ?? ''}`.toLocaleLowerCase().includes(needle);
  });
  return (
    <section className="blog-page content-width">
      <h1>Latest articles</h1>
      <div className="blog-filters">
        <label>Search articles<input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search published articles" /></label>
        <label>Category<input value={category} onChange={(event) => { setCategory(event.target.value); setPage(1); }} placeholder="All categories" /></label>
      </div>
      {postsQuery.isLoading ? <p role="status">Loading published articles…</p> : null}
      {postsQuery.isError ? <Notice kind="error">{getApiErrorMessage(postsQuery.error)}</Notice> : null}
      <div className="blog-grid">
        {posts.map((post, index) => (
          <article className="blog-card" key={post.id}>
            <div className={`blog-art ${['blog-art--blue', 'blog-art--cream', 'blog-art--purple', 'blog-art--dark'][index % 4]}`}>
              <Newspaper size={38} />
              <span>{post.category ?? 'Article'}</span>
            </div>
            <div className="blog-card-copy">
              <p className="blog-date"><Clock3 size={15} /> {new Date(post.published_at).toLocaleDateString()}</p>
              <h2>{post.title}</h2>
              <p>{post.excerpt}</p>
              {opened === post.slug ? <p className="blog-extra">{post.content}</p> : null}
              <button type="button" className="read-more" onClick={() => setOpened(opened === post.slug ? null : post.slug)}>
                {opened === post.slug ? 'Show Less' : 'Read More'} <ArrowRight size={16} />
              </button>
            </div>
          </article>
        ))}
      </div>
      {!postsQuery.isLoading && !posts.length ? <EmptyState title="No published articles found" /> : null}
      <div className="table-pagination">
        <span>{postsQuery.data?.count ?? 0} articles</span>
        <div>
          <Button type="button" variant="outline" disabled={!postsQuery.data?.previous || postsQuery.isFetching} onClick={() => setPage((value) => Math.max(1, value - 1))}>Previous</Button>
          <span>Page {page}</span>
          <Button type="button" variant="outline" disabled={!postsQuery.data?.next || postsQuery.isFetching} onClick={() => setPage((value) => value + 1)}>Next</Button>
        </div>
      </div>
    </section>
  );
}

type BlogPost = { id: string; title: string; slug: string; excerpt: string; content: string; category: string | null; published_at: string };

export function ContactPage() {
  const schema = z.object({
    name: z.string().min(2, 'Enter your name.'),
    email: z.string().email('Enter a valid email address.'),
    subject: z.string().min(3, 'Enter a subject.'),
    message: z.string().min(10, 'Please enter at least 10 characters.'),
  });
  type ContactValues = z.infer<typeof schema>;
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<ContactValues>({
    resolver: zodResolver(schema),
  });
  const [feedback, setFeedback] = useState<{ kind: 'error' | 'success'; message: string } | null>(null);

  const submit = async (values: ContactValues) => {
    setFeedback(null);
    try {
      await apiRequest('/contact-messages/', { method: 'POST', body: JSON.stringify(values) });
      setFeedback({ kind: 'success', message: 'Your message has been sent.' });
    } catch (error) {
      setFeedback({ kind: 'error', message: getApiErrorMessage(error) });
    }
  };

  return (
    <section className="contact-page content-width">
      <div className="contact-copy">
        <h1><mark>Contact</mark></h1>
        <p>Contact us if you have any questions, suggestions, feedback or complaints. You can reach us by email, phone or contact form. We are always happy to hear from you and we will do our best to respond as soon as possible.</p>
        <a href="tel:+498006279909"><PhoneCall aria-hidden size={21} /> +49 800 6279909</a>
        <p className="contact-address"><MapPin aria-hidden size={21} /> 1600 Amphitheatre Parkway, Mountain View, CA, 94043</p>
      </div>
      <form className="contact-form soft-panel" onSubmit={handleSubmit(submit)} noValidate>
        {feedback ? <Notice kind={feedback.kind}>{feedback.message}</Notice> : null}
        <label><span>Name <em>*</em></span><input autoComplete="name" {...register('name')} />{errors.name ? <small className="field-error">{errors.name.message}</small> : null}</label>
        <label><span>Email <em>*</em></span><input type="email" autoComplete="email" {...register('email')} />{errors.email ? <small className="field-error">{errors.email.message}</small> : null}</label>
        <label><span>Subject <em>*</em></span><input {...register('subject')} />{errors.subject ? <small className="field-error">{errors.subject.message}</small> : null}</label>
        <label><span>Message <em>*</em></span><textarea rows={5} {...register('message')} />{errors.message ? <small className="field-error">{errors.message.message}</small> : null}</label>
        <Button type="submit" busy={isSubmitting}>Submit</Button>
      </form>
    </section>
  );
}

export function PolicyPage({ policyKey }: { policyKey: string }) {
  const policy = useQuery({
    queryKey: ['policy', policyKey],
    queryFn: () => apiRequest<{ code: string; title: string; version: number; content: string; effective_at: string }>(`/policies/${policyKey}/`),
  });
  const title = {
    'payment-policy': 'Payment Policy',
    'privacy-policy': 'Privacy Policy',
    'support-policy': 'Support Policy',
  }[policyKey] ?? 'Policy';
  const unavailable = policy.error instanceof ApiError && policy.error.status === 404;
  return (
    <article className="policy-page content-width">
      {policy.isLoading ? <p role="status">Loading the current policy…</p> : null}
      <h1>{policy.data?.title ?? title}</h1>
      {unavailable && policyKey !== 'payment-policy' ? <EmptyState title="This policy has not been published yet" description="The current policy text is not available from the service." /> : null}
      {policyKey === 'payment-policy' && !policy.isLoading && !policy.data ? <Notice kind="info">The full payment policy text is not available from the service. The withdrawal eligibility requirements enforced by the service are listed below.</Notice> : null}
      {policy.isError && !unavailable ? <Notice kind="error">{getApiErrorMessage(policy.error)}</Notice> : null}
      {policy.data ? <><p>Revision {policy.data.version} · Effective {new Date(policy.data.effective_at).toLocaleDateString()}</p><div className="policy-content">{policy.data.content}</div></> : null}
      {policyKey === 'payment-policy' ? (
        <section className="policy-withdrawal-eligibility soft-panel" aria-labelledby="withdrawal-eligibility-title">
          <h2 id="withdrawal-eligibility-title">Withdrawal eligibility</h2>
          <p>Before a withdrawal request can be accepted, these requirements are checked in order. If a requirement is not met, the service explains that step first:</p>
          <ol>
            <li>Your account email must be verified.</li>
            <li>Your available balance must cover the amount requested.</li>
            <li>You must have at least one successfully purchased plan.</li>
            <li>At least 20 full days must have passed since your first successful plan purchase.</li>
            <li>The requested amount must be at least $100 USD equivalent.</li>
          </ol>
          <p>When all checks pass, the requested amount is reserved from your available balance while the withdrawal is pending. Rejected requests release the reservation back to your available balance.</p>
        </section>
      ) : null}
    </article>
  );
}

function BlogPreview() {
  const postsQuery = useQuery({
    queryKey: ['blog-posts', 'home'],
    queryFn: () => apiRequest<ApiPage<BlogPost>>('/blog/posts/?page_size=3'),
  });
  return (
    <section className="home-blog content-width">
      <div className="features-heading">
        <SectionHeading eyebrow="Our News & Blogs">Inside the PTP Universe:<br /> Exclusive Articles and Updates</SectionHeading>
        <Link className="button button--solid" to="/blog">View All</Link>
      </div>
      {postsQuery.isLoading ? <p role="status">Loading latest articles…</p> : null}
      {postsQuery.isError ? <Notice kind="error">{getApiErrorMessage(postsQuery.error)}</Notice> : null}
      <div className="home-blog-grid">
        {postsQuery.data?.results.map((post, index) => (
          <article className="home-blog-card" key={post.id}>
            <div className={`blog-art ${['blog-art--blue', 'blog-art--cream', 'blog-art--purple'][index % 3]}`}><Newspaper size={34} /><span>{post.category ?? 'Article'}</span></div>
            <p><Clock3 size={14} /> {new Date(post.published_at).toLocaleDateString()}</p>
            <h3>{post.title}</h3>
            <p>{post.excerpt}</p>
            <Link to="/blog">Read More <ArrowRight size={15} /></Link>
          </article>
        ))}
      </div>
      {!postsQuery.isLoading && !postsQuery.isError && !postsQuery.data?.results.length ? <EmptyState title="No published articles" /> : null}
    </section>
  );
}
