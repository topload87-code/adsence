# Isolated Adsenze browser-test environment (Windows)

This helper creates a **disposable local SQLite database** under the current Windows user's `%LOCALAPPDATA%\Adsenze-Isolated-PTC`. It does not use or change the project's root `.env`, the existing backend on port 8000, or the database configured by that existing backend.

The test backend binds only to `127.0.0.1:8001`; Vite binds only to `127.0.0.1:5174` and is configured to call that test backend. The test database is a fresh file (`test.sqlite3`) and receives only migrations plus generated synthetic test fixtures. It is not a copy of existing user or financial data.

## Prepare and start

From the project root in PowerShell:

```powershell
.\scripts\local-test-environment.ps1 -Action Prepare
.\scripts\local-test-environment.ps1 -Action Start
```

`Prepare` refuses to overwrite an existing data directory. It uses a fresh database URL explicitly set in the process environment, runs Django migrations against that file, seeds synthetic test data, and runs `manage.py check`. The Django process is explicitly configured with:

- `DATABASE_URL` pointing to the test SQLite file, not the root `.env` database.
- `REDIS_URL` empty, so local-memory cache is used instead of any configured Redis service.
- `SANDBOX_ONLY=1`.
- `CRYPTO_DEPOSIT_WALLETS={}` so real receiving addresses are never exposed to test accounts.
- Console email backend, with SMTP host/user/password blank.
- No live payment-provider configuration or adapter.
- CORS and CSRF trusted origins restricted to the local Vite origin(s).

`Start` launches the isolated backend and frontend on their dedicated loopback ports (Vite uses `--bypass-lock` so the existing development server on 5173 can remain untouched) and runs the HTTP/CSRF/session/authorization verification helper. A successful run reports PASS for backend/frontend reachability, migrated plan data, both account logins, ordinary-user denial from the admin dashboard, staff access, the absence of payment providers, and the absence of real crypto addresses.

Open the browser at:

- User app: `http://127.0.0.1:5174/`
- User login: `http://127.0.0.1:5174/user/login`
- Staff dashboard: `http://127.0.0.1:5174/admin/dashboard`

To display the credentials locally without sending them to chat or a remote service:

```powershell
.\scripts\local-test-environment.ps1 -Action ShowCredentials
```

This opens the credentials file in Notepad. Its ACL grants full control only to the current Windows user. The generated passwords are random and are not embedded in source code or printed by the helper. The accounts are:

- Ordinary user: `ptc.user@example.test`
- Non-superuser staff operator: `ptc.admin@example.test`

The staff account belongs to the `Local Test Operations` role. It has only the explicit user-management, role-assignment, plan-management, PTC review/management, deposit-reconciliation, withdrawal-review/settlement, commission, audit, ticket, contact, blog, and policy permissions listed by the seed helper. It is not a Django superuser. The ordinary account has no staff flag or role.

## Synthetic fixture contents

The migrated database provides the three existing public plans and business-rule defaults. Seeded data adds:

- Two generated accounts with profiles.
- A USD wallet with a balanced, test-only seed-funding journal.
- One active plan subscription dated 21 days in the past, with its purchase journal, to make the age-gated withdrawal scenario testable.
- One customer advertisement in pending review with reserved test funds.
- One active platform advertisement for viewer/click testing.
- One pending withdrawal request with local-only test destination and reserved test funds.
- One assigned support ticket and initial message.

All balances, journals, payout destinations, and requests exist only in the isolated SQLite file. No payment provider or deposit is preconfigured; the withdrawal fixture is not a payout.

The backend model rejects a live provider while `SANDBOX_ONLY=1`; the seed step verifies that guard and aborts if it fails. Public provider listing is checked to return no methods while live integrations are unavailable. PayPal attempts fail without creating deposits or crediting balances. Crypto deposit requests use the manual-review workflow: submission creates a pending request without crediting a wallet, and an authorized admin must confirm the chain, recipient, asset, amount, and confirmations before crediting.

## Verify again

```powershell
.\scripts\local-test-environment.ps1 -Action Verify
```

Verification logs no passwords. It obtains CSRF cookies, logs in each role using its private local file, checks the user wallet, asserts ordinary-user admin access returns 403, and asserts the authorized staff dashboard and role list return 200.

## Stop, reset, and destroy

Stop just the two processes created by the helper:

```powershell
.\scripts\local-test-environment.ps1 -Action Stop
```

Reset destroys the **disposable test database and its generated test credentials**, then creates a fresh database and rotates both passwords. It does not touch the project `.env` or primary database:

```powershell
.\scripts\local-test-environment.ps1 -Action Reset
```

Destroy removes only the marked `Adsenze-Isolated-PTC` directory after a confirmation phrase:

```powershell
.\scripts\local-test-environment.ps1 -Action Destroy
```

The script refuses to stop a PID unless its command line matches the expected test service, and refuses reset/destroy if the path or marker is not the expected test-environment directory. Do not manually point the test `DATABASE_URL` at a shared or production database.

## Isolation evidence and limits

- The existing backend listener and database configuration are not reused. The helper uses separate ports, a new explicit SQLite file, and local-memory cache.
- The test file lives outside the workspace; Windows ACLs restrict the data directory and credential/config files to the current user.
- The helper checks the test process's listening PID, health endpoint, frontend origin, plans API, payment-provider API, login sessions, CSRF, crypto-address isolation, and role-based access.
- PayPal is not connected to a payment adapter. Crypto deposit approvals are manual admin attestations and are not independently verified by the backend. Withdrawal settlement is not connected to a payout provider.
- This setup is for local functional QA only. SQLite cannot establish production-grade concurrent financial behavior. Do not use real customer data, real provider credentials, or real funds here.
- This is preparation and environment verification, not the full application audit. Payment, withdrawal, PTC reward, referral, ticket, and every admin workflow still require deliberate browser testing after the environment starts.
