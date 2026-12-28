import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

test.describe('Story 0.2 — Shared Money, Date, and Status Semantics', () => {

  test('Unit & Semantics: formatMoney handles currency context, negatives, zero, and large values', async ({ page }) => {
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 10000 });

    const results = await page.evaluate(() => {
      const F = window.FinanceFormat;
      return {
        usdPositive: F.formatMoney(1250, 'USD'),
        usdNegative: F.formatMoney(-1250, 'USD'),
        usdZero: F.formatMoney(0, 'USD'),
        usdLarge: F.formatMoney(1250000.5, 'USD'),
        usdAccounting: F.formatMoney(-4200, 'USD', { accounting: true }),
        egpPositive: F.formatMoney(450000, 'EGP'),
        egpNegative: F.formatMoney(-3500.75, 'EGP'),
        egpZero: F.formatMoney(0, 'EGP'),
        eurPositive: F.formatMoney(980, 'EUR'),
        missingVal: F.formatMoney(null, 'USD'),
        customDecimals: F.formatMoney(150.876, 'USD', { decimals: 0 }),
      };
    });

    // $ appears in front of the number without redundant trailing USD text
    expect(results.usdPositive).toBe('$1,250.00');
    expect(results.usdNegative).toBe('-$1,250.00');
    expect(results.usdZero).toBe('$0.00');
    expect(results.usdLarge).toBe('$1,250,000.50');
    expect(results.usdAccounting).toBe('($4,200.00)');

    // EGP formatting
    expect(results.egpPositive).toBe('EGP 450,000.00');
    expect(results.egpNegative).toBe('-EGP 3,500.75');
    expect(results.egpZero).toBe('EGP 0.00');

    // EUR formatting
    expect(results.eurPositive).toBe('€980.00 EUR');

    // Missing value defaults safely to 0
    expect(results.missingVal).toBe('$0.00');
    expect(results.customDecimals).toBe('$151');
  });

  test('Unit & Semantics: renderMoneyHtml produces tabular numerals and accessible labels', async ({ page }) => {
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 10000 });

    const results = await page.evaluate(() => {
      const F = window.FinanceFormat;
      return {
        posHtml: F.renderMoneyHtml(500, 'USD'),
        negHtml: F.renderMoneyHtml(-250, 'USD'),
        zeroHtml: F.renderMoneyHtml(0, 'USD'),
        egpHtml: F.renderMoneyHtml(1500, 'EGP'),
      };
    });

    expect(results.posHtml).toContain('class="money money-positive');
    expect(results.posHtml).toContain('aria-label="500.00 US Dollars"');
    expect(results.posHtml).toContain('$500.00');

    expect(results.negHtml).toContain('class="money money-negative');
    expect(results.negHtml).toContain('aria-label="negative 250.00 US Dollars"');
    expect(results.negHtml).toContain('-$250.00');

    expect(results.zeroHtml).toContain('class="money money-zero');
    expect(results.zeroHtml).toContain('$0.00');

    expect(results.egpHtml).toContain('aria-label="1500.00 Egyptian Pounds"');
    expect(results.egpHtml).toContain('EGP 1,500.00');
  });

  test('Unit & Semantics: formatFinanceDate standardizes application dates and discloses time zones', async ({ page }) => {
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 10000 });

    const results = await page.evaluate(() => {
      const F = window.FinanceFormat;
      return {
        plainDate: F.formatFinanceDate('2026-09-01'),
        isoDateTime: F.formatFinanceDate('2026-09-01T08:30:00Z'),
        emptyDate: F.formatFinanceDate(null),
        dashDate: F.formatFinanceDate('--'),
      };
    });

    expect(results.plainDate).toBe('2026-09-01');
    expect(results.isoDateTime).toMatch(/^2026-09-01 \d{2}:\d{2} \([A-Za-z0-9+-]+\)$/);
    expect(results.emptyDate).toBe('—');
    expect(results.dashDate).toBe('—');
  });

  test('Unit & Semantics: formatStatusBadge ensures status never relies on color alone', async ({ page }) => {
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 10000 });

    const results = await page.evaluate(() => {
      const F = window.FinanceFormat;
      return {
        paid: F.formatStatusBadge('invoice', 'paid'),
        overdue: F.formatStatusBadge('invoice', 'overdue'),
        sent: F.formatStatusBadge('invoice', 'sent'),
        draft: F.formatStatusBadge('invoice', 'draft'),
        void: F.formatStatusBadge('invoice', 'void'),
      };
    });

    // Every status badge must include an accessible icon, role="status", aria-label, and text
    expect(results.paid).toContain('fa-circle-check');
    expect(results.paid).toContain('role="status"');
    expect(results.paid).toContain('aria-label="Status: Paid"');
    expect(results.paid).toContain('Paid');

    expect(results.overdue).toContain('fa-circle-exclamation');
    expect(results.overdue).toContain('aria-label="Status: Overdue"');
    expect(results.overdue).toContain('Overdue');

    expect(results.sent).toContain('fa-paper-plane');
    expect(results.sent).toContain('aria-label="Status: Sent"');

    expect(results.draft).toContain('fa-file-pen');
    expect(results.draft).toContain('aria-label="Status: Draft"');

    expect(results.void).toContain('fa-ban');
    expect(results.void).toContain('aria-label="Status: Void"');
  });

  test('Acceptance Criteria 5: Overdue is a server flag (D-016/D-022); the client keeps the server status and void/cancelled', async ({ page }) => {
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 10000 });

    const results = await page.evaluate(() => {
      const F = window.FinanceFormat;
      return {
        // Due date in the past, status sent => status stays 'sent' (overdue is the separate is_overdue flag)
        pastDueSent: F.getDerivedInvoiceStatus({ status: 'sent', due_date: '2020-01-01' }),
        // Due date in the past, status paid => remains paid
        pastDuePaid: F.getDerivedInvoiceStatus({ status: 'paid', due_date: '2020-01-01' }),
        // Due date in the past, status void => remains void
        pastDueVoid: F.getDerivedInvoiceStatus({ status: 'void', due_date: '2020-01-01' }),
        // Future due date => remains original status
        futureDueSent: F.getDerivedInvoiceStatus({ status: 'sent', due_date: '2099-12-31' }),
        // Bill past due unpaid => status stays 'unpaid' (overdue is the separate is_overdue flag)
        billPastDue: F.getDerivedBillStatus({ status: 'unpaid', due_date: '2020-01-01' }),
        // Bill past due paid => paid
        billPastPaid: F.getDerivedBillStatus({ status: 'paid', due_date: '2020-01-01' }),
      };
    });

    expect(results.pastDueSent).toBe('sent');
    expect(results.pastDuePaid).toBe('paid');
    expect(results.pastDueVoid).toBe('void');
    expect(results.futureDueSent).toBe('sent');
    expect(results.billPastDue).toBe('unpaid');
    expect(results.billPastPaid).toBe('paid');
  });

  test('UI Verification: Invoices & Bills display tabular right-aligned currency and accessible badges', async ({ page }) => {
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 10000 });

    // 1. Sales Invoices
    await openAdminPage(page, 'a-finance-invoices');
    await expect(page.locator('#a-finance-invoices')).toBeVisible();

    // Verify the money header has cell-money (D-027: the Total column became the Balance column)
    const invTotalHeader = page.locator('#financeInvoicesContainer th.cell-money').first();
    await expect(invTotalHeader).toBeVisible();
    await expect(invTotalHeader).toContainText('Balance');

    // Verify the row has right-aligned money with currency symbol $ (the list opens newest issue date first, so pick by number)
    const firstInvAmount = page.locator('#financeInvoicesTableBody tr:has-text("INV-2026-001") td.cell-money');
    await expect(firstInvAmount).toBeVisible();
    await expect(firstInvAmount).toContainText('$12,500.00');

    // Verify status badge has accessible icon and role="status"
    const firstInvBadge = page.locator('#financeInvoicesTableBody .status-badge-wrap').first();
    await expect(firstInvBadge).toBeVisible();
    await expect(firstInvBadge.locator('.fv-status__dot')).toBeVisible(); // D-027: status pills use a dot, as the bills do
    await expect(firstInvBadge).toHaveAttribute('role', 'status');

    // 2. Vendor Bills
    await openAdminPage(page, 'a-finance-bills');
    await expect(page.locator('#a-finance-bills')).toBeVisible();

    const billTotalHeader = page.locator('#financeBillsContainer th.cell-money');
    await expect(billTotalHeader).toBeVisible();

    const firstBillAmount = page.locator('#financeBillsTableBody td.cell-money').first();
    await expect(firstBillAmount).toBeVisible();
    await expect(firstBillAmount).toContainText('$4,200.00');

    const firstBillBadge = page.locator('#financeBillsTableBody .status-badge-wrap').first();
    await expect(firstBillBadge).toBeVisible();
    // Direction A (D-021): bill status pills use a dot, not an icon; role and label contract unchanged
    await expect(firstBillBadge.locator('.fv-status__dot')).toBeVisible();
    await expect(firstBillBadge).toHaveAttribute('role', 'status');

    // 3. Bank Accounts
    await openAdminPage(page, 'a-finance-accounts');
    await expect(page.locator('#a-finance-accounts')).toBeVisible();

    const accBalanceHeader = page.locator('#financeSubPaneAccounts th.cell-money').first();
    await expect(accBalanceHeader).toBeVisible();

    const firstAccBalance = page.locator('#financeAccountsTableBody td.cell-money').first();
    await expect(firstAccBalance).toBeVisible();
    await expect(firstAccBalance).toContainText('USD 145,800.00'); // D-027: the account balance carries a currency prefix

    // Verify EGP bank account renders EGP
    const egpAccRow = page.locator('#financeAccountsTableBody tr:has-text("CIB EGP Operating")');
    await expect(egpAccRow.locator('td.cell-money').first()).toContainText('EGP 450,000.00');
  });

});
