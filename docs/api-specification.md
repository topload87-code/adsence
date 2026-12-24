# REST API specification

## Contract

- Root: `/api/v1/`; JSON over HTTPS.
- Publish an OpenAPI 3 schema and generate/verify frontend types from it.
- Use cookie-based Django sessions for the browser. `GET /api/v1/auth/csrf/` issues the CSRF cookie/token; unsafe requests send `X-CSRFToken`. Session cookie is `Secure`, `HttpOnly`, and `SameSite=Lax` in production.
- Standard success: resource JSON or `{ "results": [...], "next": null, "previous": null }` for paginated lists.
- Standard error: `{ "error": { "code": "stable_code", "message": "Safe message", "fields": {}, "request_id": "..." } }`. Never expose tracebacks or provider secrets.
- Use ISO-8601 UTC timestamps and decimal amounts serialized as decimal strings with an explicit ISO currency.
- Use `Idempotency-Key` on retryable financial mutations. Return the original response on a same-key/same-payload retry; return `409 idempotency_key_reused` for a changed payload.
- Use `409` for state conflicts, `401` for unauthenticated, `403` for authenticated but disallowed, `404` for inaccessible owner-scoped records (avoid ID enumeration), `422` for semantic validation where adopted consistently, and `429` for throttling.
- Apply pagination/filter limits and ordering allowlists. No arbitrary ORM fields/order expressions from query parameters.

## Authentication, accounts and profiles

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| GET | `/auth/csrf/` | Public | Issue CSRF token |
| POST | `/auth/register/` | Public, throttled | Register with email/password; send verification link without creating a session |
| GET | `/auth/google/nonce/` | Public | Create a short-lived nonce for Google Identity Services |
| POST | `/auth/google/` | Public, throttled | Sign in or register with a verified Google identity; require second factor when enabled |
| POST | `/auth/login/` | Public, throttled | Require verified email and establish session; require second factor when enabled |
| POST | `/auth/logout/` | Authenticated + CSRF | Revoke current session |
| GET | `/auth/me/` | Authenticated | Current user and capabilities |
| POST | `/auth/email-verification/` | Public/limited | Request or resend email verification; avoid account enumeration |
| POST | `/auth/email-verification/confirm/` | Public/limited | Consume the email verification token |
| POST | `/auth/password-reset/` | Public/limited | Request reset |
| POST | `/auth/password-reset/confirm/` | Public/limited | Consume reset token and change password |
| POST | `/auth/password/change/` | Authenticated + CSRF | Change own password; revoke other sessions |
| POST | `/auth/2fa/challenge/` | Auth/limited | Complete login challenge |
| POST | `/auth/2fa/setup/` | Auth + recent re-auth | Begin enrollment; return one-time setup material |
| POST | `/auth/2fa/enable/` | Auth + recent re-auth | Verify and enable |
| POST | `/auth/2fa/disable/` | Auth + recent re-auth | Disable with password/2FA confirmation |
| POST | `/auth/2fa/recovery-codes/rotate/` | Auth + recent re-auth | Rotate recovery codes; show once |
| GET/PATCH | `/profiles/me/` | Authenticated | Read/update allowlisted own profile fields; includes the read-only `email_verified` status |

`User.email_verified` is the canonical email-verification state returned by both `/auth/me/` and `/profiles/me/`; the profile API exposes it as read-only. Registration sends a verification link; Google sign-in accepts only provider-verified email addresses. Do not expose secrets in `/auth/me/` or profile responses.

## User-owned account and financial APIs

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| GET | `/wallets/` | Authenticated | List own wallet currencies and server-derived balances |
| GET | `/wallets/{wallet_id}/ledger/` | Owner or authorized finance staff | Own ledger history; paginated, read-only |
| POST | `/deposits/` | Authenticated + CSRF + idempotency | Create deposit intent; server validates amount/rules |
| GET | `/deposits/` | Authenticated | List own deposits |
| GET | `/deposits/{id}/` | Owner | Read own deposit status |
| POST | `/withdrawals/` | Authenticated + CSRF + idempotency + 2FA/verification if configured | Submit own payout request |
| GET | `/withdrawals/` | Authenticated | List own withdrawal requests |
| GET | `/withdrawals/{id}/` | Owner | Read own request/status |
| POST | `/withdrawals/{id}/cancel/` | Owner + allowed state + idempotency | Request cancellation; service releases reservation atomically if permitted |
| GET | `/withdrawals/options/` | Authenticated | List manual payout methods and supported crypto networks |
| GET | `/withdrawals/quote/?method=...&amount=...` | Authenticated + rate limited | Quote configured USD fees and live crypto conversion for the chosen payout method |
| GET | `/transactions/` | Authenticated | Read-only own transaction projection |
| GET | `/transactions/{id}/` | Owner | Read own transaction detail |

