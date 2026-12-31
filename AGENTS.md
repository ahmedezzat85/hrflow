# AGENTS.md — HRFlow Repository Guide

This file is the durable operating guide for humans and coding agents working in HRFlow. Read it before making changes. Keep it concise, current, and actionable; move lengthy rationale and completed project history to `docs/`.

## Project Context

Start with `docs/project-context/00-project-start-here.md`. Current code, migrations, and tests are the source of truth; where a document disagrees with them, fix the document.

## Product

HRFlow is an internal HR and finance management system for one company (Voyance Health / HRFlow branding). It provides:

- An **Admin** portal for HR and finance operations.
- An **Employee** portal for self-service.
- Employee records, salaries and raises, vacation requests, insurance claims and consumption tracking, employee notes, employee documents, a company Document Hub, and finance workflows (AP bills, invoices, drawer settlements, cashbooks, ledger).

## Stack and Boundaries

This section describes HRFlow (`be/`, `fe/`). The planned Support service has its own rules, below.

- **Backend:** `be/` — Python, FastAPI, `uvicorn`.
- **Data store:** relational SQL through SQLAlchemy and Alembic (SQLite for local development and tests, PostgreSQL for staging and production). `Config` rejects any `STORAGE_ENGINE` other than `sql`. Google Sheets is an export destination only (`be/sheets_client.py`, `be/services/export.py`).
- **File storage:** `StorageClient` (`be/storage.py`) with a Google Drive driver owned by the service account (`be/drive_client.py`) and a local filesystem driver. Employee documents use employee subfolders; shared documents use the Company Documents folder.
- **Authentication:** Google OAuth authorization-code flow (D-050). The backend exchanges the sign-in code, keeps the Google refresh token encrypted in `auth_sessions`, and issues HRFlow's own short-lived JWT (`PyJWT`) in an `HttpOnly` cookie (`hrflow_session`); the server renews the JWT from Google while the session lives (30 days at most).
- **Frontend:** `fe/` — vanilla HTML/CSS/JavaScript, bundled with Vite and `vite-plugin-singlefile` into a single deployable HTML artifact (`fe/dist/index.html`). Source of truth is `fe/src/`.
- **No framework in `fe/`:** do not introduce React, Vue or another frontend framework there unless explicitly approved. `support/fe` uses Vue (D-076).
- **Configuration:** the backend reads environment variables only. For local development the repo-root `.env` (template `.env.example`) is loaded; production uses a host `.env` (template `.env.prod.example`) that `deploy/prod/docker-compose.yml` passes through explicitly, with no hidden values. Secret files (Google service account key) live in `secrets/` (gitignored) and are mounted read-only in containers. The browser config is `fe/config.js` (gitignored, template `config-example.js`) in development and is generated from container env at start in production. `config/settings.toml` is the registry of every setting, and both templates are generated from it: register a new one with `python tools/envreg.py add NAME --about "..."` (Python 3.11+), pass it in compose, and never edit a template by hand (`tools/envreg.py verify` and `be/tests/test_env_contract.py` enforce this; guide: `docs/project-context/settings-registry.md`). Never commit secrets or environment-specific configuration.

## Support Service (base built, not deployed, D-076)

A second service will run two apps, Contracts and Support Desk. The approved baseline is in `docs/platform/`: `architecture-plan.md` (rules), `implementation-plan.md` (stories), `implementation-status.md` (progress), `m2-story-plans.md` and `m3-story-plans.md` (details of the next milestones), `ux-design-phase.md` and `mocks/` (accepted screens). Do not reopen its decisions unless the code proves one impossible; then stop and ask the owner.

