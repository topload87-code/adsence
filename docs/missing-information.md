# Missing information and implementation blockers

## What the supplied files establish

- The route map has 26 pages. Each has one root-level `.h2d` file and five reference screenshots.
- There are 130 readable screenshot PNGs. Filename labels are `390w`, `768w`, `1024w`, `1440w`, and `1920w`; actual raster widths are 488, 960, 1280, 1800, and 2400 pixels.
- There are 27 H2D files including one byte-identical duplicate. **None can currently be parsed**: the binary contents were not converted to JSON or HTML because no compatible H2D parser is available. This is not a corruption finding.
- All 13 files under `site_k/images` are valid PNG images (one is named with a `.com` suffix). Their inventory and route associations are in [asset-manifest.json](./asset-manifest.json).

## Temporary imagery/content replacement checklist

The user explicitly allowed temporary images when a required asset was missing and asked to be reminded which ones to replace.

| Page / component | Current treatment | Replace or approve before launch |
|---|---|---|
| Home hero artwork | CSS-built illustration labelled as pending | Provide the intended hero illustration. |
| Home/about illustration | CSS-built illustration | Provide the intended page illustration if available. |
| Blog cards and previews | CSS gradients and Lucide artwork in place of article thumbnails | Provide approved blog thumbnail images. |
| Home testimonials | Repeated sample review text and a supplied sample avatar | Replace with approved testimonials and portraits, or remove the section. |
| Home metrics and plan cards | Values copied from the supplied design references | Verify current values, terms, and whether these offers may be published. |
| Partner strip | Supplied logos used from `site_k/images` | Confirm brand usage and spelling/identity (`cucci.png` is used as the Gucci-like logo shown in the reference). |
| Contact/footer details | Address, phone, and email copied from the design references | Confirm these are the real approved support channels. |

`curserImage.png`, `usaLogo.png`, and `monday.com` are not currently used by the frontend. The `.com`-suffixed file is a valid PNG duplicate of `monday.png`. There are no supplied fonts or static icon files; interface icons use Lucide React.

## Business rules that must not be guessed

The frontend does not implement or assert any of these values as authoritative. Define them server-side and expose a managed configuration:

- Plan eligibility, price, validity, purchase limits, daily click limits, and renewal/cancellation rules.
- Minimum/maximum deposits, supported currencies, provider availability, conversion rates, provider fees, and settlement states.
- Minimum/maximum withdrawals, processing fees, review/approval rules, payout timing, cancellation, and required verification/2FA.
- Reward per valid click, ad duration, fraud/eligibility checks, daily limits, and reward posting rules.
- Referral attribution window/depth, commission rates, qualifying events, reversals, and payout timing.
- Transaction retention, reversal/refund rules, and user-visible status definitions.
- Ticket priorities, response-time targets, statuses, closure/reopen policy, attachment limits, and retention.
- Account verification, password-reset lifetime, session expiration, 2FA recovery, and account suspension rules.

No live payment-provider credentials, API documentation, or deployment configuration were supplied. Do not connect a real provider until its verified specification, credentials, webhook signing rules, and sandbox testing details are provided.

## Frontend/API integration still required

- The project currently contains the frontend only. Configure the Django REST API base URL and implement/verify the `/api/v1/` endpoints, response schemas, CSRF/session behavior, and error format before using real accounts.
- Account routes render a clearly labelled preview state; account data is not real. Form/API actions fail explicitly when the API is not configured. Financial logic and reward calculation must remain server-side.
- The PTC countdown is a local visual demo only; it creates no server session and awards no credit.
- Confirm production policy copy, blog content/dates, homepage claims, contact details, languages, currencies, locale/timezone formats, browser support, accessibility requirements, and legal/privacy review.
- H2D interaction states and exact design tokens cannot be extracted until the binary format can be opened in its supported tool or a compatible export is provided. Screenshots remain the visual source for this implementation.
