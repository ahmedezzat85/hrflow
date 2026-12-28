# Home page

**Accepted by the owner, December 28, 2026 (D-088). Design only; not built.** Story: SIGN-6f in [m3-story-plans.md](../../m3-story-plans.md). It replaces the first Home design of round 0. HRFlow's Home on `main` (SIGN-6c, 6e) still looks like the first one.

Click through it in [prototype.html](../prototype.html): "All screens", group "Home page".

## The idea

The page has one job: choose an app and see what waits. Each app is one large card with a round icon in its own colour, and the whole card is the target. No menu on the left, no charts, news, shortcuts or settings.

## Layout

| Part | Rule |
|---|---|
| Top bar | 52px, white surface, thin line below. Left: the heart logo (24px) and "HRFlow". Right: the name and the account button, as on Home today |
| Greeting | "Good morning, {first name}", Sora 700 22px, centred; date and time 12.5px under it. With no name: "Good morning" |
| 2 cards | One row, 340 x 436, gap 44 |
| 3 to 6 cards | Grid of three, 336 x 276, gap 26. Cards in a row have the same height |
| 4 cards | Two by two (not drawn) |
| 5 cards | Three, then two centred (not drawn) |
| Phone (375) | One column; icon left, text right. 100px high for 3 to 6 cards, 132px for 2; a card with two waiting lines may be taller |
| Corners, buttons | Cards 14px; buttons 32px high with 8px corners |

Six cards fit at 1440 x 860 without scrolling.

## Card

| Part | Large (2) | Grid (3-6) | Phone |
|---|---|---|---|
| Icon circle / icon | 144 / 64 | 84 / 38 | 56 / 28 |
| Name (Sora 700) | 20px | 17px | 16px |
| Description | 13.5px | 12.5px | 12.5px |
| "Open {App}" button | Yes | No | No |

Order: Contracts, Support Desk, Finance, Payroll, HR, System. Icons are the line icons of HRFlow's left strip (`fe/src/partials/admin/sidebar.html`); Contracts and Support Desk use the document and headset shapes of the prototype.

## Colours

All from `fe/src/styles/tokens.css`. No new token.

| App | Circle fill | Icon | Ring and glow |
|---|---|---|---|
| Contracts | `--fv-area-ochre-bg` | `--id-ochre-ink` | `--id-ochre` |
| Support Desk | `--fv-area-pink-bg` | `--id-pink-ink` | `--id-pink` |
| Finance | `--fv-area-teal-bg` | `--id-teal-ink` | `--id-teal` |
| Payroll | `--fv-area-violet-bg` | `--id-violet-ink` | `--id-violet` |
| HR | `--fv-area-blue-bg` | `--id-blue-ink` | `--id-blue` |
| System | `--fv-slate-tint` | `--ink-label` | `--ink-muted` |

| Part | Tokens |
|---|---|
| Page, card | `--fv-canvas`, `--fv-surface` |
| Titles, muted text | `--ink-strong`, `--ink-muted` (never `--ink-faint`) |
| Waiting line | fill `--fv-area-orange-bg`, count circle outlined `--id-orange`, text `--ink-strong` |
| Cannot be checked or reached | `--danger` |
| Buttons | outline `--fv-outline`, text `--brand-text`; on card hover fill `--brand`, text `--fv-on-brand` |

- **Light:** no border; a soft shadow in the app's colour, `color-mix` of the icon colour at 24% (large) and 10% (near).
- **Dark:** no shadow; a `--fv-line` border and a soft wash of the app's colour at the top of the card.
- **Hover:** the card rises 4px and takes a border in its colour. **Keyboard focus:** 2px `--brand` outline, 4px away. Reduced motion: no movement.

Text contrast was measured on every drawn Home screen: at least 4.9 in light and 4.89 in dark. The contrast of outlines and focus rings was not measured.

## Waiting lines

| Card state | Shows |
|---|---|
| Waiting | One pill per kind, count first: "4 bills to approve", "2 vendor payment details to verify", "1 payroll run to approve", "3 requests to approve" |
| Nothing waiting | "Nothing is waiting for you", muted |
| Still counting | "Checking what is waiting..." |
| Count failed | "Cannot be checked", "Work may be waiting", "Try again". The card still opens the app |
| No count for this app yet | Nothing. Contracts and Support Desk, until their counts exist |
| App cannot be reached | Grey icon, dashed outline, "Cannot be reached", "Try again"; the card is not a link. **Later story**, with the Contracts counts |

A waiting line is no longer a link of its own: the card has one target.

## Account menu

Unchanged: the menu HRFlow's Home has today.

## Screens

| Screen | Id | Picture |
|---|---|---|
| Owner, today | `Main` | [light](screens/Main.webp), [dark](screens/HomeDark.webp) |
| Owner, waiting in several apps | `HomeOwnerSeveral` | [picture](screens/HomeOwnerSeveral.webp) |
| Owner, waiting in one / nowhere | `HomeOwnerOne`, `HomeOwnerNone` | |
| Owner, counts still loading | `HomeLoadingOwner` | [picture](screens/HomeLoadingOwner.webp) |
| Owner, a count failed | `HomeCountFailed` | [picture](screens/HomeCountFailed.webp) |
| Support agent, today | `HomeAgent` | [picture](screens/HomeAgent.webp) |
| Support agent, with counts (later) | `HomeAgentOne`, `HomeAgentSeveral`, `HomeAgentNone` | |
| Contracts cannot be reached (later) | `HomeDown`, `HomeAgentDown` | [picture](screens/HomeDown.webp) |
| No apps yet | `HomeNoApps` | [picture](screens/HomeNoApps.webp) |
| Account menu | `HomeAccount`, `HomeAgentAccount` | [picture](screens/HomeAccount.webp) |
| Hover and keyboard focus | `HomeHover` | |
| Long name, Arabic name, email only | `HomeLongName`, `HomeArabic`, `HomeEmail` | |
| Phone | `PhoneHomeAgent`, `PhoneHomeOwner` | [agent](screens/PhoneHomeAgent.webp), [owner](screens/PhoneHomeOwner.webp) |

`HomeLoading` (grey card outlines) is drawn but not built: the list of apps arrives with sign-in, so only the counts load afterwards.