- **Do not start:** a coding milestone without the owner's go-ahead, a screen without an approved design, or a large (L) story before it is split.
- **Folders:** `support/be` (FastAPI, modules `clients`, `contracts`, `desk`), `support/fe` (Vue 3, TypeScript, Tailwind mapped to `fe/src/styles/tokens.css`), `libs/platform_kit` (shared code without business rules).
- **Module rule:** a module reads and writes only its own tables and calls others through their functions. `desk` may call `contracts`; `contracts` never calls `desk`; both may call `clients`; `clients` calls neither. Across modules, import only `app.<module>.api`. `python -m tools.check_boundaries` (in `support/be`) enforces this in CI.
- **Service rule:** HRFlow and Support never read each other's database. They use `/internal/v1` calls and outbox messages. Support never creates ledger, payment or invoice records itself; it sends billing requests to Finance.
- **Never** put ticket text, connection details, file contents or tokens in logs or audit rows, and never put real client data in tests, mock-ups or the repository, which is public.
- **Tests:** `cd support/be && pip install -r requirements-dev.txt`, then `pytest` with `SUPPORT_TEST_ADMIN_URL` pointing at a throwaway PostgreSQL server (each run creates and drops its own logins and databases). `deploy/test/up.sh` starts the test stack beside production (project `hrflow-m1test`, ports `127.0.0.1:58080-58081`); never point it at `hrflow-prod`.
- **Audit:** every column of a Support table declares its audit rule (`info={"audit": Rule.X}`, `app/service/audit.py`); a column without one fails the tests. Decisions (waivers, early releases) need `audit.reason(...)`.
- **Internal calls:** every `/internal/v1` route needs a service identity (`platform_kit.service_auth`) and a line in `app/service/internal.py` `ALLOWED`; anything unlisted is refused.
- **Files:** modules store and serve files only through `app/service/files.py` (`Files.upload` / `download` / `delete`). It checks the real type and size, refuses DICOM and programs, and serves only clean files that pass the module's permission check. Never write uploads to disk yourself or use a user's file name as a path.
- **Migrations:** run as a separate step (`python -m app.migrate`, owner login). The service itself runs with a login that cannot change the schema and never migrates at start.
- **Status:** M2 stories update `implementation-status.md` in their own pull request. From M3 on, follow "Delivery rules for milestones" below. Only the owner sets a story to Accepted.

### Delivery rules for milestones (from M3 on)

M2 finishes under its own rules. These keep pull requests from blocking each other. The coordinator is the session the owner gives the milestone to.

- **From M10, few large stories (owner, December 31, 2026, D-095):** one pull request for each feature the owner can try, never one per technical layer, as large as it needs to stay reviewable and testable. This replaces "Base story first" and "Story size" below; the milestone's story plan says the sizes and which pull requests are High-Risk.
- **Base story first.** Each milestone starts with one story that holds what the others share: tables and migrations, message contracts, known settings. Nothing else starts until it is merged.
- **Start from `main`.** Do not stack a pull request on another open one. If a story needs unmerged work, take the next story in the plan. A plan keeps its longest chain at four stories or fewer.
- **Two builders at once;** a third only if the owner agrees. Two open pull requests never add a migration to the same service. Each builder has its own worktree.
- **Story size:** aim for 300 to 800 changed lines, without generated and lock files. Tell the owner before going far beyond 1,000. Join small neighbours that touch the same files; never join a High-Risk change with something else.
- **Do not edit `implementation-status.md` in a story's pull request.** Put the test evidence in the pull request description, under "Test evidence". The coordinator updates the page in one documents-only pull request, at the end of each working day with merges and before the milestone demo. Only the owner sets Accepted.
- **Settings** that the base story missed go into every template and compose in the same pull request, as a block of their own next to related settings, not at the end of the file.
- **Update a branch only when** it has a conflict, or `main` changed something the story uses. Do not rebase just because `main` moved.
- **Review once.** A High-Risk pull request is reviewed by a session that did not write it. After a rebase, review only what the rebase changed (`git range-diff`).
- **Merging:** merge, or turn on auto-merge if the owner allowed it, only after the review. GitHub requires the Support tests, module boundaries, test stack and secret scan on `main`. It does not yet wait for the dependency scan, image scan, page build and API client checks: read their results yourself before merging. The two scans become required before the first deployment.
- **Checkpoints:** when the stories of a checkpoint are on `main` (`docs/platform/implementation-plan.md`, section 2a), the coordinator prepares the test stack, the made-up data and at most ten steps for the owner, then records the answer in the status page. No story that builds on it starts before the answer, and only one checkpoint waits at a time.
- **Deployment comes last (D-081):** no story of M4, M7 or M11 starts before the owner accepts M10.
- **If the checks on `main` fail,** merge nothing else until it is fixed or the last merge is reverted.

## Non-Negotiables

