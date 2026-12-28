# Support pages (Contracts and Support Desk)

One Vue 3 project with two entry pages, `contracts.html` and `desk.html` (served at `/contracts/...` and `/desk/...`). Each loads only its own screens; both share `src/shared/`.

| Part | Where |
|---|---|
| Entry pages | `src/contracts/`, `src/desk/` |
| Shared set-up (router, Pinia, styles) | `src/shared/` |
| Screen text, one file per language | `src/i18n/` |
| API client, generated from the backend | `src/api/` (`openapi.json` is the browser part of the schema) |

## Rules

- **Colours only from `fe/src/styles/tokens.css`.** `tokens.config.js` reads the colour tokens from that file; Tailwind gets only those (`bg-surface`, `text-accent`, ...) and no default palette. A colour value anywhere else fails the lint.
- **Text sizes, corners and fonts only from `look.config.js`,** so that Contracts and Support Desk look like HRFlow (LOOK-1). Screens use those names (`text-base`, `rounded-xl`, ...) or the shared parts of `src/styles/main.css`: `btn`, `field`, `card`, `tile`, `table-head`, `dialog`. A size of its own on a screen (`text-[13px]`) fails the lint. Every new screen's browser test calls `unlike(page)` from `tests/ui/look.ts`, in both themes, and expects `[]`.
- **The fonts are files of the app** (`src/fonts/`), never loaded from another site. Their licences are in `public/assets/licences/`.
- **No `v-html`** and no `<style>` blocks: the lint fails.
- Screen text goes in `src/i18n/en.json`, not in components.
- **Buttons that save something use `src/shared/signin/SaveButton.vue`.** While sign-in is unavailable it is switched off and says why; buttons that only copy or show stay on. The page under the "sign-in unavailable" banner is never replaced, so typed text stays (SIGN-3c).
- **Readable in both themes.** Every new screen's browser test calls `unreadable(page)` from `tests/ui/readable.ts` for each theme and expects `[]`: text contrast 4.5 or more, input outline 3 or more, no text under 12px except the left strip. Inputs use `border-field-outline`; text on or beside the accent colour uses `text-accent-text`; `--ink-faint` is never text.
- **A client is chosen with `src/clients/ClientSearchBox.vue`** (or `ClientPicker.vue`, which also asks for the site). Typed text and client details never go into an address, a title or browser storage.
- **The test-only pages** (`tests/ui/page/`, for the browser tests) is built only with `SUPPORT_UI_TEST_PAGE=1`, into `dist-ui-test/`. That flag is not a setting of any environment; `check:build` fails if the normal build holds the page, and neither `pages.py` nor the front door serves it.
- Pinned versions: `package-lock.json`, installed with `npm ci`.

## Commands

```bash
npm ci
npm run dev              # pages on Vite; /api goes to the API on port 8000 (run it with SUPPORT_PUBLIC_ORIGIN=http://localhost:5173)
npm run lint             # includes the colour, size and v-html rules
npm run test:lint-rules  # proves those rules fail on bad examples
npm run typecheck
npm run build            # dist/, copied into the Support image (support/Dockerfile)
npm run check:build      # dist/ has only the two app pages and no trace of the test-only page
npm run build:ui-test    # dist-ui-test/: the same pages plus the test-only page of tests/ui/page/ (browser tests only)
npx playwright install chromium   # once, for the browser tests
npm run test:ui          # the app shell in a browser, against dist/ and dist-ui-test/ (build both first); /api is answered by the tests
npm run api:schema && npm run api:generate   # after an API change (needs Python with support/be's packages)
npm run api:check        # fails when the client is out of date
```

`PYTHON` picks the Python used by `api:schema` and `api:check` (default `python`).
