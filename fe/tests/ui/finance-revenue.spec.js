import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

test.describe('X4: Revenue sources and revenue receipts (D-029)', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
  });

  test('Settings > Revenue sources: seeded list, add, system source cannot be deactivated', async ({ page }) => {
    await openAdminPage(page, 'a-finance-settings');
    await page.click('#subtabSettingsRevenueSources');
    await expect(page.locator('#financeSettingsPaneRevenueSources')).toBeVisible();
    const body = page.locator('#financeRevenueSourcesTableBody');
    await expect(body.locator('tr')).toHaveCount(5);
    await expect(body).toContainText('Stripe payout');
    // the Invoice source has no deactivate action
    await expect(body.locator('tr:has-text("Invoice") .btn-source-toggle')).toHaveCount(0);

    await page.click('#financeAddRevenueSourceBtn');
    await page.fill('#fRevenueSourceName', 'Marketplace payout');
    await page.fill('#fRevenueSourceCode', 'marketplace_payout');
    await page.click('#revenueSourceSaveBtn');
    await expect(page.locator('#revenueSourceModal')).not.toBeVisible();
    await expect(body.locator('tr')).toHaveCount(6);

    await body.locator('tr:has-text("Marketplace payout") .btn-source-toggle').click();
    await expect(body.locator('tr:has-text("Marketplace payout")')).toContainText('Inactive');
  });

  test('Record revenue receipt: posts to the account, same-currency rule, memo fields do not move the balance', async ({ page }) => {
    await openAdminPage(page, 'a-finance-accounts');
    await expect(page.locator('#financeAccountsTableBody tr').first()).toBeVisible({ timeout: 10000 });
    await page.click('#btnRecordRevenueReceipt');
    await expect(page.locator('#revenueReceiptModal')).toBeVisible();

    // Source list has no Invoice (invoice receipts are recorded on the invoice)
    const sources = await page.locator('#fReceiptSource option').allTextContents();
    expect(sources).not.toContain('Invoice');
    expect(sources).toContain('Stripe payout');

    await page.selectOption('#fReceiptAccount', { label: 'Voyance Overseas USD (USD · Overseas)' });
    await expect(page.locator('#fReceiptCurrency')).toHaveText('(USD)');
    await page.fill('#fReceiptAmount', '90');
    await page.fill('#fReceiptGross', '100');
    await page.fill('#fReceiptFee', '10');
    await page.selectOption('#fReceiptSource', { label: 'Stripe payout' });
    await page.selectOption('#fReceiptProduct', { label: 'HRFlow Cloud (SaaS)' });
    await page.click('#revenueReceiptSaveBtn');
    await expect(page.locator('#revenueReceiptModal')).not.toBeVisible();

    // 30,000 opening + 90 received (memo gross and fees are not posted)
    const overseas = page.locator('#financeAccountsTableBody tr:has-text("Voyance Overseas USD")');
    await expect(overseas).toContainText('30,090');

    // the breakdown carries the new receipt under its product, source and book
    const bd = await page.evaluate(() => FinanceApi.getRevenueBreakdown({ book: 'overseas', currency: 'USD' }));
    const stripe = bd.rows.filter((r) => r.source === 'Stripe payout' && r.product_name === 'HRFlow Cloud (SaaS)');
    expect(stripe.reduce((s, r) => s + r.amount, 0)).toBe(4090);
    expect(bd.totals_by_currency.USD).toBe(14090);
  });

  test('a receipt for an account in another currency is refused', async ({ page }) => {
    const err = await page.evaluate(async () => {
      try {
        await FinanceApi.createRevenueReceipt({ account_id: 5, date: '2026-09-30', amount: 10, currency: 'EGP', revenue_source_id: 2 });
        return null;
      } catch (e) { return e.message; }
    });
    expect(err).toContain('must match the account currency');
  });
});

test.describe('REV-S4: checks', () => {
  test('the Stripe account takes a balance checkpoint, and revenue with no product links to its fix', async ({ page }) => {
    await page.goto('/?mock=admin');
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await page.evaluate(() => {
      FinanceMockState.accounts.push({ id: 900, account_name: 'Stripe', account_number: 'STRIPE', currency: 'USD', account_type: 'bank', is_active: true, current_balance: 97, book_code: 'overseas' });
      FinanceMockState.revenueReceipts.push({ id: 901, account_id: 900, date: '2026-03-10', amount: 100, currency: 'USD', direction: 'in', book_code: 'overseas', revenue_source_name: 'Stripe', description: 'Made-up payment' });
    });
    await openAdminPage(page, 'a-finance-accounts');
    await expect(page.locator('#financeAccountsTable tr', { hasText: 'Stripe' }).locator('.btn-account-checkpoints')).toBeAttached();

    await openAdminPage(page, 'a-finance-reports');
    await expect(page.locator('#reportLibraryGrid .report-catalog-card').first()).toBeVisible({ timeout: 10000 });
    await page.evaluate(() => { FinanceBookView.set('reports', 'consolidated'); });
    await page.evaluate(() => openReportFromLibrary('revenue-breakdown'));
    const item = page.locator('[data-untagged-item="transaction-901"]');
    await expect(item).toContainText('Made-up payment');
    await item.locator('button', { hasText: 'Set product' }).click();
    await expect(page.locator('#financeMoneyInProductModal')).toBeVisible();
  });
});

test.describe('REV-S5: subscription commission', () => {
  test('the owner sets the start date and a rate per product, and a receipt can name its salesperson', async ({ page }) => {
    await page.goto('/?mock=admin');
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await openAdminPage(page, 'a-finance-settings');
    await page.click('#subtabSettingsSalespeople');

    await page.click('#financeCommissionStartBtn');
    await page.fill('#fCommissionStart', '2026-01-01');
    await page.click('#commissionStartSaveBtn');
    await expect(page.locator('#financeCommissionStartText')).toContainText('2026');

    await page.locator('.btn-salesperson-edit').first().click();
    const rows = page.locator('#fSalespersonRatesBody tr');
    await expect(rows.first()).toContainText('Not sold');
    await rows.first().locator('.sp-rate-on').check();
    await page.click('#financeSalespersonSaveBtn'); // a sold product needs its rate
    await expect(page.locator('#financeSalespersonModal')).toBeVisible();
    await rows.first().locator('.sp-rate').fill('7.5');
    await page.click('#financeSalespersonSaveBtn');
    await expect(page.locator('#financeSalespersonModal')).toBeHidden();
    await expect(page.locator('#financeSalespeopleTableBody tr').first()).toContainText('7.5%');

    await page.locator('.btn-salesperson-edit').first().click();
    await expect(rows.first().locator('.sp-rate')).toHaveValue('7.5');
    await rows.first().locator('.sp-rate-on').uncheck();
    await page.click('#financeSalespersonSaveBtn');
    await expect(page.locator('#financeSalespeopleTableBody tr').first()).not.toContainText('7.5%');

    await openAdminPage(page, 'a-finance-accounts');
    await page.click('#btnRecordRevenueReceipt');
    await expect(page.locator('#fReceiptSalesperson option')).not.toHaveCount(1);
  });
});