Client-provided user IDs, balance, fee, payout state, and journal references are ignored/rejected. The server derives owner from the authenticated principal.

## Admin financial management

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| GET | `/admin/users/` | Staff with `accounts.manage_users` | Search users; includes current wallet balances, active-plan state, account status, and withdrawal policy |
| PATCH | `/admin/users/{user_id}/` | Staff with `accounts.manage_users` | Update account status or withdrawal policy; an unset wait override uses the default 20 days, a custom value sets the wait after first plan purchase, and restriction exemption waives both the plan and wait requirements |
| GET | `/admin/financial/users/?q=...` | Staff with `wallet.add_ledgerjournal` | Search users by email, name, or UUID |
| GET | `/admin/users/{user_id}/wallets/` | Staff with `wallet.add_ledgerjournal` | Read server-derived available/reserved wallet balances |
| GET | `/admin/financial/users/{user_id}/transactions/` | Staff with `wallet.add_ledgerjournal` | Read recent ledger entries and their manual descriptions/references |
| POST | `/admin/wallet-transactions/` | Staff with `wallet.add_ledgerjournal` + CSRF + `Idempotency-Key` | Post an admin deposit, withdrawal, or balance adjustment through the existing wallet ledger |

The admin transaction body accepts `user_id`, `operation` (`deposit`, `withdrawal`, `balance_credit`, or `balance_debit`), decimal `amount`, `currency` (USD/BTC/TON), and optional `reason`, `reference`, `payout_destination`, and `payout_status`. Balance adjustments require a reason. Admin deposits use an administrative clearing asset, are explicitly not external payments, and do not post revenue. Manual withdrawals create a normal `WithdrawalRequest` and reserve available funds; they remain pending unless the caller explicitly records an already-completed payout with `payout_status: "paid"` and an external reference. All operations lock the wallet, post balanced immutable journals, use idempotency, and write an audit event. Correct prior actions with a reversal, never by editing or deleting history.

## Payment providers and plans

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| GET | `/payment-providers/` | Public | List enabled providers and public capabilities only |
| POST | `/providers/{provider_code}/webhooks/` | Provider signature verification; no browser session | Receive/deduplicate a provider event, then enqueue or execute verified settlement |
| GET | `/plans/` | Public | List published plans |
| GET | `/plans/{slug}/` | Public | Read one published plan |
| POST | `/plans/coupons/validate/` | Authenticated + CSRF | Validate a coupon for a published plan and return the server-calculated discount |
| POST | `/subscriptions/` | Authenticated + CSRF + idempotency | Subscribe to an eligible plan; optional coupon is revalidated and charged server-side |
| GET | `/subscriptions/` | Authenticated | List own subscriptions; optional `status` filter; each entry identifies `activation_type` as `purchased`, `admin_grant`, or `legacy`, and includes a grant reason when available |
| GET / POST | `/admin/coupons/` | Staff with `plans.manage_plans` | List coupons and create a coupon |

`POST /subscriptions/` accepts optional `use_deposited_balance` (boolean, defaults to `false`). When `true`, only externally deposited funds are considered; earnings and rewards are excluded. If the selected balance cannot cover the full price, the API returns `insufficient_funds` with the remaining `deposit_amount`, but does not debit the wallet or activate the plan. When `false`, the full plan price is required and the wallet is left untouched. Deposit still requires the existing manual staff review before funds are credited.

Django Admin plan activation requires `plans.manage_plan_activations`. Paid activation runs the normal wallet purchase service. Complimentary activation creates a separate `PlanGrant` and a normal entitlement subscription without wallet, payment, deposit, or revenue entries. Grants can be revoked in admin; grant and revocation actions are audited. Complimentary grants provide plan features and PTC limits but do not count as a posted paid purchase for withdrawal eligibility.

Provider webhook endpoints must authenticate their provider signature, validate event/reference/amount/currency, record unique provider event IDs, and handle retries safely. No live adapter or credentials are included in this design; sandbox-only.

