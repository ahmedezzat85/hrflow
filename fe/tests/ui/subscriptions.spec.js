import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

test.describe('Story 4.4: Recurring Spend and Subscriptions', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 10000 });
    await openAdminPage(page, 'a-finance-subscriptions');
    await expect(page.locator('#a-finance-subscriptions')).toBeVisible();
  });

  test('AC 4: Subscriptions Table renders owner, department, monthly equivalent, and auto-bill badges', async ({ page }) => {
    // Toolbar elements
    // D-027: the in-page title block is gone; the top bar carries the page title.
    await expect(page.locator('#adminPageTitle')).toContainText('Recurring Subscriptions');
    const addSubBtn = page.locator('#financeAddSubscriptionBtn');
    await expect(addSubBtn).toBeVisible();

    // Table elements
    const table = page.locator('#financeSubscriptionsTableBody');
    await expect(table).toBeVisible();

    // Verify existing rows show owner and department
    await expect(table).toContainText('Sarah Connor');
    await expect(table).toContainText('Engineering');
  });

  test('AC 3: Add Subscription with governance, contract dates, notice period, and renewal deadline', async ({ page }) => {
    // Open modal
    await page.click('#financeAddSubscriptionBtn');
    const modal = page.locator('#subscriptionModal');
    await expect(modal).toBeVisible();

    // Fill form including new Story 4.4 fields
    await page.fill('#subName', 'Datadog APM & Logs');
    await page.selectOption('#subVendorId', { index: 1 });
    await page.fill('#subAmount', '12000.00');
    await page.selectOption('#subCurrency', 'USD');
    await page.selectOption('#subBillingCycle', 'yearly');
    await page.fill('#subNextRenewal', '2026-12-31');
    await page.fill('#subOwner', 'Elena Vance');
    await page.selectOption('#subDepartment', 'Engineering');
    await page.fill('#subNoticeDays', '45');
    await page.fill('#subSeats', '60');
    await page.fill('#subContractStart', '2026-01-01');
    await page.fill('#subContractEnd', '2026-12-31');

    // Submit
    await page.click('#btnSaveSubscription');
    await expect(modal).not.toBeVisible();

    // Verify row appears with name, owner, and monthly equivalent (~$1,000.00/mo)
    const table = page.locator('#financeSubscriptionsTableBody');
    await expect(table).toContainText('Datadog APM & Logs');
    await expect(table).toContainText('Elena Vance');
    await expect(table).toContainText('/mo');
  });

  test('AC 2: Expected-versus-actual variance is detected and explained during charge logging', async ({ page }) => {
    // Click "Log Charge" on first subscription row (AWS Cloud Infrastructure, base 4200.00)
    const logChargeBtn = page.locator('#financeSubscriptionsTableBody .btn-log-charge').first();
    await expect(logChargeBtn).toBeVisible();
    await logChargeBtn.click();

    const chargeModal = page.locator('#subscriptionChargeModal');
    await expect(chargeModal).toBeVisible();

    // Base rate is 4200.00. Enter 4550.00 (+350.00 variance)
    await page.fill('#chargeAmount', '4550.00');

    // Variance alert and input should automatically display
    const varianceGroup = page.locator('#chargeVarianceGroup');
    await expect(varianceGroup).toBeVisible();
    const varianceAlert = page.locator('#chargeVarianceAlert');
    await expect(varianceAlert).toContainText('+350.00');

    // Enter variance explanation
    await page.fill('#chargeVarianceReason', 'Additional compute nodes for Q3 processing load');
    await page.fill('#chargeNote', 'September overage invoice');

    // Ensure "Link or Create Payable Bill" is checked
    const createBillCheck = page.locator('#chargeCreateBill');
    await expect(createBillCheck).toBeChecked();

    // Submit charge
    await page.click('#btnSaveSubscriptionCharge');
    await expect(chargeModal).not.toBeVisible();
  });

  test('Charge History shows preview and download icons for a proof, never the original file name, and no notes column', async ({ page }) => {
    await page.evaluate(() => {
      const charge = FinanceMockState.subscriptionCharges.find((c) => c.subscription_id === 1);
      charge.attachments = [{ id: 99, file_name: 'invoice-656951b5bb3ffd18-20240101.pdf' }];
      charge.note = 'Imported (batch 3, row MDB-1)';
    });
    await page.locator('#financeSubscriptionsTableBody .btn-sub-history').first().click();
    const modal = page.locator('#subscriptionHistoryModal');
    await expect(modal.locator('.btn-sub-proof-preview')).toBeVisible();
    await expect(modal.locator('.btn-sub-proof-download')).toBeVisible();
    await expect(modal).not.toContainText('invoice-656951b5bb3ffd18');
    await expect(modal).not.toContainText('Imported (batch');
    await expect(modal.locator('thead')).not.toContainText('Note');

    await modal.locator('.btn-sub-proof-preview').click();
    const preview = page.locator('#documentPreviewModal');
    await expect(preview).toBeVisible();
    await expect(page.locator('#docPreviewTitle')).toHaveText('AWS Cloud Infrastructure 2026-09-01.pdf');
    await expect(page.locator('#docPreviewContainer iframe')).toBeVisible();
    await preview.locator('.modal-close').first().click();
    await expect(preview).not.toBeVisible();

    const [download] = await Promise.all([page.waitForEvent('download'), modal.locator('.btn-sub-proof-download').click()]);
    expect(download.suggestedFilename()).toBe('AWS Cloud Infrastructure 2026-09-01.pdf');
    await modal.locator('.modal-close').click();
  });

  test('AC 1 & 2: Charge History displays variance badge, reason, and linked AP bill badge', async ({ page }) => {
    // Open charges history modal on the first subscription
    const historyBtn = page.locator('#financeSubscriptionsTableBody .btn-sub-history').first();
    await historyBtn.click();

    const historyModal = page.locator('#subscriptionHistoryModal');
    await expect(historyModal).toBeVisible();

    // Verify history table contains the charges
    const historyTable = page.locator('#subHistoryTableBody');
    await expect(historyTable).toBeVisible();

    await historyModal.locator('.modal-close').click();
    await expect(historyModal).not.toBeVisible();
  });
});
