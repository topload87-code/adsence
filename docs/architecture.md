# Project architecture

## Status and scope

This document describes the implemented React/TypeScript frontend and Django REST API architecture. Production deployment still requires operator-managed secrets, PostgreSQL/Redis, email delivery, TLS, and approved business/payment configuration.

The supplied route map defines **26 frontend routes**. The refreshed [design audit](./design-audit.md) and [asset manifest](./asset-manifest.json) record 26 route-matched H2D files, one identical nested duplicate, 130 reference screenshots, measured PNG dimensions, and 13 supplied image assets. H2D content remains unparsed; the screenshots provide the visual implementation evidence.

## System context

```text
Browser
  React + TypeScript + Vite + Tailwind
  React Router + TanStack Query + React Hook Form + Zod
          │ HTTPS, same-site session cookie, CSRF token
          ▼
Reverse proxy / TLS / static frontend
          │ /api/v1/*
          ▼
Django + Django REST Framework
  accounts/auth | profiles/2FA | wallet/ledger | deposits/withdrawals
  PTC/referrals/commissions | content/support | notifications/admin
       │                    │
       ▼                    ▼
 PostgreSQL             Redis
                        shared cache / throttling / lockout state
```

Keep the frontend and backend as separate deployable applications. In production, route `/api/v1/` through the same site/reverse proxy as the SPA where possible. If separate origins are necessary, explicitly allow only the production frontend origin and configure credentialed CORS, trusted CSRF origins, and cookie `SameSite` behavior; never use wildcard credentialed CORS.

### Frontend

- One feature-oriented SPA. React Router owns route selection; each page route is a distinct page component even where pages share a layout.
- TanStack Query is the server-state/cache layer. Invalidate or refetch after mutations; never treat browser cache as financial truth.
- React Hook Form + Zod validate user input for usability. The API independently validates all input.
- A typed API client sends same-origin credentials and the CSRF header for unsafe methods. Do not put session credentials or provider secrets in local storage or `VITE_*` variables.
- Route guards are a UX aid only. Django authorizes every request.
- Use shared public and authenticated layouts only after confirming the provided designs; do not infer a visual shell from route names.
- Generate or maintain TypeScript API types from the versioned OpenAPI document.

### Backend

- Django owns business rules, permissions, state transitions, and all monetary calculations.
- DRF views/viewsets stay thin: parse/validate, authorize, call an application service, serialize the result.
- Put cross-model use cases (deposit confirmation, withdrawal review, ledger posting, PTC completion, commission award) in explicit service modules, not model signals.
- Use PostgreSQL as the source of truth. Use transactions, constraints, and row locks for concurrency-sensitive operations.
- Redis is required in production for shared throttling/lockout state, but is never a financial source of truth. Celery is not currently configured; if background jobs are added, make them retry-safe and idempotent and persist an outbox event in the same database transaction.
- Use Django migrations and versioned API contracts. Add health/readiness endpoints without exposing configuration or secrets.

## Authentication and authorization

- Recommended browser authentication: Django session cookie (`Secure`, `HttpOnly`, `SameSite=Lax`) with CSRF protection on every state-changing request. Rotate the session at login and after privilege changes; expire/revoke sessions on logout, password change, and account suspension.
- Require HTTPS outside local development. Rate-limit login, registration, password reset, and 2FA verification; avoid revealing whether an email address exists.
- Require verified email before password-based login. Send a verification link after registration; Google sign-in accepts only provider-verified email addresses. Store password hashes using Django's configured password hasher. Store TOTP secrets encrypted and recovery codes hashed.
- Use Django's permission framework/Groups for manageable roles, plus explicit DRF permissions for domain actions. Staff status alone is not a permission grant.
- Enforce tenant/ownership boundaries in the queryset/service layer: a normal user receives only records with their own user ID. Never rely on an ID supplied by the browser or a frontend-only route guard.
- Admin actions use separate permissions and are audited. Financial approval and ledger posting are server-side operations.

## Financial integrity rules

