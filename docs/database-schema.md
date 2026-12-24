# Database schema

## Conventions

- PostgreSQL; UUID primary keys for domain records; `created_at` / `updated_at` timestamps where applicable.
- User-facing resources have explicit owner/actor foreign keys and indexes. Use `PROTECT` for financial references and `CASCADE` only where deletion is safe and legally acceptable.
- Store monetary values as `NUMERIC(20, 8)` (Python `Decimal`) with an ISO currency code. Define currency precision/rounding by configured currency metadata; never use `FLOAT`.
- Use `JSONB` only for bounded metadata or versioned settings, not as a substitute for relational financial facts.
- All listed tables include appropriate audit timestamps unless append-only/immutable semantics make updates invalid. Foreign keys and unique/check constraints are required in addition to application validation.
- Do not hard-delete users with financial history; deactivate/anonymize according to the retention policy. Financial journals and audit events are append-only.

## Accounts and authentication

| Model / table | Important fields and constraints | Relationships |
|---|---|---|
| `accounts.User` | UUID, normalized unique email, password hash, `is_active`, `is_staff`, `date_joined`, status, optional per-user withdrawal wait override and restriction exemption; no publicly exposed password fields | Base owner for profiles and user-owned resources |
| `accounts.Role` | Unique name, description, active | M2M to users and granular role permissions |
| `accounts.RolePermission` | Unique `(role, permission_code)`; permission code names a server-side action | FK to role; permission codes mapped to DRF policy |
| `accounts.UserRole` | Unique `(user, role)`, granted_by, granted_at, expires_at nullable | FKs to user and role |
| `authentication.EmailVerification` | User, token hash, expires_at, consumed_at | FK to user; never store raw token |
| `authentication.PasswordReset` | User, token hash, expires_at, consumed_at, request metadata | FK to user |
| `authentication.TwoFactorCredential` | User unique, encrypted TOTP secret, enabled_at, last_used_step | One-to-one with user |
| `authentication.RecoveryCode` | User, code hash, consumed_at | FK to user; each code consumable once |
| `authentication.LoginEvent` | User nullable, outcome, timestamp, redacted request metadata | FK to user nullable |

Use Django's custom user model from the first migration. Django Groups/Permissions may implement the role permission catalogue; the explicit role assignment records above provide auditable, expiring user-role grants. Do not invent per-object sharing: ordinary account data is owner-only.

## Profile

| Model / table | Important fields and constraints | Relationships |
|---|---|---|
| `profiles.UserProfile` | User unique, display name and approved profile fields, locale/time zone if supported | One-to-one with user |

Avoid storing unnecessary identity or payout data in the general profile. Strongly sensitive values require separate encryption, masking, retention rules, and access controls.

## Wallet and ledger

| Model / table | Important fields and constraints | Relationships |
|---|---|---|
| `wallet.Wallet` | UUID, user, currency, status; unique `(user, currency)`; **no authoritative balance column** | FK to user; owns user ledger accounts |
| `wallet.LedgerAccount` | Code, currency, account type, wallet nullable, active; uniqueness for wallet/type/currency | FK to wallet nullable; internal clearing/revenue accounts have no user |
| `wallet.LedgerJournal` | UUID, journal type, source type/id, bounded metadata, state (posted/reversal), idempotency record, actor, posted_at, reversal_of nullable | Parent for entries; may reference a compensating journal |
| `wallet.LedgerEntry` | Journal, account, side (debit/credit), amount `NUMERIC(21,9)` > 0, currency, created_at; immutable after posting | FK to journal and ledger account |
| `wallet.IdempotencyRecord` | Scope, key, canonical request hash, result status/body reference, created_at; unique `(scope, key)` | Optional actor FK; scope includes actor and operation |

Each journal must balance debits and credits per currency. Enforce through the posting service inside a transaction; where feasible add a deferred database constraint trigger. Posted entries are never updated or deleted. A correction is a new reversing journal. Wallet available/reserved balance is derived from ledger accounts and entries; any read projection/cache is rebuildable from the ledger.

## Deposits, withdrawals, transactions and providers

| Model / table | Important fields and constraints | Relationships |
|---|---|---|
| `deposits.DepositRequest` | User, provider, requested amount/currency, status, public reference unique, provider reference unique nullable, expires_at, settled_at, ledger journal nullable | FK to user/provider/journal |
| `withdrawals.WithdrawalRequest` | User, amount/fee/net and payout currency/amount, payout method/network, fee/rate or admin-manual snapshot, status, idempotency record, timestamps, reviewer, encrypted destination, reservation/settlement journal refs | FK to user, reviewer, provider, journals; admin withdrawals use the same pending/approved/paid lifecycle |
| `payment_providers.PaymentProvider` | Code unique, display name, enabled, mode (`sandbox`/`live`), supported currencies/public configuration | Referenced by deposit/withdrawal; credentials are not stored here |
| `payment_providers.PaymentAttempt` | Provider, deposit/withdrawal, provider reference, state, amount/currency, timestamps | FK to provider and one business request |
| `payment_providers.WebhookEvent` | Provider, provider event ID, received_at, verified_at, processing status, redacted payload/hash; unique `(provider, event_id)` | FK to provider |
| `transactions.TransactionReadModel` | Prefer a query/projection over a duplicate mutable transaction table; journal ID, owner, type, amount, currency, posted_at | Read-only view over ledger/business references |

