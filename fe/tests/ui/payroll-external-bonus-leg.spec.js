// A saved run's bonus line paid from the external account is counted as external on the payment screen.
import { test, expect } from './helpers/test.js';

test('payment totals put an external bonus on the external account', async ({ page }) => {
  await page.goto('/?mock=admin');
  await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });

  const totals = await page.evaluate(() => {
    PayrollApp.rows = [{ id: 1, baseExt: 1020, baseInt: 300, bonuses: [] }];
    PayrollApp.currentRun = { id: 1, lines: [
      { employee_id: 1, compensation_type: 'external_usd', net_pay: 1020 },
      { employee_id: 1, compensation_type: 'internal_usd_cash', net_pay: 300, final_internal_payment_usd: 300 },
      { employee_id: 1, compensation_type: 'bonus', net_pay: 660, payment_source: 'EXT' },
      { employee_id: 1, compensation_type: 'bonus', net_pay: 50, payment_source: 'INT' },
    ] };
    return PayrollApp.paymentTotals();
  });

  expect(totals).toEqual({ ext: 1680, int: 350, net: 2030 });
});
