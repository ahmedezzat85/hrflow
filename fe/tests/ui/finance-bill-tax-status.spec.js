import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

// D-065: Taxable / Non-taxable on EGP vendor bills. Mock vendors: 1 defaults to Taxable, 2 to Non-taxable, 3 has none.
const checked = (page) => page.locator("input[name='billTaxStatus']:checked");

async function fillBill(page, vendorId, reference) {
  await page.selectOption('#billVendorId', String(vendorId));
  await page.fill('#billVendorReference', reference);
  await page.selectOption('#billCategoryId', { label: 'Infrastructure' });
  await page.fill('#billAmount', '750');
}

test.describe('Bill tax status', () => {
  test.beforeEach(async ({ page }) => {
    page.on('pageerror', (err) => console.error('BROWSER ERROR:', err));
    await page.goto('/?mock=admin');
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    // the demo bills are in USD: put the ones used here in EGP before the list loads
    await page.evaluate(async () => {
      await FinanceApi.getBills();
      for (const [id, tax] of [[1, 'taxable'], [2, 'non_taxable'], [7, null]]) {
        Object.assign(FinanceMockState.bills.find((b) => b.id === id), { currency: 'EGP', tax_status: tax });
      }
    });
    await openAdminPage(page, 'a-finance-bills');
    await page.click('#tabBillQueueAll');
    await expect(page.locator('#financeBillsTableBody tr').first()).toBeVisible({ timeout: 10000 });
  });

  test('is prefilled from the vendor, required to save, and a choice is not overwritten', async ({ page }) => {
    await page.click('#financeRecordBillBtn');
    await expect(checked(page)).toHaveCount(0);
    await fillBill(page, 3, 'TAX-UI-1');

    await page.click('#billModalSaveBtn');
    await expect(page.locator('#billModal')).toBeVisible();
    await expect(page.locator('#billModal .field-error-msg')).toContainText('Choose Taxable or Non-taxable');

    await page.selectOption('#billVendorId', '1');
    await expect(checked(page)).toHaveValue('taxable');
    await page.selectOption('#billVendorId', '2');
    await expect(checked(page)).toHaveValue('non_taxable');

    await page.click('label[for="billTaxTaxable"]');
    await page.selectOption('#billVendorId', '2');
    await expect(checked(page)).toHaveValue('taxable');
    await page.click('#billModalSaveBtn');
    await expect(page.locator('#billModal')).not.toBeVisible();

    const saved = await page.evaluate(() => FinanceMockState.bills.find((b) => b.vendor_reference === 'TAX-UI-1').tax_status);
    expect(saved).toBe('taxable');
  });

  test('filters the list, shows in the details and can be changed on a paid bill', async ({ page }) => {
    const rows = page.locator('#financeBillsTableBody tr');
    await page.selectOption('#financeBillTaxFilter', 'non_taxable');
    await expect(rows.filter({ hasText: 'BILL-2026-002' })).toBeVisible();
    await expect(rows.filter({ hasText: 'BILL-2026-001' })).toHaveCount(0);
    await page.selectOption('#financeBillTaxFilter', 'missing');
    await expect(rows.filter({ hasText: 'BILL-2026-007' })).toBeVisible();
    await expect(rows.filter({ hasText: 'BILL-2026-002' })).toHaveCount(0);
    await page.selectOption('#financeBillTaxFilter', '');

    await page.evaluate(() => openEditBillModal(2)); // paid
    await expect(page.locator('#billModal')).toBeVisible();
    await expect(checked(page)).toHaveValue('non_taxable');
    await page.click('label[for="billTaxTaxable"]');
    await page.click('#billModalSaveBtn');
    await expect(page.locator('#billModal')).not.toBeVisible();

    await page.evaluate(() => FinanceDrawer.open('bill', 2));
    const attribute = page.locator('#financeDrawerAttributesList .drawer-attr-item', { hasText: 'Tax Status' });
    await expect(attribute.locator('.drawer-attr-value')).toHaveText('Taxable');
    await page.evaluate(() => FinanceDrawer.close());
  });

  test('an approved bill left blank is not labelled by editing it', async ({ page }) => {
    await page.evaluate(() => openEditBillModal(7)); // scheduled, no tax status, vendor default Taxable
    await expect(page.locator('#billModal')).toBeVisible();
    await expect(checked(page)).toHaveCount(0);
    await page.click('#billModalSaveBtn');
    await expect(page.locator('#billModal')).not.toBeVisible();
    expect(await page.evaluate(() => FinanceMockState.bills.find((b) => b.id === 7).tax_status || null)).toBeNull();
  });

  test('only EGP bills have a tax status', async ({ page }) => {
    await page.click('#financeRecordBillBtn');
    await fillBill(page, 1, 'TAX-UI-USD');
    await expect(page.locator('#billTaxStatusField')).toBeVisible();
    await page.selectOption('#billCurrency', 'USD');
    await expect(page.locator('#billTaxStatusField')).toBeHidden();
    await page.click('#billModalSaveBtn');
    await expect(page.locator('#billModal')).not.toBeVisible();
    expect(await page.evaluate(() => FinanceMockState.bills.find((b) => b.vendor_reference === 'TAX-UI-USD').tax_status || null)).toBeNull();

    await page.selectOption('#financeBillTaxFilter', 'missing');
    await expect(page.locator('#financeBillsTableBody tr').filter({ hasText: 'BILL-2026-007' })).toBeVisible();
    await expect(page.locator('#financeBillsTableBody tr').filter({ hasText: 'BILL-2026-004' })).toHaveCount(0);
  });

  test('the vendor form keeps the default tax status', async ({ page }) => {
    await page.evaluate(() => openAddVendorModal());
    await expect(page.locator('#vendorModal')).toBeVisible();
    await page.fill('#fVendorName', 'Tax Default Vendor');
    await page.selectOption('#fVendorDefaultTaxStatus', 'non_taxable');
    await page.click('#vendorSaveBtn');
    await expect(page.locator('#vendorModal')).not.toBeVisible();
    const saved = await page.evaluate(() => FinanceMockState.vendors.find((v) => v.name === 'Tax Default Vendor').default_tax_status);
    expect(saved).toBe('non_taxable');
  });
});
