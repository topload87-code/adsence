# Components inventory

The inventory contains **21 reusable/shared UI component families** observed across the page references and represented in the frontend. Screenshots verify the static visual patterns; interactions such as menu states, validation, modal actions, and loading/error feedback are implemented behavior, not all of which is visible in the static references.

| # | Component family | Reuse / variants | Responsive behavior and notes |
|---:|---|---|---|
| 1 | Brand / logo | Public header, account sidebar, footer | Scales within the header/sidebar width. Uses supplied `fooderLogo.png`. |
| 2 | Public header | Public pages and authentication pages | Horizontal navigation on wider screens; collapsible menu on mobile. |
| 3 | Public navigation links | Header and footer | Active route state; mobile menu closes when a route is selected. |
| 4 | Public footer | Public pages | Multi-column on desktop/tablet; stacked content on mobile. |
| 5 | Dashboard shell | Account, wallet, PTC, profile, security, and support pages | Desktop sidebar plus content area; sidebar becomes a drawer with backdrop at narrower widths. |
| 6 | Account sidebar navigation | Dashboard shell | Grouped expandable items, active route state, mobile drawer behavior. |
| 7 | Account topbar and account menu | Dashboard shell | Page title and actions; menu controls compact/reflow at mobile widths. |
| 8 | Page title / action row | Account routes | Supports a title and optional route-specific action such as “Create Advertisement”. |
| 9 | Buttons and icon buttons | Forms, navigation, filters, modals, and actions | Solid, outline, text, disabled, busy, and icon-only variants. |
| 10 | Form fields and validation feedback | Login, registration, contact, profile, security, finance, and tickets | Multi-column when space allows; stacked or compact inputs on mobile. |
| 11 | Notices and feedback messages | Preview mode, form errors/success, sample-data disclosures | Error/success/info variants; text wraps at narrow widths. |
| 12 | Preview-mode notice | Account routes without a connected backend | Explicitly distinguishes demo/reference data from real account data. |
| 13 | Filter and search controls | Transaction, commission, and history pages | Reflow to a mobile filter panel; transaction page has a mobile toggle. |
| 14 | Data table and empty state | Deposit/withdrawal history, transactions, referrals, commissions, tickets, PTC history | Wide-screen table; compact “Data not found” row on mobile when the reference state is empty. |
| 15 | Modal / dialog surface | PTC preview, password reset, notifications, create-ad flow | Centered dialog on desktop and viewport-constrained dialog on mobile; close controls are keyboard-accessible. |
| 16 | Plan cards | Home and plans pages | Three-column desktop presentation; cards stack on mobile. |
| 17 | Dashboard statistic cards | Dashboard | Multi-column grid becomes fewer columns on tablet and mobile. |
| 18 | Click/earn report chart panel | Dashboard | Plot area resizes with the available content width; no account values are fabricated. |
| 19 | Feature cards | Home page | Four-column wide-screen grid that reflows on tablet/mobile. |
| 20 | Blog and testimonial cards | Home and blog pages | Multi-column card grids become single-column on mobile. Thumbnail art and testimonial copy/avatar remain explicitly temporary where no final asset/content was supplied. |
| 21 | FAQ accordion | Home and plans pages | Native disclosure interaction; items remain vertically stacked at every size. |

## Additional page-specific patterns

- **Payment method selector and amount/summary panels:** deposit and withdrawal flows.
- **Two-factor setup/status panels:** security route; QR/setup secret is intentionally not fabricated.
- **Ticket form and attachment affordance:** support request route.
- **PTC preview modal/countdown:** local-only demo; it never creates a click session or credits a reward.

## Supplied assets used

- `site_k/images/fooderLogo.png`: shared brand image.
- `site_k/images/{bosch.png,cucci.png,monday.png,nestel.png,nvidia.png,the new hork nimes.png,webflow.png,wix.png}`: home partner strip.
- `site_k/images/humans.png`: temporary sample testimonial avatar.
- `curserImage.png`, `usaLogo.png`, and `monday.com` are not currently used by the frontend. The `.com`-suffixed file is a valid PNG duplicate of `monday.png`.
- No static font files were supplied. UI icons come from the Lucide React dependency, not emoji substitutes.
