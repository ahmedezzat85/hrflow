import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

test.describe('REV-S1: product on what is already recorded', () => {
  let errors;
  test.beforeEach(async ({ page }) => {
    errors = [];
    page.on('pageerror', (err) => errors.push(err.message));
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
  });
  test.afterEach(() => expect(errors).toEqual([]));

  test('issued invoice: the product can be changed, the rest stays locked', async ({ page }) => {
    await openAdminPage(page, 'a-finance-invoices');
    await expect(page.locator('#financeInvoicesTableBody tr').first()).toBeVisible();
    await page.evaluate(() => openEditInvoiceModal(1));
    const line = page.locator('#invoiceLinesBody tr').first();
    await expect(line.locator('.inv-price')).toBeDisabled();
    await expect(line.locator('.inv-product')).toBeEnabled();
    await line.locator('.inv-product').selectOption('1');
    await expect(line.locator('.inv-price')).toHaveValue('12500');
    await page.click('#invoiceModalSaveBtn');
    await expect(page.locator('#invoiceModal')).not.toBeVisible();
    const saved = await page.evaluate(() => FinanceMockState.invoices.find((i) => i.id === 1).lines[0]);
    expect(saved.product_id).toBe(1);
    expect(saved.unit_price).toBe(12500);
  });

  test('Settings > Products: tag a customer\'s invoices after a preview', async ({ page }) => {
    await openAdminPage(page, 'a-finance-settings');
    await page.click('#subtabSettingsProducts');
    await page.click('#financeTagInvoicesBtn');
    await expect(page.locator('#financeTagInvoicesModal')).toBeVisible();
    await expect(page.locator('#financeTagApplyBtn')).toBeDisabled();
    await page.selectOption('#fTagCustomer', '1');
    await page.selectOption('#fTagProduct', '1');
    await expect(page.locator('#financeTagTableBody')).toContainText('INV-2026-001');
    expect(await page.evaluate(() => FinanceMockState.invoices[0].lines[0].product_id)).toBeFalsy();
    await page.click('#financeTagApplyBtn');
    await expect(page.locator('#financeTagInvoicesModal')).not.toBeVisible();
    expect(await page.evaluate(() => FinanceMockState.invoices[0].lines[0].product_id)).toBe(1);
  });

  test('account activity: money received without an invoice gets a product', async ({ page }) => {
    await openAdminPage(page, 'a-finance-accounts');
    await page.evaluate(() => FinanceMockState.transactions.push({
      id: 9001, account_id: 1, date: '2026-09-20', direction: 'in', amount: 50, currency: 'USD', reference: 'po_1',
      description: 'Untagged card payment', source: 'manual', running_balance: 50,
    }));
    await page.locator('#financeAccountsTableBody .fv-name-btn').first().click();
    const row = page.locator('#workspaceLedgerTableBody tr:has-text("Untagged card payment")');
    await row.getByRole('button', { name: 'Set product' }).click();
    await expect(page.locator('#financeMoneyInProductModal')).toBeVisible();
    await page.selectOption('#fMoneyInProduct', '1');
    await page.click('#financeMoneyInProductSaveBtn');
    await expect(page.locator('#financeMoneyInProductModal')).not.toBeVisible();
    expect(await page.evaluate(() => FinanceMockState.transactions.find((t) => t.id === 9001).product_id)).toBe(1);
  });
});
