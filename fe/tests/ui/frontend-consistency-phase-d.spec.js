import { test, expect } from './helpers/test.js';

test.describe('Frontend Consistency — Phase D Verification (Accessibility & Attention Queue Routes)', () => {
  test('AC 1: Admin topbar buttons have valid aria-labels and clean notification bell', async ({ page }) => {
    await page.goto('/?mock=admin');
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });

    const hamburger = page.locator('#admin-app .topbar .hamburger');
    await expect(hamburger).toHaveAttribute('aria-label', 'Toggle navigation menu');

    const exportBtn = page.locator('#adminExportBtn');
    await expect(exportBtn).toHaveAttribute('aria-label', 'Export Data');

    // Top-bar search button is removed in restyle v3 (D9; entry via sidebar or Ctrl+K)
    await expect(page.locator('#adminSearchBtn')).toHaveCount(0);

    // Legacy bell id stays absent; the bell is #adminNotifBtn (placeholder popover)
    await expect(page.locator('#adminNotificationBtn')).toHaveCount(0);

    // Theme control moved into the account menu (top-right avatar)
    await expect(page.locator('#adminThemeToggle')).toHaveCount(0);
    await expect(page.locator('#adminAccountBtn')).toHaveAttribute('aria-label', 'Account menu');
  });

  test('AC 2: Employee topbar buttons have valid aria-labels and clean notification bell', async ({ page }) => {
    await page.goto('/?mock=employee');
    await expect(page.locator('#empSidebar')).toBeVisible({ timeout: 15000 });

    const hamburger = page.locator('#employee-app .topbar .hamburger');
    await expect(hamburger).toHaveAttribute('aria-label', 'Toggle navigation menu');

    // Top-bar search button is removed in restyle v3 (D9; entry via sidebar or Ctrl+K)
    await expect(page.locator('#empSearchBtn')).toHaveCount(0);

    await expect(page.locator('#empNotificationBtn')).toHaveCount(0);

    // Theme control moved into the account menu (top-right avatar)
    await expect(page.locator('#empThemeToggle')).toHaveCount(0);
    await expect(page.locator('#empAccountBtn')).toHaveAttribute('aria-label', 'Account menu');
  });

  test('AC 3: Attention-item route for Transfers opens Banking page on Transfers tab', async ({ page }) => {
    await page.goto('/?mock=admin');
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });

    // Trigger openAttentionItem with transfers route
    await page.evaluate(() => {
      window.openAttentionItem('a-finance-transfers');
    });

    // Accounts section must be active
    const accountsSection = page.locator('#a-finance-accounts');
    await expect(accountsSection).toHaveClass(/active/);

    // Transfers tab button must be active
    const transfersTab = page.locator('#subtabFinanceTransfers');
    await expect(transfersTab).toHaveClass(/active/);

    // Transfers sub-pane must be visible
    const transfersPane = page.locator('#financeSubPaneTransfers');
    await expect(transfersPane).toBeVisible();

    // Topbar title reflects Account Transfers
    await expect(page.locator('#adminPageTitle')).toHaveText('Account Transfers');
  });

  test('AC 4: Attention-item routes for Cheques and Statements open matching tabs', async ({ page }) => {
    await page.goto('/?mock=admin');
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });

    // Cheques route
    await page.evaluate(() => {
      window.openAttentionItem('a-finance-cheques');
    });
    await expect(page.locator('#a-finance-accounts')).toHaveClass(/active/);
    await expect(page.locator('#subtabFinanceCheques')).toHaveClass(/active/);
    await expect(page.locator('#financeSubPaneCheques')).toBeVisible();
    await expect(page.locator('#adminPageTitle')).toHaveText('Cheque Register');

    // Statements route
    await page.evaluate(() => {
      window.openAttentionItem('a-finance-statements');
    });
    await expect(page.locator('#a-finance-accounts')).toHaveClass(/active/);
    await expect(page.locator('#subtabFinanceStatements')).toHaveClass(/active/);
    await expect(page.locator('#financeSubPaneStatements')).toBeVisible();
    await expect(page.locator('#adminPageTitle')).toHaveText('Statements & Reconciliation');
  });
});
