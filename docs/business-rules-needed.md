# Business rules requiring product decisions

No values below are guessed or enabled by this architecture. Each rule should have an owner, approved value, currency/scope, effective date, version, and audit trail before it can affect a financial operation. Missing required configuration must fail closed; it must not silently fall back to zero, a hard-coded default, or a browser value.

## Financial and provider rules

| Rule group | Decisions required |
|---|---|
| Currency | Supported currencies, decimal precision, rounding mode, display format, and whether currency conversion is permitted |
| Deposits | Minimum/maximum amount by currency/provider, supported methods, confirmation policy, expiry, fees, and handling of under/overpayment |
| Withdrawals | Minimum/maximum, fees (fixed/percentage/tiered), payout methods, verification requirements, review/approval workflow, processing SLA, cancellation cutoff, and failed payout handling |
| Wallet accounting | Whether multiple currency wallets are enabled, treatment of reserved funds, internal clearing/revenue accounts, correction/reversal approval, and statement retention |
| Payment providers | Provider selection, exact sandbox documentation/configuration, callback verification keys and rotation, supported currencies, reconciliation process; live integration remains disabled until documentation and credentials are supplied |
| Idempotency | Retention duration and client retry expectations; financial keys must remain unique for at least the maximum provider/client retry horizon |
| Financial review | Who may approve/reject/payout/reconcile; whether maker-checker (two-person approval) is required and thresholds for additional review |

## Plans and PTC

| Rule group | Decisions required |
|---|---|
| Plans | Plan names, prices/currencies, billing or one-time purchase, benefits/limits, upgrade/downgrade/refund/cancellation and effective-date rules |
| Advertisements | Allowed destinations/content, campaign budget rules, approval criteria, allowed duration, targeting, pause/expiry/refund behavior |
| PTC rewards | Earnings per valid click, advertiser charge per click, currency, click duration/qualification, daily caps, cooldown, repeat-view policy, and invalid/fraudulent click handling |
| PTC funding | Whether and when campaign funds are reserved/debited, how unspent funds are refunded, and what happens when a campaign is paused or rejected |
| Anti-abuse | Signals, thresholds, review/appeal workflow, privacy constraints, retention for IP/device-related evidence, and whether geography/device limitations apply |

## Referrals and commissions

| Rule group | Decisions required |
|---|---|
| Referral attribution | Referral code format, attribution window, self-referral/multiple-account rules, attribution changes, and privacy shown to referrers |
| Commission | Plan referral rates are configured at 5%, 3%, and 2% for levels 1-3 on successful paid plan purchases, applied to the final wallet charge after discounts. Other referral events, caps, reversals, and vesting are not enabled. |
| Commission lifecycle | When a commission becomes payable, handling source refunds/chargebacks, and whether changes apply prospectively only |

## Accounts, policies and support

| Rule group | Decisions required |
|---|---|
| Registration/access | Required fields, email verification, age/region eligibility, account suspension/deletion, and verification needed for financial actions |
| Authentication | Session expiry, concurrent sessions, password policy, 2FA requirement, recovery process, and lockout/rate-limit thresholds |
| Roles | Named business roles, who may grant each role, expiration/review, staff support boundaries, and immutable system roles |
| Ticket support | Ticket categories/priorities, who can view/respond, status transitions, attachment limits, SLA, reopen/close rules |
| Contact | Required fields, spam policy, retention, responder workflow |
| Blog/policies | Publication and approval workflow, locales, canonical current revision, policy re-acceptance requirements |
| Notifications | Which events notify users, delivery channels, retry policy, retention, and user preferences |
| Data governance | Personal-data retention/deletion, audit retention, export rights, jurisdiction, and handling of sensitive payout information |

## Operational configuration approach

