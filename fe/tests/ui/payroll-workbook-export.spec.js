import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

// The Excel workbook export dialog on the payroll runs list (D-072). The file itself is covered by backend tests.
const RUNS = [
  { id: 12, period_label: '2026-02', status: 'paid' },
  { id: 13, period_label: '2026-03', status: 'draft' },
  { id: 11, period_label: '2026-01', status: 'paid' },
  { id: 10, period_label: '2025-12', status: 'cancelled' },
];

async function openDialog(page) {
  await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => window.PayrollApp && typeof showSection === 'function' && window.AdminNav);
  await openAdminPage(page, 'a-finance-payroll-runs');
  await expect(page.locator('#btnExportWorkbook')).toBeVisible();
  await page.evaluate((runs) => { FinanceApi.getPayrollRuns = async () => runs; }, RUNS);
  await page.click('#btnExportWorkbook');
  await expect(page.locator('#payrollExportRuns input')).toHaveCount(3);
}

const requested = (page) => page.evaluate(() => FinanceMockState.lastWorkbookExport);

test.describe('payroll Excel export', () => {
  test('starts with the latest paid month and the simple version', async ({ page }) => {
    await openDialog(page);

    await expect(page.locator('#payrollExportCount')).toHaveText('1 month selected');
    await expect(page.locator('#payrollExportRuns')).toContainText('March 2026 · draft');
    await expect(page.locator('#payrollExportRuns')).not.toContainText('December 2025');
    await page.click('#btnDownloadWorkbook');

    await expect(page.locator('#payrollExportModal')).not.toBeVisible();
    expect(await requested(page)).toEqual({ runIds: [12], variant: 'simple' });
  });

  test('exports several months in the full version', async ({ page }) => {
    await openDialog(page);

    await page.click('#btnExportAll');
    await expect(page.locator('#payrollExportCount')).toHaveText('3 months selected');
    await page.click('#payrollExportVariant [data-variant="full"]');
    await page.click('#btnDownloadWorkbook');

    expect(await requested(page)).toEqual({ runIds: [13, 12, 11], variant: 'full' });
  });

  test('nothing selected cannot be downloaded, and a server refusal is shown', async ({ page }) => {
    await openDialog(page);

    await page.click('#btnExportNone');
    await expect(page.locator('#btnDownloadWorkbook')).toBeDisabled();

    await page.click('#btnExportAll');
    await page.evaluate(() => { FinanceApi.exportPayrollWorkbook = async () => { throw new Error('Payroll run 2026-02 has no exchange rate.'); }; });
    await page.click('#btnDownloadWorkbook');

    await expect(page.locator('#payrollExportError')).toHaveText('Payroll run 2026-02 has no exchange rate.');
    await expect(page.locator('#payrollExportModal')).toBeVisible();
  });
});
