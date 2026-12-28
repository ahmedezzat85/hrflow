# HRFlow Design Tokens & UI System

**Status:** Reference. The values come from `fe/src/styles/tokens.css`, which wins if the two differ.
**Version:** 2.0 (sections 1 to 4 refreshed December 27, 2026)
**Scope:** Design tokens, CSS custom properties, and UI component standards across HRFlow.

---

## 1. Colour Palette

Royal blue (`--accent`) with semantic state colours. Light theme values are in `:root`; dark theme values are in `[data-theme="dark"]` and are navy. The file holds more tokens than listed here (aliases and component tokens).

### Brand & accents
| Token | Light | Dark | Use |
|---|---|---|---|
| `--accent` | `#2056e8` | `#3566ef` | Primary actions, active items |
| `--accent2` | `#3a68ec` | `#3a6bf0` | Gradient companion |
| `--accent-text` | `#2056e8` | `#8fb0ff` | Accent used as text |
| `--accent-soft` | `#e8eeff` | `rgba(53, 102, 239, .22)` | Soft badge and icon backgrounds |
| `--on-accent` | `#ffffff` | `#ffffff` | Text on accent fills |

### State colours
| Token | Light | Dark | Use |
|---|---|---|---|
| `--success` | `#06703f` | `#1fc27a` | Approved, active, healthy |
| `--success-soft` | `rgba(14, 169, 102, .12)` | `rgba(31, 194, 122, .18)` | Success pill background |
| `--warning` | `#8f4a00` | `#f09228` | Pending, needs attention |
| `--warning-soft` | `rgba(224, 125, 16, .12)` | `rgba(240, 146, 40, .18)` | Warning background |
| `--danger` | `#b92424` | `#f58585` | Rejected, delete, errors |
| `--danger-soft` | `rgba(214, 59, 59, .12)` | `rgba(226, 83, 83, .18)` | Danger background |
| `--info` | `#3253d0` | `#86a6ff` | Information |
| `--info-soft` | `rgba(79, 122, 248, .12)` | `rgba(93, 134, 249, .18)` | Information background |
| `--purple` | `#6d3fd0` | `#b9a2ff` | Extra category |
| `--purple-soft` | `rgba(139, 92, 246, .12)` | `rgba(167, 139, 250, .18)` | Extra category background |

### Surfaces & borders
| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#f7f8fb` | `#0b1634` | Page background |
| `--fv-canvas` | `#f4f6fd` | `#0b1634` | Page background on restyled pages |
| `--surface` | `#ffffff` | `#101d44` | Cards, popups, menus |
| `--surface2` | `#fafbfd` | `#15275a` | Table headers, sub-cards |
| `--border` | `rgba(30, 60, 140, .08)` | `#26396f` | Borders, dividers |
| `--border2` | `rgba(30, 60, 140, .15)` | `rgba(38, 57, 111, .5)` | Stronger borders |
| `--fv-input-border` | `rgba(32, 86, 232, .18)` | `rgba(160, 180, 230, .22)` | Input borders |
| `--fv-scrim` | `rgba(22, 36, 94, .42)` | `rgba(5, 8, 20, .6)` | Dimmed layer behind popups |

### Text
| Token | Light | Dark | Use |
|---|---|---|---|
| `--text` | `#141e30` | `#e9eeff` | Body text |
| `--text2` | `#556983` | `#9fb0dc` | Secondary text |
| `--text3` | `#5f708a` | `#7f90c0` | Quieter text |
| `--ink-strong` | `#16245e` | `#e9eeff` | Headings and strong values |
| `--ink-body` | `#2b3a5c` | `#c9d2e8` | Body text on restyled pages |
| `--ink-muted` | `#5d6b8f` | `#9fb0dc` | Help text |
| `--ink-label` | `#4b5c92` | `#7f90c0` | Labels |
| `--ink-faint` | `#8f9cc2` | `#6b7891` | Decoration, not for text that must be read |

### Left module strip
| Token | Light | Dark | Use |
|---|---|---|---|
| `--rail-bg` | `#e9eefc` | `#0f1c42` | Strip background |
| `--rail-border` | `rgba(32, 86, 232, .10)` | `#26396f` | Strip border |
| `--rail-idle` | `#4b5c92` | `#a9b6dc` | Idle item |
| `--rail-active-bg` | `#ffffff` | `#1c3068` | Active item background |
| `--rail-active-color` | `#1a46bd` | `#9db8ff` | Active item text |

### Identity hues
For icon tiles that tell areas apart. Use the `-ink` token for text.

