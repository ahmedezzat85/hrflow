# Document naming, bill IDs and voucher numbers (DOC-ID-1)

Status: plan approved 2026-12-02 (D-062). Slice 1 built on `feature/doc-naming-slice1`; slices 2 to 4 not started.

Related: `docs/file-storage/26-file-storage-layout-plan.md` (layout v1, `be/file_layout.py`), D-019 (bill drafts), D-033 (bulk import), D-057 (payroll run finalize).

## Why

1. Stored files have names nobody can read (`chq-0127295__341.pdf`, `<yyyy-mm>__<att_id>.pdf`) and bills are named by an internal database id.
2. `finance_bills.bill_number` holds the vendor's own invoice number. The company wants its own bill ID that is system-owned, sequential per year, and the same on the screen, the file name and the paper.
3. The company's Excel books carry a transaction (voucher) number per decision, archived on paper in running order. HRFlow has no equivalent.

These are three changes that can ship separately. Order is in "Slices".

## Part A. File names (new uploads and old files)

Folders do not change: `finance/<yyyy>/<type>/...` as in the layout plan. Only file names change. A name is decided once at write time and is not recomputed when data is edited.

| Type | Template | Example |
|---|---|---|
| Cheque | `<BANK>_CHQ_<chequeNo>_<CUR>_<MON>-<DD>-<YYYY>.<ext>` | `ARABBANK_CHQ_0127295_EGP_JAN-26-2026.pdf` |
| Bank statement | `<BANK>_STATEMENT_<CUR>_<MM>-<MON>-<YYYY>.<ext>` | `ARABBANK_STATEMENT_EGP_01-JAN-2026.pdf` |
| Sales invoice | `INV-<invoice_number>__<customer-slug>.<ext>` | `INV-25060002__edusoft.pdf` |
| Bill | `BILL-<YYYY>-<nnnn>.<ext>` (see Part B) | `BILL-2026-0001.pdf` |

Rules:

