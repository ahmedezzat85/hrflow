# Voucher numbers: start at 1, no year prefix, renumbered in date order (plan)

Status: decided and built as D-075 (`be/scripts/renumber_vouchers.py`); kept for its reasoning. Where this plan says D-073, read D-075. It was written because it changes D-063 ("a number is never reused", "format YYNNNN").

## 1. What exists today
- A voucher number is text `YYNNNN` (`260063`), one global sequence per year, restarting each January (`be/finance/vouchers.py`, counters in `finance_voucher_counters`).
- Stored in four tables, each with a unique index: `finance_bills.voucher_number`, `finance_payments.voucher_number` (statutory remittances), `finance_payroll_runs.voucher_number`, `insurance_claims.payment_voucher_number`.
- 2025 records were numbered once by migration 0087 (`25nnnn`, date order). 2026 numbers follow approval time, so in date order they jump (32 lines of the 2026 sheet go backwards). The 2026 counter is at 207 while the sheet shows 184 numbered lines: the rest are void, rejected-then-voided or out-of-sheet records that still hold a number.
- Shown as `V260063` on the statutory and insurance screens, as plain text on bills and payroll, as `Voucher No` in the bills export (`be/services/export.py`), and as the bare number in the accountant sheet (`accountant_sheet/rows.py::_voucher`). No stored file name contains it.

## 2. Decisions needed
1. **Storage or display.** (A, recommended) keep `YYNNNN` in the database and show only the sequence (`63`) everywhere; the unique indexes keep working and a sheet is per year, so `1` is unambiguous inside it. (B) store the bare number and make the unique key (year, number): a schema change in four tables for no visible gain.
2. **Order of the renumbering.** Date order, the same order as the sheet (recommended; this is what v5 of the sheet already shows), or keep approval order and only close the gaps.
3. **Gaps.** Close the gaps left by void records (1..N with no holes) or keep their numbers. Closing them reuses numbers, which D-063 forbids; D-073 must say so explicitly.
4. **Which years.** 2026 only (recommended), or 2025 as well (already in date order, so only the display changes).
5. **After the renumbering.** New approvals take N+1, N+2 in approval order, so a late entry (like the four cash payments dated February to August) lands out of date order. Accept that, or run the same tool again at year end.

## 3. Steps
1. **Decision record D-073** (what changes in D-063), then update `vouchers.py` docstring.
2. **Display helper** `vouchers.display(number)` returning the sequence without year, leading zeros or `V`. Use it in the accountant sheet, the bills export, and the four screens (`finance-statutory.js`, `insurance.js`, bills search by either form, payroll), and in the mock (`finance-api.js::_mockAssignVoucher`). Search keeps accepting the full stored number.
3. **One-time tool** `be/scripts/renumber_vouchers.py`, same shape as the other one-offs: dry run by default, `--apply --by`, one transaction.
   - Builds the order from the accountant sheet's own row builder, so the database and the sheet cannot disagree (a voucher shared by several payments is numbered at its first line).
   - Two-phase update (temporary values first, then the final ones) so the unique indexes never collide.
   - Sets the year's counter to the last number used; writes an audit entry per record and an old-to-new CSV.
   - Refuses to run if any approval is in flight, if two records would get one number, or if a number is missing from the map.
4. **Tests:** the tool (order, no gaps, counter, repeat, refusal), display helper, sheet export, existing voucher tests, and the UI spec `finance-voucher.spec.js`.
5. **Rollout:** backup, dry run on the local copy, review the map, release the display change, apply the tool, regenerate the 2026 sheet and require an exact match with the approved v5 numbering, keep the CSV with the paper files.

## 4. Risks
- Papers already printed or filed carry the old numbers. The CSV is the only link; keep it with the files.
- Audit log entries and any earlier export sent to the accountant mention old numbers.
- The change cannot be undone by the tool itself; rollback is the backup, or the CSV applied in reverse.
- Until step 5, exports show the old numbers; v5 of the sheet is hand-renumbered and will differ from an export.