1. Represent money as `Decimal` / PostgreSQL `NUMERIC`, with currency on every amount. Never use binary floating-point for money.
2. Keep an append-only, double-entry ledger. A posted journal has balanced debit/credit totals per currency. A wallet balance is calculated from ledger entries (an optional cached projection must be rebuildable and never authoritative).
3. Posted journal entries cannot be edited or deleted. Correct errors with compensating/reversal journals linked to the original.
4. Execute each financial state transition in one `transaction.atomic()` block. Lock affected ledger accounts with `select_for_update()`, validate funds and state, post balanced entries, and persist the business record/audit/outbox together.
5. Require an `Idempotency-Key` for retryable financial mutations. Persist scope, key, canonical request hash, and result. Same key + same request replays the original result; same key + different request is a conflict.
6. Never accept a balance, fee, exchange rate, click reward, commission, provider status, or payout result as authoritative from the browser.
7. Withdrawal requests have explicit states and reserve available funds before processing. Release the reservation on a valid rejection/cancellation; settle it only after verified payout. State transitions and ledger entries are auditable.
8. Payment webhooks must be signature-verified by the selected provider adapter, deduplicated by provider event ID, and independently checked against expected amount/currency/reference before posting.
9. Keep provider credentials in server-side environment/secret storage. The initial adapter is sandbox-only; no live payment endpoint is enabled.

## Module ownership

The database/API details are in [database-schema.md](./database-schema.md) and [api-specification.md](./api-specification.md). Application boundaries:

| Django app | Owns |
|---|---|
| `accounts` | Custom user, role assignments, registration and account lifecycle |
| `authentication` | Sessions, verification/reset flows, login audit and 2FA challenges |
| `profiles` | User-editable profile fields |
| `wallet` | Ledger accounts, immutable journals, idempotency and wallet read models |
| `deposits` | Deposit intents and verified settlement requests |
| `withdrawals` | Payout requests, review states, reservations and settlement |
| `transactions` | User-scoped read-only transaction history projection |
| `payment_providers` | Provider registry, sandbox adapter and verified webhook intake |
| `plans` | Public plans and user subscriptions |
| `ptc` | Advertisements and server-validated click sessions |
| `referrals` | Referral relationship and attribution |
| `commissions` | Rule-versioned commission calculations and payable records |
| `tickets` | Support tickets and messages |
| `blog` | Public articles and editorial management |
| `contact` | Public contact submissions and staff handling |
| `policies` | Versioned policy documents and acceptance records |
| `notifications` | In-app notifications and transactional outbox |
| `audit` | Append-only administrative/security/financial audit events |
| `business_rules` | Versioned, typed, auditable operational settings |

`admin_management` is an access boundary rather than a second owner of domain data: use Django Admin or restricted `/api/v1/admin/` endpoints to manage the owning apps' records and settings.

## Frontend route map

Every listed route has its own React Router route. The route guard/layout is noted as a proposed grouping only; page appearance is to be derived from the supplied references, not from this table.

| Route key | URL | Proposed route group |
|---|---|---|
| `root` | `/` | Public |
| `root.about` | `/about` | Public |
| `root.blog` | `/blog` | Public |
| `root.contact` | `/contact` | Public |
| `root.plans` | `/plans` | Public |
| `root.policy.payment-policy` | `/policy/payment-policy` | Public policy |
| `root.policy.privacy-policy` | `/policy/privacy-policy` | Public policy |
| `root.policy.support-policy` | `/policy/support-policy` | Public policy |
| `root.ticket` | `/ticket` | Authenticated support |
| `root.ticket.new` | `/ticket/new` | Authenticated support |
| `root.user.change-password` | `/user/change-password` | Authenticated account |
| `root.user.commissions` | `/user/commissions` | Authenticated account |
| `root.user.dashboard` | `/user/dashboard` | Authenticated account |
| `root.user.deposit` | `/user/deposit` | Authenticated wallet |
| `root.user.deposit.history` | `/user/deposit/history` | Authenticated wallet |
| `root.user.login` | `/user/login` | Authentication |
| `root.user.profile-setting` | `/user/profile-setting` | Authenticated account |
| `root.user.ptc` | `/user/ptc` | Authenticated PTC |
| `root.user.ptc.clicks` | `/user/ptc/clicks` | Authenticated PTC |
| `root.user.ptc.my-ads` | `/user/ptc/my-ads` | Authenticated PTC |
| `root.user.referred-users` | `/user/referred-users` | Authenticated referrals |
| `root.user.register` | `/user/register` | Authentication |
| `root.user.transactions` | `/user/transactions` | Authenticated wallet |
| `root.user.twofactor` | `/user/twofactor` | Authenticated security / challenge |
| `root.user.withdraw` | `/user/withdraw` | Authenticated wallet |
| `root.user.withdraw.history` | `/user/withdraw/history` | Authenticated wallet |

