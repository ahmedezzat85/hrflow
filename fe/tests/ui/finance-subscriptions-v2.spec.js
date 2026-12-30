import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

const receipt = { name: 'slack-receipt.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4 receipt') };
const slack = (page) => page.locator('#financeSubscriptionsTableBody tr', { hasText: 'Slack Business+' });
const chargeThree = (page) => page.evaluate(() => {
  const c = FinanceMockState.subscriptionCharges.find((x) => x.id === 3);
  return { status: c.status, proof: c.proof_status, files: (c.attachments || []).map((a) => a.file_name) };
});
const balance = (page) => page.evaluate(() => FinanceMockState.accounts.find((a) => a.id === 1).current_balance);

test.describe('X5: Subscriptions v2 (D-031)', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await openAdminPage(page, 'a-finance-subscriptions');
    await expect(page.locator('#financeSubscriptionsTableBody tr').first()).toBeVisible({ timeout: 10000 });
  });

  test('the waiting charge shows on its row, and the book switcher filters the list', async ({ page }) => {
    await expect(page.locator('#financeBookSwitcherSubscriptions [data-book="consolidated"]')).toHaveAttribute('aria-pressed', 'true');
    await expect(page.locator('#subPillCountToSettle')).toHaveText('1');
    await expect(slack(page).locator('.fv-note--late')).toContainText('not settled');
    await page.click('#financeSubscriptionStatusPills [data-filter="to_settle"]');
    await expect(page.locator('#financeSubscriptionsTableBody tr')).toHaveCount(1);
    await page.locator('#financeBookSwitcherSubscriptions [data-book="overseas"]').click();
    await expect(page.locator('#financeSubscriptionsEmpty')).toBeVisible();
  });

  test('settling the waiting charge advances the renewal and asks a reason only for another amount', async ({ page }) => {
    const renewal = () => page.evaluate(() => FinanceMockState.subscriptions.find((s) => s.id === 2).next_renewal_date);
    const before = await renewal();
    await slack(page).locator('.btn-charge-settle').click();
    await expect(page.locator('#subSettleTarget option:checked')).toHaveText('Charge waiting since 3 Oct 2026');
    await expect(page.locator('#subSettleDate')).toHaveValue('2026-10-03');
    await expect(page.locator('#subSettleVarianceGroup')).toBeHidden();
    await page.fill('#subSettleAmount', '350');
    await page.fill('#subSettleVarianceReason', 'Extra seats');
    await page.setInputFiles('#subSettleFile', [receipt, { ...receipt, name: 'second.pdf' }]);
    await page.click('#subSettleSaveBtn');
    await expect(page.locator('#subSettleModal')).not.toBeVisible();
    await expect(page.locator('#subPillCountToSettle')).toHaveText('0');
    expect(await renewal() > before).toBe(true);
    expect(await chargeThree(page)).toEqual({ status: 'settled', proof: 'attached', files: ['slack-receipt.pdf', 'second.pdf'] });
  });

  test('the account is required and starts on the US account when the subscription has none', async ({ page }) => {
    await page.evaluate(() => { FinanceMockState.subscriptions.find((s) => s.id === 2).payment_account_id = null; return loadFinanceSubscriptions(); });
    await expect(slack(page)).toContainText('Not set');
    await slack(page).locator('.btn-charge-settle').click();
    await expect(page.locator('#subSettleAccount option:checked')).toHaveText('Voyance Overseas USD');
    await page.selectOption('#subSettleAccount', '');
    await page.click('#subSettleSaveBtn');
    await expect(page.locator('#subSettleModal')).toBeVisible();
    expect((await chargeThree(page)).status).toBe('expected');
  });

  test('a failed upload keeps the charge settled and opens its files', async ({ page }) => {
    await page.evaluate(() => { FinanceApi.uploadSubscriptionChargeProof = async () => { throw new Error('storage is down'); }; });
    await slack(page).locator('.btn-charge-settle').click();
    await page.setInputFiles('#subSettleFile', receipt);
    await page.click('#subSettleSaveBtn');
    await expect(page.locator('#subFilesModal')).toBeVisible();
    await expect(page.locator('#subFilesChargeId')).toHaveValue('3');
    await expect(page.locator('#subSettleModal')).not.toBeVisible();
    expect((await chargeThree(page)).status).toBe('settled');
  });

  for (const [button, outflows] of [['#subSettleUseRecordedBtn', 0], ['#subSettleRecordAnywayBtn', 1]]) {
    test(`a payment already recorded is offered before paying twice: ${button}`, async ({ page }) => {
      await page.evaluate(() => { FinanceMockState.transactions.push({ id: 90001, account_id: 1, date: '2026-10-05', amount: 320, currency: 'USD', direction: 'out', description: 'Slack Technologies' }); });
      const before = await balance(page);
      await slack(page).locator('.btn-charge-settle').click();
      await page.click('#subSettleSaveBtn');
      await expect(page.locator('#subSettleDuplicateText')).toContainText('5 Oct 2026');
      expect((await chargeThree(page)).status).toBe('expected');
      await page.click(button);
      await expect(page.locator('#subSettleModal')).not.toBeVisible();
      expect(before - await balance(page)).toBe(320 * outflows);
    });
  }

  test('the next renewal can be paid early, and changing the form drops the question', async ({ page }) => {
    await page.evaluate(() => {
      Object.assign(FinanceMockState.subscriptions.find((s) => s.id === 1), { next_renewal_date: '2027-06-01', contract_end_date: null });
      FinanceMockState.transactions.push({ id: 90003, account_id: 1, date: new Date().toLocaleDateString('en-CA'), amount: 4200, currency: 'USD', direction: 'out', description: 'AWS' });
      return loadFinanceSubscriptions();
    });
    await page.locator('#financeSubscriptionsTableBody tr', { hasText: 'AWS' }).locator('.btn-sub-open').click();
    await page.click('#subDetailSettleBtn');
    await expect(page.locator('#subSettleTarget option:checked')).toHaveText('Next renewal, 1 Jun 2027 (paid early)');
    await page.click('#subSettleSaveBtn');
    await expect(page.locator('#subSettleDuplicate')).toBeVisible();
    await page.fill('#subSettleAmount', '4300');
    await expect(page.locator('#subSettleDuplicate')).toBeHidden();
    await page.click('#subSettleSaveBtn');
    await expect(page.locator('#subSettleModal')).not.toBeVisible();
    const made = await page.evaluate(() => ({
      charge: FinanceMockState.subscriptionCharges.find((c) => c.subscription_id === 1 && c.billing_date === '2027-06-01'),
      next: FinanceMockState.subscriptions.find((s) => s.id === 1).next_renewal_date,
    }));
    expect(made.charge.status).toBe('settled');
    expect(made.next).toBe('2027-07-01');
  });

  test('another charge leaves the waiting one and the renewal, and the same one again is asked about', async ({ page }) => {
    const count = () => page.evaluate(() => FinanceMockState.subscriptionCharges.filter((c) => c.subscription_id === 2 && Number(c.amount) === 41).length);
    const record = async () => {
      await slack(page).locator('.btn-sub-open').click();
      await page.click('#subDetailSettleBtn');
      await page.selectOption('#subSettleTarget', 'other');
      await page.fill('#subSettleAmount', '41');
      await page.click('#subSettleSaveBtn');
    };
    await record();
    await expect(page.locator('#subSettleModal')).not.toBeVisible();
    expect((await chargeThree(page)).status).toBe('expected');
    await page.click('#subBackBtn');
    await record();
    await expect(page.locator('#subSettleDuplicateText')).toContainText('already has a charge of 41.00 USD');
    await expect(page.locator('#subSettleUseRecordedBtn')).toBeHidden();
    await page.click('#subSettleDoNotRecordBtn');
    expect(await count()).toBe(1);
  });

  test('proofs missing are counted per subscription and can be marked unavailable with a reason', async ({ page }) => {
    const before = Number(await page.locator('#subPillCountProofs').textContent());
    expect(before).toBeGreaterThan(0);
    await slack(page).locator('.btn-sub-missing').click();
    await expect(page.locator('#subChargeStatus')).toHaveValue('missing');
    const rows = page.locator('#subChargesBody tr');
    const n = await rows.count();
    await rows.first().locator('.btn-charge-unavailable').click();
    await page.click('#financeConfirmSubmitBtn');
    await expect(rows).toHaveCount(n);
    await page.fill('#financeConfirmReason', 'The vendor portal is down');
    await page.click('#financeConfirmSubmitBtn');
    await expect(rows).toHaveCount(n - 1);
  });

  test('skipping needs a reason and removes the charge from the list', async ({ page }) => {
    await slack(page).locator('.btn-charge-skip').click();
    await page.fill('#financeConfirmReason', 'Seat removed this month');
    await page.click('#financeConfirmSubmitBtn');
    await expect(page.locator('#subPillCountToSettle')).toHaveText('0');
    expect((await chargeThree(page)).status).toBe('skipped');
  });

  test('the page tells expected, settled and skipped charges apart and uses the charge currency', async ({ page }) => {
    await page.evaluate(() => {
      const base = { subscription_id: 2, amount: 50, currency: 'GBP', linked_transaction_id: null, linked_bill_id: null, variance_amount: 0, attachments: [], proof_status: 'pending' };
      FinanceMockState.subscriptionCharges.push({ ...base, id: 70, billing_date: '2026-08-03', status: 'skipped', skipped_reason: 'Paused' });
    });
    await page.locator('#financeSubscriptionsTableBody tr', { hasText: 'Slack Business+' }).locator('.btn-sub-open').click();
    await page.locator('#subYearPills [data-year="all"]').click();
    const rows = page.locator('#subChargesBody tr');
    await expect(rows.filter({ hasText: '3 Oct 2026' })).toContainText('Expected');
    await expect(rows.filter({ hasText: '3 Sep 2026' })).toContainText('Settled');
    const skipped = rows.filter({ hasText: '3 Aug 2026' });
    await expect(skipped).toContainText('Skipped');
    await expect(skipped).toContainText('Paused');
    await expect(skipped).toContainText(/GBP|£/);
    await expect(skipped).not.toContainText('$');
  });
});
