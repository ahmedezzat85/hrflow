import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

// BIL-6: the daily check's list in Sales invoices. Made-up data.
// Mock mode reproduces what a person sees; the comparison, sending again and permissions are covered by
// be/tests/test_billing_check.py and support/be/tests/test_billing_check.py.

async function open(page, { query = '/?mock=admin&contracts=1', theme = 'light', permissions } = {}) {
  page.errors = [];
  page.on('pageerror', (err) => page.errors.push(String(err)));
  page.on('console', (msg) => { if (msg.type() === 'error' && !msg.location().url.endsWith('/favicon.ico')) page.errors.push(msg.text()); });
  await page.addInitScript((t) => localStorage.setItem('hrflow-theme', t), theme);
  await page.goto(query);
  await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
  if (permissions) await page.evaluate((keys) => { SessionInfo._permissions = keys; }, permissions);
  await openAdminPage(page, 'a-finance-invoices');
  await expect(page.locator('#financeInvoicesTableBody tr').first()).toBeVisible({ timeout: 10000 });
}

const tab = (page) => page.locator('#tabFinanceDifferences');
const rows = (page) => page.locator('#financeDifferencesTableBody tr');
const checkNow = (page) => page.locator('#financeDifferencesContainer .btn-check-now:visible');

test.afterEach(async ({ page }) => {
  expect(page.errors).toEqual([]);
});

test('with Contracts off there is no tab', async ({ page }) => {
  await open(page, { query: '/?mock=admin' });
  await expect(tab(page)).toBeHidden();
});

for (const theme of ['light', 'dark']) {
  test(`the list, send again and check now (${theme})`, async ({ page }) => {
    await open(page, { theme });
    await expect(page.locator('#financeDifferencesCount')).toHaveText('3');
    await tab(page).click();
    await expect(tab(page)).toHaveClass(/active/);
    await expect(page.locator('#tabFinanceInvoices')).not.toHaveClass(/active/);
    await expect(page.locator('#financeNewInvoiceBtn')).toBeHidden();
    await expect(page.locator('#financeInvoicesContainer')).toBeHidden();
    await expect(page.locator('#financeDifferencesLast')).toHaveText('Last full check: today 06:00. Compares Contracts with Finance.');
    await expect(rows(page)).toHaveCount(3);
    await expect(rows(page).nth(0)).toContainText('A request did not arrive');
    await expect(rows(page).nth(0)).toContainText('AGR-2026-0324 · Harbor Line Hospital');
    await expect(rows(page).nth(0)).toContainText('Asked for');
    await expect(rows(page).nth(0)).toContainText('54,000');
    await expect(rows(page).nth(0)).toContainText('Nothing');
    await expect(rows(page).nth(0)).toContainText('Yesterday');
    await expect(rows(page).nth(1)).toContainText('Payment is not shown');
    await expect(rows(page).nth(1)).toContainText('Unpaid');
    await expect(rows(page).nth(2)).toContainText('A message is stopped');
    await expect(rows(page).nth(2)).toContainText('2 days');
    await expect(page.locator('#financeDifferencesNote')).toContainText('It cannot be dismissed.');
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme);

    for (let i = 0; i < 3; i += 1) {
      await rows(page).nth(i).locator('.btn-send-again').click();
      await expect(rows(page).nth(i).locator('.btn-send-again')).toHaveText('Sent');
    }
    await expect(rows(page)).toHaveCount(3); // sending alone clears nothing
    await checkNow(page).click();
    await expect(page.locator('#financeDifferencesNone')).toContainText('Contracts and Finance agree');
    await expect(page.locator('#financeDifferencesNoneLast')).toContainText('Last full check: today');
    await expect(page.locator('#financeDifferencesCount')).toBeHidden();
    await expect(page.locator('#financeDifferencesCard')).toBeHidden();
    await expect(checkNow(page)).toHaveCount(1);

    await page.locator('#tabFinanceInvoices').click();
    await expect(page.locator('#financeDifferencesContainer')).toBeHidden();
    await expect(page.locator('#financeNewInvoiceBtn')).toBeVisible();
  });
}

test('when Contracts cannot be reached the page says when the last good check was', async ({ page }) => {
  await open(page, { query: '/?mock=admin&contracts=1&contractsDown=1' });
  await tab(page).click();
  await checkNow(page).click();
  await expect(page.locator('#financeDifferencesLast')).toHaveText(
    'The last check failed. Contracts could not be reached. Last full check: today 06:00.');
  await expect(rows(page)).toHaveCount(3);
});

test('a reader sees the list and cannot act', async ({ page }) => {
  await open(page, { permissions: ['finance.invoice.read'] });
  await tab(page).click();
  await expect(rows(page)).toHaveCount(3);
  await expect(page.locator('#financeDifferencesContainer button:visible')).toHaveCount(0);
});

test('phone width keeps every part of a line', async ({ page }) => {
  await open(page);
  await tab(page).click();
  await page.setViewportSize({ width: 390, height: 800 });
  await expect(rows(page).first().locator('.btn-send-again')).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(1);
});