Webhook raw bodies and payout destinations must follow retention and secret-handling policy. A provider adapter verifies authenticity and maps provider events to internal commands; it never posts directly from untrusted client parameters.

## Plans, PTC, referrals and commissions

| Model / table | Important fields and constraints | Relationships |
|---|---|---|
| `plans.Plan` | Name, description, price/currency, version, active interval, limits/features snapshot, publication state | Referenced by subscriptions |
| `plans.PlanSubscription` | User, plan, immutable activation snapshot, activation type (`purchased`, `admin_grant`, or legacy), status, starts_at/ends_at, optional related ledger journal and grant | FK to user and plan; complimentary grants do not create a ledger journal |
| `plans.PlanGrant` | User, plan, granting admin, start/end, duration, optional reason, active/revoked state and revocation actor/time/reason | Linked one-to-one from its entitlement subscription; immutable audit history |
| `plans.Coupon` | Unique normalized code, fixed or percentage discount, currency, active interval, optional maximum uses | Referenced by coupon redemptions |
| `plans.CouponRedemption` | User, coupon, subscription, applied discount amount; one redemption record per subscription | FK to coupon, user, and subscription |
| `ptc.Advertisement` | Owner, title, destination URL, duration, budget/currency, status, approved_by, rule version snapshot | FK to advertiser/user |
| `ptc.PTCClick` | User, advertisement, status (started/completed/invalid/expired), server timestamps, unique claim token hash, reward snapshot/currency, completion journal | Unique valid completion per configured anti-abuse window; FK to user/ad |
| `referrals.Referral` | Referrer, referred user unique, referral code snapshot, created_at, status | Two user FKs; prohibit self-referral |
| `commissions.Commission` | Beneficiary, source user/event type/event ID, rule version/rate snapshot, amount/currency, status, journal nullable; unique source/beneficiary/type | FK to users and optional journal |

Never compute a payable amount from browser-supplied values. Persist the exact rule version and calculated snapshot used for any committed commission or click reward.

## Support and content

| Model / table | Important fields and constraints | Relationships |
|---|---|---|
| `tickets.Ticket` | Public ticket number unique, owner, subject, status, priority, assigned_staff nullable, created_at/closed_at | FK to user/staff |
| `tickets.TicketMessage` | Ticket, author, body, visibility, created_at | FK to ticket and author |
| `tickets.TicketAttachment` | Message, storage key, safe media metadata, scan status | FK to message; store files outside DB |
| `blog.BlogPost` | Unique slug, title, body, status, author, published_at, SEO metadata | FK to author |
| `contact.ContactMessage` | Sender details, subject/body, status, created_at, handling staff nullable | Staff access only after submission |
| `policies.PolicyDocument` | Type, locale, revision, body, status, published_at; unique `(type, locale, revision)` | Versions are immutable once published |
| `policies.PolicyAcceptance` | User, policy document, accepted_at, source metadata; unique `(user, policy_document)` as appropriate | FK to user and exact published revision |

## Notifications, business rules and audit

| Model / table | Important fields and constraints | Relationships |
|---|---|---|
| `notifications.Notification` | Recipient, category, bounded JSON payload, created_at, read_at | FK to recipient |
| `notifications.OutboxEvent` | Event type, aggregate ID, payload, created_at, available_at, attempts, processed_at | Persist in the same DB transaction as the state change |
| `business_rules.RuleVersion` | Key, typed JSON value, currency/locale scope, version, effective_from/to, active, changed_by, change reason | FK to staff user; immutable version history |
| `audit.AuditEvent` | Actor nullable, action, resource type/ID, request ID, before/after redacted metadata, timestamp, outcome | Append-only; indexes by actor/resource/time |

Secrets, password reset tokens, 2FA codes, complete payment credentials, and full sensitive payout details must not appear in audit payloads.

## Key integrity and query constraints

- Add owner/time indexes for user-facing lists and unique constraints for referral attribution, provider references, idempotency keys, provider webhook event IDs, and one-time recovery codes.
- Financial amount is positive and currency matches the ledger account. Posted journals balance by currency.
- Withdrawal and deposit state transitions are validated by a domain service; invalid transitions fail without partial writes.
- Use `PROTECT` or equivalent for ledger accounts/journals and published policy revisions.
- Do not create separate mutable transaction history data that can drift from the ledger. Expose a stable read projection instead.
- Rules and snapshots are versioned so later admin configuration changes cannot rewrite historical outcomes.