- Apply authentication, authorization, and company/employee scope checks on the backend (`require_permission(...)`). Frontend visibility is never authorization.
- Do not expose service-account credentials, JWTs, Google Drive IDs, storage paths, signed URLs, or sensitive personal/financial data in client code, logs, errors, fixtures, or commits.
- Reuse the nearest established repository pattern before introducing a dependency, a parallel abstraction, a new persistence mechanism, or a new API convention.
- Do not silently weaken validation, authorization, idempotency, duplicate detection, audit behavior, financial controls, or workflow safeguards to make a feature pass.
- Analyze compatibility before changing an API contract, database schema or migration, financial calculation, permission meaning, workflow state, or persisted-data format.
- Keep changes scoped to the task. Do not mix unrelated refactoring, formatting churn, dependency upgrades, or generated-file changes into a feature fix.
- Maintain strict token efficiency: NEVER poll background commands or tasks in loops (`manage_task(status)`). Rely on reactive system notifications, execute single targeted tests during development, and use compact output reporters (`--reporter=line`, `-q`).
- Never commit secrets, local configuration, temporary scripts, test output, traces, screenshots, coverage artifacts, or generated files unless the repository explicitly tracks them.

## Repository Facts and Gotchas

### Singleton Clients
`SheetsClient` in `be/sheets_client.py` and `DriveClient` in `be/drive_client.py` are singleton clients. Their construction must remain thread-safe: concurrent frontend requests can otherwise receive a partially initialized instance and fail with `AttributeError`.
- Preserve the double-checked locking pattern and `_instance_lock` when modifying these clients.
- Do not replace the pattern with unsynchronized `__new__` logic.

### Google Sheets (Export Only)
Operational data lives in SQL. Google Sheets is written only by the export pipeline (`be/services/export.py`). Sheets may auto-type cell values when read back, so treat any value read from a sheet as untrusted and normalize identifiers and filenames to strings. The old `_normalize_document_record` helpers no longer exist in `be/main.py`. The dormant Sheets and dual-write repositories were removed (CLEAN-1, D-047); `compute_consumption` now lives in `be/services/insurance_consumption.py`.