- Keep operational rules in versioned database records managed through permission-checked staff endpoints/Admin. A change creates a new immutable version with actor, reason, effective time, and audit event.
- Validate rule schemas and relationships (for example currency/provider support) before activation. Prevent overlapping active versions for the same scope/key.
- At the moment a financial action is accepted, snapshot the rule version and calculated values on the business record and journal metadata. Later changes must not rewrite history.
- Require a deliberate deployment/configuration step to activate payment providers or rules. Sandbox settings cannot be promoted implicitly to live.
- Require two-person approval for high-risk changes if the business chooses that control; this policy must be decided, not assumed.

## Runtime rule keys used by the backend

The following versioned keys are read by server-side services. Decimal values are stored as decimal strings (or as an object with a `value` string); list and enum values use JSON. Currency-specific values use the ISO currency in `currency`, and provider-specific deposit limits use the provider code as `scope`. A missing, malformed, or precision-incompatible rule blocks the operation without creating a financial journal.

| Key | Scope | Expected value |
|---|---|---|
| `currency.decimal_places` | Currency | Integer from 0 to 8 |
| `currency.rounding_mode` | Currency | An explicit supported Decimal rounding constant |
| `deposit.minimum`, `deposit.maximum` | Payment-provider code + currency | Positive decimal amounts, minimum no greater than maximum |
| `withdrawal.minimum`, `withdrawal.maximum` | Global + currency | Positive decimal amounts, minimum no greater than maximum |
| `withdrawal.fee.fixed`, `withdrawal.fee.percentage` | Global + currency | Nonnegative decimal values; percentage cannot exceed 100 |
| `ptc.advertisement.minimum_budget`, `ptc.advertisement.maximum_budget` | Global + currency | Positive decimal amounts, minimum no greater than maximum |
| `ptc.advertisement.allowed_durations` | Global | List of positive integer seconds |
| `ptc.funding_policy` | Global | Must explicitly be `reserve_on_submission` before an advertiser budget can be reserved |
| `ptc.repeat_cooldown_seconds` | Currency | Nonnegative integer seconds |
| `ptc.click.reward`, `ptc.click.advertiser_charge` | Currency | Positive decimal amounts within configured currency precision |
| `commission.<event>.percentage` | Currency | Explicit nonnegative decimal percentage for a server-defined event; eligibility and event mapping must be decided before any caller is enabled |

Plan referral commission calculation requires `currency.decimal_places` and `currency.rounding_mode`. The configured rules are `commission.plan_referral.level_1.percentage`, `commission.plan_referral.level_2.percentage`, and `commission.plan_referral.level_3.percentage` (USD defaults: 5, 3, and 2). For each successful paid plan purchase, active referrers up to three levels above the buyer receive pending commission records based on the final charged amount. Each record snapshots the source amount and rule version. Staff must approve and pay commissions through the existing workflow; payout requires an `Idempotency-Key` and credits the beneficiary wallet through a balanced ledger journal. Admin-granted plans, zero-charge purchases, and non-plan events do not generate these commissions. The existing fixed PTC referral reward is unchanged.

Plan activation additionally requires administrator-authored plan `features` to specify `billing_mode: "one_time"` and a positive integer `duration_days`. Recurring billing is not implemented. Email-verification enforcement, referral attribution changes, commission reversals, attachment scanning/limits, and live payment processing remain unavailable until their business decisions and supporting integrations are supplied.

## Blocking decisions before implementation

1. Confirm supported currencies and all deposit/withdrawal limits and fees.
2. Define commission rates and eligibility for events other than paid plan purchases.
3. Define PTC click reward, advertiser charge, qualifying duration, caps, and anti-abuse behavior.
4. Specify plan pricing and subscription lifecycle.
5. Confirm account verification, 2FA, payout review, and staff role policies.
6. Supply payment-provider sandbox documentation before implementing its adapter; provide live documentation and credentials separately before any live integration.
7. Decide retention, jurisdiction, and privacy rules for account, support, audit, and payout data.

Until approved, financial endpoints that depend on a missing rule must return a safe configuration-unavailable error and create no journal entry or state transition.
