import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

test.describe('X3: Product catalog (D-030)', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
  });

  test('Settings > Products: list, add, duplicate code refused, deactivate', async ({ page }) => {
    await openAdminPage(page, 'a-finance-settings');
    await page.click('#subtabSettingsProducts');
    await expect(page.locator('#financeSettingsPaneProducts')).toBeVisible();
    const body = page.locator('#financeProductsTableBody');
    await expect(body.locator('tr')).toHaveCount(3);
    await expect(body).toContainText('HRFlow Cloud (SaaS)');

    // Add
    await page.click('#financeAddProductBtn');
    await expect(page.locator('#financeProductModal')).toBeVisible();
    await page.fill('#fFinanceProductName', 'Premium Support');
    await page.fill('#fFinanceProductCode', 'sup-prem');
    await page.selectOption('#fFinanceProductType', 'support');
    await page.fill('#fFinanceProductPrice', '300');
    // Only same-currency accounts are offered
    const optionTexts = await page.locator('#fFinanceProductAccount option').allTextContents();
    expect(optionTexts.filter((t) => t.includes('(EGP)')).length).toBe(0);
    await page.click('#financeProductSaveBtn');
    await expect(page.locator('#financeProductModal')).not.toBeVisible();
    await expect(body.locator('tr:has-text("SUP-PREM")')).toBeVisible();

    // Duplicate code is refused and the dialog stays open
    await page.click('#financeAddProductBtn');
    await page.fill('#fFinanceProductName', 'Other');
    await page.fill('#fFinanceProductCode', 'SAAS-CLOUD');
    await page.click('#financeProductSaveBtn');
    await expect(page.locator('#financeProductModal')).toBeVisible();
    await page.click('#financeProductModal button:has-text("Cancel")');
    await expect(page.locator('#financeProductModal')).not.toBeVisible();

    // Deactivate
    await body.locator('tr:has-text("SUP-PREM") .btn-product-toggle').click();
    await page.click('button:has-text("Deactivate Product")');
    await page.click('#financeProductStatusPills [data-filter="inactive"]');
    await expect(body.locator('tr:has-text("SUP-PREM")')).toBeVisible();
  });

  test('A blank name or code is refused with a message', async ({ page }) => {
    await openAdminPage(page, 'a-finance-settings');
    await page.click('#subtabSettingsProducts');
    await page.click('#financeAddProductBtn');
    const dialog = page.locator('#financeProductModal');
    await page.fill('#fFinanceProductName', '   ');
    await page.fill('#fFinanceProductCode', '   ');
    await page.click('#financeProductSaveBtn');
    await expect(dialog).toContainText('Product name is required');
    await expect(dialog).toContainText('Product code is required');

    // The server's own answer is shown as it is, and the dialog stays open
    await page.route('**/api/finance/products', (route) => route.fulfill({ status: 422,
      headers: { 'access-control-allow-origin': new URL(page.url()).origin, 'access-control-allow-credentials': 'true' },
      json: { detail: 'Product name is required.' } }));
    await page.evaluate(() => { FinanceApi.createProduct = (p) => apiRequest('POST', '/api/finance/products', p); });
    await page.fill('#fFinanceProductName', 'Example');
    await page.fill('#fFinanceProductCode', 'EXAMPLE');
    await page.click('#financeProductSaveBtn');
    await expect(page.getByText('Product name is required.', { exact: true })).toBeVisible();
    await expect(dialog).toBeVisible();
  });

  test('A product stored with a blank name and code is listed and can be corrected', async ({ page }) => {
    await page.evaluate(() => FinanceMockState.products.push({ id: 901, name: '', code: '', product_type: 'other',
      default_currency: 'USD', default_price: null, default_receiving_account_id: null, is_active: true }));
    await openAdminPage(page, 'a-finance-settings');
    await page.click('#subtabSettingsProducts');
    const row = page.locator('#financeProductsTableBody tr[data-product-id="901"]');
    await row.locator('.btn-product-edit').click();
    await page.fill('#fFinanceProductName', 'Corrected');
    await page.fill('#fFinanceProductCode', 'fixed');
    await page.click('#financeProductSaveBtn');
    await expect(row).toContainText('Corrected');
    await expect(row).toContainText('FIXED');
  });

  test('Invoice line product picker prefills a draft', async ({ page }) => {
    await openAdminPage(page, 'a-finance-invoices');
    await expect(page.locator('#financeInvoicesTableBody tr').first()).toBeVisible({ timeout: 10000 });
    await page.click('#financeNewInvoiceBtn');
    await expect(page.locator('#invoiceModal')).toBeVisible();

    const row = page.locator('#invoiceLinesBody tr').first();
    const picker = row.locator('.inv-product');
    // Inactive products are not offered on a new line
    await expect(picker.locator('option', { hasText: 'Legacy On-prem Licence' })).toHaveCount(0);
    await picker.selectOption({ label: 'HRFlow Cloud (SaaS)' });
    await expect(row.locator("input[type='text']")).toHaveValue('HRFlow Cloud (SaaS)');
    await expect(row.locator('.inv-price')).toHaveValue('1200');
    await expect(row.locator('.inv-total')).toHaveValue('1200.00');
    await page.click('#invoiceModal .modal-close');
    await expect(page.locator('#invoiceModal')).not.toBeVisible();
  });
});
