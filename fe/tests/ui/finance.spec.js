import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

test.describe('Finance Module UI Testing', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 10000 });
  });

  test('Finance Overview: stat cards horizontal grid & typography', async ({ page }) => {
    await openAdminPage(page, 'a-finance-dashboard');
    await expect(page.locator('#a-finance-dashboard')).toBeVisible();

    // D-027: the soft summary cards (.fv-card) in one grid, and the section titles use .fv-section__title
    const statsGrid = page.locator('#a-finance-dashboard .fv-cards').first();
    await expect(statsGrid).toBeVisible();

    const statCards = statsGrid.locator('.fv-card');
    await expect(statCards).toHaveCount(4);

    await expect(page.locator('#a-finance-dashboard .fv-section__title').first()).toBeVisible();
  });

  test('Sales Invoices: toolbar, filter-select dropdown, and modal', async ({ page }) => {
    await openAdminPage(page, 'a-finance-invoices');
    await expect(page.locator('#a-finance-invoices')).toBeVisible();

    // D-027: the status select became the pill row (All, Draft, Sent, Partially paid, Paid, Void)
    await expect(page.locator('#financeInvoiceStatusFilter')).toHaveCount(0);
    await expect(page.locator('#financeInvoiceWorkQueueTabs')).toBeVisible();

    // Open New Sales Invoice modal and verify backdrop & background
    const newInvoiceBtn = page.locator('#financeNewInvoiceBtn');
    await expect(newInvoiceBtn).toBeVisible();
    await newInvoiceBtn.click();

    const modal = page.locator('#invoiceModal');
    await expect(modal).toBeVisible();
    const modalBox = modal.locator('.modal');
    await expect(modalBox).toBeVisible();

    // Close modal
    await modal.locator('.modal-close').click();
    await expect(modal).not.toBeVisible();
  });

  test('Vendor Bills: segmented tabs and status tags', async ({ page }) => {
    await openAdminPage(page, 'a-finance-bills');
    await expect(page.locator('#a-finance-bills')).toBeVisible();

    // Verify tabs
    const subNav = page.locator('#financeBillSubNav');
    await expect(subNav).toBeVisible();
    await expect(page.locator('#tabFinanceBills')).toHaveClass(/active/);

    // Direction A (D-021): no Filters button or panel; the status tags are always visible
    await expect(page.locator('#financeBillFilterToggleBtn')).toHaveCount(0);
    await expect(page.locator('#financeBillWorkQueueTabs')).toBeVisible();
  });

  test('Bank Accounts: tabs & withdraw modal', async ({ page }) => {
    await openAdminPage(page, 'a-finance-accounts');
    await expect(page.locator('#a-finance-accounts')).toBeVisible();

    // Verify withdraw cash modal can open with background
    const withdrawBtn = page.locator('button[onclick="openWithdrawCashModal()"]').first();
    if (await withdrawBtn.isVisible()) {
      await withdrawBtn.click();
      const modal = page.locator('#financeWithdrawCashModal');
      await expect(modal).toBeVisible();
      await modal.locator('.modal-close').click();
      await expect(modal).not.toBeVisible();
    }
  });

  test('Theme toggle: dark mode styling works seamlessly', async ({ page }) => {
    await openAdminPage(page, 'a-finance-invoices');
    
    // Toggle dark mode
    const themeToggle = page.locator('#themeToggle, button[title*="theme" i], button[title*="dark" i]').first();
    if (await themeToggle.isVisible()) {
      await themeToggle.click();
      await expect(page.locator('html, body')).toHaveAttribute('data-theme', 'dark');
      
      const filterSelect = page.locator('#financeInvoiceStatusFilter');
      await expect(filterSelect).toBeVisible();
      
      // Toggle back to light mode
      await themeToggle.click();
    }
  });
});
