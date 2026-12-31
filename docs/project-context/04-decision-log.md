# HRFlow Decision Log

**Status:** Draft — needs owner review  
**Last verified against:** `feature/rbac` at `c236b00cb6fea09cb3474cb8d5fbda66eb23135e` (equal to `main`)  
**Last updated:** October 18, 2026  
**Branch note:** D-011 to D-013 and the D-008/D-009/D-010 amendments were added on `feature/rbac` (base `c236b00`) and accepted by the owner on October 1, 2026. They are not part of `main` until the branch is merged. The bullet tagged **[Pending owner OK]** (startup seeding) was found during the October 1, 2026 code reconciliation, after that approval, and is not yet accepted.  
**Authority:** Owner-approved decisions, reconciled against repository context documents  

---

## How to Use This Log

This document records durable product and architectural decisions approved by the repository owner to guide future implementation and planning:

- **Scope:** Captures durable accounting, policy, and workflow decisions; does not replicate detailed schemas, API catalogs, or bug fixes.
- **Operational Reality vs. Intent:** Active code, migrations, and automated tests on `main` remain the operational source of truth. An accepted decision records approved product intent, not proof that the feature is fully implemented in the current codebase.
- **Status Lifecycle:** Entries are marked `Accepted` (active policy), `Superseded` (replaced by a newer decision), or `Needs review` (requires owner re-confirmation).
- **Maintenance:** Append new decisions sequentially using IDs starting at `D-001`. Do not overwrite historical entries; document changes by citing what they supersede.

---

## Decisions

### D-001 — Payroll Statutory-Calculation Boundary
- **Status:** Accepted  
- **Decision:**
  - HRFlow is a net-payment preparation and payroll-execution workflow, not an authoritative gross-to-net calculator for Egyptian tax or social insurance.
  - Official government portals (including EETAX where applicable) are authoritative for payroll-related statutory liabilities.
  - Internal HRFlow statutory calculations, if present, are estimates or planning aids only and must not be represented as official payable obligations.
- **Rationale:** Statutory rules are volatile, and external government portal formulas can produce results that differ from internal estimates.
- **Implementation Implications:**
  - Preserve a clear distinction between *internal estimate*, *portal-confirmed liability*, *actual paid amount*, and *variance*.
  - Do not present estimates as final legal/statutory results.
- **Evidence / Reference:**
  - Owner-approved Project discussion (September 15, 2026).
  - *Implementation Status:* Requires repository verification.

### D-002 — Actual Statutory-Payment Reconciliation
- **Status:** Accepted  
- **Decision:**
  - Record statutory obligations and their actual payments separately from payroll estimates.
  - Support adjustment and reconciliation for portal-calculation variance, actual payment variance, and payment fees.
- **Rationale:** Actual government payment receipts frequently differ from preliminary internal payroll estimates.
- **Implementation Implications:**
  - Financial records require traceability from obligation to actual payment evidence.
  - Do not lock a preliminary estimate as an immutable payable amount.
- **Evidence / Reference:**
  - Owner-approved Project discussions (September 15–17, 2026).
  - *Implementation Status:* Requires repository verification.

### D-003 — Salary-Component Carry-Forward
- **Status:** Accepted  
- **Decision:**
  - Salary components entered during employee creation must carry into compensation review without requiring the user to re-enter those same values.
  - A subsequent compensation-review step may permit confirmation or change.
- **Rationale:** Avoid duplicate data entry while maintaining a controlled review point.
- **Implementation Implications:**
  - Employee setup and compensation-review flows must preserve existing salary-component values as defaults, while allowing authorized review or amendment.
  - The specific data mapping and UI flow remain implementation details.
- **Evidence / Reference:**
  - Owner-approved payroll design context (September 2026).
  - *Implementation Status:* Requires repository verification.

### D-004 — Monthly Variable Compensation in One Payroll Flow
- **Status:** Accepted  
- **Decision:**
  - Bonus and commission are optional, dynamic monthly payroll components.
  - A payroll cycle must support adding them during the normal operational flow, without forcing a user to save a draft and return through a separate edit sequence solely to add variable items.
- **Rationale:** Monthly compensation varies, and payroll operations must remain efficient.
- **Implementation Implications:**
  - The payroll experience must accept optional monthly bonus and commission values within the normal payroll cycle.
  - The specific UI controls, save behavior, and recalculation mechanism remain implementation details.
- **Evidence / Reference:**
  - Owner-approved payroll design context (September 2026).
  - *Implementation Status:* Requires repository verification.

### D-005 — Optional Payment-Rail Execution
- **Status:** Accepted  
- **Decision:**
  - HRFlow supports internal and external payroll processing, but is not inherently a bank-transfer engine.
  - Transfer execution must be optional/configurable and disabled unless explicitly enabled.
- **Rationale:** Separate payroll preparation, approval, and recordkeeping from external payment rail integration.
- **Implementation Implications:**
  - Payroll lifecycle design must support operation without a direct external bank-transfer integration.
  - Any ledger, payment-record, or transfer-integration behavior must be verified and specified separately.
- **Evidence / Reference:**
  - Owner-approved payroll design context (September 2026).
  - *Implementation Status:* Requires repository verification.

### D-006 — Missing Employee Bank Details Are a Warning
- **Status:** Accepted  
- **Decision:**
  - In external payroll, missing employee bank-account information is a critical, highly visible warning.
  - It must not block payroll preparation or processing by itself.
- **Rationale:** Operations need to continue while payroll staff can resolve disbursement risk.
- **Implementation Implications:**
  - The payroll workflow must make missing bank details clearly visible to authorized operators while preserving the decision’s non-blocking rule.
  - The warning presentation and exact lifecycle behavior remain implementation details.
- **Evidence / Reference:**
  - Owner-approved payroll design context (September 2026).
  - *Implementation Status:* Requires repository verification.

### D-007 — Payroll Export Row Shape
- **Status:** Accepted  
- **Decision:**
  - Final payroll CSV/Excel export must emit one row per employee.
  - That employee’s relevant payroll components must appear on the same row.
- **Rationale:** Supports practical downstream review, handoff, and operational processing.
- **Implementation Implications:**
  - Payroll export design must preserve a single employee-level record per row, with applicable payroll components represented in that row.
  - Column order, file format options, and export implementation remain separate specifications.
- **Evidence / Reference:**
  - Owner-approved payroll design context (September 2026).
  - *Implementation Status:* Requires repository verification.