### Startup and Seeding
`be/main.py` calls `init_db()` (`be/db.py`) at import time. It never alters an existing table: only a brand-new SQLite file (local development, tests) gets its tables from the models; any other database is checked against the Alembic head and an error is logged when behind. It then seeds RBAC, finance lookups, and default payroll tax settings, logging but not raising on failure. Schema changes happen only through Alembic migrations (`alembic upgrade head`; in production the deploy runs them as their own step after the backup, never the app at start, so a migration must also work with the previous release's code); `tests/test_schema_drift.py` keeps the migrations and the models in step. See `docs/project-context/rbac/technical-spec.md` for the planned change to RBAC seeding.

### Session Expiry
A session ends when Google refuses the stored refresh token, the `auth_sessions` row is revoked, or `SESSION_MAX_AGE_DAYS` pass (see D-050). The short JWT (`SESSION_ACCESS_MINUTES`) is renewed by the server on a request, so a 401 means the session is over, not that a token timed out; it is unrelated to Google service-account credentials (which auto-refresh).
- Never log, return or serialize a refresh token; it exists only encrypted in `auth_sessions.refresh_token_enc`.
- Preserve the session-expiry flow in `fe/api.js`.
- Authenticated 401 responses should trigger `forceSessionExpiredLogout()` and the `hrflow:session-expired` event before fallback reload.

### File and Document Handling
- Follow existing Google Drive storage and retrieval patterns for employee documents and the Document Hub.
- Store only repository-approved storage references; never use a publicly shareable Drive link as an authorization mechanism or bypass the backend authorization layer.
- When serving a document, authorize the current user against the associated record before streaming the stored file.

## Branches and Releases

This is the development process for every person and agent (D-090). It overrides older plans and handoffs that say a release is made from the latest `main`.

| Branch | Holds | Changes only by |
|---|---|---|
| `main` | All new work; the default base | Pull request |
| `production` | The last release, which is what users have | The Release workflow, or a hotfix pull request |

- **Everyday work:** a short-lived branch from `origin/main`, a small pull request into `main`. No long-lived feature branch and no other permanent branch.
- **Unfinished work** goes to `main` in small pieces that production users cannot see or trigger: behind a setting that is off by default (such as `PLATFORM_LINK_ENABLED`), or in a service that is not deployed. `main` must be releasable at any time. Say in the pull request what is hidden and how it is switched on.
- **Never** push to `production`, open a pull request from `main` into it, move or delete a release tag, or tag by hand.
- **Only the owner decides to release.** Never start the Release or Deploy production workflow without the owner asking for it in the current conversation; a dry run is allowed.
- **Release** (minor or major version): the Release workflow takes a tested commit of `main`, tags it and moves `production` to it. Commands: `deploy/prod/RUNBOOK.md`, "Releases and automatic deploy".

### Hotfix

For a fault in production that cannot wait for the next release. Ask the owner when it is not clear that it cannot wait.

1. Branch from production: `git fetch origin && git switch -c hotfix/<name> origin/production`. Make the smallest fix, with its test, and nothing else.
2. Open the pull request with `--base production`. Use the checks and review of its risk class; urgency does not lower them.
3. After the merge, and with the owner's go-ahead: `gh workflow run release.yml -f type=hotfix` (patch version).
4. **Merge back the same day.** The hotfix is not done before this is merged: `git switch -c merge-back/<version> origin/main && git merge --no-ff origin/production`, then a pull request into `main`, merged with **a merge commit** (`gh pr merge --merge`), never squash or rebase. The next release is refused while `main` lacks a commit of `production`.

- **The fix is already on `main`:** do steps 1 to 4 with `git cherry-pick -x <commit>` in step 1. This is the only use of cherry-picking.
- **Database change:** avoid it in a hotfix. If there is no other way, ask the owner first; it only adds, and the merge-back joins the two migration heads with `alembic merge`.
- **A release that failed or was rolled back** stays on `production`. Correct it with a hotfix.

## Engineering Workflow

Choose the lightest workflow that matches the task's risk and blast radius:

### Small Changes
Use for localized bug fixes, UI polish, copy changes, simple validation, focused tests, and mechanical cleanup:
1. Inspect the relevant code and nearest existing pattern.
2. Make the smallest correct change.
3. Run targeted checks.
4. Inspect the final diff and report results.

### Standard Changes
Use for bounded features or enhancements spanning a small number of modules:
1. Inspect relevant modules, tests, and patterns.
2. State a concise approach before editing: affected modules, data/API changes, compatibility or edge cases, and test plan.
3. Implement using the established architecture.
4. Add durable tests for changed behavior where practical, and run relevant checks.

### High-Risk Changes
Use for finance (e.g., FUX stories in `docs/finance-module/`), payroll, permissions, authentication, document storage, file retrieval, migrations, data lifecycle, workflow-state changes, or broad cross-module refactors. Follow this sequence:

1. **Feature Specification & Ingestion**: Read story specs in `docs/finance-module/` or prompt. Identify user roles, acceptance criteria, schema changes, endpoints, and UI touchpoints. Resolve material ambiguities before implementation; use established local patterns for routine implementation choices.
2. **Derive Implementation Plan**: Formulate a detailed `implementation_plan.md` covering architecture, schemas/DTOs, backend services & permissions, frontend UI & mock state, and test strategy mapped to acceptance criteria.
3. **Execute Implementation**:
   - Backend 3-tier consistency (`models/schemas` $\rightarrow$ `repositories` $\rightarrow$ `services` $\rightarrow$ `routers`).
   - Frontend: update HTML partials, scripts, and mock handlers.
   - **MANDATORY**: Run `npm run build` in `fe/` whenever any frontend files are touched before running UI tests.
4. **Verification & Test Suite Augmentation**: Write durable tests (in `be/tests/` and `fe/tests/ui/`) for all acceptance criteria.
   - **Token-Efficient Verification Protocol**:
     - **Zero Polling Loops**: NEVER poll `manage_task(status)` or loop in shell checks waiting for running background commands. Each polling step resends the entire conversation context window (often 50k–150k+ tokens), consuming massive credit quotas within minutes. Launch commands with adequate `WaitMsBeforeAsync` or let background tasks run and stop calling tools—the reactive system automatically wakes up on task completion.
     - **Targeted First**: During implementation and debugging, run ONLY the single test or spec file directly addressing the change (e.g., `pytest be/tests/test_specific.py -q` or `npx playwright test tests/ui/specific.spec.js --reporter=line`).
      - **Compact Output & Scoped Diffs**: Use concise reporters (`--reporter=line` for Playwright, `-q` or `--tb=short` for `pytest`). NEVER run bare `git diff` or verbose command outputs that dump thousands of lines of code/logs into context—always use compact summaries (`git diff --stat`, `git log --oneline -n <N>`) or scope to specific single files.
      - **Direct Commands (No Exploratory Churn)**: For operational tasks (merges, pulls, branch checkouts, status checks), execute the direct command immediately rather than chaining 10+ exploratory inspection calls.
      - **Full suites run on GitHub, not on this computer** (owner, December 30, 2026): locally run only the tests for what you changed, plus lint, type check and build where relevant. Do not run the whole backend, page or UI suite locally; CI runs them on the pull request. Never merge while a check is failing or pending. When a full local run is really needed (CI unavailable, or a failure you cannot reproduce otherwise), use `cd be && python -m pytest tests -q -n 12`, one full suite at a time.
      - **Session Freshness**: Start a new chat session once a major feature/test cycle is completed before starting merges or subsequent tasks, preventing cumulative context window bloat (50k–150k+ tokens per step).
5. **Clean Teardown & Delivery**: Inspect `git status` and `git diff --stat` for zero scratch/temporary artifacts, stage cleanly, and commit with descriptive messages (`FUX-XXX`).

## Frontend and Mock Mode

- For features supported in mock mode, update `FinanceMockState` and `FinanceApi` in `fe/finance-api.js` so mock mode reproduces the user-visible states, transitions, validations, and error scenarios needed for deterministic UI testing (`?mock=admin` or `?mock=employee`).
- Do not claim mock mode validates backend-only behavior such as real authorization, Google Drive streaming, persistence, concurrency, or server-side data integrity; cover those with backend/integration tests.
- Preserve element IDs, layout structures, and semantic CSS tokens.
- **Finance styling (D-027):** Finance pages and dialogs style through the `.fv` scope in `fe/src/styles/modules/finance-v2.css` with tokens from `tokens.css` and the `FinanceUI` helpers in `finance-core.js`. No colour literals in Finance JS, partials or `finance-v2.css` (run `npm run lint:finance-tokens` in `fe/`); do not restyle the global `.btn`, `.badge`, `.card` or `.filter-tab`. Playwright runs against the built `fe/dist`, so run `npm run build` before any UI spec.

### UI Rules for Agents (apply everywhere, not only Finance)

`fe/src/styles/tokens.css` is the design source of truth. Never invent a colour, size, radius or shadow.

- **Colours:** use tokens (`var(--danger)`, `--success`, `--warning`, `--accent`, `--ink-*`, `--fv-*`, `--id-*`). No hex/rgb literals in CSS (outside `tokens.css`), JS or partials; for tints use `color-mix(in srgb, var(--token) N%, transparent)`. Canvas charts cannot use `var()`: read tokens with `getComputedStyle` at draw time (see `chartColors()` in `charts.js`).
- **Reuse before you build:** buttons `btn` / `btn-fill` / `btn-outline` / `btn-success` / `btn-warning` / `btn-danger-outline`; callouts `.fv-callout`; alerts `.alert-box` (dialogs, icon + message) and `.alert` (strips) with `alert-warning|danger|success|info`; pills `badge-pill pill-*`; tables `.fv-table`; dialogs `.fv-dialog`; filters `.fv-pill`; selects `data-hv-dropdown`; file uploads `data-hv-file`; helpers in `FinanceUI`. Do not hand-build a lookalike with inline styles.
- **No new inline `style=""`** in partials except `display:none` toggles. Put repeated styling in a class (`shared-utilities.css` for small shared ones, the module CSS for component styles). `npm run lint:token-drift` fails when a partial gains inline styles or a file gains colour literals; lower the baseline with `-- --update` only after removing drift, never to admit new drift.
- **Dates:** native `<input type="date">` is styled by its container; do not build a custom date picker.
- **File uploads (one control, everywhere):** every upload is `<input type="file" id="..." data-hv-file accept="...">`. `fe/public/js/file-input.js` turns it into the drop zone (click, keyboard, drag and drop, file card with remove, type and size checks) styled by `.hv-file` in `shared-utilities.css`. Options are attributes: `data-hv-hint`, `data-hv-title`, `data-hv-max-mb`, `data-hv-size="compact"`, `data-hv-card="off"`. Read the file from `input.files` in your `change` handler and do not re-check type or size there. Never hand-build a drop zone, handle `dataTransfer.files`, style the native file button, or add a one-off upload look; to change the look or behaviour, change the component so every screen follows. A hidden input opened by a button (no visible zone) is marked `data-hv-file-trigger`. `npm run lint:file-uploads` enforces this and runs in CI.
- **Page layout (both apps, and Contracts and Support Desk):** pages use the full width; no centred `max-w-*` page column. The top bar's title names the page, so do not repeat it as a heading in the page; add a second heading only when it says something more (a record's name, what a list holds). Actions sit in a toolbar above the table, as on Employees. The account menu looks the same in every app.
- **Lists and tables:** filters and search look and sit as on HRFlow's Employees page; the search box is small and shares the toolbar line with the buttons, never its own line. No "View" button in a table row: clicking the name (first column) opens the record.
- **Check your change:** run `npm run build`, `npm run lint:finance-tokens`, `npm run lint:token-drift`, `npm run lint:file-uploads`, and the specs for the screens you touched, in light and dark. For a styling refactor, compare computed styles of every element before and after and confirm zero real differences. `fe/tests/ui/style-baseline.spec.js` guards the computed styles of shared components; if it fails on a change you did not intend, fix the change, and only when the restyle is intentional regenerate with `UPDATE_STYLE_BASELINE=1` and let the baseline diff show in the PR.