## PTC, referrals and commissions

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| GET | `/ptc/advertisements/` | Authenticated | List eligible advertisements |
| POST | `/ptc/advertisements/` | Authenticated + CSRF | Submit own ad for validation/review |
| GET/PATCH | `/ptc/advertisements/{id}/` | Owner for private fields; public/eligible fields only as appropriate | Read/update own ad; server checks state |
| POST | `/ptc/advertisements/{id}/activate/` | Owner + idempotency | Activate if server-side funding/rules allow |
| POST | `/ptc/click-sessions/` | Authenticated + CSRF + idempotency | Start server-issued click session |
| POST | `/ptc/click-sessions/{id}/complete/` | Same user/session + CSRF + idempotency | Validate timing/eligibility and post reward atomically |
| GET | `/ptc/clicks/` | Authenticated | Own click history; optional `status` and `completed_today=true` filters |
| GET | `/ptc/advertisements/mine/` | Authenticated | Own ads and status |
| POST | `/admin/ptc/advertisements/bulk/` | Staff with `ptc.manage_platform_advertisements` | Publish up to 500 platform ads from `.xlsx` or Excel-exported `.csv`; requires `title`, `destination_url`, `description`, `duration_seconds`, `reward_per_view`, `budget`, and `max_impressions` columns. All rows are validated before any ads are created. |
| GET | `/referrals/` | Authenticated | Own referral code and paginated referred-user list, privacy-filtered |
| GET | `/commissions/` | Authenticated | Own commission history/status; optional `status` filter |
| GET | `/admin/commissions/` | Staff with `commissions.view_commission` | Paginated commission queue; optional `status` filter |
| POST | `/admin/commissions/{id}/approve/` | Staff with `commissions.approve_commission` | Approve a pending commission |
| POST | `/admin/commissions/{id}/pay/` | Staff with `commissions.pay_commission`, `Idempotency-Key` required | Credit an approved commission to the beneficiary wallet through the ledger |

Click completion is server-authoritative; do not award from a client-supplied timer, reward, or completion flag. Exact anti-abuse policy and reward are configurable and still undecided.

## Support, public content and notifications

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| GET/POST | `/tickets/` | Authenticated | List own tickets / create ticket |
| GET | `/tickets/{id}/` | Owner or support role | Read permitted ticket |
| POST | `/tickets/{id}/messages/` | Owner or support role | Add message after validating ticket state |
| POST | `/contact-messages/` | Public, throttled | Submit contact form |
| GET | `/blog/posts/` | Public | List published blog posts |
| GET | `/blog/posts/{slug}/` | Public | Read published post |
| GET | `/policies/{policy_type}/` | Public | Fetch current published policy revision |
| POST | `/policy-acceptances/` | Authenticated | Record acceptance of a specific current revision if required |
| GET | `/notifications/` | Authenticated | List own notifications |
| POST | `/notifications/{id}/read/` | Owner + CSRF | Mark own notification read |

Ticket list/detail/message operations always enforce ticket ownership or explicit support permission. Contact spam control must not leak user account information.

## Role management, staff workflows and administration

All endpoints below require their corresponding manage/review permission and are not available to ordinary users. Consider placing them under an `/admin/` namespace consistently.

| Method | Endpoint | Permission | Purpose |
|---|---|---|---|
| GET/POST | `/admin/roles/` | `accounts.manage_roles` | List/create roles |
| GET/PATCH/DELETE | `/admin/roles/{id}/` | `accounts.manage_roles` | Manage role (protect system roles) |
| PUT/DELETE | `/admin/users/{id}/roles/{role_id}/` | `accounts.assign_roles` | Grant/revoke role; audit changes |
| GET/PATCH | `/admin/users/{id}/` | `accounts.manage_users` | Manage allowed account status fields |
| GET | `/admin/audit-events/` | `audit.view` | Search redacted audit events |
| GET/PATCH | `/admin/business-rules/` | `business_rules.view` / `business_rules.change` | Read/version configurable rules; changes audited |
| POST | `/admin/withdrawals/{id}/review/` | `withdrawals.review` | Approve/reject with valid state transition, reason, audit |
| POST | `/admin/withdrawals/{id}/mark-paid/` | `withdrawals.pay` | Confirm verified payout and settle reserve |
| POST | `/admin/deposits/{id}/reconcile/` | `deposits.reconcile` | Reconcile through an audited service action |
| POST | `/admin/ptc/advertisements/{id}/review/` | `ptc.review_ads` | Approve/reject submitted ad |
| GET/PATCH | `/admin/tickets/{id}/` | `tickets.manage` | Assign/update support ticket |
| POST | `/admin/blog/posts/` | `blog.manage` | Create/edit/publish blog posts |
| POST | `/admin/policies/` | `policies.manage` | Create immutable policy revision / publish |
| GET | `/admin/contact-messages/` | `contact.manage` | Review contact submissions |

Never expose unrestricted Django model editing through a public endpoint. Log actor, reason, target, request ID, and before/after redacted values for sensitive changes.

## Authorization matrix summary

