# Design audit

## Evidence and file status

The recursive audit covers `site_k/` and the supplied route map.

- **Routes:** 26; each route has a corresponding root-level H2D file and a same-key screenshot folder.
- **Reference screenshots:** 130 PNGs: five viewport-label variants for each route.
- **H2D files:** 27 total (26 route matches plus one duplicate of the change-password H2D). **0 are currently processable**: the files are binary with a `D5` prefix, not plain JSON, HTML, or ZIP files. No compatible H2D parser was available, so none were decoded or converted. The duplicate files have identical SHA-256 hashes. Unprocessable does not mean corrupt.
- **Screenshot integrity:** all 130 screenshots and all 13 files under `site_k/images` passed PNG decoding/verification. `images/monday.com` has a `.com` filename suffix but is a valid PNG and duplicates `monday.png`.
- **Supplied image assets:** 13 PNG-format files; one is named with a `.com` suffix. No font files or separate icon set were found; the frontend uses Lucide React icons.

Screenshot names use CSS viewport labels. Their actual raster dimensions are:

| Filename label | Actual PNG width | Viewport group |
|---|---:|---|
| `390w` | 488 px | Mobile |
| `768w` | 960 px | Tablet |
| `1024w` | 1280 px | Tablet / small desktop |
| `1440w` | 1800 px | Desktop |
| `1920w` | 2400 px | Large desktop |

The height values below are actual full-page PNG heights, ordered as `390w, 768w, 1024w, 1440w, 1920w`. Every route has all five screenshots. For example, `488×[13310,10513,9340,8721,8779]` means the five actual sizes are `488×13310`, `960×10513`, `1280×9340`, `1800×8721`, and `2400×8779`. Exact filenames and dimensions are also recorded in [asset-manifest.json](./asset-manifest.json).

## Route-by-route audit