| Token | Light | Dark | Use |
|---|---|---|---|
| `--id-blue` | `#2056e8` | `#4f80f2` | Blue fill |
| `--id-blue-ink` | `#1a46bd` | `#9db8ff` | Blue text |
| `--id-orange` | `#e0701f` | `#d6742b` | Orange fill |
| `--id-orange-ink` | `#b2560f` | `#f3a467` | Orange text |
| `--id-teal` | `#0f9d8c` | `#1f9d8e` | Teal fill |
| `--id-teal-ink` | `#0b7a6d` | `#5fd0c0` | Teal text |
| `--id-violet` | `#7c4ddb` | `#8f6fe8` | Violet fill |
| `--id-violet-ink` | `#6236c0` | `#b9a2ff` | Violet text |
| `--id-green` | `#3f9a3c` | `#4fa24c` | Green fill |
| `--id-green-ink` | `#2f7a2d` | `#7ccf78` | Green text |
| `--id-pink` | `#d14d86` | `#d55f92` | Pink fill |
| `--id-pink-ink` | `#ad3469` | `#f394bc` | Pink text |
| `--id-sky` | `#1b8fd0` | `#3f98d0` | Sky fill |
| `--id-sky-ink` | `#146fa3` | `#7cc6f2` | Sky text |
| `--id-ochre` | `#b98000` | `#b98a22` | Ochre fill |
| `--id-ochre-ink` | `#8a6000` | `#e3bd5a` | Ochre text |

**Brand gradient** (`--brand-gradient`): light `linear-gradient(155deg, #2a5df0 0%, #2056e8 38%, #1a2f9c 100%)`, dark `linear-gradient(155deg, #1f48c4 0%, #1a38a0 38%, #101b5c 100%)`.

---

## 2. Typography

**Sora** (`--font-head`) for titles and large numbers; **Inter** (`--font-body`) for everything else.

| Token | Value | Use |
|---|---|---|
| `--fs-xs` | `11px` | Badges, timestamps |
| `--fs-sm` | `12px` | Secondary text |
| `--fs-md` | `13px` | Table cells, labels |
| `--fs-base` | `13.5px` | Body text |
| `--fs-lg` | `17px` | Card and popup titles |
| `--fs-xl` | `18px` | Section headings |
| `--fs-2xl` | `28px` | Large numbers |

---

## 3. Spacing Scale

4px grid.

| Token | Value | Use |
|---|---|---|
| `--space-1` | `4px` | Micro gaps |
| `--space-2` | `8px` | Button gaps |
| `--space-3` | `12px` | Input padding |
| `--space-4` | `16px` | Standard padding |
| `--space-5` | `20px` | Card padding |
| `--space-6` | `24px` | Large padding |
| `--space-8` | `32px` | Section gaps |

---

## 4. Radii & Shadows

| Token | Value | Use |
|---|---|---|
| `--radius-xs` | `6px` | Small tags |
| `--radius-sm` | `10px` | Buttons, inputs |
| `--radius-md` | `14px` | Sub-cards, icon tiles |
| `--radius-lg` | `18px` | Cards, tables |
| `--radius-xl` | `22px` | Popups, large panels |
| `--radius-full` | `9999px` | Avatars, pills |

| Token | Light | Dark | Use |
|---|---|---|---|
| `--shadow-sm` | `0 1px 3px rgba(20, 50, 120, .05)` | `0 1px 3px rgba(0, 0, 0, .3)` | Small lift |
| `--shadow` | `0 2px 12px rgba(20, 50, 120, .07)` | `0 1px 2px rgba(0, 0, 0, .3), 0 8px 24px rgba(0, 0, 0, .35)` | Cards |
| `--shadow-lg` | `0 20px 60px rgba(20, 50, 120, .13)` | `0 10px 40px rgba(0, 0, 0, .5)` | Menus, overlays |
| `--fv-shadow-dialog` | `0 24px 60px rgba(16, 30, 80, .28)` | `0 10px 40px rgba(0, 0, 0, .55)` | Popups |

---

## 5. UI Component Standards

> Written before the Finance and app-wide restyles (D-021, D-027) and **not re-checked** against today's screens. Check the code before relying on a rule here.

### 1. Stat Cards
- Must use `.stat-card` containing `.stat-top` with `.stat-icon` (using `--accent-soft` or semantic soft tints) and `.stat-label`.
- Numbers must render with `.stat-val` (`font-family: var(--font-head)`, tabular numbers).
- Optional trend or subtext tag with `.stat-trend`.

### 2. Status Badges & Pills
- Use `.badge-pill` with semantic classes: `.pill-success`, `.pill-warning`, `.pill-danger`, `.pill-info`.
- Always pair with an icon (e.g. `<i class="fa-solid fa-check"></i> Approved`).

### 3. Modals & Sectioned Forms (`.modal-v2`)
- Group fields under `.form-section` with `.form-section-label` (uppercase icon + label + line).
- Inputs use clean white/neutral background with `1px solid var(--border)` and focus accent border.
- Submit buttons use `setButtonLoading` utility during API roundtrips.

### 4. Tables
- Always enclosed within `.card`.
- Headers `<th>` use uppercase muted typography (`var(--text2)`), with `.th-sortable` where sorting is enabled.
- Empty states use `.empty-state` with a centered icon and descriptive copy.

---

## App colours

Each app has one colour wherever it needs to be told apart, first on the Home page: Contracts ochre, Support Desk pink, Finance teal, Payroll violet, HR blue, System slate. They use the existing area and `--id-*` tokens; the table is in [the Home page design](../platform/mocks/round-0/home.md#colours). Waiting work is always orange.
