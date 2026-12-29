import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

// Bonuses stored for a month whose run is not saved yet (typed earlier, or staged outside this screen) are adopted when
// the run is created, so Review pay must show every one of them and let it be removed.
const money = async (locator) => parseFloat((await locator.innerText()).replace(/[^0-9.-]/g, ''));

test.describe('Payroll review: pending bonuses carried from the server', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await openAdminPage(page, 'a-finance-payroll');
    await page.click('#btnOpenCurrentCycle');
  });

  // Stored straight in the mock server, never through this screen: an external back pay and an internal commission.
  async function seedPending(page) {
    return page.evaluate(() => {
      const [a, b] = PayrollApp.rows;
      const base = { effective_period: PayrollApp.month, direction: 'ADDITION', currency: 'USD', status: 'DRAFT' };
      FinanceMockState.payrollPendingAdjustments = [
        { ...base, id: 'adj_back', employee_id: a.id, type: 'BONUS', amount: 660, payment_source: 'EXT', description: 'Back pay' },
        { ...base, id: 'adj_comm', employee_id: b.id, type: 'COMMISSION', amount: 120.5, payment_source: 'INT', description: 'Support Commission' },
      ];
      return [a.id, b.id];
    });
  }

  async function reviewPay(page) {
    await page.click('#btnP1Proceed');
    await expect(page.locator('#payrollScreen2')).toBeVisible();
    await expect(page.locator('#payrollTableBody tr').first()).toBeVisible();
  }

  const rowOf = (page, id) => page.locator('#payrollTableBody tr:not(.expand)', { has: page.locator('.col-id', { hasText: new RegExp(`^${id}$`) }) });

  test('each one is shown with its source and the saved run holds exactly what the screen totals', async ({ page }) => {
    const [a, b] = await seedPending(page);
    const before = await page.evaluate(() => PayrollApp.rollup());
    await reviewPay(page);

    await expect(rowOf(page, a).locator('.pv-bonus-amount')).toHaveText('$660.00');
    await expect(rowOf(page, a).locator('.pv-src-dot--ext')).toHaveCount(1);
    await expect(rowOf(page, b).locator('.pv-bonus-amount')).toHaveText('$120.50');
    await expect(rowOf(page, b).locator('.pv-src-dot--int')).toHaveCount(1);
    await expect(rowOf(page, b).locator('.pv-reason-tag--support')).toHaveText('Support Commission');
    expect(await money(page.locator('#fBonus'))).toBeCloseTo(780.5, 2);
    const after = await page.evaluate(() => PayrollApp.rollup());
    expect(after.net - before.net).toBeCloseTo(780.5, 2);   // cents included

    await page.click('#btnP2SaveDraft');
    await expect.poll(() => page.evaluate(() => (PayrollApp.currentRun && PayrollApp.currentRun.adjustments || []).map((x) => x.id))).toEqual(['adj_back', 'adj_comm']);
    expect(await page.evaluate(() => FinanceMockState.payrollPendingAdjustments.length)).toBe(0);
    expect(await money(page.locator('#fBonus'))).toBeCloseTo(780.5, 2);
  });

  test('removing one, from the table or from the add row, keeps it out of the run', async ({ page }) => {
    const [a, b] = await seedPending(page);
    await reviewPay(page);

    await rowOf(page, a).locator('.pv-bonus-x').click();
    await expect(rowOf(page, a).locator('.pv-bonus-amount')).toHaveCount(0);

    await rowOf(page, b).locator('.col-actions .plus').click();
    await page.locator('#payrollTableBody tr.expand .existing .fa-xmark').click();
    await expect(rowOf(page, b).locator('.pv-bonus-amount')).toHaveCount(0);
    expect(await money(page.locator('#fBonus'))).toBe(0);

    await page.click('#btnP2SaveDraft');
    await expect.poll(() => page.evaluate(() => PayrollApp.currentRun && PayrollApp.currentRun.adjustments)).toEqual([]);
  });

  test('a bonus typed for one month does not follow the screen to another', async ({ page }) => {
    await seedPending(page);
    await reviewPay(page);
    await page.evaluate(async () => { PayrollApp.setPeriod('2031-01'); PayrollApp.currentPreview = null; await PayrollApp.fetchPreview(); PayrollApp.drawScreen2(); });
    await expect(page.locator('#payrollTableBody .pv-bonus-amount')).toHaveCount(0);
    expect(await money(page.locator('#fBonus'))).toBe(0);
  });
});
