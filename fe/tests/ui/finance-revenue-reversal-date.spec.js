import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

// A revenue receipt reversal carries its own date: the dialog asks for it, bounded by the receipt date and today.
test.describe('Revenue receipt reversal date', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await openAdminPage(page, 'a-finance-reports');
    await expect(page.locator('#reportLibraryGrid .report-catalog-card').first()).toBeVisible({ timeout: 10000 });
    await page.evaluate(() => { FinanceBookView.set('reports', 'consolidated'); });
    await page.evaluate(() => openReportFromLibrary('revenue-breakdown'));
    await expect(page.locator('#reportRevenueReceiptsBody tr').first()).toBeVisible({ timeout: 10000 });
  });

  test('the dialog asks for a date between the receipt and today, and the reversal uses it', async ({ page }) => {
    const receipt = await page.evaluate(() => FinanceMockState.revenueReceipts.find((r) => !r.is_reversal && r.date));
    const today = new Date().toISOString().slice(0, 10);
    await page.evaluate((id) => {
      const row = document.querySelector(`#reportRevenueReceiptsBody .btn-receipt-reverse[onclick^="reverseRevenueReceipt(${id},"]`);
      row.click();
    }, receipt.id);

    const date = page.locator('#financeConfirmDate');
    await expect(page.locator('#financeConfirmDateGroup')).toBeVisible();
    await expect(date).toHaveValue(today);
    await expect(date).toHaveAttribute('min', receipt.date);
    await expect(date).toHaveAttribute('max', today);

    // A date before the receipt is refused in the dialog
    const tooEarly = new Date(new Date(receipt.date).getTime() - 86400000).toISOString().slice(0, 10);
    await date.fill(tooEarly);
    await page.fill('#financeConfirmReason', 'Booked twice');
    await page.click('#financeConfirmSubmitBtn');
    await expect(page.locator('#financeConfirmDate_error')).toContainText('cannot be before');

    await date.fill(receipt.date);
    await page.click('#financeConfirmSubmitBtn');
    await expect(page.locator('#financeConfirmModal')).toBeHidden();
    const reversal = await page.evaluate((id) => FinanceMockState.revenueReceipts.find((r) => r.reference === `REV-${id}`), receipt.id);
    expect(reversal.date).toBe(receipt.date);
  });

  test('other confirmations do not show the date field', async ({ page }) => {
    await page.evaluate(() => { FinanceCommand.confirmAction({ title: 'Plain', requireReason: true }); });
    await expect(page.locator('#financeConfirmModal')).toBeVisible();
    await expect(page.locator('#financeConfirmDateGroup')).toBeHidden();
    await page.evaluate(() => FinanceCommand.handleConfirmCancel());
  });
});