- `<BANK>`: the account's bank name, uppercase, spaces and punctuation removed. For an account with no bank name (cash) use the account name, same treatment.
- `<CUR>`: the account's currency code.
- Cheque date is the **issue date**. Statement date is the **statement period**, not the upload date; `<MM>` is the month number so a directory sorts by month.
- `<chequeNo>` is used exactly as stored or imported, leading zeros kept. Only characters Windows rejects are removed.
- `<MON>` is the English three-letter month, uppercase.
- Invoice number is made filename-safe (`/` and `\` and other rejected characters removed). Editing the number later does not rename the file.
- The attachment id no longer appears in cheque and statement names. Because two different files can then map to one name (front and back of one cheque, two imports of the same month), a name already owned by another attachment row gets `_2`, `_3`; no file is overwritten or shared between two rows (built in slice 1). Deviation from the owner's "re-upload overwrites": found in the existing front/back test, where the back scan replaced the front and deleting one row would have removed the other's file. A re-upload that follows a delete takes the freed name.
- Total ref length stays capped (`MAX_REF_LENGTH`, existing clamp).
- No schema change. `finance_attachments.storage_ref` and `finance_bills` scan reference already hold strings. Check that the longest ref fits (500 characters).

## Part B. Bill ID

Rules:

- Format `BILL-<YYYY>-<nnnn>`, auto-generated with a suggested next number in the create and edit form.
- The user may change only the trailing number. `BILL-<YYYY>` is frozen. The year is the **issue-date year**.
- The number is unique across all bills with an ID. The suggestion is the highest number of that year plus one. Gaps and out-of-order numbers are allowed; the only rule is uniqueness.
- Assigned when the bill leaves Draft (submit, create-as-approved, import). Drafts have none. *(Assumption: the owner said "at issue time"; confirm this means leaving Draft.)*
- The BILL ID becomes `finance_bills.bill_number`. The vendor's own invoice number moves to a **new column `vendor_reference`** (nullable), which keeps the vendor-plus-reference duplicate check the extractor and importer rely on today. The existing duplicate-override flag applies to the vendor reference only.
- Bills linked to a subscription charge paid from an Overseas account are outside this sequence: they keep their own `SUB-…` number (Part E) and are skipped by the suggestion and the backfill.
- Concurrency: the suggestion is not a reservation. The unique index decides; on a clash the service retries with the next number or reports the clash to the user.

Schema and data:

- Migration 0084: add `finance_bills.vendor_reference`; copy existing `bill_number` into it; backfill `bill_number` for every non-draft bill in **issue-date order** (then id), `BILL-<year>-<seq>`; new unique index on the new `bill_number` (replaces `uq_bills_number`; the duplicate index moves to vendor plus `vendor_reference`).
- Every place that reads or writes `bill_number` follows the new meaning: bills service and repository, importer and its manifest, extractor (fills `vendor_reference`), attention and settlement services, exports, schemas, MCP records, front end labels and mock state. 64 files reference it today; the code audit in slice 2 lists them.
- Bills with no vendor number get an empty `vendor_reference`.

## Part C. Voucher number

A voucher number is the paper-trail number for one approval decision. It is a separate persisted value, not the bill ID, and it is never computed at export time.

Rules:

- Format `YYNNNN`: two-digit year then a four-digit sequence, for example `260001`. One global sequence, restarting at `0001` each January. The number is stored as text; if a year passes 9,999 the sequence simply gets longer.
- **Assigned at approval.** The year is the approval year. Rejected decisions get no number. A number is never reused; a bill or run that is later voided keeps its voucher and is marked void.
- Everything that is approved gets one **except** bank statements, internal account transfers and FX conversions (opt-out list, owner decision). Payments to an approved bill share the bill's voucher (one decision, one paper file).
- Bills: assigned in `approve_bill`, including auto-approved bills and bills created as already approved or imported as approved. Stored on the bill.
- Subscription charges paid from an Overseas account, and their bills, get no voucher (outside the local book; Part E).
- Payroll: one voucher per **monthly internal salary run**, assigned when the run is approved/finalized (D-057). External (overseas) salaries get none.
- Other approval-bearing records (insurance claim payment, statutory payments, transport and the like) get a voucher where an approval decision exists. Slice 3 begins with an inventory of every approval point; only the opt-out list above is excluded by default.
- Counter: one row per year (`finance_voucher_counters`: year, last_seq), incremented in the same transaction as the approval, locked on PostgreSQL, so two approvals can never take the same number. A unique index on the stored voucher number backs it up.
- Shown on the bill, payment and payroll run screens, searchable, and included as a column in the Excel and CSV exports.

Open items for the owner: see "Open points".

## Part D. Migration of old files

Extends the existing layout migration script (`be/scripts/migrate_file_layout.py`, which already has tests):

- Dry run by default. Writes nothing and prints the old and the new name for each file.
- Per file: copy to the new name, verify SHA-256, update `storage_ref` or the bill scan reference in one transaction, then remove the old file. Idempotent; a re-run does nothing.
- New names come from database data: bank, currency, cheque number and issue date; statement period; invoice number; BILL ID.
- **Never overwrites.** If two old files map to the same new name (for example front and back of one cheque), the second gets a `_2` suffix and is reported. This differs from the upload rule on purpose: a migration must not lose data.
- Per-file CSV report: old ref, new ref, result, reason. Lists files with no database row and rows with no file without deleting anything.
- Runs only after a fresh backup. Bill files are renamed only **after** the bill ID backfill (Part B), because their new name is the BILL ID. Cheques, statements and sales invoices have no such dependency.
- Production is a read-only container with `data/documents` backed up by the existing script; the migration runs in the same way as the layout migration (see `deploy/prod/RUNBOOK.md`).

## Part E. Subscription documents

A subscription charge paid from an **Overseas** account is outside the local book: its bill gets **no BILL ID and no voucher** and carries a `SUB-` number instead (owner decision 2026-12-02: the rule is limited to overseas-paid subscriptions). A subscription paid from a **Local** account follows the normal bill rules (BILL ID, voucher at approval). In both cases the charge's document uses the subscription naming and folder below and is stored once.

Data check (read-only, 2026-12-02): the company has one Overseas account, and exactly 48 bills were paid from it, all of them subscription charges (four subscriptions, monthly, 2023, imported). No other vendor bill is paid from an overseas account today, so excluding subscription bills covers the overseas case completely for now.

Current state that this part replaces:

- Proof files are `finance/<yyyy>/subscriptions/<subId>-<slug>/<charge-date>__proof-<attId>.<ext>`. The slug is recomputed from the subscription name on every upload, so renaming a subscription starts a second folder.
- The bill created for a charge is numbered `SUB-<subId>-<Name_With_Underscores>-<yyyymmdd>` (`be/finance/subscription_naming.py`) and has no file when created by Log charge or Already paid.
- The bulk import stores the same document twice: as the bill file (`bills/<yyyy-mm>/bill-<id>__<vendor>`) and as the charge proof.
- The older Log charge route (`POST /subscriptions/{id}/charges` with a file) writes `<uuid>_<name>` flat into the finance uploads folder with an absolute path.

Rules:

- **Proof or invoice file:** `SUB-<NAME>-<MM>-<MON>-<YYYY>.<ext>`, for example `SUB-GOOGLECLOUD-01-JAN-2026.pdf`, in `finance/<yyyy>/subscriptions/<subId>-<slug>/`. The date is the charge's billing date. `<NAME>` is the subscription name uppercased with spaces and punctuation removed (`Google Cloud` becomes `GOOGLECLOUD`).
- **One file per document.** It is stored only in the subscription folder, never in `bills/`. The bill created for a charge has no file of its own; the Bills screen shows the charge's proof for it.
- **Bill number:** `SUB-<NAME>-<YYYY>-<MM>`, for example `SUB-GOOGLECLOUD-2026-01`. It is unique (the year keeps January of different years apart), at most 50 characters (a long name is cut, never the year and month). Two subscriptions with the same name: the subscription id is added only when a clash occurs (`SUB-GOOGLECLOUD-7-2026-01`).
- **Second document or second charge in the same month:** the file or number gets `_2`, `_3`.
- **Which bills this covers:** every bill linked to a subscription charge whose paying account is in the Overseas book (decided when the bill is created). The marker is the link to the charge, not the `SUB-` text. The BILL ID suggestion and backfill (Part B) and voucher assignment (Part C) skip these bills; a charge-linked bill paid from a Local account gets a BILL ID and a voucher.
- **Folder name is frozen.** The folder slug is taken from the subscription's existing folder (the most recent attachment of that subscription); only a subscription with no files yet uses the current name. No schema change.
- **Log charge route:** its files use the same folder and names (no more flat `<uuid>_<name>` and absolute paths).
- Settled by linking an existing ledger payment (no bill): no voucher, same proof naming.

Migration (extends Part D):

- Rename every subscription proof, and every legacy `<uuid>_<name>` charge file, to the new name and update `storage_ref`.
- Rename existing subscription bill numbers (`SUB-1-Google_Cloud-20230131` becomes `SUB-GOOGLECLOUD-2023-01`). This is a data update in the slice 2 migration, and the unique index must still hold afterwards.
- **Remove duplicates:** where a charge's bill file and its proof are the same document (equal SHA-256), keep the copy in the subscription folder, delete the copy in `bills/`, and clear the bill's file reference; the bill's duplicate-detection fingerprint stays. If the two files differ, keep both and report it. Dry run first, after a fresh backup. The additive Drive clone still holds the old copy.

### Slice 3 as built (2026-12-02)

Inventory result: the system has two approval decisions, bill approval and payroll run approval. Insurance claim payments and statutory remittances (tax, social insurance) have no approval step, only a recorded payment; there is no transport module. Owner decisions: number those payments too (option B), and give no voucher to anything approved before release.

- **Bills:** voucher taken when the bill is approved (approved when created, imported or auto-approved, or approved after submit). A bill sent back and approved again keeps its first number. Subscription bills with a `SUB-` number (overseas-paid) get none; a Local-paid subscription bill gets one. Payments of a bill show the bill's voucher. Clients cannot set it (server-owned field).
- **Payroll runs:** taken in `approve_run` when the run has at least one line that is not `external_usd`; a run of external salaries only gets none.
- **Statutory remittances:** one voucher per payment recorded (`finance_payments.voucher_number`); the obligation shows the vouchers of its payments still in force.
- **Insurance claims:** one voucher when the claim is paid (`payment_voucher_number`); a re-payment after a reversal keeps it.
- **2025 (D-066):** the one exception to "nothing before release": migration 0087 numbers the 2025 records, in date order.
- **Counter:** `finance_voucher_counters(year, last_seq)`, one atomic UPDATE in the approval's own transaction (a rollback gives the number back); a partial unique index on each table backs it. Verified on PostgreSQL 16 with 12 concurrent takers.
- **Shown/searchable/exported:** bills list (`V260001` next to the bill ID, searchable, also in the Excel/CSV bills export as "Voucher No"), payroll runs table, statutory table, insurance claim badge. Not done: the voucher cover sheet (deferred), the statutory remitted report and payroll exports.

## Slices

| Slice | Content | Needs migration |
|---|---|---|
| 1 | Part A for new uploads: cheque, statement, sales invoice naming in `file_layout.build_ref`; callers pass bank, currency, number, date. Cash-account fallback. | No |
| 2 | Part B: audit of every `bill_number` use, migration 0084 with backfill, `vendor_reference`, numbering service and next-number suggestion, UI form, extractor and importer, mock mode. New bill file name `BILL-<YYYY>-<nnnn>`. | Yes. **Built** on `feature/bill-id-slice2` (migration 0084). |
| 3 | Part C: inventory of approval points, counter table and unique index, assignment in bill approval and payroll run approval, screens, search, exports. | Yes. **Built** on `feature/voucher-slice3` (migration 0085); see "Slice 3 as built" below. |
| 4 | Part D: file migration for cheques, statements and sales invoices; then bills after slice 2. | No (file moves and `storage_ref` updates only). **Built** on `feature/doc-naming-slice4`: `python scripts/migrate_file_layout.py` (dry run by default, `--apply` to write) now moves cheque, statement, sales-invoice and bill files to the new names (clashes get `_2`, planned names are unique in a dry run), salary documents keep their stored name and their PDF sibling, and subscription bills are left to `--only subscriptions`. Safe to run without `--only`. |
| 5 | Part E for new documents: subscription file and bill naming, one stored file per charge document, frozen folder slug, Bills screen shows the charge's proof, Log charge route moved into the layout, SUB- bill numbers for overseas-paid charges only. | No. **Built** on `feature/doc-naming-subscriptions`. |
| 6 | Part E migration: rename subscription proofs and legacy files, remove duplicates; rename existing `SUB-<id>-…` bill numbers (run with slice 4, after slice 2). | No (file moves, references and bill-number data). **Built** on `feature/doc-naming-sub-migration`: `python scripts/migrate_file_layout.py --only subscriptions` (dry run by default, `--apply` to write). Old numbers of Local-paid charges are reported and left unchanged (they need a BILL ID, slice 2 backfill). |

Slices 1, 4 and 5 are independent of 2 and 3, except bills in slice 4 and the subscription bill numbers in slice 6 (slice 5 builds on slice 2). Each ships on its own branch.

## Tests

- Unit: every template, zero-padding kept, uppercase and sanitising, cash fallback, Windows-reserved names, length clamp, month and number formatting.
- Bill ID: suggestion, frozen year, uniqueness, retry on clash, drafts get none, backfill order, vendor-reference duplicate check, migration up and down on SQLite and on real PostgreSQL (scratch container, see repo notes), `test_schema_drift` and `test_schema_parity` still green.
- Voucher: concurrent approvals never share a number, January reset, rejected gets none, void keeps the number, opt-out kinds get none, payroll internal gets one and external none.
- File migration: dry run writes nothing, re-run is a no-op, clash gets a suffix, hash verified, legacy refs still resolve.
- Subscriptions: file and bill name templates, year in the bill number, `_2` suffixes, id added only on a name clash, frozen folder slug after a rename, no copy in `bills/`, Bills screen shows and serves the charge's proof, Local-paid subscription bills get a BILL ID, duplicate removal (equal hash removed, different hash kept and reported), rename of the existing `SUB-<id>-…` numbers keeps the unique index valid.
- UI specs in mock mode for the bill form, the voucher display and the exports; backend tests cover the real behaviour.

## Risks

- Changing the meaning of `bill_number` touches duplicate detection, the importer and the extractor: the highest-risk part. Mitigation: the code audit in slice 2 and a full finance test run before delivery.
- Out-of-order BILL numbers by issue date are expected and accepted.
- File renames break any outside link or external copy that uses old names (the additive Drive clone keeps the old names). Accepted; the clone is additive.
- Overwrite-on-reupload can replace a file silently. Accepted for uploads by the owner.

## Open points (owner)

1. Bill ID assigned when the bill leaves Draft? (assumed)
2. Bill file name plain `BILL-2026-0001.pdf` (planned) or with a vendor slug appended?
3. Cheque issuance, drawer settlements and commissions: do they get a voucher when they have an approval decision? (default in this plan: yes, unless they only move money between company accounts). Overseas-paid subscription charges are decided: no voucher (Part E).
4. The Excel books already hold transaction numbers. Should the existing numbers be imported and the sequence continue from the highest, or should vouchers start at go-live? (this plan assumes they start at go-live, with no backfill)
5. Voucher year is the approval date in the company's timezone: confirm which timezone the app uses today.

## Part E decisions (owner, 2026-12-02)

- The SUB- number and the no-voucher rule apply only to subscription charges paid from an Overseas account; a Local-paid subscription follows the normal bill rules.
- Log charge route: its files move into the layout (same folder and naming), done in slice 5.
- Same-name subscriptions get the id in the bill number only on a clash; a second charge in the same month gets `_2`.
- Ordinary vendor bills later paid from an overseas account keep their BILL ID and voucher (the book is only known at payment); a book chosen at creation is not planned.
- Existing duplicate copies from imports are removed in the migration (slice 6).

## Deferred (future feature, to log later)

- Printable voucher cover sheet: first page of the paper file showing the voucher number, date, payee, amount, purpose, approver, list of attached documents and a signature line. Not part of DOC-ID-1.
