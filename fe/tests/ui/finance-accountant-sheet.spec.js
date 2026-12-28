import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

// D-067: the yearly accountant sheet is downloaded from the Reports screen (mock mode; the file content is backend-tested).
test('downloads the accountant sheet for the chosen year', async ({ page }) => {
  page.on('pageerror', (err) => console.log('PAGE ERROR:', err));
  await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
  await openAdminPage(page, 'a-finance-reports');

  await expect(page.locator('#accountantSheetCard')).toBeVisible();
  const year = String(new Date().getFullYear() - 1);
  await expect(page.locator('#accountantSheetYear')).toHaveValue(year);

  const download = page.waitForEvent('download');
  await page.locator('#accountantSheetDownloadBtn').click();
  expect((await download).suggestedFilename()).toBe(`accountant-sheet-${year}.xlsx`);
});