## Playwright UI Testing Instructions

The repository has a comprehensive Playwright test suite in `fe/tests/ui/` configured via `fe/playwright.config.js`.

### How to Run Tests Efficiently
From the `fe/` directory (or with `npx` inside `fe/`):

```powershell
# Run a specific spec file with compact output (fastest and token-efficient):
npx playwright test tests/ui/finance-bill-repository.spec.js --reporter=line

# Run a specific test by title match:
npx playwright test tests/ui/finance-bill-repository.spec.js -g "paperclip attachment action" --reporter=line

# Run multiple related regression specs (final verification only):
npx playwright test tests/ui/finance-bills-inbox.spec.js tests/ui/finance-bills-approval.spec.js --reporter=line

# Run headed mode (for visual inspection when needed):
npx playwright test tests/ui/finance-bill-repository.spec.js --headed
```

### UI Testing Conventions & Gotchas
- **Deterministic Mock Mode**:
  ```javascript
  await page.goto('/?mock=admin');
  await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
  ```
- **Console & Page Error Monitoring**:
  ```javascript
  page.on('console', (msg) => console.log('BROWSER CONSOLE:', msg.text()));
  page.on('pageerror', (err) => console.error('BROWSER ERROR:', err));
  ```
- **Z-Index & Modal Stacking**:
  - Overlays have distinct stacking contexts: Detail drawer (`1050`), Document preview modal (`2000`), Safe confirmation modal (`9999`).
  - When testing nested modals (e.g. previewing an attachment from inside a drawer), ensure the top modal is closed before interacting with the underlying modal/drawer to avoid pointer-intercept errors.