### D-008 — Payroll UI Redesign: Screen 6 Statutory Linkage, Permission Scope, and Screen-to-Lifecycle Mapping
- **Status:** Accepted  
- **Decision:**
  - The payroll UI journey redesign (six-screen sequence) links its Screen 6 (Statutory Payments) to the existing statutory-obligations module via **Option (b)**: a frontend-only call to the existing manual `POST /api/finance/statutory-obligations` endpoint, prefilled from the payroll run's SI/tax snapshot totals (`total_social_insurance_egp`, `total_employee_tax_egp`). No backend lifecycle change to `finalize_run()` or the statutory obligations state machine.
  - Traceability from a created statutory obligation back to its originating payroll run is achieved by tagging the obligation's `notes` field with a structured marker (e.g., `payroll_run_id:{id}`) at creation time, since `StatutoryObligationCreate` has no formal `payroll_run_id` field.
  - Two new RBAC permission keys are introduced: `finance.statutory.read` and `finance.statutory.write`, distinct from both `finance.payroll.*` (Screens 1–5) and `finance.bill.*` (the existing statutory-obligations router's current guards).
  - For the current testing phase, both new keys are granted explicitly to the `system_admin` role via role-permission rows, in addition to the implicit wildcard (`*`) grant `system_admin` already receives.
  - The new `finance.statutory.*` keys gate the **frontend** Screen 6 UI only. The **backend** statutory-obligations endpoints Screen 6 calls continue to enforce their existing `finance.bill.read`/`finance.bill.write` guards, unchanged. This is an accepted, documented gap: a future non-admin role granted only `finance.statutory.write` would pass the Screen 6 frontend gate but receive a 403 from the backend call, since it would lack `finance.bill.write`. This gap must be resolved (either by granting both key sets together, or by widening the backend guard) before any non-admin role is ever assigned `finance.statutory.write`. It is not a concern while only `system_admin` holds these permissions.
  - Definition and management of custom roles built from individual permission groups (which would allow assigning `finance.statutory.*` independently of `finance.bill.*`/`finance.payroll.*`) is explicitly deferred to a future initiative.
  - The six UI screens map onto the real backend payroll lifecycle (`draft → submitted → approved → finalized → paid/partially_paid`) as follows: Screen 1 (Initiation) operates on a preview only; Screen 2 (Approve) persists the run as `draft`, then transitions `draft → submitted → approved`; the transition into Screen 3 (Processing) triggers `finalize_run` (`approved → finalized`); Screen 4 (Payment Preview) is read-only against the `finalized` run; Screen 5 (Payment Confirmation) triggers disbursement (`finalized → paid`/`partially_paid`); Screen 6 (Statutory Payments) operates on the statutory-obligations module independently of payroll run status.
- **Rationale:**
  - Option (b) preserves the redesign's frontend-only premise and avoids reversing the existing, deliberate code comment in `finalize_run()` stating that finalization does not create statutory obligations under the current net-payment runner.
  - Keeping SI/tax figures as obligations only when manually recorded (rather than auto-accrued at finalize) is consistent with D-001 and D-002: HRFlow's internal SI/tax figures are estimates, and government-portal-confirmed liabilities are recorded and reconciled separately.
  - Splitting `finance.statutory.*` from `finance.bill.*` avoids conflating "manage vendor bills" with "manage payroll-linked statutory obligations," which are distinct operational concerns even though they currently share a backend router and guard.
  - Frontend-only enforcement of the new keys for now is proportionate to the current single-admin-role reality of the system and avoids a backend change that was not requested for this redesign; the gap is explicitly documented rather than silently accepted.
- **Implementation Implications:**
  - `be/core/rbac_seed.py`: add `finance.statutory.read` and `finance.statutory.write` to `SEED_PERMISSIONS`, and add explicit `system_admin` role-permission rows for both.
  - Screen 6 calls existing `FinanceStatutoryApi.createStatutoryObligation` (`POST /api/finance/statutory-obligations`) prefilled from run totals with `notes` tagged with `payroll_run_id:{id}` and variance, and optionally `settleStatutoryObligation` (`/settle`) for remittance.
  - No changes to `be/finance/routers/statutory.py`'s existing `finance.bill.read`/`finance.bill.write` guards.
  - No changes to `be/finance/services/payroll_service.py`'s lifecycle guards beyond the six-screen redesign calling `finalize_run` at the confirmed screen boundary above.
- **Evidence / Reference:**
  - Owner-approved Project discussion (September 25, 2026), payroll UI journey redesign planning thread.
  - Verified against `feature/payroll-deductions` branch code: `be/finance/routers/payroll.py`, `be/finance/routers/statutory.py`, `be/finance/services/payroll_service.py`, `be/core/permissions.py`, `be/core/rbac_seed.py`, `be/finance/schemas.py`, `fe/api/finance/payroll-api.js`, `fe/api/finance/statutory-api.js`, `fe/public/js/finance-payroll.js`.
  - *Implementation Status:* Implemented in code as of the October 1, 2026 reconciliation: Screen 6 creates statutory obligations with the `payroll_run_id:{id}` note tag and gates on `finance.statutory.write` in `fe/public/js/finance-payroll.js`; the backend statutory routes still enforce `finance.bill.*` until RBAC slice 4. The remaining screen-to-lifecycle mapping was not re-audited.
- **Amendment (accepted via D-011, October 1, 2026):**
  - The accepted frontend/backend gap is closed: the six statutory-obligation routes move to `finance.statutory.read` and `finance.statutory.write`.
  - Financial-Admin receives `finance.statutory.*`, which satisfies this decision's condition for assigning it to a non-admin role.
  - The deferral of custom roles ends: roles are defined by D-011.
  - Unchanged: Screen 6 linkage via the manual statutory-obligations endpoint, the `payroll_run_id:{id}` note tag, and the six-screen-to-lifecycle mapping.

### D-009 — Payroll Income Tax Calculation, Effective-Dated Persistence, and NET Basis Solver
- **Status:** Accepted
- **Decision:**
  - **Scope:** Income tax applies strictly to internal salary lines (`component_type="internal_usd_cash"`). External lines (`external_usd`) are never taxed and do not require tax settings to exist.
  - **Calculation Authority:** Implements the owner's Egyptian income tax formula verbatim from the Excel model, preserving exact inclusive thresholds, tax jumps, unrounded Decimal arithmetic, and monthly tax rounded with `ROUND_HALF_UP` to 0.01 EGP.
  - **Social Insurance Integration:** For insured employees, employee SI is deducted from gross before annualization (`ANNUAL_TAXED = (taxable gross - employee SI) x 12 - TAX_LIMIT_P`). For uninsured employees, SI = 0.
  - **Variable Compensation:** Bonuses and commissions are added to taxable gross after recurring gross determination and taxed forward; they do not feed or alter the recurring NET basis solver target.
  - **NET Basis Solver:** Inverts the bracket function for target net $N$, limit $L$, and employee SI $S$ across ascending tax bands (`Y = (12N - L - r*b + F) / (1 - r)`). Accepts the first band where $Y$ lies within the band (lowest valid gross rule). Self-checks that forward tax calculation on derived gross matches target net within 0.01 EGP.
  - **Effective-Dated Persistence:** Settings (`tax_limit_p_egp` and brackets JSON) are persisted in `finance_payroll_tax_settings` table (Alembic migration `0023_payroll_income_tax_settings`). `effective_from` must be the first of a calendar month (`YYYY-MM-01`). A payroll run resolves the newest settings record with `effective_from` on or before the period start date.
  - **Blocking Safeguard:** If any internal salary line exists and no tax settings record is resolved for the period, the calculation emits the blocking exception `MISSING_TAX_SETTINGS`, which blocks run approval.
  - **Snapshot Immutability:** Persisted runs store `tax_settings_version_id` on the run and line-level snapshots (`taxable_gross_egp`, `tax_employee_si_egp`, `annual_taxed_salary_egp`, `annual_tax_egp`, `tax_settings_version_id`). Persisted runs are never silently recalculated when new tax settings are created.
  - **RBAC Governance:** New permission keys `finance.payroll_tax.read` and `finance.payroll_tax.write` restricted to `system_admin`.
- **Rationale:**
  - Egyptian income tax is mandatory for internal payroll cash flows. Applying the owner's exact formula preserves parity with existing manual spreadsheets while enforcing auditability, effective-dating, and immutability.
- **Evidence / Reference:**
  - Owner-approved Project discussion (September 29, 2026), `docs/payroll/12-payroll-income-tax-calculation-spec.md`.
  - Implemented in `be/finance/services/payroll_calculation_helper.py`, `be/finance/services/payroll_service.py`, `be/finance/models.py`, `be/finance/routers/payroll.py`, `be/migrations/versions/0023_payroll_income_tax_settings.py`, and verified in `be/tests/test_payroll_income_tax.py`.
- **Amendment (accepted via D-011, October 1, 2026):**
  - "Restricted to `system_admin`" becomes "granted to Super-Admin and Financial-Admin". All other content is unchanged.
- **Code reconciliation (October 1, 2026):** `init_db()` seeds default tax settings (effective 2026-01-01) at startup when none exist, so `MISSING_TAX_SETTINGS` applies to periods before the earliest settings record or if seeding failed. The rest was confirmed present: migration `0023`, `finance.payroll_tax.*` keys, and the `/api/finance/payroll/tax-settings` routes.

### D-010 — Admin Dual-Rail Navigation Redesign and Payroll Module Separation (N-1–N-10)
- **Status:** Accepted
- **Decision:**
  - **Dual-Rail Shell:** The single 22-item scrollable admin sidebar is replaced by a dual-rail navigation structure consisting of a slim 64px module rail and a 232px collapsible contextual page panel. The Employee portal sidebar remains completely untouched (N-1, N-2).
  - **Module Rail:** Features HR, Finance, and Payroll as top-level navigation modules (N-3). The rail remains permanently visible; only the contextual page panel collapses.
  - **Finance Simplification:** The Finance panel is organized into 6 primary domain pages: Overview, Sales, Spend, Banking, Reports & Export, and Finance Settings (N-4). Nested child rows (Invoices, Bills, Subscriptions, Statutory, Bank Accounts) are removed from the sidebar (N-4/N-5).
  - **Unified Spend Sub-Navigation:** In-page tabs carry sub-domain detail. A unified 4-button Spend sub-navigation bar (`Vendor Bills`, `Vendors`, `Subscriptions`, `Statutory`) is embedded across all three Spend pages (`a-finance-bills`, `a-finance-subscriptions`, `a-finance-statutory`) with identical labels, order, and bidirectional routing (N-5).
  - **Payroll Separation (N-10):** Payroll is separated from `#adminFinanceNavGroup` into its own top-level module rail entry (`data-module="payroll"`), with a dedicated panel (`#adminPayrollNavGroup`) containing Payroll Runs and Payroll Settings. This supersedes Story 1.1 Acceptance Criteria 1 ('7 finance domains in sidebar') by validating 6 domains in the Finance panel while Payroll is independently reachable via its own module rail with Runs and Settings.
  - **Terminology Renames:** HR page "Invoices" is renamed **Salary Payment Docs** (label, title, topbar, command palette) to prevent confusion with Finance Sales Invoices (N-6). Finance Settings is labeled **Finance Settings** (N-7).
  - **Independent State Persistence:** Admin panel collapsed/expanded state is persisted under its own key `hrflow.admin.navPanelCollapsed`. The Employee portal's collapse key (`hrflow-sidebar-collapsed`) is preserved independently without cross-portal sync (N-8).
  - **Active State & Backward Compatibility:** Legacy child routes (`a-finance-invoices`, `a-finance-bills`, etc.) and programmatic attention links resolve cleanly through `financeParentMap`, activating the corresponding parent item and view with single highlighting (no double-highlighting).
  - **Gated Module Access:** Permissions remain unchanged; module rail visibility for Finance and Payroll reuses existing role/permission checks (`AdminNav.canSeeModule`) without modifying backend RBAC (N-9).
- **Rationale:**
  - Solves cognitive overload and excessive scrolling caused by the legacy 22-item flat navigation list while maintaining 100% backward compatibility for all existing tests, deep-linking, and legacy section routes.
- **Evidence / Reference:**
  - Implementation plan: `docs/ui-design/dual-rail-navigation-plan-v2.md`.
  - Visual reference: `docs/ui-design/hrflow-dual-rail-design.html`.
  - Branch `ui/dual-rail-nav`, commit `c5b6b67`. Verified across 252 tests with 0 regressions.
  - *Implementation Status:* Complete.
- **Amendment (accepted via D-011, October 1, 2026):**
  - N-9 is superseded for visibility rules: module visibility becomes permission-derived per module, and a Super-Admin-only System module is added. All other content is unchanged.


### D-011 — RBAC Role Model: Permission-Based Roles, Code-Defined Catalog, Seeded Roles

- **Status:** Accepted (owner approval, October 1, 2026; implemented; merged to `main` from branch `feature/rbac`)
- **Decision:**
  - **Single authority. [Agreed]** RBAC (`roles`, `role_permissions`, `user_roles`) is the sole authorization authority. The legacy `users.role` string, the `role` claim in the session token, and the `*` wildcard are retired. This is a long-term direction delivered in slices; legacy paths stay until each consumer is migrated.
  - **Permissions are code. [Agreed]** Permission keys are defined in a code catalog with the format `<module>.<resource>.<action>`. Roles are database rows composed from catalog keys. There are no prefix wildcards.
  - **Implication rule. [Agreed]** Write implies read. Action keys such as `approve`, `pay`, `prepare`, `reveal`, `manage` and `verify` imply read of the same resource and never imply another action. Implication is declared per key in the catalog, enforced in the role editor, and re-validated on the server when a role is saved. Role rows are stored closed under implication.
  - **Maker / authorizer. [Agreed]** Payroll's single `finance.payroll.write` is split into `finance.payroll.prepare`, `finance.payroll.approve` and `finance.payroll.pay` (approve and pay are separate keys). Only the Super-Admin role holds all three. Payroll already enforces at runtime that the user who submitted a run cannot approve it (`approve_run`; bypassed by env `ENFORCE_MAKER_CHECKER=false` or by the `allow_self_approval` query parameter, which any `finance.payroll.write` holder can pass today); that check stays. **[Approved October 2, 2026; resolves Q-013]** After the split, `allow_self_approval` is honored only for a caller who holds both `finance.payroll.prepare` and `finance.payroll.approve`, which only Super-Admin does by default.
  - **Initial roles. [Agreed]** Five seeded roles: **Super-Admin**, **HR-Admin**, **Financial-Admin**, **Payroll-Maker**, **Employee** (grants in `rbac/permission-matrix.md`).
    - Super-Admin: locked by a flag; cannot be edited, renamed or deleted by anyone, including a Super-Admin.
    - The other four are editable by Super-Admin and are created once by the seed and never overwritten afterwards.
    - Only Super-Admin may create, edit or delete roles and assign them.
  - **`system.*` keys. [Agreed]** `system.users.manage`, `system.roles.manage` and `system.audit.read` are held only by the locked Super-Admin role and cannot be assigned to any other role.
  - **Composition. [Agreed]** Union of roles only. No deny rules, no role inheritance.
  - **Scope. [Agreed]** Data scope follows the keys: `self.*` means own records, `hr.*` means all records, and a user holding both sees all. Shared endpoints stop deciding scope from `role == "admin"`. Company-wide resources (company documents) carry no employee scope.
  - **Role contents. [Agreed]**
    - HR-Admin: full HR including salaries, employee bank details and salary payment documents; no finance or payroll.
    - Financial-Admin: all finance and payroll including `finance.statutory.*` and `finance.payroll_tax.*`; can approve and pay payroll but not prepare it.
    - Payroll-Maker: prepare only.
    - Employee: own records, plus submitting requests, vacations and claims.
    - New `self.*` keys are created for vacations, claims, bank details and documents ("do it properly").
  - **Super-Admin completeness. [Approved]** Super-Admin's effective permissions are the full catalog, computed at resolution time, so a newly added key can never be missing for Super-Admin. Its `role_permissions` rows are kept in sync by the seed for display.
  - **Catalog sync. [Approved; resolves Q-010]** An idempotent catalog sync inserts missing keys and never removes or re-grants keys on editable roles. It runs at application start through the existing `init_db()` startup path (permission rows and Super-Admin rows only). New keys are granted to editable roles only through migrations that carry a frozen key list.
  - **Startup seeding. [Pending owner OK]** Verified in code: `seed_rbac` runs on every start, re-grants all keys to `system_admin`, and re-links users to roles from the legacy `users.role`. The re-link would undo role changes made on the Users page, so it is removed; role assignment is owned only by the access service and the migration. Seeding and sync errors are logged and fail startup instead of being swallowed by `except Exception: pass`.
  - **Guard clean-up. [Approved]** (a) The `finance.vendor.write` alias that lets a vendor-writer manage and verify payment instructions is removed. (b) The finance activity timeline gets per-entity read guards. (c) Feature-flag and observability GETs get a new `finance.settings.read`. (d) The `finance.adjustment.manage` check reads resolved permissions instead of the session payload. (e) A coverage test fails any route that has neither a permission guard nor an explicit public/authenticated allow-list entry.
- **Rationale:**
  - The schema already models a role as a set of permissions. What is missing is a single authority (today a legacy admin string and a name-matched wildcard run alongside RBAC), role and user management, and guards on the 31 `require_admin` route registrations in the HR routers.
  - Splitting payroll keys gives the maker/authorizer control the owner wants while letting the Super-Admin keep both for a small team.
  - Keeping roles few and Super-Admin-defined avoids a complex permission matrix and corner cases (owner's stated goal).
- **Implementation Implications:**
  - New code module for the catalog and role seeds; new Alembic migration(s) for role columns; `core/permissions.py` rewrite; scope helpers in `be/deps.py` rewritten; all HR routers moved off `require_admin`.
  - Test fixtures that mint session tokens with the legacy role must be reworked.
  - Frontend `SessionInfo.hasPermission` and `AdminNav.canSeeModule` stop shortcutting on role strings.
  - Full detail: `rbac/technical-spec.md`, `rbac/implementation-plan.md`.
- **Evidence / Reference:** `be/core/permissions.py`, `be/core/rbac_seed.py`, `be/core/rbac_models.py`, `be/db.py` (`init_db`), `be/deps.py`, `be/auth.py`, `be/finance/services/payroll_service.py` (`approve_run`), `be/finance/routers/payroll.py`, `vendors.py`, `activity.py`, `observability.py`, `bank_accounts.py`; route inventory in `rbac/route-guard-inventory.csv` (236 route registrations).
- **Amendment (owner decision, October 3, 2026) — one assigned role per user:**
  - Supersedes the **Composition** bullet above ("Union of roles only").
  - A user holds **at most one assigned role**. Effective permissions are that role plus the derived Employee baseline when an employee is linked (for example Employee + Payroll-Maker, or Employee + Super-Admin). Still no deny rules and no role inheritance.
  - The Employee role stays editable on the Roles page but is never assigned to, or shown on, a user.
  - Whether a custom role may combine `finance.payroll.prepare` with `approve` or `pay` is left to the Super-Admin's judgment; the role editor does not block it.
  - Existing development data is not migrated: the access service replaces whatever rows a user holds with the single role the next time the role is set. No database constraint is added yet.

### D-012 — Identity Lifecycle: Users Page, External Users, Archiving, Self-Protection

- **Status:** Accepted (owner approval, October 1, 2026; implemented; merged to `main` from branch `feature/rbac`)
- **Decision:**
  - **Users page. [Agreed]** A Super-Admin-only Users page (Core domain), alongside a Roles page, in a new Super-Admin-only System area of the admin navigation. Roles are not assigned from the Employees page.
  - **One creation path. [Agreed]** An employee is created only on the Employees page; a user is provisioned for them automatically. No second creation step.
  - **Employee role is derived. [Agreed]** Any user with a linked employee record automatically receives the Employee role's permissions. It is not shown, highlighted or manually assigned. If the link disappears, so does the baseline.
  - **Assigning roles. [Agreed]** From the Users page the Super-Admin picks an existing employee or creates a new **external user** (no linked employee), which is labeled External. A user created from the Users page must be given at least one role.
  - **Always one effective role. [Agreed]** A user always has at least one effective role. For external users this means their last role cannot be revoked; they are archived instead.
  - **Deletion rule. [Agreed]** An employee whose user holds a role above the Employee baseline cannot be deleted until the Users page revokes it. Deleting a baseline-only employee also removes the linked user. *(The user-removal half is the drafter's reading of the discussion; confirm.)*
  - **Archived, not disabled. [Agreed]** There is no disable switch. External users who must be removed are **Archived**, so history is kept. The future employee equivalent is also called **Archived** (see the intake note).
  - **Archived users keep roles but have no access. [Approved mechanism]** Roles stay on the record for history. Access is blocked by an archived check at sign-in and on every authenticated request, so a still-valid session cookie stops working immediately. Whether an archived user can ever be restored is open (Q-006).
  - **Super-Admin management. [Agreed]** A Super-Admin can add other Super-Admins and can remove (revoke or archive) other Super-Admins, for example when one leaves the company.
  - **Self-protection. [Agreed]** No user can delete, archive or revoke the access of their own account, whatever their role (examples: an HR-Admin deleting their own employee record; a Super-Admin archiving themselves; a Super-Admin revoking their own Super-Admin role). The last active Super-Admin cannot be revoked, archived or deleted.
  - **One rules owner. [Approved]** All lifecycle rules live in one Core access service. HR calls it when creating and deleting employees; the HR repository stops writing the users table directly.
- **Rationale:**
  - Avoids duplicate user creation, supports non-employee users (for example an external accountant), keeps history, and gives a guarantee that departed people cannot return through an old session.
  - HR owns employees and Core owns authentication and RBAC (doc 02 §3); a single access service keeps that boundary instead of letting two routers each enforce part of the rules.
- **Implementation Implications:**
  - New `users` columns for archive state and external-user name; an access service; roles and users APIs; two new frontend pages and navigation entries; a per-request database check in `get_current_user`.
  - Today employee creation inserts a `users` row with the legacy role and no `user_roles` row; employee deletion deletes only the employee, leaving the `users` row in place (read from code, not executed). Both change.
- **Evidence / Reference:** `be/routers/employees.py`, `be/repositories/sql/employees.py` (`create`, `delete`), `be/models_db.py` (`UserDB`), `be/repositories/sql/auth.py`.
- **Amendment (owner decision, October 3, 2026) — one assigned role per user:**
  - **Assigning roles:** a user created from the Users page (external user) must be given **exactly one** role, replacing "at least one role".
  - **Always one effective role:** an external user's role can be changed but not cleared; to remove access the user is archived. A user with a linked employee has zero or one assigned role; zero means Employee baseline only.
  - API: `PUT /api/access/users/{id}/role` with `{role_id}` replaces `PUT /users/{id}/roles`; assigning the Employee role is rejected.

### D-013 — Sign-In Policy: Provisioned Google Accounts of Any Domain

- **Status:** Accepted (owner approval, October 1, 2026; implemented; merged to `main` from branch `feature/rbac`)
- **Decision:**
  - **Google-only. [Agreed]** Sign-in remains Google Sign-In only. No passwords or other providers.
  - **Any domain. [Agreed]** Accounts outside the company Workspace domain are allowed, so external users can sign in.
  - **Provisioned only. [Agreed]** Access requires an existing, non-archived HRFlow user matched by verified Google email. There is no self-registration.
  - **Verification kept. [Approved]** `email_verified` stays mandatory and email matching stays case-insensitive. The workspace-domain check (`ALLOWED_WORKSPACE_DOMAIN` against the Google `hd` claim) is dropped as an access gate; if retained at all it would become informational. The exact configuration change is for the spec to settle.
- **Rationale:** External users cannot be provisioned if only Workspace accounts can sign in. The user table already acts as the allow-list, and the archived check closes the remaining gap.
- **Implementation Implications:** amends `be/auth.py` (`verify_google_credential`), production configuration, and doc 02 §5 rule 2, which currently states that production mandates domain validation.
- **Evidence / Reference:** `be/auth.py`, `be/config.py`.

### D-014 — Top-Bar Account Menu, Title-Only Header and Visible Bell

- **Status:** Accepted by owner 2026-10-05; merged to `main` (branch `fix/review-ui-fixes`).
- **Decision (OD-1…OD-10):**
  - **Account menu top-right (OD-1).** Identity, the Light/Dark control and Sign out live in a top-bar account menu in both the Admin and Employee portals. The admin rail avatar and logout, the admin panel user card, and the employee sidebar user card and logout button are removed.
  - **Theme control in the menu (OD-2).** A two-option Light/Dark segmented control replaces the top-bar theme icon buttons. The login screen keeps its own toggle.
  - **Visible bell (OD-3).** The notification bell is shown in both top bars and opens a "No notifications yet" popover; no unread dot or API until notifications exist.
  - **Title only (OD-4).** The page subtitle is removed; the top bar shows the title only.
  - **Compact top bar (OD-5).** About 56 px on desktop.
  - **Avatar component (OD-6).** Non-bold initials on a soft tinted background, built so a user picture can be added later.
  - **Brand footer removed (OD-7).** The "HRFlow by Voyance Health" logo footer is removed from both sidebars.
  - **Employee portal included (OD-8).**
  - **Navigation polish (OD-9).** HR panel groups are "People" and "Benefits & records"; Salary & Raises and Salary Payment Docs have distinct icons; the active indicator sits inside the active pill.
  - **No Profile item yet (OD-10).** A "Profile" menu item ships only when a target page exists.
- **Supersedes:** `docs/UI-UX-FIX-PLAN.md` items "Notification bell: remove from both topbars" and "show title and subtitle on every page" (the "title on every page" part still holds).
- **Amends:** D-010 N-1/N-2 ("Employee portal sidebar remains completely untouched"): the Employee portal shell now receives the same top bar, account menu and bell and loses its sidebar footer. All other D-010 rules remain: the module rail stays visible, only the panel collapses, the collapse keys stay independent, and `AdminNav.canSeeModule` gating is unchanged.
- **Rationale:** One identity location that works on desktop and phone, less sidebar clutter, and a compact, elegant header.
- **Evidence / Reference:** implementation plan `docs/ui-design/topbar-account-menu-implementation-plan.md`; branch `fix/review-ui-fixes`.

### D-015 — Admin Rail Clicks Navigate to a Landing Page

- **Status:** Accepted by owner 2026-10-05; merged to `main` (branch `fix/review-ui-fixes`).
- **Decision:** Clicking an admin module rail button opens a page instead of only swapping the side panel. The landing page is the last sidebar page visited in that module during the current session, otherwise the module default: HR `a-dashboard`, Finance `a-finance-dashboard`, Payroll `a-finance-payroll-runs`, System `a-system-roles`. Clicking the current module's button leaves the page unchanged. With the mobile drawer open, the rail still only swaps the panel, because navigating closes the drawer.
- **Details:** Remembered pages are kept in memory only (never persisted) and cleared on sign-out, session expiry and session change. Pages not listed in the sidebar are remembered as their parent sidebar page (for example employee detail as Employees). Module visibility rules (`AdminNav.canSeeModule`) are unchanged.
- **Amends:** the "rail click only switches the panel" behaviour in `docs/ui-design/dual-rail-navigation-plan-v2.md`; D-010 is otherwise unchanged.
- **Rationale:** A rail click that leaves the previous page on screen under a different module's menu was a navigation glitch.

### D-016 — Vendor Bill Status Model

- **Status:** Accepted by owner, October 8, 2026. Implemented and merged to `main` (branch `feature/bills-b1-status-model`) (slice B1); plan in [../finance-module/18-bill-workflow-v2.md](../finance-module/18-bill-workflow-v2.md).
- **Decision:**
  - Eight bill statuses: Draft, Pending approval, Rejected, Approved, Scheduled, Partially paid, Paid, Void. `inbox`, `needs_coding`, `unpaid`, `ready_to_pay` and `exceptions` are removed; the `is_reviewed` flag is no longer used.
  - Overdue is a flag derived from the due date, not a status.
  - Status changes only through server actions; no form or API input sets it directly. Partially paid and Paid come only from recorded payments.
  - Void means cancelled and kept on record with a reason, excluded from every total, final. A bill with unreversed payments cannot be voided. Only drafts may be deleted.
  - Only Approved, Scheduled and Partially paid count as money owed (AP aging, cash forecast, vendor open totals). Draft, Pending approval and Rejected do not.
- **Rationale:** The old set mixed workflow queues, payment state and date facts; most moves were free edits and several statuses had no user meaning for a single operator.
- **Supersedes:** FUX-401 status queues; the status list in FUX-414 (the tab-bar control itself stays).

### D-017 — Bill Approval and Bill Permissions

- **Status:** Accepted by owner, October 8, 2026. Implemented and merged to `main` (branch `feature/bills-b1-status-model`) (slice B2).
- **Decision:**
  - New permissions `finance.bill.approve` and `finance.bill.pay`. Super admin holds them; no seeded role is granted them for now, so Financial-Admin keeps create/edit but loses approve and pay until granted.
  - Bills saved by a holder of `finance.bill.approve` are Approved immediately, marked auto-approved. Others submit for approval; the super admin approves or rejects (reason required).
  - A creator may not approve their own bill unless super admin.
  - Withdrawing a submitted bill returns it to Draft. A rejected bill is edited and resubmitted, or voided.
  - A material edit (vendor, amount, currency, lines) by a non-approver returns an Approved or Scheduled bill to Pending approval.
  - Approval fields (`approval_status`, `approved_by`, `approved_at`, `created_by`) are server-controlled and refused as input.
  - Finance users cannot record a bill as already paid; payment needs `finance.bill.pay`. Approval applies to every finance-user bill (no threshold yet).
- **Rationale:** Today self-approval is blocked even for super admin while the approval fields are writable by any bill-write user, which blocks honest use without preventing misuse.

### D-018 — Bill Payment Fields, Currency and Balance Rules

- **Status:** Accepted by owner, October 8, 2026. Implemented and merged to `main` (branch `feature/bills-b1-status-model`) (slice B3).
- **Decision:**
  - No exchange rate on bills or bill payments. The paying account must be in the bill's currency; a mismatch is an error. Currency exchange happens only through account transfers.
  - A bill payment the account balance cannot cover is an error, for every account (no overdraft). Extending the check to other outflows is a later slice.
  - Source account and payment type are separate fields, defaulting to CASH - EGP and Cash payment; payment types are limited to outgoing types that fit the account kind. Cheque payments require a cheque number.
  - The ledger row records the chosen payment type, the reference as entered (empty by default), details as entered (default vendor name), the vendor as payee and the creating user. New bills default to EGP.
  - Creating a bill as already paid is one transaction: bill, payment, balance and ledger row together or nothing.
  - The cashbook layout is a reference, not a specification.
- **Rationale:** Live data showed USD bill payments posted against an EGP account with no rate; the ledger ignored entered references and recorded every bill payment as an outgoing transfer.

### D-019 — Bill Drafts and PDF Upload

- **Status:** Accepted by owner, October 8, 2026. Implemented and merged to `main` (branch `feature/bills-b1-status-model`) (slice B4).
- **Decision:**
  - Draft holds unfinished bills; it needs a vendor or an attachment. Leaving Draft runs full validation.
  - Every PDF or photo upload creates a Draft; several files can be uploaded at once from different vendors, each becoming its own Draft with its own vendor match. Weak matches are flagged "vendor to confirm"; new vendors are suggested, never auto-created.
  - Discard draft deletes it permanently.
  - The new-bill form offers "Not paid yet / Already paid" to approvers, starting on the user's last choice, and an "Add another after saving" option.
- **Deferred:** a visual restyle of the bill screens (separate plan, shown visually before approval; decided in D-021) and bulk/historical import (separate plan; historical bills link to existing ledger transactions rather than posting payments again).

### D-020 — Banking Rules: Same-Currency Entries, Spend as Bills, Cheque Reversals

- **Status:** Accepted by owner, October 9, 2026. Implemented and merged to `main` (branch `feature/bills-b1-status-model`) (slice B6).
- **Decision:**
  - A ledger transaction is always in its account's currency. Manual entries lose the exchange-rate path; exchange happens only through FX transfers. Cash withdrawals (teller or cheque) require the cash account to have the bank account's currency.
  - Spend with a vendor or shop is recorded as a bill (one-step "Already paid" where it is already paid). Plain transactions are for bank fees, transfers, exchange, withdrawals and money in.
  - Every route that pays a bill (bill dialogs, manual transaction linked to a bill, cheque linked to a bill) goes through the settlement service with the D-017 permission and D-018 checks.
  - Undoing a cheque posts reversing entries with a reason; ledger rows are never deleted for a reversal.
- **Amendment (owner decision, October 9, 2026) — unknown or minor vendors:** spend with a shop not worth tracking is still a bill, recorded against a protected **Miscellaneous** vendor with the shop name in Details; category carries the reporting. A blank bill number is auto-assigned (`EXP-YYMM-NNNN`). A shop can be promoted to its own vendor at any time; earlier bills stay under Miscellaneous. Delivered in slices B4 and B5.
- **Rationale:** Code review on October 9, 2026 found foreign-currency manual entries reducing balances by the unconverted amount, withdrawals crediting cash accounts in the wrong currency, cheques marking bills paid without a payment record, and cheque reversals deleting ledger rows.

### D-021 — Finance Bills Visual Restyle: Direction A "Clean Table"

- **Status:** Accepted by owner, October 9, 2026. Implemented and merged to `main` (branch `feature/finance-ui-restyle-a`); plan in [../finance-module/19-finance-ui-restyle-direction-a.md](../finance-module/19-finance-ui-restyle-direction-a.md).
- **Decision:**
  - Restyle the shared Finance components (data table, status pills and flags, status filter, page header and toolbar, summary cards, dialog) with direction A "Clean Table", starting with the Bills page. Sales invoices are not restyled in this work; they get a regression check only. Three other directions (Compact Ledger, Soft Cards, Structured Workbench) were explored and not chosen.
  - FUX-414's status pill with a "Change view" panel is replaced by an always-visible status row with counts and an Overdue only control. The row wraps to a second line when narrow. This is an explicit owner override of FUX-414's "exact and only approved layout".
  - The FUX-415 global density setting stays and Regular remains the default. The three density class definitions are not changed.
  - In-page tabs and text buttons carry no icons. Icons stay in the sidebar, search box, filter button and row "more" menu.
  - Table dates keep the year. Two solid blue primary buttons (top-bar "Add transaction" and the page-level "Record bill") are accepted; the top bar is not changed.
- **Scope:** Visual only. No API, schema, permission or workflow change; D-016 to D-020 are unchanged.
- **Rationale:** Today's bill rows are 100 to 200 px tall because text wraps; direction A reaches about 53 px at Regular with the lowest review risk of the four directions explored on the "Finance Restyle: Alternative Directions" design canvas.

### D-022 — Sales Invoice Status and Safety Rules

- **Status:** Accepted by owner, October 10, 2026. Invoice rules implemented and merged to `main` (branch `feature/fin-f1-invoice-rules`) (slice F1, migration `0031_invoice_status_model`); the statutory-payment currency rule was delivered in slice F4 (no migration). Plan: [../finance-module/20-finance-review-round-2.md](../finance-module/20-finance-review-round-2.md).
- **Decision:** Invoice statuses are Draft, Sent, Partially paid, Paid, Void; overdue is a flag. Status changes only through actions. A sent invoice's customer, currency, lines, amounts, VAT and withholding rate are locked (void and reissue to correct). Void is refused while unreversed receipts exist. Receipts must use an account in the invoice's currency, with no exchange rate, and go through the settlement service. Statutory payments follow the same currency rule (F4).
  - Owner clarifications (October 10, 2026): issue date is also locked once issued; receipts use Cash payment for cash accounts and Incoming transfer for bank accounts; refusals use 409 (`invoice_locked`, `invoice_void`, `invalid_transition`, `has_unreversed_receipts`) and 400 `currency_mismatch` / `payment_type_not_allowed`.
- **Rationale:** Mirrors D-016, D-018 and D-020 for receivables; the review found partly paid invoices voidable, sent invoices editable and receipts accepted in another currency.

### D-023 — VAT on Sales Invoices

- **Status:** Accepted by owner, October 10, 2026. Implemented and merged to `main` (branch `feature/fin-f1-invoice-rules`) (slice F2, migration `0032_invoice_vat_rate`). A confirmed or remitted monthly obligation is never overwritten by regenerating the estimate (409 `obligation_confirmed`).
- **Decision:** Each invoice carries a VAT rate (default 14% for EGP, 0% otherwise). Revenue is the net amount. A user-triggered "Generate VAT estimate" creates or updates one monthly sales-tax obligation (estimated, EGP) from invoices issued that month; the portal-confirmed figure is entered through the existing confirm/adjust step (D-001, D-002). No scheduler.
- **Rationale:** The owner's EGP invoices include 14% VAT (cashbook REVENUE sheet), while HRFlow hard-codes invoice tax to 0 and reports VAT-inclusive totals as revenue.

### D-024 — Customer Withholding Tax at Invoice Preparation

- **Status:** Accepted by owner, October 10, 2026 (owner delegated the design). Implemented and merged to `main` (branch `feature/fin-f1-invoice-rules`) (slice F3, migration `0033_customer_withholding_tax`). Withheld tax on a receipt cannot exceed the invoice's expected withholding.
- **Decision:** Optional withholding rate per customer (default 0) copied to the invoice and editable while Draft. The invoice shows the amount expected to be received; a receipt plus the withheld amount settles it. Withheld amounts are recorded on the payment without a bank movement and listed in a withholding-credits report.
- **Rationale:** Customers withheld tax last year but not currently; the feature must stay invisible at rate 0.
- **Amendment (invoice form):** the rate field is no longer hidden at rate 0. The invoice form has a "Withholding tax applies" checkbox, off by default; ticking it applies the customer's default rate, or 3% when the customer has none, and the rate stays editable while Draft. Needed so historical invoices that had withholding can be entered. No backend or schema change.
- **Amendment (vendor bills, migration `0077_bill_withholding`):** a bill can carry a typed withholding amount (`finance_bills.withholding_amount`, default 0), set with a "Withholding tax applies" checkbox on the bill modal and left empty when ticked (no rate: bills have no VAT split, so there is no known base). A bill with withholding is settled by one payment of total minus withholding; the withheld part is recorded as `withheld_amount` on that payment and moves no cash. A bill's `amount_paid` is now cash plus withheld, so `total - amount_paid` stays the amount still owed in aging and vendor reports. The amount is editable until the bill has a payment. Existing and imported bills stay at 0. A quarterly Form 41 tracker action is not built: the historical cases are already remitted.

### D-025 — Payroll Paid Moves Net Pay Only; Payroll Posting Fixes

- **Status:** Accepted by owner, October 10, 2026. Resolves Q-001 (Option A). Implemented and merged to `main` (branch `feature/fin-f1-invoice-rules`) (slice F5, migration `0034_payroll_ledger_source`). Marking a run fully paid posts the net-pay rows immediately; the migration recalculates affected account balances, which lowers them by the historical net pay that was never deducted.
- **Decision:** Marking a payroll run paid moves net pay only; employer tax and social insurance are paid as statutory obligations. Payroll ledger rows are `source="payroll"` (not editable as manual entries), follow the funding account's currency and kind, update balances immediately, and are refused when funding accounts are missing (no hard-coded fallback IDs).
- **Rationale:** Matches current behaviour and the cashbook; the review found payroll rows saved as manual, balances not recalculated and fallbacks to account 1.

### D-026 — Cash Basis Is the Main P&L View

- **Status:** Accepted by owner, October 10, 2026. Implemented and merged to `main` (branch `feature/fin-f1-invoice-rules`) (slice F6, no migration). Scope: the cash/accrual summary KPIs and the cash/accrual P&L statement; other cash-basis reports (cash flow, category rollups) keep their own logic.
- **Decision:** The cash-basis P&L is the primary view. Reversals reduce the side they reverse; movements between own accounts (transfers, exchange, withdrawals) are excluded; payroll and statutory payments count as spend. "All currencies" shows one column per currency with no converted total. The accrual view is labelled partial until completed later.
- **Rationale:** The owner runs the business on a cashbook; the review found reversals counted as revenue, withdrawals counted on both sides, and USD and EGP summed under a USD label.

### D-027 — Finance UI Restyle v2: Colour Direction on Every Finance Page

- **Status:** Accepted by owner, October 10, 2026. Implemented and merged to `main` (branch `feature/finance-ui-restyle-v2`, UI only); UI plan in [../finance-module/21-finance-ui-restyle-v2.md](../finance-module/21-finance-ui-restyle-v2.md), backend support in [../finance-module/22-finance-restyle-v2-backend.md](../finance-module/22-finance-restyle-v2-backend.md). Approved references: `docs/finance-module/mocks/restyle-v2/`.
- **Decision:**
  - Every Finance page in the six Finance sidebar items (Overview, Sales, Spend, Banking, Reports & Export, Finance Settings), their dialogs and drawers move to the colour direction: navy ink instead of black, brand blue for anything clickable or identifying, eight identity colours (fixed order, colour-blind validated in light and dark) for avatars, category dots and future charts, one colour per Finance area, white table header rows, direction C soft summary cards.
  - Bills keeps its approved UX (D-021, doc 19 §12); only colours and sizes change. Every table follows the Bills row-action pattern: at most one text button plus up to three icon buttons, no "⋯" menus.
  - Finance buttons get smaller: page buttons 32 px, row buttons 28 px, dialog footer buttons 34 px, dialog fields 36 px. Applied inside Finance only; global button rules are unchanged.
  - Categories get a stored colour; customers and vendors lists return open balances per currency (backend, additive).
  - Payroll Runs and Payroll Settings are out of scope (separate plan later).
- **Scope:** Visual and small UI-level changes (control types, client-side counts and sums, removal of obsolete columns). Three additive API fields (doc 22). No workflow, permission or calculation change; D-016 to D-026 unchanged.
- **Rationale:** The owner wants a calmer, more colourful Finance module that uses the brand colour and stays readable; the Bills restyle proved the table pattern, and the full design was reviewed screen by screen in a clickable prototype before approval.

### D-028 — Books: Local and Overseas, Three Report Views

- **Status:** Accepted by owner, October 18, 2026. Resolves Q-017 and Q-020. Implemented and merged to `main` (branch `feature/finance-expansion`) (slice X2, migration 0038); plan in [../finance-module/23-finance-expansion-plan.md](../finance-module/23-finance-expansion-plan.md) (slice X2).
- **Decision:**
  - New `finance_books`: `Local` (Egyptian entity, default; every existing account migrates here) and `Overseas` (overseas entity). Every company account has a required book and a visibility of `full` or `partial`.
  - A `partial` account (the overseas bank account) shows its balance as known movements plus owner-entered balance checkpoints; the gap is shown as "Unrecorded difference" and is never auto-adjusted.
  - Money moving between the two entities is recorded once, as an inter-book transfer, and read three ways: **Local** = "Income from overseas entity" (counts as Local revenue); **Overseas** = "Transferred to local entity" (outflow, not an operating expense); **Consolidated** = eliminated on both sides (same rule as D-026 own-account movements). An invoice from the local entity to the overseas entity uses a customer marked intercompany and is eliminated the same way in Consolidated.
  - Finance pages get a `Local | Overseas | Consolidated` switcher, remembered per user. First defaults: dashboard, cash-basis P&L and cash flow = Local (unchanged from today); accounts = all accounts grouped by book; revenue analytics = Consolidated; spend/subscriptions/vendors/categories = Consolidated with a "Paid from" book column.
  - Overseas external salaries stay in HRFlow payroll runs using the existing `external_funding_account_id` (overseas account); no payroll model change.
  - Legal and tax treatment of the two entities is outside the system; HRFlow labels and separates only. D-026 currency rule unchanged (no converted totals).
- **Rationale:** The two entities are legally separate but one company logically; local income tracking must count overseas money as income while company-wide figures must not double count it.

### D-029 — External Revenue: Receipts Tagged by Source, No Stripe Account Yet

- **Status:** Accepted by owner, October 18, 2026. Resolves Q-019. Implemented and merged to `main` (branch `feature/finance-expansion`) (slice X4, migration 0039).
- **Decision:** Stripe is not modelled as an account now. Money reaching a company account without an HRFlow invoice is recorded as a **revenue receipt** (a `money_in` ledger row) with `revenue_source` from an editable list (`Invoice`, `Stripe payout`, `Direct transfer`, `Cash`, `Other`), optional product and customer, period covered, and optional memo-only gross and fee amounts. When the planned revenue-service integration arrives, imported service revenue becomes the revenue record and bank payouts are matched to it; earlier payout receipts stay as historical records.
- **Rationale:** Stripe money mostly originates from other services the owner plans to integrate directly; a Stripe account now would be replaced later.

### D-030 — Product Catalog and Revenue Tagging

- **Status:** Accepted by owner, October 18, 2026. Implemented and merged to `main` (branch `feature/finance-expansion`) (slices X3, migration 0037, and X4, migration 0039 for `product_id` on revenue receipts). Permissions `finance.product.read` / `finance.product.write` (write granted to Financial-Admin).
- **Decision:** New Finance-owned `finance_products` (name, code, type `saas_subscription | license | implementation_service | support | other`, default currency/price, default receiving account, active). Optional `product_id` on sales invoice lines and revenue receipts; untagged revenue stays visible in reports. Invoice book is derived from its expected receiving account; `revenue_channel` is kept for history and mapped to book + source.
- **Rationale:** The owner wants revenue by product across local and overseas accounts.

### D-031 — Subscriptions: Expected Charges, Proof Tracking, In-App Reminders Only

- **Status:** Accepted by owner, October 18, 2026. Resolves Q-016 (no email, no scheduler for now). Implemented and merged to `main` (branch `feature/finance-expansion`) (slice X5, migration 0040).
- **Decision:** Subscriptions gain `billing_email`, `proof_source` (`email_inbox | vendor_portal | bank_only | none`), paid-from account (any book) and `proof_expected`. Expected charges are generated on demand and idempotently (button and on page open), status `expected → settled | skipped` with variance. Settle links an existing ledger/statement row or creates an "Already paid" bill through the settlement service (D-020) and advances the renewal date. Proof per charge is `attached | pending | unavailable` with reason, never blocks settlement, and feeds a "proofs missing" list. Reminders are in-app attention items only. Email and a background scheduler are a future standalone feature.
- **Amended by owner, December 29, 2026 (payment by bank account only):** Settle asks for the bank account, amount and payment date, and no longer for a ledger row or a bill. It starts on the subscription's own account, else the US (Overseas book) bank account, in the charge's currency. The paid bill and its ledger row are still recorded behind it. In Settle and in Log charge, when the account already holds a payment of the same amount within 7 days that no other charge, vendor or bill owns, the server answers `possible_duplicate_payment` and the user links that payment or records a second one. A charge of the same date and amount that the subscription already has is asked about too (`charge_already_logged`). An unpaid bill of the same vendor, date and amount has to be paid in Bills first. Transfers, payroll, tax, fee, customer and reversed entries can never settle a charge. Log charge with an account records its bill as paid, follows the bill switch, and can settle an expected charge of another date.
- **Rationale:** Some proofs cannot be obtained; recurring charges must be visible and settled monthly without new infrastructure.

### D-032 — Cheque Scans and Manual Entry; No Extraction

- **Status:** Accepted by owner, October 18, 2026. Resolves Q-015. Implemented and merged to `main` (branch `feature/finance-expansion`) (slice X1, migration 0036). Scans use the finance-attachment local store (same as subscription charges); read/write use `finance.account.read` / `finance.account.write`, the existing cheque-register permissions.
- **Decision:** No external OCR or AI service and no extraction. Cheques get one or more stored scans (front, back, bank stamp) through `finance_attachments` (`cheque_id`), with a "scan missing" flag and filter; existing `attachment_url` values are migrated and the column deprecated. Entry shortcuts: next cheque number suggested per account; payee, amount and currency prefilled from a linked bill.
- **Rationale:** The owner will not subscribe to an external service; free local OCR cannot read handwritten cheques reliably.

### D-033 — Bulk Import via Manifest + ZIP Upload; Drafts Only

- **Status:** Accepted by owner, October 20, 2026. Resolves Q-021. Plan: [../finance-module/25-bulk-historical-import-plan.md](../finance-module/25-bulk-historical-import-plan.md). Implemented and merged to `main` (branch `feature/bulk-import`) (slices I0–I4).
- **Decision:** Import is an authenticated upload of a manifest (CSV/XLSX) and a ZIP of PDFs/images through the HRFlow UI; HRFlow never reads caller-supplied filesystem paths. It creates only Draft bills, draft cheques and Draft sales invoices: it never approves, sends, issues, pays, posts ledger rows, or creates vendors/customers/categories/accounts. Provenance is recorded on every record (`capture_source = import`, batch id, source file, confidence, review flags); imported bills start `is_reviewed = false`. Permissions mirror the target entity (`finance.bill.write`, `finance.account.write`, `finance.invoice.write`); no new permission. HRFlow calls no external OCR/AI service: documents are read outside the app and the owner reviews the manifest (consistent with D-032). The 25 MB nginx limit stays; the ZIP carries compressed copies.
- **Rationale:** One-time backlog of old documents; an MCP/public endpoint was disproportionate. Dry run then commit keeps the owner in control, and Drafts keep the ledger untouched.

### D-034 — Pay Plan Sync: Raises Reach the Plan, Zero Closes a Component, One-Form Pay Plan Modal

- **Status:** Accepted by owner, October 21, 2026. Plan: [../finance-module/27-pay-plan-sync-and-modal-plan.md](../finance-module/27-pay-plan-sync-and-modal-plan.md). Implemented and merged to `main` (slices P1–P3 on `feature/pay-plan-sync`). Extends the Q-008 interim treatment; Q-008 stays Open. Decision 6 (pay in the create/edit modals) is superseded by D-036.
- **Decision:** (1) Either pay component (internal USD cash, external USD) may be 0, never both; a 0 closes the active plan row the day before the effective date and keeps history. (2) The Pay plan modal writes plan rows only; the Raise modal remains the raise event (plan + raise history + next-raise date). (3) A raise dated today or earlier applies to the plan if the plan guards pass; future dates and guard failures are rejected and nothing is written. (4) Raises update the plan through the service under `hr.salary.write` (as employee create/update already do under `hr.employee.write`). (5) The Pay plan modal becomes one form saved through one atomic endpoint (`PUT /api/finance/employees/{id}/compensation-plan`), single transaction, single audit entry. (6) The employee create modal gains "Pay effective from"; the edit modal shows pay read-only with an "Edit pay plan" button.
### D-035 — Unified File Storage Root and Folder Layout

- **Status:** Accepted by owner, October 21, 2026. Resolves local scope of Q-003. Plan: [../file-storage/26-file-storage-layout-plan.md](../file-storage/26-file-storage-layout-plan.md). Implemented and merged to `main` (branch `feature/file-storage-layout`) (slices F0–F6).
- **Decision:**
  - HRFlow unifies all stored files (Finance and HR) under a single environment-configured root `HRFLOW_FILES_ROOT` (defaults to `/data/documents` in container, `${HRFLOW_DATA_DIR}/documents` on host).
  - Database records store root-relative POSIX paths only (e.g., `finance/2026/bills/2026-04/12-vendor.pdf`), never absolute host filesystem paths.
  - Files are written once to their canonical layout path and never moved or renamed afterwards, even if underlying records (vendor name, account details) change.
  - File deletions are hard deletes (no recycle bin).
  - Finance files follow year-first layout: `finance/<yyyy>/<type>/...` (`bills`, `cheques`, `invoices`, `statements`, `subscription-proofs`, `balance-checkpoints`, `ledger-attachments`, `imports`).
  - HR files preserve approved structure: `hr/salary-payment-docs/<yyyy>/<yyyy-mm>/...`, `hr/employees/<id>-<name>/...`, `hr/company-documents/...`.
  - Account folders are structured as `<id>-<bank-slug>-<currency>` (cash accounts: `<id>-<account-name-slug>`).
  - Google Drive is used strictly as an additive, unencrypted one-way backup clone (`deploy/prod/scripts/backup-files-clone.ps1`) for instant disaster recovery and file browsing, plus the existing encrypted tar.gz backup destination; it is not a runtime API backend.
- **Rationale:** Eliminate fragmented storage locations (`BILL_UPLOADS_DIR`, `FINANCE_UPLOADS_DIR`, `LOCAL_STORAGE_PATH`), replace brittle absolute file paths in database tables with root-relative paths, and make the files folder human-browsable and portable without database updates.

### D-036 — Personal Details Behind a Dedicated Permission, One-Row Pay History, Pay Only in the Pay Plan Modal

- **Status:** Accepted by owner, October 21, 2026. Plan: [../finance-module/29-personal-details-and-pay-history-plan.md](../finance-module/29-personal-details-and-pay-history-plan.md). Implemented and merged to `main` (slices S1–S3 on `feature/personal-details-pay-history`). Supersedes decision 6 of D-034 (the create/edit modals no longer carry pay).
- **Decision:** (1) Every pay change writes exactly one `salary_history` record, and every screen, including the Pay plan modal, shows that table as one row per change with Internal and External as columns. (2) The Add/Edit employee modal has no pay fields; after creating an employee the Pay plan modal opens and may be skipped (an employee may have no plan, shown as "Not set"). (3) `name` stays the short display name used everywhere; new `legal_name` is the full legal name used only on the employee page, contracts and rendered payment documents. (4) New personal fields `legal_name`, `phone`, `id_type`, `id_number` join the existing address lines; the ID is optional, validated per type and stored as text. (5) Personal details are HR-admin only through new permissions `hr.employee_personal.read|write|reveal`, served only by a dedicated endpoint, audited, and excluded from lists, self-service and the Sheets export. (6) Payment-doc generation is blocked when the legal name or address line 1 is missing and never falls back to the display name; generated documents are not rewritten when details change.
- **Rationale:** Two pay surfaces and two history shapes kept disagreeing (D-034 findings); the payment documents need a legal name and address that the system's short names and open employee reads should not expose. Production is empty, so the schema and permission changes need no data migration beyond local test data.

### D-037 — Employee Pay Analytics: Composer Architecture, Scoped Permissions, and Export Audit

- **Status:** Accepted by owner, October 24, 2026. Backend implemented and merged to `main` (PR #48). Frontend implemented and merged to `main` (PR #49, merge `fbd3456`); review fixes (plan-change ordering, null effective date, HR-only link and tooltips) are handed to Claude Code on branch `fix/pay-analytics-plan-order`, not yet merged.
- **Decision:**
  1. New read-only composer package `be/analytics/`. It depends on HR and Finance service interfaces only; no domain depends on it.
  2. No new permission. Payments section requires `finance.report.read`. Plan/raises section requires `hr.salary.read`. The endpoint requires at least one of them, otherwise 403.
  3. Sections the caller cannot see are omitted from the response (key absent). No placeholder, no flag that data exists.
  4. Amounts are gross payroll-line amounts as recorded (`base_salary + allowances_total`), as the existing compensation report does. Not net, not statutory.
  5. Classify by `compensation_type`: `external_usd` = base external; `internal_usd_cash` = base internal; any type containing "commission" = commission; "bonus" = bonus. An unknown type is counted under base internal and logged, never dropped.
  6. Cancelled runs are excluded. Draft runs are included with `payment_status = "draft"`.
  7. An employee viewing their own record (self-service scope) gets 403. Unknown employee id gets 404.
  8. Currency: one currency per request, default USD. Never sum across currencies. No FX. Return `currencies_available` with the payments section.
  9. Export audit: log through the existing HR audit repository (`AuditRepository`, as `routers/salary.py` does) with action key `analytics.employee_pay.export`, recording user email, employee id, format and filters.
- **Rationale:** Delivers an employee-level pay view combining gross payment history (split into base external, base internal, commission, bonus) and compensation plan changes (raises) for HR and Finance users while preserving modular-monolith domain boundaries and avoiding cross-domain direct table queries.

---


### D-038 — Compensation Plan Access for HR (Resolves Q-008)

- **Status:** Accepted by owner, October 24, 2026. Resolves Q-008. Not implemented: the code change is a separate slice that needs its own approval. Extends the Q-008 interim treatment recorded with D-011 and D-034.
- **Decision:** (1) Compensation-plan routes accept either the finance key or the matching HR salary key. Write routes (`PUT /api/finance/employees/{id}/compensation-plan` and `PUT .../compensation-plan/{component_type}`) accept `finance.payroll.prepare` or `hr.salary.write`. Read routes (`GET .../compensation-plan`, `.../history`, `.../pay-history`) accept `finance.payroll.read` or `hr.salary.read`. (2) No new permission key and no change to role grants: HR-Admin already holds `hr.salary.read` and `hr.salary.write`, Payroll-Maker and Financial-Admin keep their finance keys. (3) Frontend gating of the Pay plan modal and its entry points follows the same either-or rule. (4) The existing `require_any_permission` guard is reused; nothing else about plan behaviour (D-034, D-036) changes.
- **Rationale:** HR-Admin could record raises through `hr.salary.write` (D-034) but could not open or save the Pay plan modal, so it could not set an employee's starting pay after D-036 removed pay from the create and edit modals. Both paths change the same data, so they should be reachable by the same holders of the HR salary permission. This also avoids granting HR-Admin any finance key.

### D-039 — RBAC Interim Treatments Confirmed as Final (Resolves Q-007, Q-009, Q-011, Q-012)

- **Status:** Accepted by owner, October 24, 2026. Resolves Q-007, Q-009, Q-011 and Q-012. Records the current behaviour; no code change except the verification follow-up in decision 1.
- **Decision:** (1) **Q-007:** Payroll-Maker is not granted `finance.account.read`. The API lets it create a run without that key (the service defaults to the first active company account when none is given). Follow-up, not yet done: check that the payroll run creation screen degrades gracefully for Payroll-Maker (the account list call returns 403) and report; any change to how the funding account is chosen is a separate decision. (2) **Q-009:** `finance.account.*` stays one read/write pair; revisit only if a role needs a subset (for example an auditor who reads the ledger but must not edit accounts). (3) **Q-011:** employees keep upload and delete of their own documents (`self.document.write`) and can view their own bank details (`self.bank_account.read`); they cannot edit their own bank details. Bank details are maintained by HR. (4) **Q-012:** `POST /runs/{run_id}/post-journal` requires `finance.payroll.pay`.
- **Rationale:** The interim treatments from the RBAC initiative (D-011) have run since October 1, 2026 without a role needing a different rule. Keeping bank-detail edits with HR prevents an account swap by the employee; keeping post-journal with the pay permission keeps preparing payroll separate from posting it.

### D-040 — Payroll Cutover Strategy for Historical Data (partly resolves Q-022)

- **Status:** Accepted by owner, October 25, 2026 (recorded from the owner's answers in session). Implementation not started. The step-by-step guide is a draft in the Project: `claude/hrflow-historical-data-cutover-guide-2026-10-25.md`.
- **Decision:** (1) Payroll history for **2023 and 2024 is deferred** (may never be done). Bills, invoices and cash payments for those years are imported as ordinary transactions; salary payments come in as plain transactions. (2) **2025 and 2026** payroll is entered **manually**, one native run per month, in calendar order, with the USD-EGP rate **typed in for each run**. Each month is finalized only after it is compared with the accountant's sheet. The runs stay **unpaid** in HRFlow. (3) **One home for salary cash:** for any month, salary cash exists either as an imported transaction or as a run payment, never both. Salary payments are not part of the bank import. (4) **Raise history first:** every employee's full pay and insured-base history (including 2023-2024 raises) is entered oldest to newest **before** the first 2025 run is finalized, because pay and insured-base changes dated in or before a finalized period are rejected. (5) Employees paid with **no social insurance and a fixed 10% tax** appear in 2025-2026: HRFlow gets an employee-level **tax method setting with its own dated history**, like the insured base (slice FT-1), before those runs: `progressive` (the default when no row exists) or `flat` with the rate stored on the row (10% for these employees); an employee can move from flat to progressive over time, and a move to fully external pay is a pay plan change, not a tax method change. Agreed definition: 10% deducted from gross; applies to salary, bonus and commission; no personal exemption; no social insurance; remitted with the regular payroll tax on its own line. (6) The **fiscal year is January to December**, with the start month as a setting. Reports only (opening balance, money in, money out, spend, closing balance per account and per category); **no year lock for now** (slice FY-1).
- **Rationale:** Native runs read employees who are Active today, with no hire or leave date filter, and recalculate tax and social insurance, so they suit recent months and not history. Salary cash in two places would be counted twice. Locking rules make the order of data entry matter more than the data itself.
- **Not decided:** the historical payroll import (PI-0 to PI-4) stays planned and unscheduled; whether the Social Insurance rate becomes effective-dated (Q-023); handling of employees who joined or left during 2025-2026.
- **Verified in code on October 25, 2026:** a run can stay finalized without being paid and then posts nothing to the ledger; payroll reports include every non-cancelled run; the run FX rate is one value per run and falls back silently to 50.0 when no manual rate and no earlier USD-to-EGP transfer exist; tax is calculated only for the internal USD part; point-in-time balances exist but no fiscal-year concept exists apart from the cheque field.
- **Related References:** [06-open-questions.md](06-open-questions.md) (`Q-022`, `Q-023`); [05-roadmap-and-next-slices.md](05-roadmap-and-next-slices.md) (`3K`); D-025, D-033, D-036, D-037.

### D-041 — Effective-Dated Social Insurance Rates (resolves Q-023)

- **Status:** Accepted by owner, October 25, 2026. Implemented on `feat/payroll-si-rates-effective-dated` (SI-1).
- **Decision:** The employee and employer social insurance rates are effective-dated. New table `finance_payroll_rate_settings` (`effective_from` = first day of a month, `employee_rate`, `employer_rate`); the newest row with `effective_from` on or before the payroll period start applies, like the income tax settings. The migration (`0046`) seeds one row from the current global rates dated `2000-01-01`, so existing results do not change. A rate is added with `POST /api/finance/payroll/settings/rates` (a row with the same date is edited in place, another date is never overwritten) and is rejected when dated in or before the latest finalized, paid or partially paid period. `PUT /api/finance/payroll/settings` with rates and no date creates or edits the row for the first day of the current month. The global `finance_payroll_settings` rates stay as the readable fallback and mirror the rates in force for the current month; the funding accounts stay on that row.
- **Rationale:** A rate change must affect only later periods; a refreshed draft used to re-read the current global setting. The owner's 2023 workbook used 18.75% for the employer share.
- **Owner choices:** no pre-seeded 2023 rate (2023 payroll is deferred by D-040; it can be added later as a dated row); seed date `2000-01-01`; undated `PUT /settings` rates default to the first day of the current month.
- **Related References:** [06-open-questions.md](06-open-questions.md) (`Q-023`); [05-roadmap-and-next-slices.md](05-roadmap-and-next-slices.md) (`3K`, `SI-1`); `docs/finance-module/payroll-si-rates-effective-dated-plan.md`; D-040.

### D-042 — Fiscal Year Reporting (FY-1)

- **Status:** Accepted by owner, October 25, 2026. Implemented on `feat/fiscal-year-reporting`.
- **Decision:** (1) The fiscal year is always the calendar year, January to December; there is no start-month setting and no new settings store. (2) `GET /api/finance/reports/fiscal-year-summary?year=` (permission `finance.report.read`, optional xlsx) returns, per account and in its own currency, opening (balance on 31 December of the year before), money in, money out and closing, plus totals per currency (never added across currencies) and company spend per category and currency. (3) Account figures include every ledger movement, transfers between own accounts included, so they match the system and each account reconciles (opening + in - out = closing). (4) Company spend excludes movements between own accounts in the same country; a movement to an account in another country stays in spend as "Transfers to another country". (5) A year that ends before an account's opening date shows "no data"; transactions dated before the opening date are counted as a warning. (6) Inactive accounts appear for a year only when they had activity or a balance. (7) Reports only: no year lock.
- **Not changed (reported):** `get_point_in_time_balances` ignores `opening_balance_date` (pinned by tests); the Cash Flow statement counts the first day of its range twice and always reports `is_reconciled = true`; the Category Summary adds currencies together unless filtered and counts own-account movements as spend. The owner left the cash flow as is.
- **Related References:** [05-roadmap-and-next-slices.md](05-roadmap-and-next-slices.md) (`3K`, `FY-1`); `docs/finance-module/fiscal-year-reporting-discovery.md`; D-040.

### D-043 — Fiscal-Year Opening Balances Entered by Hand (BI-1)

- **Status:** Accepted by owner, October 26, 2026; implemented in BI-1a, BI-1b and BI-1c, awaiting review and merge (branch `feat/fiscal-year-opening-balances`).
- **Decision:** (1) The owner enters an opening balance by hand for each account and each fiscal year (calendar year, D-042); it is stored in a new table and is the starting point of that year, so an error stays inside its year. (2) The system compares each entered opening with the previous year's calculated closing and shows the difference with a warning; the note is optional. (3) A year with no entered opening falls back to the previous closing, labelled "carried forward", and is never blocked. (4) The yearly summary gains a month view (opening, money in, money out, closing for one month). (5) Negative yearly openings are allowed. (6) The cash flow statement is corrected so that the first day is no longer counted twice and `is_reconciled` becomes a real check; year-boundary differences appear as an explicit adjustment line. (7) No year lock (D-042 stands). (8) The rule that a payment may not exceed the account balance is unchanged (Q-024).
- **Rationale:** Resolves known issues 1 (as far as reporting), 4 and 5 of D-042 (findings F1, F4, F5 of the FY-1 discovery note). Accounts with no entered rows behave exactly as today, so the change is inert until data is entered.
- **Related References:** [05-roadmap-and-next-slices.md](05-roadmap-and-next-slices.md) (`3L`, `BI-1`); [06-open-questions.md](06-open-questions.md) (`Q-024`); `docs/finance-module/fiscal-year-opening-balances-plan.md`; D-028, D-040, D-042.

### D-045 — Historical Period Eligibility for Payroll Runs (HP-1)

- **Status:** Accepted by owner, October 26, 2026; implemented on `feat/hp1-historical-payroll-eligibility`, awaiting review and merge. (D-044 is not in this log at the time of writing.)
- **Decision:** (1) A period whose `period_end` is before the first day of the current month is historical. (2) For a historical period the run takes every employee regardless of status who has at least one compensation component overlapping the period and whose `join_date`, when it parses to a date, is not after `period_end`; an empty or unparsable `join_date` never excludes. (3) Employees left off a historical run are never dropped silently: preview, create, generate and refresh return `historical_period` and `skipped_employees` (`employee_id`, `employee_name`, reason `NO_PLAN_IN_PERIOD` or `JOINED_AFTER_PERIOD`), saved in the run's existing variance JSON (no migration), and the payroll screen shows a "Historical period" badge and a collapsible skipped list. (4) The current month and later are unchanged: status Active only, a missing plan blocks. (5) Leavers are handled by closing their last pay plan; the leave month keeps full plan amounts and is edited by hand (no proration). (6) Refresh follows the same rule; finalized and paid runs are never recomputed. Existing draft runs for past periods can lose lines on refresh.
- **Rationale:** The owner can set leavers Inactive without losing their historical months and without deleting lines by hand when entering 2025 and 2026 payroll. The plan-based inference is interim; EA-1/LJ-1 (employment periods, owner choice E2) later replace it with real employment periods and do not conflict with it.
- **Related References:** [05-roadmap-and-next-slices.md](05-roadmap-and-next-slices.md) (`3M`, `HP-1`); `docs/finance-module/hp-1-historical-payroll-eligibility-plan.md`; D-040.

### D-046 — Pay Has One Stored Source: the Compensation Plan (PAY-1)

- **Status:** Accepted by owner, October 27, 2026; implemented on `refactor/pay-single-source`, awaiting review and merge.
- **Decision:** (1) `finance_employee_compensation_plans` is the only stored source of pay amounts. (2) The columns `employees.salary`, `internal_salary_usd`, `external_salary_usd` and `salary_history.previous_salary`, `new_salary` are dropped (migration `0048_pay_single_source`). (3) The API keeps the same field names; employee pay is derived from the plan rows in force today (`finance/current_pay.py`) and history totals are internal plus external. (4) `salary_history` stays as an append-only log of pay-change events (reason, author, percentage, date), written in the same transaction as the plan change; it is never a source of amounts. (5) The migration writes nothing to the plan table and logs any old amount that differs from the plan; `scripts/check_pay_columns.py` shows the same list before upgrading. (6) The script that copied the old columns into plans is removed.
- **Rationale:** A plan corrected directly in the database did not show in the app because the same pay was stored three times and only the app kept the copies in step. No payroll data existed yet, so the change was cheap now. The history log is kept because it holds what the plan cannot (reason, author, one event per raise).
- **Not in this change:** removal of the dormant Sheets and dual-write repositories (separate slice).
- **Related References:** `docs/finance-module/pay-single-source-plan.md`; D-034, D-036, D-040.

### D-047 — Remove the Dormant Sheets and Dual-Write Repositories (CLEAN-1)

- **Status:** Accepted by owner, October 27, 2026; implemented on `refactor/remove-sheets-dual` (stacked on PAY-1), awaiting review and merge.
- **Decision:** (1) Delete `be/repositories/sheets/` and `be/repositories/dual/`; `Config` already rejects any storage engine other than `sql`, so this code could not run. (2) Move `compute_consumption` and its helpers to `be/services/insurance_consumption.py`. (3) Remove the unused imports in `be/auth.py`. (4) Delete the tests that only exercised the removed code; keep the dependency-injection and router-import tests. (5) Keep `be/sheets_client.py` (export destination), the Sheets backfill and reconcile scripts, and the test scaffolding for them.
- **Related References:** [05-roadmap-and-next-slices.md](05-roadmap-and-next-slices.md) (`3N`, `CLEAN-1`); D-046.

### D-048 — Pay History Stores the Event Only; Amounts Come from the Plan (PAY-2)

- **Status:** Accepted by owner, October 27, 2026; implemented on `refactor/history-derived-amounts`, awaiting review and merge. Completes D-046.
- **Decision:** (1) `salary_history` keeps only the event: employee, date, reason, applied by. The columns `previous_internal_usd`, `previous_external_usd`, `new_internal_usd`, `new_external_usd` and `pct_change` are dropped (migration `0049_history_amounts_derived`). (2) For a change dated D, the new pay is the plan in force on D and the previous pay is the plan in force the day before; totals and the percentage are computed from those (`finance/pay_history.py`). The API, exports and screens keep their field names. (3) A corrected plan row therefore corrects the history list; the two can no longer disagree. (4) The migration writes nothing to the plan table and logs every history row whose stored new amounts differ from the plan; the downgrade refills the columns from the plan.
- **Consequence to know:** several changes with the same effective date show the same amounts (the plan keeps no memory of an in-place same-day edit). Use different effective dates for different changes.
- **Rationale:** D-046 left the amounts stored on the history row, so a plan corrected directly in the database conflicted with its history. No payroll data existed yet, so removing the second copy was cheap.
- **Related References:** `docs/finance-module/pay-single-source-plan.md`; D-046.

### D-049 — Database Redesign: One Source per Fact, Exact Money, Constraints in the Database (DB-1)

- **Decision:** Stages 0 to 6 of `db-redesign-plan.md` (migrations 0050 to 0069): derived values are computed, not stored (employee leave used and next raise, bill paid amount, payroll line totals); money is exact `NUMERIC` in the database and plain floats in Python (`finance/money.py`); the rules the application relied on are database constraints (unique bill number, one open plan row, value sets, 40 date formats, no-overlap pay history on PostgreSQL, foreign keys enforced); employees are archived with a real state and cannot be deleted once they have pay history; a bill's scan is a `finance_attachments` row like every other scan; Alembic is the only way the schema changes.
- **Rule for migrations:** a migration that meets data it cannot convert safely stops with a list of the rows instead of guessing, and has a downgrade.
- **Related References:** `docs/project-context/db-redesign-plan.md`; `docs/project-context/db-redesign-release-checklist.md`.

### D-050 — Google OAuth Authorization-Code Sign-In with Refresh Tokens (AUTH-1)

- **Decision:** (1) Sign-in is the OAuth 2.0 authorization-code flow with PKCE, run by the backend: `GET /api/auth/google/start` redirects to Google (`access_type=offline`, `prompt=select_account consent`, scopes `openid email profile`), `GET /api/auth/google/callback` exchanges the one-time code with the client secret, verifies the ID token and stores the Google refresh token **encrypted** (Fernet, `TOKEN_ENCRYPTION_KEY`) in a new `auth_sessions` row (migration `0072`). The browser never handles a Google token; the old `POST /api/auth/google` (ID-token credential) is removed. (2) The session cookie stays HRFlow's own HttpOnly JWT, now carrying the row id (`sid`), with a short `exp` (`SESSION_ACCESS_MINUTES`, 60). `exp` is the time the server must next ask Google: in the last half of its life, or after it, `get_current_user` calls Google's token endpoint with the refresh token and, if Google accepts, issues a new JWT (the cookie middleware in `main.py` sets it). The cookie itself lives for the whole session, so a user returning after days is renewed in the same request. (3) A session ends when Google answers `invalid_grant` (revoked, disabled account, unused for six months), the row is revoked (logout, user archived), or `SESSION_MAX_AGE_DAYS` (30) have passed since the Google sign-in. (4) If Google cannot be reached the request is not signed out: a still-valid token keeps working, an expired one gets 503.
- **Compatibility:** deploying signs everyone out once (old cookies have no `sid` row and expire at their old `exp`, at most 12 hours). A token without `sid` keeps a hard `exp`. `TOKEN_EXPIRY_HOURS` is removed; `GOOGLE_OAUTH_CLIENT_SECRET` and `TOKEN_ENCRYPTION_KEY` are new and required in production. The OAuth client must be a Web application with redirect URI `<public origin>/api/auth/google/callback`, and the consent screen must be Internal (an External app in Testing makes refresh tokens expire after 7 days).
- **Not done / follow-ups:** sign-out does not revoke the grant at Google (the grant may be shared by other sessions of the same user); the Google Workspace domain is still only a hint (`hd`) because access is decided by the HRFlow user record (an existing test pins that); the web container still receives `GOOGLE_CLIENT_ID`, which the page no longer uses.
- **Related References:** `be/auth.py`, `be/google_oauth.py`, `be/token_crypto.py`, `be/routers/auth.py`, `deploy/prod/RUNBOOK.md`.

### D-051 — MCP Server for Historical HR Data: Staged, Reviewed, Key-Protected (MCP-1)

- **Status:** Accepted by owner, November 3, 2026 (plan: [../mcp-server-plan.md](../mcp-server-plan.md)). Slices M1 to M4 implemented; the M0 spike (claude.ai key format through the tunnel) is the owner's to run. Revisits the D-033 rejection of an MCP, for HR leave and work-from-home history only.
- **Decision:** (1) A separate MCP server process (remote, streamable HTTP) reached from claude.ai through its own Cloudflare tunnel hostname with an API key; no OAuth; switched off by stopping the process. It calls the HRFlow REST API with a personal access token and never touches the database or files. (2) Personal access tokens (`api_tokens`, migration `0073`) are `hrf_` plus 256 random bits, stored as SHA-256, expire in at most 90 days, and are created and revoked only on the host (`be/scripts/manage_api_tokens.py`). A bearer request acts as the token's user with permissions narrowed to the token's scopes. (3) Claude reads documents and emails outside HRFlow; HRFlow receives typed values into staging tables and a human accepts each item (M2/M3). No tool approves, edits or deletes live records, and no finance, payroll, salary or bank data is exposed.
- **Staging (M2):** migration `0074` adds `history_import_batches` / `history_import_items` and permissions `hr.history_import.read|write|review`, granted to no seeded role (Super-Admin has them). `write` (validate, stage) is in the `mcp:stage` token scope; `review` (edit, accept, reject) is in no scope, so only a signed-in person creates leave. Accepted items create `vacation_history` and `requests` rows like the back-dated admin path. Balances need no change: `vac_used` already counts approved Annual Leave starting in the calendar year.
- **Compatibility:** additive migrations; cookie sign-in unchanged. No new env variables.
- **MCP server (M4):** `mcp_server/` runs as its own process on the HRFlow PC (not in the production stack), serves seven tools over streamable HTTP, checks the API key before anything else (bare 404, per-client and overall rate limits, key redacted from logs), and calls HRFlow only through the token. See `mcp_server/README.md`.
- **Related References:** `mcp_server/`, `be/api_tokens.py`, `be/auth.py`, `be/scripts/manage_api_tokens.py`, `be/tests/test_api_tokens.py`.

### D-052 — Bulk Import Can Record Paid Bills, Subscription Charges and Transfers (IMP-2)

- **Status:** Accepted by owner, November 5, 2026 (plan: [../finance-module/import-paid-bills-and-transfers-plan.md](../finance-module/import-paid-bills-and-transfers-plan.md)). Extends D-033; implemented on `feat/import-paid-bills-transfers`.
- **Decision:** (1) D-033 stays the default: bills, cheques and sales invoices import as Drafts. Two things now opt in to posting: a bill row with `paid_date` and `paid_from_account` (optional `payment_type`, `payment_reference`) is created already paid through `BillsService.create_bill`, so it posts one outflow in that account, and a new `transfers` kind creates a transfer between two company accounts through `TransfersService`. A bill is in the book of the account that paid it (D-028), so an overseas payment belongs to the Overseas cashbook only, and an overseas to local transfer posts a leg in each cashbook. (2) A `subscription` column (exact name) records the paid bill as that subscription's settled charge, through the existing Already paid settlement; the vendor is the subscription's, and the document is also the charge's proof. (3) The dry run marks every posting row with `will_post_ledger` and reports `rows_posting`; a commit that contains such rows is refused (409 `posting_confirmation_required`) unless the request carries `confirm_posting`, and the screen asks for that confirmation. (4) Paid rows need `finance.bill.pay` and `finance.bill.approve` as well as `finance.bill.write`; transfers use `finance.account.write`. (5) Invoices gain optional `expected_account` and `revenue_channel`, which decide the book an invoice is reported in. (6) The local entity's payment document for an overseas to local movement is stored as proof on both transfer legs and is not also imported as a sales invoice (it would count the money twice).
- **Subscription bill numbers:** one rule for the Log charge, Already paid and import routes: `SUB-<subscription id>-<name with spaces as underscores>-<yyyymmdd>` (name cut so the number stays within 50 characters). Bills numbered the old way (`SUB-<id>-<date>`) keep their numbers.
- **Compatibility:** no migration and no new permission. The new manifest columns are optional, so existing manifests still work. Paid rows are checked in the dry run against the same rules payment uses (currency of the account, payment type for the account type, no overdraft counted across the rows of the run, closed reconciliation month) and against an existing ledger row of the same date and amount. The overdraft rule uses the account's balance today, not on the payment date. Amendment, November 5, 2026: the no-overdraft rule on bill payments (`SettlementService.settle_bill`) and its dry-run check no longer apply to a partial-visibility account (D-028), whose recorded balance is only the movements known to HRFlow, so a payment from the overseas account the owner cannot see is recorded; full-visibility accounts keep the rule.
- **Related References:** `be/finance/services/bills_importer.py`, `be/finance/services/transfers_importer.py`, `be/finance/subscription_naming.py`, `be/finance/services/import_service.py`, `be/tests/test_finance_import_paid_bills.py`, `be/tests/test_finance_import_transfers.py`.

### D-053 — An Approved Insurance Claim Is Paid Through the Ledger (CLM-PAY-1)

- **Status:** Accepted by owner, November 10, 2026 (the owner agreed with the built defaults, Q-025 a to e). Built on `feature/insurance-claim-payment-link`. (The planning note `claude/insurance-claim-payment-link-plan-2026-11-10.md` was not available to the builder, so these defaults come from the handoff, not from the plan.)
- **Decision:** (1) An Approved claim dated 2026-01-01 or later (`CLAIM_PAYMENT_START_DATE`, one constant) can be paid from a company account. Older claims are left alone and not flagged. (2) Paying posts exactly one money-out ledger row through the manual-transaction validation path (`LedgerService.record_manual_transaction`: account exists, currency equals the account currency, category and payment type exist, employee payee exists, closed reconciliation period refused) under the new source `insurance_claim`. The category is "Medical Insurance", resolved by name (a clear 409 `category_missing` if absent), the payee is the employee, and the amount is the claim amount. (3) Undoing never deletes: a reversal adds an opposite row with source `insurance_claim_reversal`, a required reason and reference `REV-TX-<id>`, and the original stays. (4) HR reaches Finance only through `finance/services/claim_payment_service.py` (`ClaimPaymentPosting`: plain values in, a ledger row id out); HR imports no Finance model. The claim row is locked while paid, and the ledger row and the claim update commit in one transaction (`create_transaction(commit=False)`), so a failure rolls both back. (5) The claim keeps `payment_status` (`unpaid` | `paid` | `reversed`), `paid_at`, `paid_by_user_id`, `ledger_transaction_id` (unique) and `payment_reversal_transaction_id`. A reversed claim can be paid again; the new payment replaces the claim's ledger id and the earlier pair stays in the ledger. (6) `POST /api/insurance/claims/{id}/pay` and `/payment/reverse` need both `hr.insurance.write` and `finance.account.write`. Claim responses gain `payment_status`, `paid_at` and `ledger_transaction_id` (additive; the ledger id is hidden from employees). (7) Company accounts only: no employee bank account is read or written.
- **Compatibility:** migration `0075_claim_payment` (single head; PostgreSQL 16 and SQLite upgrade and downgrade verified). It rebuilds the small `insurance_claims` table because migration 0013 already adds model columns with a plain ALTER, which leaves them without NOT NULL and foreign keys on a database built from scratch. The ledger `source` column has no check constraint, so the new sources need no schema change; `finance/cash_basis.py` counts `insurance_claim` as spend and `insurance_claim_reversal` as a reversal (negative spend). Claim ledger rows are not `manual`, so they cannot be edited or deleted through the manual-transaction routes. Existing claims become `unpaid`. No new permission key.
- **Related References:** `be/services/insurance_claim_payment.py`, `be/finance/services/claim_payment_service.py`, `be/routers/insurance.py`, `be/migrations/versions/0075_claim_payment.py`, `be/tests/test_insurance_claim_payment.py`, `be/tests/test_insurance_claim_payment_api.py`, `fe/tests/ui/insurance-claim-payment.spec.js`, Q-025, Q-024.

### D-054 — A Wrong Account Transfer Is Voided, Never Edited (TRF-VOID-1)

- **Status:** Accepted by owner, November 11, 2026 (voided transfers are hidden by default). Built on `feat/void-transfer`.
- **Decision:** (1) One action, `POST /api/finance/transfers/{id}/void` with a reason of at least 5 characters, removes every ledger row of the transfer (outflow, inflow and fee) and recomputes the running and current balances of the affected accounts through the single balance writer, all in one transaction. An internal transfer needs one void, not one per leg. (2) The transfer record is kept, marked `voided_at`, `voided_by`, `void_reason` and `settlement_status = voided`, and is hidden from the list unless `include_voided=true`. An audit log entry `finance.transfer.voided` records the reason and the removed ledger row ids. (3) The void is refused, changing nothing, when a leg is matched to a bank statement line, sits in a closed reconciliation month, or has an attached document. A voided transfer cannot be matched, and it never supplies the payroll USD-EGP rate or appears in the attention list, the forecast or the export. (4) To correct a transfer, void it and enter the right one. There is still no edit of a transfer. (5) Permission `finance.account.write`, the same as creating a transfer; no new permission.
- **Compatibility:** migration `0076_transfer_void` adds three nullable columns to `finance_account_transfers` (and an index on `voided_at`); existing transfers are untouched. Payroll runs already created keep their locked FX rate, so voiding a transfer does not change them; a draft run picks the next available rate when refreshed.
- **Related References:** `be/finance/services/transfers_service.py`, `be/finance/routers/transfers.py`, `be/migrations/versions/0076_transfer_void.py`, `be/tests/test_finance_transfer_void.py`, `fe/tests/ui/finance-transfer-void.spec.js`.

### D-055 — A Statutory Payment May Differ From the Calculated Amount (STAT-PAY-1)

- **Status:** Accepted by owner, November 11, 2026 (the owner confirmed that actual payments differ from the system figure, up or down, as agreed at design time). Built on `feat/statutory-payment-differs`.
- **Decision:** (1) The amount paid against a statutory obligation is a fact and is never refused for being more than the accrued figure (the earlier "overpayment is prevented" rule, FUX-410, is removed for statutory obligations only; bills and invoices keep it). (2) Paying the accrued amount or more remits the obligation. (3) Paying less leaves it partially remitted (an instalment) unless the payment is marked `final_payment`, which closes it as remitted; the settle screen has a "final payment" tick for this. (4) The response carries `payment_difference` (paid minus accrued, only once remitted); the list shows it as "Paid +X / -X vs accrued", next to the existing estimate-vs-accrued variance. A remitted obligation reports no remaining balance and no pending amount in the statutory reports, even when paid less. (5) The ledger row and the account balance always use the amount actually paid.
- **Compatibility:** no migration and no change to stored columns (`payment_difference` is computed). Existing remitted obligations show a difference of zero. The payroll step-6 button still pays the recorded accrued amount; to pay a different amount, record the actual figure there or use the Statutory tab.
- **Related References:** `be/finance/services/settlement_service.py` (`settle_statutory_obligation`), `be/finance/services/statutory_service.py`, `be/finance/schemas.py`, `fe/public/js/finance-statutory.js`, `fe/api/finance/statutory-api.js`, `be/tests/test_finance_statutory_obligations.py`, `fe/tests/ui/finance-statutory-obligations.spec.js`.

### D-056 — Bulk Import Can Post Standalone Bank Fees (IMP-3)

- **Status:** Proposed, November 15, 2026; the defaults below await owner confirmation (Q-026). Plan: [../finance-module/bank-fees-import.md](../finance-module/bank-fees-import.md). Extends D-033 and D-052; built on `feature/bank-fees-import`.
- **Decision:** (1) A new `bank_fees` import kind (manifest only, no ZIP) posts one money-out ledger row per line on a company account, for fees the `transfers` kind cannot carry (monthly charge, card fee, subscription charge). (2) Each row goes through `LedgerService.record_manual_transaction`, the manual-transaction path, so the account-currency rule, the closed reconciliation month lock and the permission (`finance.account.write`) apply unchanged. The row uses payment type `BANK_FEES` and the category "Bank Fees" (resolved by code and name, never by id), entry type `bank_fee`, no payee. (3) Like D-052 rows, a bank fee row carries `will_post_ledger` and the commit needs `confirm_posting`. (4) Provenance stays out of the ledger text: rows are plain manual rows, and each created row is written to the audit log with its batch and `row_ref`. The audit entry also stops a re-commit of the same file from posting twice (same `row_ref`, account, date and amount is a duplicate).
- **Defaults awaiting owner confirmation (Q-026):** the default category is "Bank Fees" unless the row names another; an identical fee already in the ledger (same account, date, amount, category) is a warning, not an error, because identical monthly fees are legitimate; there is no balance check, so a fee can take an account below zero, as a manual transaction can today (see Q-024).
- **Compatibility:** no migration and no new permission key. Ledger rows have no `import_batch_id` column, so a batch cannot be queried from the ledger; the undo is the existing manual delete (`DELETE /api/finance/transactions/{id}`, manual-source rows only). `currency`, `description`, `category` and `reference` are optional for this kind only; `currency` stays required for bills, cheques and invoices.
- **Related References:** `be/finance/services/bank_fees_importer.py`, `be/finance/import_config.py`, `be/finance/import_manifest.py`, `fe/api/finance/imports-api.js`, `fe/public/js/finance-import.js`, `be/tests/test_finance_import_bank_fees.py`, `fe/tests/ui/finance-import.spec.js`.

### D-057 — Finalizing a Run Opens Its Statutory Obligations; They Are Paid From a Chosen Account (STAT-RUN-1)
- **Decision:** (1) Finalizing a payroll run opens its income-tax and social-insurance obligations as `estimated` EGP rows (`source_type = payroll_run`, `source_id = run id`, amounts from the run's EGP totals, due the 15th of the next month), so they show in Finance > Spend > Statutory. This supersedes the "finalize creates no statutory obligations" note in D-025 and the Option (b) manual-only creation in the Screen 6 decision; finalize still posts no ledger or liability entries. (2) Runs finalized earlier get theirs the first time the statutory list is read (idempotent; a run that already has an obligation of that type, linked by source or by the old `payroll_run_id:{id}` note tag, gets none). (3) The user confirms the portal amount (estimated to accrued, variance kept), on Screen 6 ("Confirm amount") or in the Statutory tab. (4) Every statutory payment, payroll-sourced ones included, names its paying account; it no longer follows the payroll funding account in Payroll Settings, which is a salary (usually USD) account and cannot pay an EGP obligation. Screen 6 offers the active EGP accounts, with no default when there is more than one.
- **Compatibility:** no migration or schema change. The `funding_accounts_not_set` and `funding_accounts_come_from_settings` refusals no longer apply to statutory payments (they stay for salary payment). Existing manually recorded obligations are untouched.
- **Related References:** `be/finance/services/payroll_statutory_sync.py`, `be/finance/services/payroll_service.py` (`finalize_run`), `be/finance/services/statutory_service.py`, `fe/public/js/finance-payroll.js`, `be/tests/test_payroll_statutory_sync.py`.

### D-058 — Read-Only Finance Tools in the MCP Server, Behind a Route Allow-List (FM-1, FM-2)
- **Status:** Accepted by owner, November 16, 2026. FM-1 and FM-2 implemented on `feature/finance-mcp-read-tools`. FM-3 (`finance_match_expected`, matching Excel rows against HRFlow) is deferred by the owner and not built. Extends D-051; the D-033 reasoning (no MCP for the finance backlog) still holds for anything that writes.
- **Decision:** (1) The MCP server gains eleven read-only tools over company finance data: `finance_list_accounts`, `finance_get_balances`, `finance_get_month_end_balances`, `finance_list_transactions`, `finance_summarize_transactions`, `finance_list_transfers`, `finance_list_bills`, `finance_list_cheques`, `finance_list_reference_data`, `finance_list_import_batches`, `finance_get_import_batch_rows`. They are thin REST calls like the HR tools, so HRFlow's own permission checks apply. Balance arithmetic stays in the shared backend functions (BI-1 rules included); the tools only format. (2) A new token scope `mcp:finance` holds `finance.account.read`, `finance.report.read`, `finance.bill.read` and `finance.vendor.read`. Because those keys are coarse (`finance.report.read` also opens payroll and compensation reports, `finance.vendor.read` opens vendor bank details), a token request under `/api/finance` must also match a route allow-list in `be/api_tokens.py` (`FINANCE_ROUTE_ALLOW`): GET only, the listed routes only, JSON only. Everything else under `/api/finance` returns 403 to a token, whatever the user's role. (3) Owner decisions: ledger descriptions, payee names and amounts of company accounts may be returned to the chat app; Overseas-book and partial-visibility accounts are included, showing the latest checkpoint and unrecorded difference as the app does; caps are 200 rows per call and 24 months; the tools are open to any user holding the matching finance permissions, exactly like the REST routes (the owner gave no recommendation on Q-E, so this default is an assumption).
- **Data exposure:** never returned: account numbers, IBANs, vendor tax ids or contacts, cheque signers, attachment names or paths, creator emails, employee bank accounts, payroll or salary reports. Ledger rows about employees (payee type employee, or source `payroll`, `insurance_claim`, `insurance_claim_reversal`) are returned without payee, description, reference or category (marked `details_withheld`); their amounts remain so balances reconcile (see Q-027).
- **Backend changes (additive, no migration):** the transactions report rows gain `linked_bill_id`, `linked_transfer_id`, `linked_cheque_id`; bill and cheque responses gain `import_batch_id`; two read-only routes, `GET /api/finance/imports/batches` and `/batches/{id}/rows` (`finance.account.read`), list committed import runs and what each created. Ledger rows have no `import_batch_id` or `row_ref` column; the rows route finds created records through the per-row audit entries every importer already writes ("imported from batch N row REF"; bank fees as "REF|account|date|amount batch N"). Failed rows were never created and are not stored.
- **Limits and audit:** every list needs a date range or a limit, at most 200 rows (offset cursor, `truncated` and `next_cursor` in the result), at most 24 months; bills are read 100 at a time up to 30 pages, after which the caller must narrow the question. Each tool call writes one log line in the MCP process (tool, arguments, row count). There is no per-user rate limit beyond the existing 120 calls a minute.
- **Compatibility:** existing HR tools, scopes and REST contracts are unchanged; the new response fields are additive.
- **Related References:** `mcp_server/finance_tools.py`, `mcp_server/finance_records.py`, `mcp_server/README.md`, `be/api_tokens.py`, `be/auth.py`, `be/finance/services/import_batches_read.py`, `be/finance/routers/imports.py`, `be/tests/test_finance_mcp_read.py`, `be/tests/test_finance_mcp_records.py`, `mcp_server/tests/`.

### D-059 — Sales Commissions Accrue When a Customer Invoice Is Fully Paid (COMM-1)
- **Status:** Accepted by owner, November 18, 2026. Implemented on `feat/sales-commissions` (migration 0078).
- **Decision:** (1) A customer links to a salesperson and a commission rate (percent). Salespeople are their own list (`finance_salespeople`, Settings > Salespeople) and may or may not be employees (`employee_id` is optional). The free-text `owner` on the customer is unchanged and unrelated. (2) When a receipt makes an invoice **Paid**, one commission row (`finance_sales_commissions`) is created in `SettlementService.settle_invoice`, the single path for every receipt. A partial receipt earns nothing until the invoice is fully paid. (3) The base is the invoice **net subtotal, excluding VAT**; withholding tax does not reduce it. Rate and base are snapshotted on the row, so later customer changes never rewrite history. (4) Reversing a receipt that leaves the invoice un-paid **voids** the row (kept, with a reason); paying again accrues a fresh row at the then-current rate. (5) Amounts stay in the invoice currency, with no conversion; the report totals each currency separately. (6) Quarters are calendar quarters, assigned by the date the invoice became fully paid (the closing receipt's date). (7) No back-fill: only invoices paid after the migration earn commission. A customer with no salesperson or a 0 rate earns nothing.
- **Settlement confirmation:** each salesperson has a settlement frequency (monthly for employees, quarterly otherwise; default from the employee link, editable). On Reports > Sales Commissions the owner confirms a whole month or quarter with a date, reference and note (`finance_commission_settlements`, migration 0079); it can be undone. HRFlow only records the confirmation: the payout is made elsewhere by someone else and nothing is posted to the ledger. A receipt whose commission is settled cannot be reversed until the settlement is undone. Commissions that accrue later into an already settled period stay open and can be settled again.
- **Not in scope:** commission is not posted to payroll; payroll keeps its manually entered sales commission (`commission_sales`). Commission on credit notes or refunds is not modelled.
- **Permissions:** `finance.commission.read` (list, quarterly report) and `finance.commission.write` (manage salespeople, granted to Financial-Admin); `finance.customer.write` may also list salespeople for the customer form. Setting a customer's salesperson and rate needs only `finance.customer.write`.
- **Compatibility:** additive. New tables, two new customer columns (`salesperson_id`, `commission_rate` default 0) and two permissions; no existing invoice, receipt or payroll behaviour changes.
- **Related References:** `be/finance/services/commissions_service.py`, `be/finance/routers/commissions.py`, `be/finance/services/settlement_service.py`, `be/finance/repositories/invoices_repository.py` (`reverse_payment`), `be/migrations/versions/0078_sales_commissions.py`, `be/tests/test_finance_sales_commissions.py`, `fe/tests/ui/finance-sales-commissions.spec.js`.

## Related but Not Decisions

### D-060 — VAT on an Issued Sales Invoice Joins the Statutory Tracker Automatically; EGP Form Prefills 14% (VAT-STAT-1)
- **Status:** Accepted by owner, November 18, 2026. Implemented on `feat/vat-statutory-obligation`. Amends D-023 (the "Generate VAT estimate" button stays as a manual recompute).
- **Decision:** (1) When an invoice is **sent** (issued), its VAT (`tax_amount > 0`, any currency) is added to one `sales_tax` obligation per **issue month and currency** (`source_type = invoice_tax_line`, status `estimated`, same key D-023 used). The amount is recomputed from the month's sent / partially paid / paid invoices on every send and void, never incremented, so it cannot double count. (2) The **due date is the last day of the calendar quarter of the issue month** (issue date = tax point, as in D-023's monthly grouping). It is set when the row is created; a due date the user edits later is kept. (3) **Drafts owe nothing**: no obligation until send. VAT rate, issue date, currency and lines are locked once sent (D-022), so send and void are the only events that change the VAT. (4) **Void** of a sent invoice removes its VAT; an `estimated` row with no VAT left is deleted (nothing was remitted). Voiding a draft changes nothing. (5) An obligation that is already `accrued`, partly or fully remitted is **never rewritten**: send/void still succeed and the response carries `vat_obligation_notice` (shown as a warning toast) when the invoices and the confirmed row no longer agree; the user adjusts it in the Statutory tracker. (6) A failed sync never undoes the committed invoice action: it is logged and reported through the same notice. (7) No back-fill: invoices sent before this change, and bulk-imported historical invoices (created as drafts), are not touched; the existing Generate VAT estimate button covers a month on demand (EGP).
- **Form:** the invoice form prefills VAT 14% for EGP and 0% otherwise when the currency changes or when a customer whose default currency is EGP is picked on a new invoice (backend `default_vat_rate()` already did this when no rate is sent). A rate the user typed, or the saved rate of the draft being edited, is never replaced by the currency default.
- **Compatibility:** no migration. New optional `vat_obligation_notice` on the invoice response (send/void only). Existing obligations and the D-023 endpoint contract are unchanged; the manual estimate now also sets the quarter-end due date on rows it creates.
- **Related References:** `be/finance/services/vat_statutory_sync.py`, `be/finance/services/invoices_service.py`, `be/finance/services/statutory_service.py`, `fe/public/js/finance-invoices.js`, `be/tests/test_vat_statutory_sync.py`, `fe/tests/ui/finance-invoice-vat-obligation.spec.js`.

### D-061 — A Customer Receipt Is Reversed as of the Date the Money Went Back, Labelled Refund or Correction (INV-REFUND-1)
- **Status:** Proposed, November 23, 2026; awaiting owner review. Built on `feature/invoice-refund-dated-reversal` (migration 0080). Defaults are listed in Q-028.
- **Decision:** (1) The existing reverse action on a customer receipt takes an optional **reversal date** and a **kind**, `refund` (money went back to the customer) or `correction` (the receipt was entered wrongly, the default). The reversing ledger row (source `payment_reversal`, direction out, same account and currency, amount equal to the receipt) carries the reversal date, not the day of the click, so month-end balances and cash-basis revenue are right in every month. (2) The date must be a valid `YYYY-MM-DD`, not in the future (UTC today), not before the receipt date, and not in a closed reconciliation month of the receiving account; each refusal has a machine code (`reversal_date_invalid`, `reversal_date_future`, `reversal_date_before_receipt`, `period_closed` as 409, `reversal_kind_invalid`) and writes nothing. (3) The closed-month check is the same one every ledger posting uses (`LedgerRepository.assert_period_open`) and **now also applies to a reversal that defaults to today**; before this it bypassed the lock. (4) Nothing is deleted. The original receipt row stays; the payment keeps `reversed_at` (when the user acted) and gains `reversal_date`, `reversal_kind` and the existing reason. One activity entry (`invoice.payment_reversed`) records the payment, kind, date, ledger row and reason. (5) After the only receipt is reversed the invoice is **Sent** again and the existing void applies (reason required, D-022). There is no automatic void and no new status, ledger source or credit-note feature. (6) Old callers are unchanged: without the new parameters the date is today, the kind is `correction` and the ledger wording is as before ("Reversal of payment #id"). A refund's wording is "Refund of payment #id: reason".
- **Unchanged rules:** a settled sales commission still blocks the reversal (D-059); reversing a receipt that un-pays the invoice still voids the accrued commission; void is still refused while unreversed receipts exist (D-022); withheld tax on a receipt (D-024) has no bank movement, so it posts no row.
- **Interface:** `POST /api/finance/invoices/{id}/payments/{payment_id}/reverse` gains optional query parameters `reversal_date` and `kind`; same permission (`finance.invoice.write`). Receipt responses gain `reversal_date` and `reversal_kind` (null for bill payments). The invoice drawer lists the invoice's receipts with a Reverse button (dialog: kind, date, required reason, consequence text) and shows "Refunded on <date>" or "Reversed on <date>" with the reason.
- **Not in scope:** a refund amount different from the receipt (the difference is a separate manual transaction), partial refund of one receipt, refund to a different account, credit notes, a void date other than the action date, dating of bill payment reversals (same pattern in `bills_repository`; follow-up), tax-invoice cancellation or VAT filing.
- **Compatibility:** additive. Migration 0080 adds two nullable columns with check constraints to `finance_payments` and backfills already reversed payments (`reversal_date` = date part of `reversed_at`, kind `correction`); downgrade drops them. A reversal dated in an earlier fiscal year changes that year's closing balance, so an opening already entered for the next year (BI-1, D-043) shows a variance warning; this is expected.
- **Related References:** `be/finance/repositories/invoices_repository.py` (`reverse_payment`), `be/finance/repositories/ledger_repository.py` (`assert_period_open`), `be/finance/services/invoices_service.py`, `be/finance/routers/sales_invoices.py`, `be/finance/routers/activity.py`, `be/migrations/versions/0080_payment_reversal_date_kind.py`, `be/tests/test_finance_invoice_refund.py`, `fe/public/js/finance-invoices.js`, `fe/src/partials/modals/invoice-refund-modal.html`, `fe/tests/ui/finance-invoice-refund.spec.js`, `docs/finance-module/invoice-refund-dated-reversal.md`.

### D-062 — Readable Names for Cheque, Statement and Sales Invoice Files; Bill IDs and Voucher Numbers Planned (DOC-ID-1)
- **Status:** Accepted, December 2, 2026. Slice 1 (file names) built on `feature/doc-naming-slice1`; slice 2 (bill ID and vendor invoice number) built on `feature/bill-id-slice2` (migration 0084); slices 3 and 4 are planned, not built. Full plan: `docs/finance-module/document-naming-bill-ids-and-vouchers-plan.md`.
- **Decision:** (1) New cheque scans are named `<BANK>_CHQ_<chequeNo>_<CUR>_<MON>-<DD>-<YYYY>` (issue date, cheque number exactly as stored, leading zeros kept), new statements `<BANK>_STATEMENT_<CUR>_<MM>-<MON>-<YYYY>` (statement period; the month number sorts a folder by month) and new sales invoice scans `INV-<invoice_number>__<customer-slug>`. Folders are unchanged. (2) The attachment id leaves cheque and statement names, so two different files can map to one name; a name already owned by another attachment gets `_2`, `_3`, so no file is overwritten or shared between two rows. (3) Planned, not built: bill ID `BILL-YYYY-nnnn` (system-owned, year frozen, the vendor's own number moves to `vendor_reference`), a voucher number `YYNNNN` assigned at approval with a yearly reset (opt-out: bank statements, internal transfers, FX), and a migration of old files (dry run first, never overwrites).
- **Slice 2 (built):** `bill_number` is now the company's bill ID `BILL-<YYYY>-<nnnn>`, assigned when a bill leaves Draft (default: highest of the issue-date year plus one; the user may change only the trailing number; the year is fixed; unique on every non-empty value). The vendor's own number moves to the new optional `vendor_reference`, which drives duplicate detection (vendor + vendor_reference). Subscription bills keep `SUB-...`. The scan is renamed to the bill ID once assigned; draft scans keep `bill-<id>__vendor` until then. Import manifest `bill_number` now means the vendor's number (`vendor_reference` accepted); the extraction API field is `vendor_reference`. Migration 0084 backfills old bills per issue-date year; downgrade loses the BILL IDs of bills that had a vendor number.
- **Compatibility:** slice 1 changes only the ref of new files; existing refs keep resolving. Slice 2 changes the meaning of `bill_number` (migration 0084, back up first).
- **Related References:** `be/file_layout.py`, `be/finance/services/attachment_refs.py`, `be/tests/test_file_layout.py`, `be/tests/test_finance_file_layout.py`.

### D-063 — Voucher Numbers (YYNNNN) for Approval Decisions and Recorded Payments (DOC-ID-1 slice 3)
- **Status:** Accepted, December 2, 2026. Built on `feature/voucher-slice3` (migration 0085).
- **Decision:** (1) A voucher number is the paper-trail number of one decision, format `YYNNNN` (`260001`), one global sequence restarting each January, stored as text. (2) It is taken in the same transaction as the decision, by one atomic UPDATE of a per-year counter row; a rollback returns it; never reused; rejected decisions take none; void records keep theirs. (3) Who gets one: bills at approval (not overseas `SUB-` subscription bills), payroll runs that pay internal salaries at approval, each statutory remittance payment, each insurance claim payment; payments of a bill share the bill's voucher. Bank statements, internal transfers and FX conversions are excluded. (4) Re-approval of a bill or a re-payment of a claim keeps the first number. (5) Records approved before release get no voucher; numbering starts with the first approval after release.
- **Compatibility:** additive (nullable columns, new counter table, partial unique indexes). Downgrade drops them and loses issued numbers.
- **Related References:** `be/finance/vouchers.py`, `be/migrations/versions/0085_voucher_numbers.py`, `be/tests/test_voucher_numbers.py`, `fe/tests/ui/finance-voucher.spec.js`, `docs/finance-module/document-naming-bill-ids-and-vouchers-plan.md`.

### D-064 — Salary Payment PDFs Get a Second Copy in the Employee Folder
- **Status:** Accepted, December 2, 2026.
- **Decision:** (1) Every generated salary payment PDF is also saved to `hr/employees/<id>-<name-slug>/salary-payments/<yyyy>/` under the same file name; the main copy in `hr/salary-payment-docs/<yyyy>/<yyyy-mm>/` stays the one the database points to. Word drafts are not copied. (2) A failed second copy is logged and never fails the document. (3) No copy is put under `finance/`: D-8b keeps salary data out of the finance year folders so they can be shared. (4) Folder names keep the existing lowercase `<id>-<slug>` format. (5) Documents generated earlier are copied by `scripts/copy_salary_docs_to_employee_folders.py` (dry run by default, never overwrites).
- **Compatibility:** additive; local storage driver only (the Google Drive driver is unchanged).
- **Related References:** `be/storage.py`, `be/file_layout.py`, `be/scripts/copy_salary_docs_to_employee_folders.py`, `be/tests/test_hr_file_layout.py`.

### D-065 — Taxable / Non-taxable Label on Vendor Bills
- **Status:** Accepted, December 3, 2026. Built on `feature/bill-tax-status` (migration 0086).
- **Decision:** (1) A bill carries `tax_status` (`taxable`, `non_taxable` or empty) and a vendor carries `default_tax_status`, which fills new bills. It is a label only: no total, VAT, withholding or report figure changes. The older vendor `tax_treatment` field is not reused. (2) A person taking a bill out of Draft (submit, or approve on save) must choose one. Subscription charges and importer rows are never blocked when the vendor has no default, and overseas `SUB-` bills are exempt. (3) It can be changed at any time, also on a paid bill, by anyone with `finance.bill.write`, without re-approval; once the bill has left Draft it cannot be emptied. Each change writes `bill.tax_status_changed`. (4) Existing bills stay empty (no backfill); the Bills list filters Taxable, Non-taxable and Missing. (5) The bills import file takes an optional `tax_status` column, the bills export and the read-only MCP bill list show the value. (6) One year of existing bills can be labelled once from a spreadsheet with `scripts/label_bill_tax_status.py` (empty bills only; see the production runbook). (7) **Amended December 3, 2026:** the label applies to EGP bills only. A bill in any other currency is never asked for it, never takes the vendor default, shows no value, is not listed under Missing and is refused an explicit value; changing a bill away from EGP empties it. The model clears it on every write, and migration 0088 cleared existing values.
- **Not in scope:** expenses that are not bills (bank fees, salaries, payroll taxes, social insurance, manual money out), a default from the category, tax calculation or filing, and the accountant's shared sheet export.
- **Compatibility:** additive nullable columns with check constraints; downgrade drops them and the values. An API client that creates approved bills for a vendor without a default must now send `tax_status`.
- **Related References:** `be/finance/tax_status.py`, `be/migrations/versions/0086_bill_tax_status.py`, `be/finance/services/bills_service.py`, `be/tests/test_finance_bill_tax_status.py`, `fe/public/js/finance-bills.js`, `fe/tests/ui/finance-bill-tax-status.spec.js`.

### D-066 — 2025 Records Get Voucher Numbers by Migration
- **Status:** Accepted, December 3, 2026. Migration 0087. Amends D-063 point (5) for 2025 only.
- **Decision:** (1) The accountant sheet's expense entry number is the HRFlow voucher number for every year, so the 2025 records entered before numbering existed are numbered once. (2) Migration 0087 numbers approved bills (not overseas `SUB-`), salary runs that pay internal salaries and unreversed statutory remittances whose date is in 2025, as `25nnnn` in date order. A bill's date is its first payment, or its issue date while unpaid. (3) Existing numbers never change. (4) 2023, 2024 and 2026 are not touched.
- **Compatibility:** data only. Runs on the next production deploy. Downgrade clears all `25nnnn` numbers.
- **Open:** historical imports of 2026 still take numbers at import time, in import order; to be changed before 2026 is imported.
- **Related References:** `be/migrations/versions/0087_voucher_numbers_2025.py`, `be/tests/test_voucher_numbers_2025_migration.py`.

### D-067 — Yearly Accountant Sheet Export (first slice: draft, no schema change)
- **Status:** Accepted, December 3, 2026. Built on `feature/accountant-sheet-export`.
- **Decision:** (1) `GET /api/finance/reports/accountant-sheet?year=` generates the accounting office's Arabic sheet from the Local-book ledger in the approved layout (original columns A–P, then `وارد` and `منصرف` split by EGP account). It needs `finance.report.read` and `finance.payroll.read`, and writes an export audit. The look (colours, fonts, widths, heights, tax-status colouring) comes from `be/finance/accountant_sheet/template.xlsx`, made from the accountant's own sheet and holding styles only, no value; a test keeps it that way. (2) The expense entry number is the voucher number, written as the number alone (`yynnnn`, without the `V` HRFlow shows). (3) Salaries paid in USD show as an exchange into cash EGP at the run's rate, then the EGP salary. (4) Salaries and remittances are taxable; a bill uses its own label; bank fees from the ledger are taxable (a fee entered as a bill keeps the bill's label). (5) A corrected entry and its reversal are both left out; a refund keeps both. (6) Lines with no accountant category or tax status get an orange category cell and are listed on a `Review` tab. (7) No employee name or per-employee amount appears in a description.
- **Not in this slice:** overrides and mapping rules, moving dates or combining lines, an entered opening balance, keeping shared copies.
- **Related References:** `be/finance/accountant_sheet/`, `be/tests/test_accountant_sheet_export.py`, `fe/tests/ui/finance-accountant-sheet.spec.js`.

### D-068 — Analytics Page, Separate from Reports
- **Status:** Accepted by the owner, December 3, 2026. Plan: `docs/finance-module/analytics-page-plan.md`.
- **Decision:** (1) A new Finance page, Analytics, sits beside Reports & Export, which is unchanged. (2) One currency at a time (USD or EGP); a converted total needs a new decision and an owner-maintained rate. (3) Egypt and US are the consolidated figures split by the book of the receiving account; money between the two companies is never revenue. (4) Analytics counts only money linked to an invoice, a revenue receipt, or money with a revenue category; anything else shows as "Not counted, needs review". Existing reports keep their rule. (5) A year with no US receipts reads "No US revenue recorded", with no US percentage change. (6) For later phases: a salesperson's sales collected is the commission base; a running period cannot be marked paid; access is `finance.report.read` for revenue, `finance.commission.read` and `.write` for commissions.
- **Compatibility:** no schema change. `revenue-breakdown` rows gain `customer_id` and `counted`; its totals and exports keep their columns.
- **Phase 3 (Commissions):** the Commissions tab lists periods per salesperson, with a statement that can be printed or downloaded as Excel (downloads are audited). Settling a period that has not ended is now refused by the server (400) for every client, including the older commission report.
- **Phase 4 (Sales performance):** needs `finance.commission.read`. Every figure comes from accrued commission rows (`GET /api/finance/commissions/performance`); products are each commission split over its invoice's lines by line total, in cents, so the parts add up to the row.
- **Hub and income report:** see D-069 (hub) and D-070 (Egypt income report) below.
- **Related References:** `fe/public/js/finance-analytics-page.js`, `be/tests/test_finance_analytics_page.py`, `fe/tests/ui/finance-analytics-page-revenue.spec.js`.

### D-068 — Accountant Sheet: Petty Cash Rule, Arabic Wording and Overseas Money as Invoices
- **Status:** Accepted, December 21, 2026. Migration 0092. Amends D-067.
- **Decision:** (1) Every bill has an accountant category. HRFlow categories with no direct match map as `Facilities & Maintenance` → `تجهيزات`; `Infrastructure`, `Robot/R&D Equipment` → `أصول`; `Other`, `Operating Expense`, `Robot`, `SaaS` → `نثريات`. Anything unmapped also becomes `نثريات` and is listed on the Review tab. A bill from a vendor named `Miscellaneous…` is `نثريات` and its description is its item text alone, except a machine or piece of furniture (server, machine, printer, computer, desk, chair…), which is `أصول` (amended December 21, 2026). (2) Lines that need a person are no longer coloured; the Review tab lists them. (3) English wording is put into Arabic: a built-in glossary, then stored translations (`finance_sheet_translations`), then, when `ANTHROPIC_API_KEY` is set, a translation made once and stored. Only the item text of vendor bills is sent; ledger notes, names, amounts and account details never are, and vendor names stay as written. What cannot be translated stays English and is listed. (4) A transfer from the overseas book into a Local account shows as an invoice: `فاتورة رقم <number> (تحويل للحساب الدولاري …)`. The number is typed in the transfer's reference or note (`Invoice #…`), else `YY01nnnn` in date order (`26010001`), saved on the transfer at the first export in `finance_account_transfers.invoice_number` so it never changes. Transfers out stay transfers.
- **Compatibility:** additive column (unique when set) and table; the export now writes (numbers and translations) and commits. Downgrade drops both.
- **Open:** the translation key is not set in production until it is added to the host `.env`; without it the glossary applies and the rest is listed.
- **Related References:** `be/finance/accountant_sheet/translation.py`, `labels.py`, `rows.py`, `be/migrations/versions/0092_sheet_invoice_numbers_translations.py`.

### D-075 — Voucher Numbers Are Shown as the Sequence Alone, and 2026 Is Renumbered in Date Order
- **Status:** Accepted, December 22, 2026. Amends D-063 and D-066.
- **Decision:** (1) A voucher number is still stored as `YYNNNN`, but every screen and export shows only the sequence (`63`, no year, no leading zeros, no `V`) through `vouchers.display`. A sheet is per year, so the number is unambiguous there. Searching still accepts the full stored number. (2) The 2026 numbers are renumbered once by `be/scripts/renumber_vouchers.py`: records on the accountant sheet get 1..N in the sheet's own order (date, then entry order); records that hold a number but are not on the sheet (void or outside the Local book) follow in their old order. The year's counter moves to the last number. (3) This overrides "a number is never reused" of D-063 for that one run; afterwards the rule holds again. New approvals take the next number in approval order, so a late entry can sit out of date order. (4) 2025 is not renumbered; it is already in date order (D-066).
- **Why:** the owner wants the accountant sheet's entry numbers to start at 1 and rise down the sheet; approval order made them jump.
- **Related References:** `be/finance/vouchers.py`, `be/scripts/renumber_vouchers.py`, `be/tests/test_renumber_vouchers.py`, `docs/finance-module/voucher-renumbering-plan.md`.

### D-072 — Miscellaneous Internet Stays Internet; Customs Is Non-taxable
- **Status:** Accepted, December 21, 2026. Amends D-068 and D-071.
- **Decision:** a Miscellaneous bill whose own category is Internet is filed under انترنت on the accountant sheet, not نثريات (the other Miscellaneous bills stay نثريات, machines and furniture أصول). With no label on the bill, customs wording (customs, Gomroky, جمرك, تخليص) is Non-taxable, like robot costs.
- **Why:** the accountant files internet under its own column; the user decided customs and robot shipping are non-taxable.
- **Related References:** `be/finance/accountant_sheet/labels.py`, `rows.py`, `be/tests/test_accountant_sheet_export.py`.

### D-071 — Robot Costs, Tips and Assets on the Accountant Sheet
- **Status:** Accepted, December 21, 2026. Extends D-070.
- **Decision:** with no label on the bill, the sheet files robot-category bills (customs wording excluded) and tips as Non-taxable, and assets (machines and furniture) as Taxable. A label on the bill still wins. Customs, tools and other Miscellaneous items stay empty until decided one by one.
- **Why:** the 2026 hand sheet has robot costs non-taxable (3 of 3), tips non-taxable (4 of 4) and assets taxable (2 of 2); the other Miscellaneous types are mixed.
- **Related References:** `be/finance/accountant_sheet/labels.py`, `rows.py`, `be/tests/test_accountant_sheet_export.py`.

### D-070 — Accountant Sheet Files Internet, Transport and Medical by Category
- **Status:** Accepted, December 21, 2026. Amends D-067.
- **Decision:** When a line on the accountant sheet has no tax label of its own, its category decides: Internet is Taxable; Transportation and Medical Insurance (bills and insurance claim payments) are Non-taxable. The bill's own category counts even when a Miscellaneous bill is filed under نثريات. A label set on the bill still wins.
- **Why:** the 2026 hand sheet has every internet line taxable (10 of 10) and every transport and medical line non-taxable (5 of 5, 8 of 8); those lines showed empty in the export.
- **Related References:** `be/finance/accountant_sheet/labels.py` (`CATEGORY_TAX`), `rows.py`, `be/tests/test_accountant_sheet_export.py`.

### D-069 — Vendors Default to Taxable, Except Miscellaneous
- **Status:** Accepted, December 21, 2026. Migration 0093. Amends D-065.
- **Decision:** (1) A new vendor's default tax status is Taxable unless someone chooses another, except a vendor named `Miscellaneous…`, which has no default because its bills differ and a person decides each one. (2) Migration 0093 gives the same default to existing vendors that have none; a default someone chose stays. (3) The rest of D-065 is unchanged: a person taking a bill out of Draft still must choose when the vendor has no default.
- **Why:** in the 2026 hand sheet every vendor bill outside Miscellaneous is taxable (30 of 30 marked); only Miscellaneous varies. The few exceptions in 2025 (a handful of Carrefour, Trust Stores and Alfuttaim bills) are changed on the bill itself.
- **Compatibility:** data only. Downgrade does nothing.
- **Related References:** `be/finance/tax_status.py`, `be/migrations/versions/0093_vendor_default_taxable.py`, `be/tests/test_vendor_default_taxable.py`.

The following items are established architectural baseline rules or future roadmaps rather than standalone decision entries:

- **Modular Monolith Architecture:** Established architectural pattern canonically documented in [02-architecture-and-domain-boundaries.md](02-architecture-and-domain-boundaries.md).
- **SQL Persistence & Google Sheets Export Role:** Verified operational facts documented in [01-repository-baseline.md](01-repository-baseline.md) and [02-architecture-and-domain-boundaries.md](02-architecture-and-domain-boundaries.md).
- **Statutory Obligations Workflow Scope (VAT & Annual Income Tax):** Multi-tax obligation tracking is planned roadmap work, not an accepted implementation decision.
- **Branch-Specific Test Status and UI Defects:** Ephemeral test suite results and branch-specific UI defect fixes are historical branch records, not durable product context.

### D-069 — Analytics Hub: Gallery, Report List, Search and Customize
- **Status:** Accepted by the owner, December 6, 2026. Built (PR 218). Plan: `docs/finance-module/analytics-hub-plan.md`.
- **Decision:** (1) Analytics opens on a gallery of reports; each report is its own page with its own address and a report list beside it; tabs exist only inside one report. (2) Every report is one registry entry; new reports arrive switched off and the owner switches them on in Customize (switch, group, order, pin). (3) Preferences are kept in the browser for now. (4) A report is listed only for roles holding its permission; every endpoint keeps its own check. (5) Nothing is added to Reports & Export.
- **Not yet:** card previews, folding the list to icons, a phone bottom sheet, server-side preferences.
- **Related References:** `fe/public/js/finance-analytics-hub.js`, `fe/tests/ui/finance-analytics-hub.spec.js`.

### D-070 — Egypt Income Report (All Money In, By Source)
- **Status:** Accepted by the owner, December 6, 2026. Built (PRs 219, 220 and this one). Plan: `docs/finance-module/income-report-plan.md`.
- **Decision:** (1) A report for the Egyptian entity (Local book) only, for the owner and the accountant, showing all money in by source: customer invoices, direct and other receipts, money from the US company, and money needing review. (2) It reuses the Local profit and loss classification and shows a reconciliation to it per currency, with the difference never hidden. (3) Money from the US company is recorded as a transfer; no invoice is used. A receipt on an intercompany invoice is grouped with it. (4) Figures follow the ledger, so a transfer with a money-in row counts and is flagged when not settled. (5) Currencies are never added; EGP is shown only as credited. (6) Read-only: Classify uses the existing transaction editor. (7) The Excel export is audited and formula-safe and carries the note that no written services agreement is on file. HRFlow never works out tax.
- **Related References:** `be/finance/services/reports_service.py` (`get_income_by_source`), `be/finance/services/excel_exporter.py`, `be/tests/test_finance_income_by_source.py`, `fe/public/js/finance-analytics-income.js`, `fe/tests/ui/finance-analytics-income.spec.js`.

### D-071 — Employee Arabic Full Name
- **Status:** Requested by the owner, December 13, 2026.
- **Decision:** Employees get an optional Arabic full name (`employees.legal_name_ar`), for new and existing records. It is one of the personal details (D-036): same `hr.employee_personal.*` permissions, never in the list or detail responses. It accepts Arabic letters only. Intended uses are the Arabic payroll export and, on request, documents such as an Arabic HR letter.
- **Related References:** `be/migrations/versions/0089_employee_legal_name_ar.py`, `be/tests/test_employee_personal.py`.

### D-072 — Payroll Excel Workbook
- **Status:** Requested by the owner, December 16, 2026; layout approved from samples.
- **Decision:** One or several payroll runs export to an Arabic workbook, simple or full, with one tab per run, a settings tab holding each month's exchange rate and tax parameters, and a summary tab. It covers internal salaries only: external salaries and external-source bonuses or commissions are left out. A cell holds a formula only where the formula reproduces the figure the run stored; otherwise it holds the stored figure. Names use the Arabic name (D-071), then the legal name. As in the company's earlier sheet, the journal entry covers the salary-tax table only, and the national ID column is left blank. Permission is `finance.payroll.read`, and each download is recorded in the export audit.
- **Related References:** `be/finance/services/payroll_workbook.py`, `be/tests/test_payroll_workbook.py`, `fe/tests/ui/payroll-workbook-export.spec.js`.

### D-073 — Q1 2026 Medical Reimbursements Converted From Bills to Claim Payments
- **Status:** Decided by the owner, December 16, 2026. Applied to production the same day.
- **Decision:** (1) All medical insurance claims go through HR claim payments (D-053), not vendor bills. (2) The four January to March 2026 reimbursements that had been imported as paid Miscellaneous bills (BILL-2026-0006, 0019, 0031, 0042) are now paid claims in the Outpatient Care category. (3) Each existing ledger row was kept (same account, date, amount and running balance) and relabelled from `bill_payment` to `insurance_claim`; the voucher number moved to the claim; the bill, its lines and its payment record were deleted. This was a one-off exception, approved by the owner, to "no direct database edits"; no ledger row was added or deleted and no month-end balance changed. (4) Reimbursements recorded as bills before 2026 stay as they are (claims dated before 2026 are not payable, D-053).
- **Follow-on:** the January to March bills import files must not be committed again with those four rows.
- **Related References:** `be/scripts/fix_2026_q1_medical_bills_to_claims.py`, D-053.

### D-074 — Bonuses and Commissions Are Taxed With the Salary
- **Status:** Decided by the owner, December 17, 2026.
- **Decision:** An employee's internal bonuses and commissions are taxable income of the month. They are NET amounts, like the salary: the salary and the bonuses are grossed up together as one net, and the tax is computed on that combined gross (annualised brackets; a flat-tax employee pays the flat rate on the bonus gross). This is how the accountant sheet computes it. The salary line still pays only the salary; the bonus lines pay the bonuses; the extra tax is borne by the company, as for the salary. External-source bonuses are not taxed here. The tax follows every change to a draft run or preview (add, remove, carry-forward) and is derived from the line's recurring snapshot, so it is repeatable. Paid, partially paid and processing runs are never re-taxed.
- **Not changed:** runs already paid before this decision keep their stored tax; April and May 2026 are 56,200 and 27,742 EGP lower than the sheet because of it. An employee with a bonus and no internal salary line has nothing to tax it on and is left as before.
- **Related References:** `apply_taxable_variable_pay` in `be/finance/services/payroll_calculation_helper.py`, `be/tests/test_payroll_variable_pay_tax.py`, D-072.

### D-076 — Platform With a Separate Support Service
- **Status:** Accepted by the owner, December 25, 2026. The base (M1) is built; nothing is deployed.
- **Decision:** (1) HRFlow stays one service for HR, Finance and sign-in, and gains a home page with app cards. (2) One new Support service runs two apps, Contracts and Support Desk, with its own PostgreSQL database. A split into three services was considered and refused. (3) Staff sign in through HRFlow with company Google accounts; Support receives a 1-hour token and keeps its own session. (4) One hostname per service shares pages and API: `hrflow.` and `support.`; `help.` is reserved for a later client portal. (5) Support cover belongs to a product at a site, and one site can have several contracts. (6) HRFlow owns customers, products and invoices; Support sends billing requests and Finance issues the invoice. (7) A manager can mark a client as trusted, with a limit per currency, to start on-demand work before payment. (8) `support/fe` uses Vue 3, TypeScript and Tailwind; `fe/` keeps its no-framework rule. (9) No screen is built before its design is approved.
- **Left out by the owner:** Egyptian data protection law, a formal complaint procedure, and credit notes.
- **Related References:** `docs/platform/architecture-plan.md`, `docs/platform/implementation-plan.md`, `docs/platform/deployment-and-cloud-plan.md`, `docs/platform/ux-design-phase.md`.

### D-077 — Sign-in and Permission Choices for the New Apps
- **Status:** Accepted by the owner, December 27, 2026. Not implemented; until SIGN-1b is merged, a person still has one role.
- **Decision:** (1) A person may hold two roles: one for HRFlow and one for Contracts and Support Desk. This replaces the single-role rule of D-011 and D-012 for the new apps only; there is still at most one role per area. (2) Super Admins receive the new permissions automatically. Nobody else does. (3) M2 records the last real action in Support but does not end idle sessions; the limit is built with CLD-3. (4) "Sign out everywhere" keeps a person's API tokens when they do it themselves, and says so. When an administrator does it, the tokens are cancelled.
- **Why:** (1) combined roles would multiply with every mix of jobs; (2) a Super Admin can take any role's rights anyway; (3) the limit also needs a change in HRFlow's own screens; (4) signing out of a browser should not break a person's other tools.
- **Related References:** `docs/platform/m2-story-plans.md`.

### D-078 — Design of Contracts and Support Desk Accepted
- **Status:** Accepted by the owner, December 27, 2026. Design only; not implemented.
- **Decision:** (1) The clickable mock-ups are the reference for the build. (2) Home is used only to choose an app; apps are switched from a strip on the left, also on HRFlow pages. (3) Clients and Distributors are shared pages in both apps, not a separate app. (4) Tickets are New, Open, Waiting, Resolved or Closed, with fixed close reasons, a client conversation and a team discussion, on a full screen. (5) Installed versions are part of a site's details; sites have follow-ups. (6) Most clients buy through distributors and get one free year of support. (7) Contracts are paid by bank transfer or Stripe link, marked by hand until a Stripe integration later.
- **Not covered:** reissue, daily check and the other screens listed as not drawn; instalments stay as planned until the owner decides. Try-outs and the accessibility check are still to do.
- **Related References:** `docs/platform/mocks/README.md`, `docs/platform/architecture-plan.md` (sections 4, 7 and 9).

### D-079 — Support Staff Work in Both Apps
- **Status:** Accepted by the owner, December 27, 2026. Not implemented.
- **Decision:** (1) Support staff are responsible for both contracts and tickets, so they work in both apps: they see contract amounts, create and edit contracts, and ask Finance for invoices. The Contracts officer role stays for someone who does not work on tickets. Waiving charges and early release stay with managers, and invoices with Finance. Contracts and Support Desk are separate only to keep navigation clean and organized. This replaces "agents cannot see prices beyond the ticket". (2) Two permissions are added: pricing extra work on a ticket and asking for its invoice (agents and managers), and managing product releases (managers). (3) The account menu, sign-out and sign-in screens are approved; while sign-in is unavailable, buttons that save something are switched off.
- **Related References:** `docs/platform/architecture-plan.md` (section 5), `docs/platform/m2-story-plans.md` (SIGN-1a, SIGN-3c), `docs/platform/mocks/round-0/README.md`.

### D-080 — Clients and Distributors in the New Apps
- **Status:** Accepted by the owner, December 27, 2026. Not implemented. Points 1 and 2 are superseded by D-083; points 3 and 4 stay.
- **Decision:** (1) Every HRFlow customer appears as a client, except group companies and those marked "distributor only". (2) A distributor is also an HRFlow customer, because it can be invoiced. (3) Cover and money columns stay off the client pages until their data exists (M5 and M6); no zeros are shown in their place. (4) Moving a duplicate client's records to the right client is a new story, CON-12, built in M5 before the real contracts are imported.
- **Related References:** `docs/platform/m3-story-plans.md`, `docs/platform/implementation-plan.md` (CON-12).

### D-081 — Development First, Deployment Last, with Checkpoints
- **Status:** Accepted by the owner, December 27, 2026.
- **Decision:** (1) All development milestones come first: M3, M5, M6, M8, M9, M10. The deployment milestones follow: M4 (laptop test), M7 (cloud and Contracts go-live), M11 (Support Desk go-live). Milestone numbers do not change. (2) Every development milestone has at least one checkpoint before its demo, where the owner tries finished work on the test stack with made-up data.
- **Reason:** The owner wants to concentrate on development, and to verify it in small steps instead of once at the end.
- **Consequence:** No real use of the new apps before M10 is accepted. HRFlow's own releases and backups are not part of this delay.
- **Related References:** `docs/platform/implementation-plan.md` (sections 1 and 2a), `docs/platform/deployment-and-cloud-plan.md` (section 7), `AGENTS.md` (delivery rules).

### D-082 — Two Deployment Phases With Mandatory Gates
- **Status:** Phases chosen by the owner, December 27, 2026. Not implemented.
- **Decision:** (1) Phase 1 makes HRFlow's releases, backups, settings and tests safe on the current setup, beside the development milestones. Phase 2 is the live cloud and comes after M10, as D-081 says. (2) Each phase has a gate that only the owner marks as passed, and no live data enters the cloud before gate 2. (3) The environments are a local test copy on demand, BETA and PROD. BETA is created in the cloud with the same setup as PROD. (4) PostgreSQL becomes the only database; SQLite is retired in phase 1. (5) One registry in the repository names every setting. TEST keeps its values in a local `.env`; the secrets of BETA and PROD go to Google Secret Manager (owner, December 28, 2026).
- **Open:** whether BETA replaces the laptop in M4 (proposed); cloud provider, layout, region and budget (CLOUD-1).
- **Related References:** `docs/platform/deployment-phases.md`, `docs/platform/implementation-plan.md`, `docs/platform/deployment-and-cloud-plan.md`.

### D-083 — Clients and Payers Are Separate, and Cover Belongs to Each Product
- **Status:** Accepted by the owner, December 28, 2026. Not implemented. Replaces points 1 and 2 of D-080.
- **Decision:** (1) A client (who we serve) belongs to the Support service; a customer (who we invoice) belongs to HRFlow Finance. Neither list is copied to the other. (2) Finance matches a payer to a customer once, at its first billing request. (3) Hospitals, clinics and distributors are one client list. (4) Cover belongs to each product at a site, not to the client. Its reason is annual support, on-demand work, free first year, cloud subscription, free by our decision, or grace. (5) "Bought through" is recorded on each product a client uses. (6) Contracts opens on clients with a contract or deal, Support Desk on tickets, and other clients are found by search. A new client needs only a name.
- **Reason:** Customers in Finance often have no contract, many supported clients are never billed, and one client can have a cloud product beside one under annual support or without cover. One shared list made every app heavier.
- **Consequence:** M3 no longer copies customers from HRFlow, and Finance no longer reviews new clients. Fast adding can create duplicates, which are hinted at while typing and corrected with CON-12. A manager must enter when a cloud subscription ends.
- **Related References:** `docs/platform/architecture-plan.md` ("Clients, products and payers", "Why a product is covered"), `docs/platform/m3-story-plans.md`, `docs/platform/implementation-plan.md`.

### D-084 — Contract, Free Year and Grace Rules for M5
- **Status:** Accepted by the owner, December 28, 2026. Not implemented.
- **Decision:** (1) A contract is billed to the distributor by default; staff can change it to the client. (2) The free first year starts on the installation date and is given for each newly bought product, not once per client; staff start it, and a cloud product gets none. (3) A manager may give grace before cover ends. (4) A contract is one year by default, and staff may change the end date. (5) If payment comes after the start date, the agreed dates do not move and cover runs from the day of payment.
- **Reason:** Cover belongs to each product (D-083), and end dates must stay stable so that renewals and aligned contracts are predictable.
- **Related References:** `docs/platform/m5-story-plans.md` (section 1), `docs/platform/architecture-plan.md` (section 4).

### D-085 — Client Search Box: One List
- **Status:** Accepted by the owner, December 28, 2026. Design only; not implemented.
- **Decision:** (1) A client is chosen everywhere with one search box: a single list under the field, one row per client. A list with a preview panel was drawn and not chosen. (2) "Add as new" is the last line; a similar client is a hint above it and never blocks. (3) The site is asked after the client, only when there are several. (4) A newly added client is chosen at once, with optional phone and contact name in the same place.
- **Reason:** The box is used while someone is talking, so speed matters most, and one layout works in a window, a side panel and on a phone.
- **Consequence:** The long "New client" form is not built; see D-086 for adding on purpose. In the New ticket window this replaces the "Who is it?" list of site and client pairs, and its "Client not registered" line becomes "Open without a client", offered to everyone. No separate path is designed for a site that is not registered.
- **Related References:** `docs/platform/m3-story-plans.md` (CLI-1, CLI-3a, CLI-3c), `docs/platform/mocks/round-1/README.md`.

### D-086 — Client, Site, Contact, Product and Distributor Screens
- **Status:** Accepted by the owner, December 28, 2026. Design only; not implemented.
- **Decision:** (1) A client is added in two ways: "Add as new" in the search box, and a "New client" button that opens a window with only the name and shows similar clients while typing. (2) Support Desk has no Clients or Distributors menu pages; "Find a client" is in the top bar. (3) Cover and "bought through" are shown on each product. (4) A save that would overwrite another person's change is refused, shows what they changed and keeps the typed text. (5) Products are not added here; each has "we support this", "support is included in the subscription" and "invoice its support as".
- **Reason:** Adding on purpose, or into an empty list, must not depend on searching first. The rest follows D-083.
- **Related References:** `docs/platform/m3-story-plans.md`, `docs/platform/mocks/round-1/README.md`.

### D-087 — M5 Screens: Contracts and Cover
- **Status:** Accepted by the owner, December 28, 2026. Design only; not implemented.
- **Decision:** (1) The client page shows cover grouped by site. (2) Grace given after cover has ended counts the days since it ended as covered. (3) "Where did you check it?" on confirming a cloud subscription is optional. (4) Only managers see the monthly list of decisions. (5) Only managers choose the SLA policy on a contract. (6) Officers see "Released, not paid" on the dashboard. (7) Officers may mark "Not renewing", with a written reason. (8) A duplicate client is moved in a step-by-step window. (9) The contract page shows the SLA policy.
- **Reason:** Staff are often on the phone, so the answer is shown where the product is, and officers see what they need to answer a client. Choices that change what a client is owed stay with managers.
- **Related References:** `docs/platform/m5-story-plans.md`, `docs/platform/mocks/round-1/m5-screens.md`.

---

### D-088 — Home Page Redesign
- **Status:** Accepted by the owner, December 28, 2026. Design only; not implemented.
- **Decision:** (1) Each app is one large card with a round icon in the app's own colour, centred under the greeting; no menu on the left. (2) The whole card is the one target; waiting lines are no longer links. (3) Two apps use large cards, three to six a grid of three. (4) The account menu stays as it is. (5) The work is story SIGN-6f in M3.
- **Reason:** Home is used for a few seconds. The first layout looked empty with one or two apps and gave no difference between apps.
- **Consequence:** No new token. Counts for Contracts and Support Desk still wait for HRFlow to be able to ask Support.
- **Related References:** `docs/platform/mocks/round-0/home.md`, `docs/platform/m3-story-plans.md`.

### D-089 — A Pay Change Inside a Payroll Period Gives One Line at the Later Rate

- **Status:** Accepted by the owner, December 29, 2026.
- **Decision:** When two compensation rows of one component overlap a payroll period, the run takes one line for that component from the row with the later start date, for the full period, and adds the warning `PAY_CHANGED_IN_PERIOD` with both amounts. The warning does not block submission.
- **Reason:** A raise dated after the 1st made two base lines, which `uq_payroll_lines_base_pay` refused, so the month could not be saved. No proration (D-045).
- **Consequence:** A mid-month raise pays the new rate for the whole month unless the amount is changed by hand.
- **Related References:** `be/finance/services/payroll_service.py`; `be/tests/test_payroll_mid_month_raise.py`.

### D-090 — Two Permanent Branches: `main` for Development, `production` for Releases

- **Status:** Accepted by the owner, December 29, 2026.
- **Decision:** (1) `main` stays the development branch for every pull request. (2) `production` holds the last release and starts at `v1.4.17`. (3) A release moves `production` forward to a tested commit of `main` without a new commit, so the tested commit and the released commit are the same. It is a minor or major version. (4) A hotfix is made from `production`, released as a patch version, and merged back into `main` with a merge commit. (5) The Release workflow refuses a release while `production` has a commit that `main` lacks. (6) Unfinished work is merged in small pieces and stays hidden in production; there are no long-lived feature branches.
- **Reason:** Releases were always the latest `main`, so an urgent fix would have shipped all unreleased work with it.
- **Alternatives not chosen:** `develop` plus `master` (every tool and session targets `main` already, and a release would be a new, untested merge commit); a release branch per version (only one version is live); fixing on `main` and cherry-picking (easy to pick too much or too little; kept only for a fix that is already on `main`).
- **Consequence:** `production` is the last release even when its deployment failed or was rolled back; that is corrected with a hotfix. HRFlow and Support share the branch. Separate version tags come with DEP-9; if Support ever needs its own hotfix line, that is a new decision.
- **Related References:** `AGENTS.md` ("Branches and Releases"), `deploy/prod/RUNBOOK.md`, `docs/platform/deployment-phases.md`, `.github/scripts/release-plan.sh`, `be/tests/test_release_plan.py`.

### D-091 — M6 Billing Rules and a Test Copy With Real Data

- **Status:** Accepted by the owner, December 29, 2026. Not implemented.
- **Decision:** (1) A contract has one invoice and one payment. Instalments are not built, and story BIL-4 is removed. A site or product added later still has its own invoice. (2) An imported contract that names an HRFlow invoice is linked only after the accountant confirms it. (3) The owner may run a test copy of HRFlow with Contracts and Support Desk on a clone of production HRFlow, on the development PC only. Agents build it with made-up data and never run it on real data. (4) The M6 story plans and the five new M6 screens are approved.
- **Reason:** Instalments are not used now. A typed invoice number can be wrong. Payer matching and linking need real customers and invoices to be judged.
- **Consequence:** Replaces the instalment rules of the architecture plan. Adds an exception to the rule that real data goes only where the go-live checklist has passed.
- **Related References:** `docs/platform/m6-story-plans.md`, `docs/platform/architecture-plan.md`, `docs/platform/deployment-and-cloud-plan.md`.

### D-092 — A Smaller M8, Built Beside M6

- **Status:** Accepted by the owner, December 29, 2026. Not implemented.
- **Decision:** (1) M8 records released versions, what each site runs, its history and a list of sites. (2) Connection details (SYS-4) are removed: no TeamViewer or other access data is recorded. (3) Site follow-ups (SYS-6) and the import of current systems are later; the import is done before go-live. (4) Only installed software has systems; a subscription product has none. (5) M8 may be built beside M6, with one builder each. (6) The decisions in section 1 of the M8 story plans are accepted. (7) No environment is recorded: every system is in live use.
- **Reason:** Remote sessions all use TeamViewer, whose details arrive by email. One installed application and one cloud service are sold, so the rest is not needed yet.
- **Consequence:** Changes the order of D-081 for M8. The new M8 mock-ups still need approval.
- **Related References:** `docs/platform/m8-story-plans.md`, `docs/platform/implementation-plan.md`, `docs/platform/architecture-plan.md`.

### D-093 — M9 Tickets Before Deadlines and Scanner

- **Status:** Accepted by the owner, December 30, 2026. Not implemented. The owner approved the M9 story plan, its new screens and its proposals A to E the same day.
- **Decision:** (1) M9 has no deadlines: the queue is ordered by priority, then by how long a ticket is open or waiting; deadline columns and notices come with M10. (2) No virus scanner is chosen yet: attachments are built in M9, stored, and cannot be opened until a scanner is connected. (3) Everyone who works tickets is told of a new ticket nobody owns. (4) Only people who may work tickets can be assigned or mentioned. (5) A ticket waiting for the client with nothing logged for 3 working days reminds its owner once. (6) A Support Desk count on the Home page is later. (7) "Sites" stays in Support Desk's menu (left open by D-092).
- **Reason:** Tickets can be used and checked before the clocks and the money of M10; the scanner choice stays open, as for contract files.
- **Consequence:** A scanner must be connected before go-live, or staff cannot open attached or signed files.
- **Related References:** `docs/platform/m9-story-plans.md`, `docs/platform/implementation-plan.md`, D-092.

### D-094 — Stripe Is an Account in HRFlow, Recorded From Stripe Files

- **Status:** Accepted by the owner, December 30, 2026. Import built (REV-S3).
- **Decision:** (1) Stripe is a USD bank account (account number `STRIPE`); this replaces the "no Stripe account" part of D-029. (2) Each payment is revenue on its day, its fee a separate bank fee; a payout is a transfer to the bank, never revenue. (3) A refund row returns as much of the fee as its `fee` column says; blank means Stripe kept it. (4) A part refund of a subscription payment reduces revenue by that part; a part refund of an invoice payment is recorded by hand.
- **Reason:** Revenue is counted per customer payment, and the account's balance must follow Stripe's.
- **Consequence:** Payouts recorded before as revenue must not also be imported.
- **Related References:** `docs/finance-module/product-revenue-and-stripe-plan.md`, D-029.

### D-095 — M10 Money and Deadline Rules, and Fewer, Larger Stories

- **Status:** Accepted by the owner, December 31, 2026. Not implemented. The owner approved the M10 story plan, its new screens and its proposals A to H the same day.
- **Decision:** (1) The price of one paid hour is a saved rate per currency, editable on the ticket. (2) A critical job with no cover is priced after the work and Finance is asked at once, without the client's acceptance. (3) When work starts before payment, Finance is asked when the work is done, for the accepted price; a request already made stays. (4) Critical deadlines count around the clock. (5) From M10, stories are few and large: one pull request for each feature the owner can try. (D-094 is taken by the Stripe work.)
- **Reason:** Critical faults cannot wait for a price, an answer or office hours. Many small pull requests made earlier milestones slow.
- **Consequence:** Someone must be on duty for critical tickets, because notices show only in the app. `AGENTS.md` story-size and base-story rules do not apply from M10.
- **Related References:** `docs/platform/m10-story-plans.md`, `docs/platform/implementation-plan.md`, `docs/platform/architecture-plan.md`, `AGENTS.md`.

### D-096 — A Fourth Dark Theme and the M12 Theme Plan

- **Status:** Accepted by the owner, December 31, 2026. Not implemented.
- **Decision:** (1) Indigo (working name) joins Navy, Midnight and Graphite as a dark theme. Navy stays the main one; which of the others ship is decided later. (2) The themes stay in M12. (3) Small theme pictures under Light / Dark are the way to choose. (4) Without a saved choice every app starts in light. (5) In Midnight, "Scheduled" and payroll "Recorded" are teal and "Approved" uses the info colour. A status label never uses the main action colour. Proposed, to confirm with the Midnight pictures: part-paid labels are pink, because teal would then mean two things.
- **Reason:** People differ in what is comfortable to read for long. In Midnight the main action colour is violet, so a violet status would look clickable.
- **Consequence:** Every new screen is checked in each shipped theme. Replaces the earlier choice of three dark themes.
- **Related References:** `docs/platform/m12-dark-themes-plan.md`, `docs/platform/m12-ui-enhancements.md`.
