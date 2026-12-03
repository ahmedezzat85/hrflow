import { test, expect } from '@playwright/test';
import { openAdminPage } from './helpers/admin-nav.js';

// "Today" is fixed at 25 August 2026: Sarah (quarterly) has a running Q3 with USD and EGP lines,
// Omar (monthly) has an ended July. Mock mode does not prove permissions or the server's own refusal.
test.describe('Analytics page, Commissions (D-068)', () => {
  let errors;

  async function open(page, at) {
    await page.clock.setFixedTime(new Date(at));
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await openAdminPage(page, 'a-finance-analytics');
    await page.locator('#analyticsTabs [data-analytics-tab="commissions"]').click();
    await expect(page.locator('#commissionRows tr').first()).toBeVisible({ timeout: 10000 });
  }

  const row = (page, name) => page.locator(`#commissionRows tr:has-text("${name}")`);

  test.beforeEach(({ page }) => {
    errors = [];
    page.on('pageerror', (err) => errors.push(err.message));
  });

  test.afterEach(() => expect(errors).toEqual([]));

  test('cards, periods and statuses; the revenue filters are not shown', async ({ page }) => {
    await open(page, '2026-08-25T12:00:00');
    await expect(page).toHaveURL(/analytics\/commissions/);
    await expect(page.locator('#analyticsFilters')).toBeHidden();
    await expect(page.locator('#commissionCardDue')).toContainText('$100.00');
    await expect(page.locator('#commissionCardRunning')).toContainText('$500.00');
    await expect(page.locator('#commissionCardRunning')).toContainText('6,000.00');
    await expect(row(page, 'Sarah Connor')).toContainText('Q3 2026');
    await expect(row(page, 'Sarah Connor')).toContainText('In progress');
    await expect(row(page, 'Omar Khaled')).toContainText('Jul 2026');
    await expect(row(page, 'Omar Khaled')).toContainText('To pay');
    await expect(page.locator('#commissionPendingRows')).toContainText('INV-2026-201');

    await page.locator('#commissionStatus [data-status="to_pay"]').click();
    await expect(page.locator('#commissionRows tr')).toHaveCount(1);
    await page.locator('#commissionStatus [data-status="all"]').click();
    await page.locator('#commissionRep').selectOption('2');
    await expect(row(page, 'Sarah Connor')).toHaveCount(0);
    await expect(page.locator('#commissionPendingRows')).toContainText('No open invoices');
  });

  test('a running period shows its statement but cannot be marked as paid', async ({ page }) => {
    await open(page, '2026-08-25T12:00:00');
    await row(page, 'Sarah Connor').locator('.btn-commission-open').click();
    const panel = page.locator('#analyticsStatementModal');
    await expect(panel).toBeVisible();
    await expect(panel).toContainText('INV-2026-101');
    await expect(panel).toContainText('INV-2026-102');
    await expect(page.locator('#analyticsStatementWait')).toBeVisible();
    await expect(page.locator('#analyticsStatementPayBtn')).toBeHidden();
    await panel.locator('.modal-close').click();
    await expect(panel).toBeHidden();
  });

  test('mark as paid, download, print and undo', async ({ page }) => {
    await open(page, '2026-08-25T12:00:00');
    await row(page, 'Omar Khaled').locator('.btn-commission-open').click();
    const panel = page.locator('#analyticsStatementModal');
    await page.locator('#analyticsPaidReference').fill('TRX-9');
    await page.locator('#analyticsStatementPayBtn').click();
    await expect(panel).toContainText('reference TRX-9');
    await expect(page.locator('#analyticsStatementPayBtn')).toBeHidden();
    await expect(row(page, 'Omar Khaled')).toContainText('Paid');
    await expect(page.locator('#commissionCardPaid')).toContainText('$100.00');
    await expect(page.locator('#commissionCardDue')).toContainText('None');

    const download = page.waitForEvent('download');
    await page.locator('#analyticsStatementExcelBtn').click();
    expect((await download).suggestedFilename()).toMatch(/^commission-statement-2-2026-07-01\.xlsx$/);

    // Printing shows the panel alone
    await page.evaluate(() => { window.print = () => { window.__printed = document.body.classList.contains('fv-an-printing'); }; });
    await page.locator('#analyticsStatementPrintBtn').click();
    expect(await page.evaluate(() => window.__printed)).toBe(true);
    await page.emulateMedia({ media: 'print' });
    await expect(page.locator('#adminSidebar')).toBeHidden();
    await expect(page.locator('#analyticsStatementTotal')).toBeVisible();
    await page.emulateMedia({ media: 'screen' });
    await page.evaluate(() => window.dispatchEvent(new Event('afterprint')));
    await expect(page.locator('body')).not.toHaveClass(/fv-an-printing/);

    await panel.locator('.btn-commission-revert').click();
    await page.locator('button:has-text("Undo")').last().click();
    await expect(row(page, 'Omar Khaled')).toContainText('To pay');
    await panel.locator('.modal-close').click();
  });
});
