# Support pages (Contracts and Support Desk)

One Vue 3 project with two entry pages, `contracts.html` and `desk.html` (served at `/contracts/...` and `/desk/...`). Each loads only its own screens; both share `src/shared/`. No screens exist yet: the shell and screens come in later stories.

| Part | Where |
|---|---|
| Entry pages | `src/contracts/`, `src/desk/` |
| Shared set-up (router, Pinia, styles) | `src/shared/` |
| Screen text, one file per language | `src/i18n/` |
| API client, generated from the backend | `src/api/` (`openapi.json` is the browser part of the schema) |

## Rules

- **Colours only from `fe/src/styles/tokens.css`.** `tokens.config.js` reads the colour tokens from that file; Tailwind gets only those (`bg-surface`, `text-accent`, ...) and no default palette. A colour value anywhere else fails the lint.
- **No `v-html`** and no `<style>` blocks: the lint fails.
- Screen text goes in `src/i18n/en.json`, not in components.
- Pinned versions: `package-lock.json`, installed with `npm ci`.

## Commands

```bash
npm ci
npm run dev              # pages on Vite; /api goes to the API on port 8000 (run it with SUPPORT_PUBLIC_ORIGIN=http://localhost:5173)
npm run lint             # includes the colour and v-html rules
npm run test:lint-rules  # proves those rules fail on bad examples
npm run typecheck
npm run build            # dist/, copied into the Support image (support/Dockerfile)
npx playwright install chromium   # once, for the browser tests
npm run test:ui          # the app shell in a browser, against dist/ (build first); /api is answered by the tests
npm run api:schema && npm run api:generate   # after an API change (needs Python with support/be's packages)
npm run api:check        # fails when the client is out of date
```

`PYTHON` picks the Python used by `api:schema` and `api:check` (default `python`).