The API is versioned independently under `/api/v1/`. URL-to-endpoint mapping is specified in [api-specification.md](./api-specification.md).

## Proposed project structure

```text
project/
├── docs/
│   ├── design-audit.md
│   ├── asset-manifest.json
│   ├── components-inventory.md
│   ├── missing-information.md
│   ├── architecture.md
│   ├── database-schema.md
│   ├── api-specification.md
│   └── business-rules-needed.md
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── app/                 # router, providers, app shell
│   │   ├── components/          # reusable, design-system-backed UI
│   │   ├── features/
│   │   │   ├── auth/ accounts/ wallet/ deposits/ withdrawals/
│   │   │   ├── transactions/ plans/ ptc/ referrals/ commissions/
│   │   │   ├── tickets/ blog/ contact/ policies/ notifications/ admin/
│   │   ├── layouts/
│   │   ├── lib/                 # API client, query client, shared utilities
│   │   ├── routes/              # route definitions / lazy page imports
│   │   ├── styles/
│   │   └── types/
│   ├── index.html
│   ├── package.json
│   ├── tsconfig.json
│   └── vite.config.ts
├── backend/
│   ├── config/                  # settings, root URLs, ASGI/WSGI
│   ├── apps/
│   │   ├── accounts/ authentication/ profiles/
│   │   ├── wallet/ deposits/ withdrawals/ transactions/ payment_providers/
│   │   ├── plans/ ptc/ referrals/ commissions/
│   │   ├── tickets/ blog/ contact/ policies/ notifications/
│   │   ├── audit/ business_rules/
│   │   └── common/              # pagination, errors, base utilities (not domain models)
│   ├── api/v1/                  # versioned router and API schema
│   ├── tests/
│   ├── manage.py
│   ├── pyproject.toml
│   └── requirements/
├── infra/
│   ├── docker/                  # optional local/prod images
│   └── proxy/                   # reverse proxy configuration
├── .env.example                 # names/placeholders only; never real secrets
└── README.md
```

Keep each Django app internally organized around `models.py`, `serializers.py`, `permissions.py`, `views.py`, `urls.py`, `services.py`, and `tests/` as its complexity warrants. Do not create a generic repository layer or split apps further until real code demonstrates a need.

## Cross-cutting quality and operations

- Add unit tests for business-rule boundaries and permission tests for every user-owned resource; add PostgreSQL-backed concurrency/idempotency tests for ledger use cases.
- Run static checks, formatters, migrations checks, and API schema compatibility checks in CI.
- Log structured request IDs and actor IDs, but redact credentials, session tokens, 2FA codes, payout details, and secrets. Keep immutable business audit events separate from ordinary diagnostic logs.
- Use explicit database backups, restore drills, and ledger reconciliation before production.
- Redis failure must not lose a committed financial event. Persist state first; queue follow-up work using a transactional outbox.
- Sandbox provider callbacks must be clearly separated from production config and incapable of reaching a live provider.

## Decisions before implementation

Confirm the items in [business-rules-needed.md](./business-rules-needed.md), deployment origin/cookie topology, supported currencies, account verification policy, and whether the supplied screenshots are the authoritative design. The frontend preview is implemented, but backend integration and production content/assets remain open.
