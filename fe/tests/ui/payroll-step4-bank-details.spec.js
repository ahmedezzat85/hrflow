import { test, expect } from './helpers/test.js';
import { submitAndApprove } from './helpers/payroll.js';
import { openAdminPage } from './helpers/admin-nav.js';

// Payment preview shows the account on the run's lines, and flags only the employees the server flags.
test('step 4 shows the bank account held for each employee instead of "Missing bank details"', async ({ page }) => {
  await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
  await openAdminPage(page, 'a-finance-payroll');
  await page.click('#btnOpenCurrentCycle');
  await page.click('#btnP1Proceed');
  await submitAndApprove(page);
  await page.click('#btnP3Next');

  const body = page.locator('#payrollPaymentPreviewTableBody');
  await expect(body.locator('tr').first()).toBeVisible();
  await expect(body).toContainText('••••');
  await expect(body).not.toContainText('Missing bank details');
});