| Page key | URL | Reference PNG dimensions (actual heights in viewport-label order above) | H2D / companion directory | Visible page structure and responsive differences |
|---|---|---|---|---|
| `root` | `/` | `488×[13310,10513,9340,8721,8779]` | `root.h2d` / `root/`; present, not parsed | Public header; hero with headline, CTA and artwork; partner logos; about/features; plan cards; statistics; testimonials; blog previews; FAQ; footer. Desktop is multi-column; tablet/mobile stack content and reorganize navigation. |
| `root.about` | `/about` | `488×[4373,3573,3960,3605,3605]` | `root.about.h2d` / `root.about/`; present, not parsed | Public shell with page introduction, explanatory copy, benefit content and illustration. Narrow layouts stack the copy and art. |
| `root.blog` | `/blog` | `488×[5511,3158,2509,2545,2545]` | `root.blog.h2d` / `root.blog/`; present, not parsed | Public shell and article-card grid with artwork, date, title, excerpt and read-more link. Grid reduces to one column on mobile. |
| `root.contact` | `/contact` | `488×[2665,2211,1900,1800,1800]` | `root.contact.h2d` / `root.contact/`; present, not parsed | Contact details beside a message form on wide screens; details and form stack on narrow screens. |
| `root.plans` | `/plans` | `488×[4398,3770,3149,3088,3088]` | `root.plans.h2d` / `root.plans/`; present, not parsed | Introductory heading, tier cards with price/limits/features and FAQ. Cards stack on mobile. Business values visible in references still require confirmation before launch. |
| `root.policy.payment-policy` | `/policy/payment-policy` | `488×[4099,2825,2591,2268,2273]` | `root.policy.payment-policy.h2d` / same-key folder; present, not parsed | Public policy heading and long-form, sectioned copy; narrow layouts use a single text column. |
| `root.policy.privacy-policy` | `/policy/privacy-policy` | `488×[4099,2825,2591,2268,2273]` | `root.policy.privacy-policy.h2d` / same-key folder; present, not parsed | Public policy heading and long-form, sectioned copy; narrow layouts use a single text column. |
| `root.policy.support-policy` | `/policy/support-policy` | `488×[4099,2825,2591,2268,2273]` | `root.policy.support-policy.h2d` / same-key folder; present, not parsed | Public policy heading and long-form, sectioned copy; narrow layouts use a single text column. |
| `root.ticket` | `/ticket` | `488×[1105,2005,885,1213,1588]` | `root.ticket.h2d` / `root.ticket/`; present, not parsed | Account shell, ticket-list heading, actions and a ticket table/empty row. Mobile uses a compact empty state. |
| `root.ticket.new` | `/ticket/new` | `488×[1149,2005,915,1213,1588]` | `root.ticket.new.h2d` / same-key folder; present, not parsed | Account shell and support form with subject, priority, message and attachment area; fields stack on mobile. |
| `root.user.change-password` | `/user/change-password` | `488×[1105,2005,885,1213,1588]` | `root.user.change-password.h2d` / same-key folder; present; nested copy is byte-identical | Account shell and compact password form. Form remains a single column. |
| `root.user.commissions` | `/user/commissions` | `488×[1105,2005,885,1213,1588]` | `root.user.commissions.h2d` / same-key folder; present, not parsed | Account shell, commission filters and history table/empty state. Filters reflow on mobile. |
| `root.user.dashboard` | `/user/dashboard` | `488×[2688,2005,1958,2039,1679]` | `root.user.dashboard.h2d` / same-key folder; present, not parsed | Account shell, summary-stat cards and click/earn report chart. Card grid and chart adapt to narrow layouts. |
| `root.user.deposit` | `/user/deposit` | `488×[1188,2005,958,1213,1588]` | `root.user.deposit.h2d` / same-key folder; present, not parsed | Account shell, payment-method choices, amount entry and calculation/summary panel. Summary and form stack on mobile. |
| `root.user.deposit.history` | `/user/deposit/history` | `488×[1105,2005,885,1213,1588]` | `root.user.deposit.history.h2d` / same-key folder; present, not parsed | Account shell, transaction search and deposit-history table/empty state. |
| `root.user.login` | `/user/login` | `488×[2115,1920,1804,1710,1714]` | `root.user.login.h2d` / same-key folder; present, not parsed | Public shell and centered sign-in form with password recovery. Form remains single-column on mobile. |
| `root.user.profile-setting` | `/user/profile-setting` | `488×[1353,2005,885,1213,1588]` | `root.user.profile-setting.h2d` / same-key folder; present, not parsed | Account shell and profile fields in a multi-column form; mobile reduces the grid while retaining readable inputs. |
| `root.user.ptc` | `/user/ptc` | `488×[7778,5066,5124,4516,4489]` | `root.user.ptc.h2d` / same-key folder; present, not parsed | Account shell and advertisement cards with duration/reward details and a view interaction. Cards reflow to one column on mobile. |
| `root.user.ptc.clicks` | `/user/ptc/clicks` | `488×[1105,2005,885,1213,1588]` | `root.user.ptc.clicks.h2d` / same-key folder; present, not parsed | Account shell and PTC click-history table/empty state; compact empty-row presentation on mobile. |
| `root.user.ptc.my-ads` | `/user/ptc/my-ads` | `488×[1105,2005,885,1213,1588]` | `root.user.ptc.my-ads.h2d` / same-key folder; present, not parsed | Account shell, advertisement-management action and ads table/empty state. |
| `root.user.referred-users` | `/user/referred-users` | `488×[1105,2005,885,1213,1588]` | `root.user.referred-users.h2d` / same-key folder; present, not parsed | Account shell, referral-link copy area and referred-users table/empty state. |
| `root.user.register` | `/user/register` | `488×[2418,1920,1878,1784,1789]` | `root.user.register.h2d` / same-key folder; present, not parsed | Public shell and registration form. Fields stack on mobile. |
| `root.user.transactions` | `/user/transactions` | `488×[1105,2005,885,1213,1588]` | `root.user.transactions.h2d` / same-key folder; present, not parsed | Account shell, transaction filters and history table/empty state. Mobile exposes a filter toggle and condensed empty row. |
| `root.user.twofactor` | `/user/twofactor` | `488×[1469,2005,1179,1213,1588]` | `root.user.twofactor.h2d` / same-key folder; present, not parsed | Account shell, two-factor setup/status panels and verification form. Panels stack on mobile. |
| `root.user.withdraw` | `/user/withdraw` | `488×[1105,2005,984,1213,1588]` | `root.user.withdraw.h2d` / same-key folder; present, not parsed | Account shell, withdrawal method/amount form and summary panel. Panels stack on mobile. |
| `root.user.withdraw.history` | `/user/withdraw/history` | `488×[1105,2005,885,1213,1588]` | `root.user.withdraw.history.h2d` / same-key folder; present, not parsed | Account shell, transaction search and withdrawal-history table/empty state. |

## Shared design patterns

- **Public pages:** white navigation bar with blue calls to action, generous headline/content sections, selected lime highlight, a light/gradient footer and common contact links.
- **Account pages:** separate shell with a blue active-navigation state, left navigation on desktop, page title/action area, light-gray work surface and white content cards.
- **Mobile/tablet:** public navigation becomes a menu; account navigation becomes an overlay drawer; multi-column copy/forms/cards stack or reflow; empty tables use a condensed state rather than relying solely on a narrow horizontal table.
- **Common elements:** brand/logo, navigation, buttons, headings, cards, form controls, empty states, filters, tables, feedback notices, menus and modal surfaces. The inventory and reuse notes are in [components-inventory.md](./components-inventory.md).

## Gaps, caveats, and placeholders

- All 26 routes have five reference PNGs; there are no missing screenshot variants. All provided PNG-format files are readable.
- H2D contents remain unparsed. No claim is made about their internal layers, links, fonts, or whether the binary export itself is semantically valid.
- `site_k/images` has no final hero/about illustration or blog-thumbnail set that can be confidently matched to those UI regions. The current frontend uses labeled CSS artwork placeholders there. The shared `humans.png` image is also used only as sample testimonial imagery.
- User-facing screenshots show empty table/data states in several account routes. This is design evidence for the empty state, not real account data or proof that the backend should always return no records.
- Visible rates, plan values, marketing figures, contact details, and testimonial content require business/owner verification before production.
