import { test, expect } from '@playwright/test';

// Restyle v3 fixes, slice 2: employee detail header, KPI strip and bank card states (HR-EmployeeDetail mock).
async function openProfile(page) {
  await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
  await page.locator('a.nav-item[data-page="a-employees"]').click();
  await page.locator('#employeesTableBody tr').first().locator('td.tname a').click();
  await expect(page.locator('#a-employee-detail')).toBeVisible();
}

test.describe('v3 employee detail (fixes slice 2)', () => {
  test('header shows the employee code, sentence-case pill and no joined date', async ({ page }) => {
    await openProfile(page);
    const head = page.locator('#detailProfileHead');
    await expect(head.locator('.esc-meta')).toContainText(/EMP\d{3}/);
    await expect(head.locator('.esc-meta')).not.toContainText('Joined');
    await expect(head).toContainText('Full-time');
    await expect(head).not.toContainText('Full-Time');
  });

  test('leave history groups by year, keeps work from home out of the list and shows its total', async ({ page }) => {
    await openProfile(page);
    const body = page.locator('#detailVacationBody');
    const year = new Date().getFullYear();
    // WFH appears only as a count chip, never as a row
    await expect(page.locator('#detailLeaveMeta .lh-wfh')).toHaveText(new RegExp(`WFH 5 days in ${year}`));
    await expect(body).not.toContainText('Work From Home');
    // One block per year, newest first and open, older collapsed
    const blocks = body.locator('details.lh-year');
    await expect(blocks).toHaveCount(2);
    await expect(blocks.nth(0)).toHaveAttribute('open', '');
    await expect(blocks.nth(0).locator('.lh-yr')).toHaveText(String(year));
    await expect(blocks.nth(1)).not.toHaveAttribute('open', '');
    // Approved totals per type; the 3 pending days are excluded
    await expect(blocks.nth(0).locator('.lh-used')).toHaveText(/^Annual: 2 of \d+ days used · Sick: 1 day$/);
    await expect(blocks.nth(1).locator('.lh-used')).toHaveText('Annual: 10 days · Unpaid: 3 days');
    // Every row states its length; only a row that is not approved names its status
    await expect(blocks.nth(0).locator('.lh-days')).toHaveText(['3 days', '1 day', '2 days']);
    await expect(blocks.nth(0)).not.toContainText('Approved');
    await expect(blocks.nth(0).locator('.lh-row--pending .lh-state')).toHaveText('Pending');
    await expect(blocks.nth(0).locator('.lh-type')).toHaveText('Sick');
    // Older year expands on click
    await blocks.nth(1).locator('summary').click();
    await expect(blocks.nth(1).locator('.lh-row')).toHaveCount(2);
    await expect(blocks.nth(1)).toContainText('Unpaid');
  });

  test('KPI strip has the mock labels and sub lines', async ({ page }) => {
    await openProfile(page);
    const kpis = page.locator('#detailInfoGrid .ed-kpi');
    await expect(kpis).toHaveCount(5);
    await expect(kpis.nth(0)).toContainText('Monthly total');
    await expect(kpis.nth(0)).toContainText('per month, USD');
    await expect(kpis.nth(1)).toContainText('paid locally');
    await expect(kpis.nth(2)).toContainText('US transfer');
    await expect(kpis.nth(3)).toContainText('Next raise');
    await expect(kpis.nth(4)).toContainText('Vacation left');
    await expect(kpis.nth(4)).toContainText(/\d+ days?.*\d+ of \d+ annual days used in \d{4}/s);
  });

  test('bank card: missing details show a flag, the alert text and an Add action; on file shows the details', async ({ page }) => {
    await openProfile(page);
    const pill = page.locator('#bankAccountPill');
    await page.evaluate(() => {
      Api.getBankAccount = () => Promise.resolve({ has_details: false });
      return loadBankAccountStatus(currentDetailEmployeeId);
    });
    await expect(pill).toContainText('Missing');
    await expect(page.locator('#bankAccountStatusText')).toBeVisible();
    await expect(page.locator('#bankAccountStatusActionBtn')).toHaveText('Add bank details');
    await expect(page.locator('#bankAccountDetailsBody')).toBeHidden();
    await expect(page.locator('#bankAccountActionBtn')).toBeHidden();

    await page.evaluate(() => {
      Api.getBankAccount = () => Promise.resolve({ has_details: true, bank_name: 'CIB', iban: 'EG38 **** 0721', swift_code: 'CIBEEGCX' });
      return loadBankAccountStatus(currentDetailEmployeeId);
    });
    await expect(pill).toContainText('On file');
    await expect(page.locator('#bankAccountStatusText')).toBeHidden();
    await expect(page.locator('#bankAccountDetailsBody')).toBeVisible();
    await expect(page.locator('#bankDetailName')).toHaveText('CIB');
    await expect(page.locator('#bankAccountActionBtn')).toHaveText('Edit');
  });

  test('unset details read "Not set" and edit actions are text links', async ({ page }) => {
    await openProfile(page);
    await expect(page.locator('#detailMetaBody .ed-unset').first()).toHaveText('Not set');
    await expect(page.locator('#socialInsuranceActionBtn')).toHaveText('Edit');
    await expect(page.locator('#a-employee-detail').getByRole('button', { name: 'Upload document' })).toBeVisible();
  });
});
