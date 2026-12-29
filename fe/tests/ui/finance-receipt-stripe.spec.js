import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

// BIL-3c: "Paid by" and the Stripe fee on "Record receipt". Mock mode reproduces the dialog and its refusals; the fee's
// ledger row, the balance, the closed month and the reports are covered by be/tests/test_receipt_stripe_fee.py.
test.describe('Record receipt: Stripe link and fee (BIL-3c)', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/?mock=admin');
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await openAdminPage(page, 'a-finance-invoices');
    await expect(page.locator('#financeInvoicesTableBody tr').first()).toBeVisible({ timeout: 10000 });
    await page.click('#tabQueueAll');
    await page.locator('#financeInvoicesTableBody tr:has-text("INV-2026-001") button[title="Record Payment"]').click();
    await expect(page.locator('#invoicePaymentModal')).toBeVisible();
    await page.selectOption('#paymentBankAccountId', { index: 1 });
  });

  const lastReceipt = (page) => page.evaluate(async () => {
    const inv = (await window.FinanceApi.getInvoices({ status: 'all' })).find((i) => i.invoice_number === 'INV-2026-001');
    const payments = await window.FinanceApi.getInvoicePayments(inv.id);
    return payments[payments.length - 1] || null;
  });

  test('The fee can be typed only for a Stripe link, and is recorded with the receipt', async ({ page }) => {
    const paidBy = page.locator('#paymentTypeId');
    await expect(paidBy.locator('option')).toHaveText(['Bank transfer', 'Stripe link']);
    await expect(page.locator('#paymentStripeFee')).toBeDisabled();

    await paidBy.selectOption({ label: 'Stripe link' });
    await page.fill('#paymentStripeFee', '29.30');
    await paidBy.selectOption({ label: 'Bank transfer' });
    await expect(page.locator('#paymentStripeFee')).toBeDisabled();
    await expect(page.locator('#paymentStripeFee')).toHaveValue('');

    await paidBy.selectOption({ label: 'Stripe link' });
    await page.fill('#paymentAmount', '1000');
    await page.fill('#paymentStripeFee', '29.30');
    await page.click('#invoicePaymentSubmitBtn');
    await expect(page.locator('#invoicePaymentModal')).not.toBeVisible();
    expect(await lastReceipt(page)).toMatchObject({ paid_by: 'stripe_link', stripe_fee: 29.3, amount: 1000, method: 'bank_transfer' });
  });

  test('A bank transfer is recorded as such, with no fee', async ({ page }) => {
    await page.fill('#paymentAmount', '1000');
    await page.click('#invoicePaymentSubmitBtn');
    await expect(page.locator('#invoicePaymentModal')).not.toBeVisible();
    expect(await lastReceipt(page)).toMatchObject({ paid_by: 'bank_transfer', stripe_fee: null });
  });

  test('A fee not below the amount is refused in the dialog', async ({ page }) => {
    await page.selectOption('#paymentTypeId', { label: 'Stripe link' });
    await page.fill('#paymentAmount', '100');
    await page.fill('#paymentStripeFee', '100.01');
    await page.click('#invoicePaymentSubmitBtn');
    await expect(page.locator('#invoicePaymentModal .field-error-msg')).toContainText('less than the amount');
    await expect(page.locator('#invoicePaymentModal')).toBeVisible();
    expect(await lastReceipt(page)).toBeNull();
  });

  test('Mock API refuses a fee with a bank transfer', async ({ page }) => {
    const code = await page.evaluate(async () => {
      const inv = (await window.FinanceApi.getInvoices({ status: 'all' })).find((i) => i.invoice_number === 'INV-2026-001');
      try {
        await window.FinanceApi.recordInvoicePayment(inv.id, { direction: 'incoming', amount: 100, currency: 'USD', payment_date: '2026-09-10', bank_account_id: 1, paid_by: 'bank_transfer', stripe_fee: 3 });
        return 'recorded';
      } catch (e) { return e.detail.code; }
    });
    expect(code).toBe('fee_needs_stripe_link');
  });

  for (const theme of ['light', 'dark']) {
    test(`Dialog at phone width, ${theme}`, async ({ page }, testInfo) => {
      await page.evaluate((t) => document.documentElement.setAttribute('data-theme', t), theme);
      await page.screenshot({ path: testInfo.outputPath(`receipt-${theme}-desktop.png`) });
      await page.setViewportSize({ width: 390, height: 800 });
      await page.locator('#paymentStripeFee').scrollIntoViewIfNeeded();
      await expect(page.locator('#paymentStripeFee')).toBeVisible();
      await page.screenshot({ path: testInfo.outputPath(`receipt-${theme}-phone.png`) });
    });
  }
});