| Resource | Anonymous | Signed-in user | Owner | Staff |
|---|---|---|---|---|
| Published plans/blog/policies | Read | Read | — | Manage with permission |
| Profile | — | Own profile only | Read/update allowed fields | Support/admin only as explicitly granted |
| Wallet, ledger, deposits, withdrawals, transactions | — | Own records only | Own records only | Narrow finance permissions; audited |
| PTC ads/clicks, referrals, commissions | Eligible public listing only if configured | Own private records; eligible actions | Own resources only | Review/manage by permission |
| Tickets | — | Create/list own | Own ticket and messages | Support permission |
| Contact submissions | Submit only | Submit only | — | Contact management permission |
| Roles, rules, audit | — | — | — | Explicit admin permissions |

DRF object permissions alone do not secure list endpoints: filter querysets by owner before serialization and test cross-user access for every retrieve/list/mutation path.

## Implemented request and response details

- The API is mounted at `/api/v1/`; `GET /api/v1/auth/csrf/` issues the CSRF cookie required for browser mutations. Session cookies are HttpOnly. Anonymous login, registration, password-reset, email-verification, 2FA challenge, and contact mutations also enforce CSRF.
- Registration accepts `email`, `first_name`, `last_name`, `password`, and optional `referral_code`; an active referral code creates the referral association in the registration transaction. Passwords must pass Django validators (12-character minimum). Login accepts `username` (currently an email address) and `password`. Responses never contain password hashes, TOTP secrets, recovery-code hashes, session keys, or payout destinations.
- `POST /auth/2fa/setup/` requires the current `password` and returns one-time `secret` and `otpauth_uri`; `/auth/2fa/enable/` accepts `otp` and returns recovery codes once. Login with 2FA enabled returns HTTP 202 and `two_factor_required`; `/auth/2fa/challenge/` accepts an `otp` or recovery code.
- Password reset confirmation accepts `uid`, `token`, `password`, and `confirm_password`. Password reset and email verification use distinct time-limited token purposes.
- Profile `GET/PATCH` supports `first_name`, `last_name`, `mobile`, `address`, `state`, `zip`, `city`, and `country`; email is read-only.
- Financial mutation bodies are server-validated. Deposit creation requires `amount`, `currency`, and `provider_code` (the legacy `method` field is accepted as a provider alias) plus `Idempotency-Key`. Withdrawal creation requires `amount`, `method`, `payout_destination`, and `Idempotency-Key` for the supported manual methods. Amount/fees are reserved in USD; the live crypto estimate and payout currency are stored with the request. Withdrawal payout destinations are encrypted at rest and returned only to authorized staff for manual fulfillment.
- Withdrawal eligibility is enforced server-side in this order: verified email, available balance sufficient for the requested amount, a posted paid plan purchase, 20 complete days since the earliest posted plan-purchase journal, then the $100 USD minimum (or USD-equivalent minimum for legacy BTC/TON wallet withdrawals). A failed check returns one reason and no balance is reserved. The wallet balance is locked and rechecked inside the reservation transaction; concurrent SQLite write contention returns a retryable conflict.
- PayPal, Visa, Bitcoin, USDT (TRC20/ERC20), USDC (ERC20/Polygon), and GRAM (TON) are manual payout request methods. No PayPal/Visa or blockchain transfer is initiated by Adsenze; staff must verify and execute payments externally. Crypto conversion estimates use Coinbase spot prices, except GRAM which uses CoinGecko's `the-open-network` USD price (TON contract `EQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAM9c`); quotes can change before fulfillment. Visa requests accept a provider-issued payout reference only; raw card numbers are rejected and must never be collected.
- A new deposit is only a sandbox intent and returns `sandbox: true`; it cannot credit a wallet until an explicitly confirmed sandbox reconciliation. Live webhooks return configuration-unavailable until a provider-specific signature verifier and documentation are configured. Sandbox payout settlement similarly requires an explicit staff action.
- PTC advertisement creation requires `title`, `destination_url`, `duration_seconds`, `budget`, and `currency`, plus `Idempotency-Key`; the server reserves the budget before submitting it for review. Click completion requires the server-issued `claim_token`, but the reward and advertiser charge always come from versioned server rules.
- Collection responses are paginated as `{count, next, previous, results}`. Amounts are decimal strings, and all owner-scoped querysets are filtered by the authenticated account before lookup.
- Admin review routes are under `/admin/` and use Django permissions, including withdrawal review/settlement, deposit reconciliation, PTC review, ticket management, roles, business rules, audit events, blog posts, and policy revisions. Rule and policy revisions are append-only.
- Ticket attachment upload deliberately returns configuration-unavailable until accepted file types, size limits, and malware scanning are configured. The API schema is available at `/api/schema/`; Swagger UI is at `/api/docs/`.

Financial operations that depend on unconfigured limits, fees, currency precision/rounding, PTC pricing/funding, or plan billing fail closed with a standard 503 or validation response. They do not use browser-supplied prices or create partial ledger entries.
