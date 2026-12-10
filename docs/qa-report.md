# QA, Responsive UI, and Security Report

## Summary

- **Routes reviewed:** 26
- **Current screenshots:** 78 (one per route at each target viewport)
- **Viewports:** mobile 390×844, tablet 768×1024, desktop 1440×900 CSS px; screenshots are full-page captures at device scale factor 1.25.
- **Responsive scan:** all routes rendered at their target width with no horizontal overflow or JavaScript exceptions.
- **Visual fidelity:** partial. Screens were captured for all routes; detailed visual comparison was performed on the home page, dashboard, ticket list, and policy page. Broad content and artwork differences remain where approved assets or published business content are absent. This is not a claim of pixel-perfect parity.

Screenshot raster widths are 488 px (mobile), 960 px (tablet), and 1800 px (desktop). Full-page heights vary by route.

## Route and viewport results

“Responsive pass” means the route rendered at the selected viewport without horizontal overflow or a JavaScript exception. “Partial fidelity” records known gaps in content/assets and should not be read as a pixel-diff pass.

| Route | Desktop | Tablet | Mobile |
|---|---|---|---|
| `/` | [Screenshot](./qa-screenshots/home-desktop.png) — Responsive pass; partial fidelity | [Screenshot](./qa-screenshots/home-tablet.png) — Responsive pass; partial fidelity | [Screenshot](./qa-screenshots/home-mobile.png) — Responsive pass; partial fidelity |
| `/about` | [Screenshot](./qa-screenshots/about-desktop.png) — Responsive pass; partial fidelity | [Screenshot](./qa-screenshots/about-tablet.png) — Responsive pass; partial fidelity | [Screenshot](./qa-screenshots/about-mobile.png) — Responsive pass; partial fidelity |
| `/blog` | [Screenshot](./qa-screenshots/blog-desktop.png) — Responsive pass; partial fidelity | [Screenshot](./qa-screenshots/blog-tablet.png) — Responsive pass; partial fidelity | [Screenshot](./qa-screenshots/blog-mobile.png) — Responsive pass; partial fidelity |
| `/contact` | [Screenshot](./qa-screenshots/contact-desktop.png) — Responsive pass | [Screenshot](./qa-screenshots/contact-tablet.png) — Responsive pass | [Screenshot](./qa-screenshots/contact-mobile.png) — Responsive pass |
| `/plans` | [Screenshot](./qa-screenshots/plans-desktop.png) — Responsive pass; partial fidelity | [Screenshot](./qa-screenshots/plans-tablet.png) — Responsive pass; partial fidelity | [Screenshot](./qa-screenshots/plans-mobile.png) — Responsive pass; partial fidelity |
| `/policy/payment-policy` | [Screenshot](./qa-screenshots/payment-policy-desktop.png) — Responsive pass; unpublished content | [Screenshot](./qa-screenshots/payment-policy-tablet.png) — Responsive pass; unpublished content | [Screenshot](./qa-screenshots/payment-policy-mobile.png) — Responsive pass; unpublished content |
| `/policy/privacy-policy` | [Screenshot](./qa-screenshots/privacy-policy-desktop.png) — Responsive pass; unpublished content | [Screenshot](./qa-screenshots/privacy-policy-tablet.png) — Responsive pass; unpublished content | [Screenshot](./qa-screenshots/privacy-policy-mobile.png) — Responsive pass; unpublished content |
| `/policy/support-policy` | [Screenshot](./qa-screenshots/support-policy-desktop.png) — Responsive pass; unpublished content | [Screenshot](./qa-screenshots/support-policy-tablet.png) — Responsive pass; unpublished content | [Screenshot](./qa-screenshots/support-policy-mobile.png) — Responsive pass; unpublished content |
| `/ticket` | [Screenshot](./qa-screenshots/ticket-list-desktop.png) — Responsive pass | [Screenshot](./qa-screenshots/ticket-list-tablet.png) — Responsive pass | [Screenshot](./qa-screenshots/ticket-list-mobile.png) — Responsive pass |
| `/ticket/new` | [Screenshot](./qa-screenshots/ticket-new-desktop.png) — Responsive pass; uploads unavailable | [Screenshot](./qa-screenshots/ticket-new-tablet.png) — Responsive pass; uploads unavailable | [Screenshot](./qa-screenshots/ticket-new-mobile.png) — Responsive pass; uploads unavailable |
| `/user/change-password` | [Screenshot](./qa-screenshots/change-password-desktop.png) — Responsive pass | [Screenshot](./qa-screenshots/change-password-tablet.png) — Responsive pass | [Screenshot](./qa-screenshots/change-password-mobile.png) — Responsive pass |
| `/user/commissions` | [Screenshot](./qa-screenshots/commissions-desktop.png) — Responsive pass; empty data | [Screenshot](./qa-screenshots/commissions-tablet.png) — Responsive pass; empty data | [Screenshot](./qa-screenshots/commissions-mobile.png) — Responsive pass; empty data |
| `/user/dashboard` | [Screenshot](./qa-screenshots/dashboard-desktop.png) — Responsive pass; account data is empty | [Screenshot](./qa-screenshots/dashboard-tablet.png) — Responsive pass; account data is empty | [Screenshot](./qa-screenshots/dashboard-mobile.png) — Responsive pass; account data is empty |
| `/user/deposit` | [Screenshot](./qa-screenshots/deposit-desktop.png) — Responsive pass; provider configuration needed | [Screenshot](./qa-screenshots/deposit-tablet.png) — Responsive pass; provider configuration needed | [Screenshot](./qa-screenshots/deposit-mobile.png) — Responsive pass; provider configuration needed |
| `/user/deposit/history` | [Screenshot](./qa-screenshots/deposit-history-desktop.png) — Responsive pass; empty data | [Screenshot](./qa-screenshots/deposit-history-tablet.png) — Responsive pass; empty data | [Screenshot](./qa-screenshots/deposit-history-mobile.png) — Responsive pass; empty data |
| `/user/login` | [Screenshot](./qa-screenshots/login-desktop.png) — Responsive pass | [Screenshot](./qa-screenshots/login-tablet.png) — Responsive pass | [Screenshot](./qa-screenshots/login-mobile.png) — Responsive pass |
| `/user/profile-setting` | [Screenshot](./qa-screenshots/profile-setting-desktop.png) — Responsive pass | [Screenshot](./qa-screenshots/profile-setting-tablet.png) — Responsive pass | [Screenshot](./qa-screenshots/profile-setting-mobile.png) — Responsive pass |
| `/user/ptc` | [Screenshot](./qa-screenshots/ptc-ads-desktop.png) — Responsive pass; no published ads | [Screenshot](./qa-screenshots/ptc-ads-tablet.png) — Responsive pass; no published ads | [Screenshot](./qa-screenshots/ptc-ads-mobile.png) — Responsive pass; no published ads |
| `/user/ptc/clicks` | [Screenshot](./qa-screenshots/ptc-clicks-desktop.png) — Responsive pass; empty data | [Screenshot](./qa-screenshots/ptc-clicks-tablet.png) — Responsive pass; empty data | [Screenshot](./qa-screenshots/ptc-clicks-mobile.png) — Responsive pass; empty data |
| `/user/ptc/my-ads` | [Screenshot](./qa-screenshots/my-ads-desktop.png) — Responsive pass; empty data | [Screenshot](./qa-screenshots/my-ads-tablet.png) — Responsive pass; empty data | [Screenshot](./qa-screenshots/my-ads-mobile.png) — Responsive pass; empty data |
| `/user/referred-users` | [Screenshot](./qa-screenshots/referred-users-desktop.png) — Responsive pass; empty data | [Screenshot](./qa-screenshots/referred-users-tablet.png) — Responsive pass; empty data | [Screenshot](./qa-screenshots/referred-users-mobile.png) — Responsive pass; empty data |
| `/user/register` | [Screenshot](./qa-screenshots/register-desktop.png) — Responsive pass | [Screenshot](./qa-screenshots/register-tablet.png) — Responsive pass | [Screenshot](./qa-screenshots/register-mobile.png) — Responsive pass |
| `/user/transactions` | [Screenshot](./qa-screenshots/transactions-desktop.png) — Responsive pass; empty data | [Screenshot](./qa-screenshots/transactions-tablet.png) — Responsive pass; empty data | [Screenshot](./qa-screenshots/transactions-mobile.png) — Responsive pass; empty data |
| `/user/twofactor` | [Screenshot](./qa-screenshots/twofactor-desktop.png) — Responsive pass | [Screenshot](./qa-screenshots/twofactor-tablet.png) — Responsive pass | [Screenshot](./qa-screenshots/twofactor-mobile.png) — Responsive pass |
| `/user/withdraw` | [Screenshot](./qa-screenshots/withdraw-desktop.png) — Responsive pass; business rules needed | [Screenshot](./qa-screenshots/withdraw-tablet.png) — Responsive pass; business rules needed | [Screenshot](./qa-screenshots/withdraw-mobile.png) — Responsive pass; business rules needed |
| `/user/withdraw/history` | [Screenshot](./qa-screenshots/withdraw-history-desktop.png) — Responsive pass; empty data | [Screenshot](./qa-screenshots/withdraw-history-tablet.png) — Responsive pass; empty data | [Screenshot](./qa-screenshots/withdraw-history-mobile.png) — Responsive pass; empty data |

