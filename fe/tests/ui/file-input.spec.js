import { test, expect } from './helpers/test.js';

// The one upload control (public/js/file-input.js): drop zone that becomes a file card.
async function openAdmin(page) {
  await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
}

test('zone shows a prompt and hint, then a file card, and resets with value=""', async ({ page }) => {
  await openAdmin(page);
  const wrap = page.locator('.hv-file:has(#financeImportManifest)');
  await expect(wrap).toHaveCount(1);
  await expect(wrap.locator('.hv-file__title')).toHaveText('Choose a file or drop it here');
  await expect(wrap.locator('.hv-file__hint')).toHaveText('CSV or XLSX');
  await expect(wrap.locator('.hv-file__zone')).toHaveAttribute('role', 'button');

  await page.locator('#financeImportManifest').setInputFiles({ name: 'bills.csv', mimeType: 'text/csv', buffer: Buffer.from('a,b') });
  await expect(wrap).toHaveClass(/is-filled/);
  await expect(wrap.locator('.hv-file__name')).toHaveText('bills.csv');
  await expect(wrap.locator('.hv-file__size')).toHaveText('3 B');

  await wrap.locator('.hv-file__remove').evaluate((b) => b.click());
  await expect(wrap).toHaveClass(/is-empty/);
  await expect(page.locator('#financeImportManifest')).toHaveJSProperty('value', '');

  await page.locator('#financeImportManifest').setInputFiles({ name: 'bills.csv', mimeType: 'text/csv', buffer: Buffer.from('a,b') });
  await page.evaluate(() => { document.getElementById('financeImportManifest').value = ''; });
  await expect(wrap).toHaveClass(/is-empty/);
});

test('dropping a file onto the zone selects it and fires change', async ({ page }) => {
  await openAdmin(page);
  const wrap = page.locator('.hv-file:has(#financeImportManifest)');
  await page.evaluate(() => { window.__changed = 0; document.getElementById('financeImportManifest').addEventListener('change', () => { window.__changed++; }); });
  const dt = await page.evaluateHandle(() => {
    const d = new DataTransfer();
    d.items.add(new File(['x,y'], 'dropped.csv', { type: 'text/csv' }));
    return d;
  });
  await wrap.locator('.hv-file__zone').dispatchEvent('dragenter', { dataTransfer: dt });
  await expect(wrap).toHaveClass(/is-dragover/);
  await wrap.locator('.hv-file__zone').dispatchEvent('drop', { dataTransfer: dt });
  await expect(wrap).not.toHaveClass(/is-dragover/);
  await expect(wrap.locator('.hv-file__name')).toHaveText('dropped.csv');
  expect(await page.evaluate(() => window.__changed)).toBe(1);
});

test('a wrong file type is rejected before any page handler runs', async ({ page }) => {
  await openAdmin(page);
  const wrap = page.locator('.hv-file:has(#financeImportManifest)');
  await page.evaluate(() => { window.__changed = 0; document.getElementById('financeImportManifest').addEventListener('change', () => { window.__changed++; }); });
  await page.locator('#financeImportManifest').setInputFiles({ name: 'notes.txt', mimeType: 'text/plain', buffer: Buffer.from('hi') });
  await expect(wrap).toHaveClass(/is-empty/);
  expect(await page.evaluate(() => window.__changed)).toBe(0);
});