- **Robust Scoped Selectors**:
  - Prefer explicit IDs (`#financeBillAttachmentFilter`, `#billModalSaveBtn`).
  - Use scoped row lookups:
    ```javascript
    const billRow = page.locator('#financeBillsTableBody tr:has-text("BILL-2026-003")');
    await billRow.locator('.btn-bill-attachment').click();
    ```
- **Clean Modal Teardown**:
  - Always close opened modals and drawers within the test so active overlay state cannot leak to subsequent tests.

## Git and Delivery

- Inspect `git status` and the final `git diff`; ensure no temporary, scratch, generated, or test-output files are included.
- Stage only relevant source, documentation, and test files.
- Use a descriptive commit message explaining what changed and why; include a story identifier such as `FUX-XXX` when applicable.
- The target branch is `main`, or `production` for a hotfix. See "Branches and Releases".
- Once implementation passes all checks, automatically stage relevant files, commit with a descriptive message (including story ID where applicable), and push to your own branch without waiting for a separate prompt. This never includes a release.
- For large files or reconstructed patches, read back the resulting content or inspect the diff before and after committing.

## Definition of Done

Before declaring a task complete:
- Confirm implementation satisfies all accepted scope and acceptance criteria.
- Inspect `git diff` and verify only intended files changed (verify no placeholder content).
- Run the relevant build (`npm run build`) and applicable backend/unit/integration/UI tests for the touched area.
- Add or update permanent tests for changed behavior.
- Cleanly stage, commit, and push changes to the active branch.
- Report: summary of changes, test commands run and results, any limitations, and unresolved assumptions.

## Maintaining This Guide

- Update this file when a durable, repeated rule, architectural decision, recurring failure mode, or command changes.
- Do not add transient branch status, one-off task plans, lengthy historical narrative, or completed migration checklists here.
- Put detailed design rationale in `docs/project-context/` (architecture, decision log, roadmap, open questions) or ADR-style documents; link to them from this file when relevant.
- Keep instructions imperative, specific, and verifiable.