## Issues found and changes made

- Wrapped required field labels and markers so the asterisk does not break or displace label text; strengthened authentication headings.
- Added a named empty-state heading for policy routes when no policy revision is published, rather than hiding the route title.
- Linked the existing SVG favicon to prevent the browser’s automatic `/favicon.ico` 404.
- Fixed authentication lockout handling so Django Axes sees the underlying request and its lockout produces the expected JSON `429`; added a regression test.
- Added backend tests for logout invalidating the session and ticket attachments failing closed while upload configuration is unavailable.

## Test evidence

| Check | Result |
|---|---|
| Playwright route/viewport capture and responsive scan | 78 captures; no horizontal overflow and no JavaScript exceptions |
| Playwright public/account interaction smoke tests | Passed: public navigation, FAQ, password visibility, recovery dialog, login/register/contact/ticket validation, authenticated login, account drawer, account menu, notifications dialog |
| Policy API requests during browser scan | 9 expected 404 responses: three unpublished policy routes at three viewports; the UI now explains the empty state |
| `python manage.py test` (from `backend`) | Passed: 23 tests |
| `python manage.py check` (from `backend`) | Passed: no issues |
| `python manage.py makemigrations --check --dry-run` (from `backend`) | Passed: no model changes detected |
| `npm --prefix frontend run build` | Passed: TypeScript check and Vite production build |
| `GET /favicon.svg` | Passed: HTTP 200 |

The browser smoke tests use a disposable account and a local development environment. The full UI was not exercised with populated production-like finance, referral, advertising, or policy data.

## Remaining gaps and unverified areas

- The supplied H2D files could not be decoded with an available parser; the visual audit relies on reference PNGs.
- Full pixel-by-pixel comparison was not performed for all 78 captures. The four representative comparisons found visible differences, especially home-page length/content, dashboard data/labels, empty listings, and unavailable approved artwork. These routes are marked partial above rather than claimed as pixel-perfect.
- Blog posts, plan catalog entries, PTC campaigns, and published policy revisions are not available in the current data. Do not populate them with fabricated business content.
- No production payment-provider credentials or documentation were supplied; live payment processing was not attempted.
- PostgreSQL-specific concurrency/row-lock behavior was not verified by the SQLite-backed test suite.
- Ticket attachments intentionally return `503` until file-size limits, accepted formats, storage, and malware scanning are configured.
- The smoke tests did not simulate simultaneous financial requests, perform a complete payment/withdrawal lifecycle against PostgreSQL, or run a dedicated adversarial security scanner. These remain release gates.
