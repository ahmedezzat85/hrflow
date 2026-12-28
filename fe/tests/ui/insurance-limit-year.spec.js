// Category limits are per calendar year: the "this year" claim figures ignore other years.
import { test, expect } from './helpers/test.js';

test('claim figures count only the current calendar year', async ({ page }) => {
  await page.goto('/?mock=admin');
  await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });

  await page.evaluate(() => {
    const year = new Date().getFullYear();
    insuranceClaims = [
      { id: 1, employee_name: 'A', category: 'Dental', amount: 900, status: 'Approved', date: `${year - 1}-12-31` },
      { id: 2, employee_name: 'A', category: 'Dental', amount: 100, status: 'Approved', date: `${year}-01-01` },
    ];
    renderInsuranceTable();
    renderDashboardInsuranceHighlights();
  });

  await expect(page.locator('#statClaimsYtd')).toHaveText('1');
  await expect(page.locator('#statClaimsReimbursed')).toContainText('100');
  await expect(page.locator('#dashInsuranceSub')).toHaveText('1 claim · EGP 100 claimed · EGP 100 reimbursed');
  // Older claims stay listed in the table.
  await expect(page.locator('#insuranceTableBody tr')).toHaveCount(2);
});
