import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

test.describe('X5: Subscriptions v2 (D-031)', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await openAdminPage(page, 'a-finance-subscriptions');
    await expect(page.locator('#financeSubscriptionsTableBody tr').first()).toBeVisible({ timeout: 10000 });
  });

  test('shows the charge waiting to be settled and the Paid from book column', async ({ page }) => {
    await expect(page.locator('#financeBookSwitcherSubscriptions [data-book="consolidated"]')).toHaveAttribute('aria-pressed', 'true');
    await expect(page.locator('#subChgCountExpected')).toHaveText('1');
    const row = page.locator('#financeSubChargesBody tr').first();
    await expect(row).toContainText('Slack Business+');
    await expect(row.locator('.fv-note--late')).toContainText('Not settled');
    await expect(page.locator('#financeSubscriptionsTableBody tr').first().locator('[data-book-chip]')).toContainText('Local');

    // the Overseas view has no subscriptions paid from an overseas account
    await page.locator('#financeBookSwitcherSubscriptions [data-book="overseas"]').click();
    await expect(page.locator('#financeSubscriptionsEmpty')).toBeVisible();
    await page.locator('#financeBookSwitcherSubscriptions [data-book="consolidated"]').click();
    await expect(page.locator('#financeSubscriptionsTableBody tr').first()).toBeVisible();
  });

  test('settle as an Already paid bill advances the renewal and leaves the to-settle list', async ({ page }) => {
    const renewalBefore = await page.evaluate(() => FinanceMockState.subscriptions.find((s) => s.id === 2).next_renewal_date);
    await page.locator('#financeSubChargesBody tr .btn-charge-settle').click();
    await expect(page.locator('#subSettleModal')).toBeVisible();
    await expect(page.locator('#subSettleAccountGroup')).toBeVisible();
    await page.fill('#subSettleAmount', '350');
    await page.fill('#subSettleVarianceReason', 'Extra seats');
    await page.click('#subSettleSaveBtn');
    await expect(page.locator('#subSettleModal')).not.toBeVisible();
    await expect(page.locator('#subChgCountExpected')).toHaveText('0');
    await expect(page.locator('#financeSubChargesEmpty')).toBeVisible();
    const result = await page.evaluate(() => ({
      renewal: FinanceMockState.subscriptions.find((s) => s.id === 2).next_renewal_date,
      charge: FinanceMockState.subscriptionCharges.find((c) => c.id === 3),
    }));
    expect(result.renewal > renewalBefore).toBe(true);
    expect(result.charge.status).toBe('settled');
    expect(result.charge.variance_amount).toBe(30);
  });

  const receipt = { name: 'slack-receipt.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4 receipt') };
  const chargeThree = (page) => page.evaluate(() => {
    const c = FinanceMockState.subscriptionCharges.find((x) => x.id === 3);
    return { status: c.status, proof: c.proof_status, files: (c.attachments || []).map((a) => a.file_name) };
  });

  test('the settle dialog attaches an optional receipt in the same step', async ({ page }) => {
    const missingBefore = Number(await page.locator('#subChgCountProofs').textContent());
    await page.locator('#financeSubChargesBody tr .btn-charge-settle').click();
    await page.setInputFiles('#subSettleFile', receipt);
    await page.click('#subSettleSaveBtn');
    await expect(page.locator('#subSettleModal')).not.toBeVisible();
    await expect(page.locator('#subChgCountExpected')).toHaveText('0');
    await expect(page.locator('#subChgCountProofs')).toHaveText(String(missingBefore - 1));
    expect(await chargeThree(page)).toEqual({ status: 'settled', proof: 'attached', files: ['slack-receipt.pdf'] });
  });

  test('settling without a file still works, and a file picked then cancelled is not kept', async ({ page }) => {
    await page.locator('#financeSubChargesBody tr .btn-charge-settle').click();
    await page.setInputFiles('#subSettleFile', receipt);
    await page.click('#subSettleModal button:has-text("Cancel")');
    await expect(page.locator('#subSettleModal')).not.toBeVisible();
    await page.locator('#financeSubChargesBody tr .btn-charge-settle').click();
    await expect(page.locator('#subSettleModal')).toBeVisible();
    expect(await page.locator('#subSettleFile').evaluate((el) => el.files.length)).toBe(0);
    await page.click('#subSettleSaveBtn');
    await expect(page.locator('#subSettleModal')).not.toBeVisible();
    expect(await chargeThree(page)).toEqual({ status: 'settled', proof: 'pending', files: [] });
  });

  test('a failed upload keeps the charge settled and offers the proof dialog again', async ({ page }) => {
    await page.evaluate(() => { FinanceApi.uploadSubscriptionChargeProof = async () => { throw new Error('storage is down'); }; });
    await page.locator('#financeSubChargesBody tr .btn-charge-settle').click();
    await page.setInputFiles('#subSettleFile', receipt);
    await page.click('#subSettleSaveBtn');
    await expect(page.locator('#subProofModal')).toBeVisible();
    await expect(page.locator('#subProofChargeId')).toHaveValue('3');
    await expect(page.locator('#subSettleModal')).not.toBeVisible();
    await expect(page.locator('#subChgCountExpected')).toHaveText('0');
    expect((await chargeThree(page)).status).toBe('settled');
    await page.click('#subProofModal button:has-text("Cancel")');
  });

  test('settle asks only for the account, amount and date, and starts on the US account', async ({ page }) => {
    await page.evaluate(() => { FinanceMockState.subscriptions.find((s) => s.id === 2).payment_account_id = null; });
    await page.evaluate(() => loadFinanceSubscriptions());
    await expect(page.locator('#financeSubChargesBody tr').first()).toContainText('Not set');
    await page.locator('#financeSubChargesBody tr .btn-charge-settle').click();
    await expect(page.locator('#subSettleModal')).toBeVisible();
    await expect(page.locator('#subSettleAccount option:checked')).toHaveText('Voyance Overseas USD');
    await expect(page.locator('#subSettleDate')).toHaveValue('2026-10-03');
    await expect(page.locator('#subSettleModal')).not.toContainText('ledger');
    // the account is required
    await page.selectOption('#subSettleAccount', '');
    await page.click('#subSettleSaveBtn');
    await expect(page.locator('#subSettleModal')).toBeVisible();
    expect((await chargeThree(page)).status).toBe('expected');
    await page.click('#subSettleModal button:has-text("Cancel")');
  });

  for (const [button, outflows] of [['#subSettleUseRecordedBtn', 0], ['#subSettleRecordAnywayBtn', 1]]) {
    test(`a payment already recorded is offered before paying twice: ${button}`, async ({ page }) => {
      const before = await page.evaluate(() => {
        FinanceMockState.transactions.push({ id: 90001, account_id: 1, date: '2026-10-05', amount: 320, currency: 'USD', direction: 'out', description: 'Slack Technologies' });
        return FinanceMockState.accounts.find((a) => a.id === 1).current_balance;
      });
      await page.locator('#financeSubChargesBody tr .btn-charge-settle').click();
      await page.click('#subSettleSaveBtn');
      await expect(page.locator('#subSettleDuplicate')).toBeVisible();
      await expect(page.locator('#subSettleDuplicateText')).toContainText('5 Oct 2026');
      expect((await chargeThree(page)).status).toBe('expected');
      await page.click(button);
      await expect(page.locator('#subSettleModal')).not.toBeVisible();
      const after = await page.evaluate(() => ({
        balance: FinanceMockState.accounts.find((a) => a.id === 1).current_balance,
        tx: FinanceMockState.subscriptionCharges.find((c) => c.id === 3).linked_transaction_id,
      }));
      expect(before - after.balance).toBe(320 * outflows);
      expect(after.tx).toBe(outflows ? null : 90001);
    });
  }

  test('Log Charge asks about a recorded payment, and an extra charge leaves the expected one open', async ({ page }) => {
    const before = await page.evaluate(() => {
      const today = new Date().toISOString().split('T')[0];
      FinanceMockState.transactions.push({ id: 90002, account_id: 1, date: today, amount: 320, currency: 'USD', direction: 'out', description: 'SLACK T0ABC123 DUBLIN' });
      return FinanceMockState.accounts.find((a) => a.id === 1).current_balance;
    });
    const row = page.locator('#financeSubscriptionsTableBody tr', { hasText: 'Slack Business+' });
    await row.locator('.btn-log-charge').click();
    await page.click('#btnSaveSubscriptionCharge');
    await expect(page.locator('#chargeDuplicateText')).toContainText('SLACK T0ABC123 DUBLIN');
    await page.fill('#chargeNote', 'October');
    await page.click('#chargeUseRecordedBtn');
    await expect(page.locator('#subscriptionChargeModal')).not.toBeVisible();
    const used = await page.evaluate(() => ({ c: FinanceMockState.subscriptionCharges.find((x) => x.id === 3), balance: FinanceMockState.accounts.find((a) => a.id === 1).current_balance }));
    expect(used.c.status).toBe('settled');
    expect(used.c.linked_transaction_id).toBe(90002);
    expect(used.balance).toBe(before);

    // an extra charge on the very date of an expected one, with a file whose upload fails
    await page.evaluate(() => {
      FinanceMockState.subscriptionCharges.push({ id: 88, subscription_id: 2, billing_date: '2026-11-03', amount: 320, expected_amount: 320, currency: 'USD', attachments: [], status: 'expected', proof_status: 'pending' });
      FinanceApi.uploadSubscriptionChargeProof = async () => { throw new Error('storage is down'); };
      return loadFinanceSubscriptions();
    });
    await row.locator('.btn-log-charge').click();
    await page.fill('#chargeAmount', '15');
    await page.fill('#chargeDate', '2026-11-03');
    await page.locator('#chargeExpectedGroup .slider').click();
    await page.setInputFiles('#chargeFile', receipt);
    await page.click('#btnSaveSubscriptionCharge');
    await expect(page.locator('#subProofModal')).toBeVisible();
    await expect(page.locator('#subscriptionChargeModal')).not.toBeVisible();
    await expect(page.locator('#subChgCountExpected')).toHaveText('1');
    const extra = await page.evaluate(() => FinanceMockState.subscriptionCharges.filter((c) => c.billing_date === '2026-11-03').map((c) => [c.amount, c.status]));
    expect(extra.sort()).toEqual([[15, 'settled'], [320, 'expected']]);
    await page.click('#subProofModal button:has-text("Cancel")');
  });

  test('Logging the same charge twice asks first, and an answer about changed figures is not offered', async ({ page }) => {
    const row = page.locator('#financeSubscriptionsTableBody tr', { hasText: 'Slack Business+' });
    const count = () => page.evaluate(() => FinanceMockState.subscriptionCharges.filter((c) => c.subscription_id === 2 && Number(c.amount) === 41).length);
    const log = async () => {
      await row.locator('.btn-log-charge').click();
      await page.fill('#chargeAmount', '41');
      const settles = page.locator('#chargeSettlesExpected');
      if (await page.locator('#chargeExpectedGroup').isVisible() && await settles.isChecked()) await page.locator('#chargeExpectedGroup .slider').click();
      await page.click('#btnSaveSubscriptionCharge');
    };
    await log();
    await expect(page.locator('#subscriptionChargeModal')).not.toBeVisible();
    await log();
    await expect(page.locator('#chargeDuplicateText')).toContainText('already has a charge of 41.00 USD');
    await expect(page.locator('#chargeUseRecordedBtn')).not.toBeVisible();
    expect(await count()).toBe(1);

    // the amount changes while the server is still answering: the old question is dropped
    await page.evaluate(() => {
      const real = FinanceApi.logSubscriptionCharge.bind(FinanceApi);
      FinanceApi.logSubscriptionCharge = async (...args) => { await new Promise((r) => { window.__answer = r; }); return real(...args); };
    });
    await page.click('#btnSaveSubscriptionCharge');
    await page.waitForFunction(() => !!window.__answer);
    await page.fill('#chargeAmount', '42');
    await page.evaluate(() => window.__answer());
    await expect(page.locator('#btnSaveSubscriptionCharge')).toBeEnabled();
    await expect(page.locator('#chargeDuplicate')).not.toBeVisible();
    expect(await count()).toBe(1);
    await page.click('#subscriptionChargeModal button:has-text("Cancel")');
  });

  test('Log Charge starts on the paying account and settles the expected charge unless told not to', async ({ page }) => {
    const row = page.locator('#financeSubscriptionsTableBody tr', { hasText: 'Slack Business+' });
    await row.locator('.btn-log-charge').click();
    await expect(page.locator('#subscriptionChargeModal')).toBeVisible();
    await expect(page.locator('#chargeBankAccountId option:checked')).toHaveText('Voyance Operating USD');
    await expect(page.locator('#chargeExpectedLabel')).toContainText('3 Oct 2026');
    await page.click('#btnSaveSubscriptionCharge');
    await expect(page.locator('#subscriptionChargeModal')).not.toBeVisible();
    await expect(page.locator('#subChgCountExpected')).toHaveText('0');
    const bill = await page.evaluate(() => {
      const c = FinanceMockState.subscriptionCharges.find((x) => x.id === 3);
      return FinanceMockState.bills.find((b) => b.id === c.linked_bill_id && b.total === c.amount && /Slack/.test(b.notes || '')).status;
    });
    expect(bill).toBe('paid');

    // AWS has no open expected charge, so nothing is offered; another currency lists only its own accounts
    await page.locator('#financeSubscriptionsTableBody tr', { hasText: 'AWS' }).locator('.btn-log-charge').click();
    await expect(page.locator('#chargeExpectedGroup')).toBeHidden();
    await page.selectOption('#chargeCurrency', 'EGP');
    await expect(page.locator('#chargeBankAccountId')).toContainText('CIB EGP Operating');
    await expect(page.locator('#chargeBankAccountId')).not.toContainText('Voyance Operating USD');
    await expect(page.locator('#chargeBankAccountId')).toHaveValue('');
    await page.click('#subscriptionChargeModal button:has-text("Cancel")');
  });

  test('proofs missing are listed, never block, and can be marked unavailable with a reason', async ({ page }) => {
    await page.click('#financeSubChargePills [data-filter="proofs_missing"]');
    const rows = page.locator('#financeSubChargesBody tr');
    await expect(rows.first()).toBeVisible();
    const before = await rows.count();
    await rows.first().locator('.btn-charge-proof').click();
    await expect(page.locator('#subProofModal')).toBeVisible();
    // a reason is required
    await page.click('#subProofUnavailableBtn');
    await expect(page.locator('#subProofModal')).toBeVisible();
    await page.fill('#subProofReason', 'The vendor portal is down');
    await page.click('#subProofUnavailableBtn');
    await expect(page.locator('#subProofModal')).not.toBeVisible();
    await expect(page.locator('#subChgCountProofs')).toHaveText(String(before - 1));
  });

  test('skipping needs a reason and removes the charge from the list', async ({ page }) => {
    await page.locator('#financeSubChargesBody tr .btn-charge-skip').click();
    await page.fill('#financeConfirmReason', 'Seat removed this month');
    await page.click('#financeConfirmSubmitBtn');
    await expect(page.locator('#subChgCountExpected')).toHaveText('0');
    const status = await page.evaluate(() => FinanceMockState.subscriptionCharges.find((c) => c.id === 3).status);
    expect(status).toBe('skipped');
  });

  test('the subscription dialog carries Paid from, billing email and proof settings', async ({ page }) => {
    await page.click('#financeAddSubscriptionBtn');
    await expect(page.locator('#subscriptionModal')).toBeVisible();
    await expect(page.locator('#subPaymentAccount')).toBeVisible();
    await expect(page.locator('#subBillingEmail')).toBeVisible();
    await expect(page.locator('#subProofSource option')).toHaveCount(4);
    await expect(page.locator('#subProofExpected')).toBeChecked();
    await page.click('#subscriptionModal button:has-text("Cancel")');
  });

  test('Charge History tells expected, settled and skipped apart and uses the right currency', async ({ page }) => {
    await page.evaluate(() => {
      const base = { subscription_id: 2, amount: 50, currency: 'GBP', linked_transaction_id: null, linked_bill_id: null, variance_amount: 0, attachments: [], proof_status: 'pending' };
      FinanceMockState.subscriptionCharges.push({ ...base, id: 70, billing_date: '2026-08-03', status: 'skipped', skipped_reason: 'Paused' });
    });
    await page.locator('#financeSubscriptionsTableBody tr', { hasText: 'Slack Business+' }).locator('.btn-sub-history').click();
    const rows = page.locator('#subHistoryTableBody tr');
    await expect(rows.filter({ hasText: '3 Oct 2026' })).toContainText('Expected');
    await expect(rows.filter({ hasText: '3 Sep 2026' })).toContainText('Settled');
    const skipped = rows.filter({ hasText: '3 Aug 2026' });
    await expect(skipped).toContainText('Skipped');
    await expect(skipped).toContainText('Paused');
    await expect(skipped).toContainText(/GBP|£/);
    await expect(skipped).not.toContainText('$');
    await page.locator('#subscriptionHistoryModal .modal-close').click();
  });

  test('the reason shows only for a different amount, and the proof dialog names its charge', async ({ page }) => {
    await page.locator('#financeSubChargesBody tr .btn-charge-settle').click();
    await expect(page.locator('#subSettleSub')).toContainText('3 Oct 2026');
    await expect(page.locator('#subSettleVarianceGroup')).toBeHidden();
    await page.fill('#subSettleAmount', '330');
    await expect(page.locator('#subSettleVarianceGroup')).toBeVisible();
    await page.fill('#subSettleAmount', '320');
    await expect(page.locator('#subSettleVarianceGroup')).toBeHidden();
    await page.click('#subSettleModal button:has-text("Cancel")');
    await page.locator('#financeSubChargesBody tr .btn-charge-proof').click();
    await expect(page.locator('#subProofFor')).toHaveText('Slack Business+, 3 Oct 2026.');
    await page.click('#subProofModal button:has-text("Cancel")');
  });
});
