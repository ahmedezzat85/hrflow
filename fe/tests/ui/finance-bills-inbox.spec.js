import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';


// The dialog keeps Department, Notes and Line items under "More details (optional)".
async function openBillMore(page) {
  if ((await page.getAttribute('#billMoreToggle', 'aria-expanded')) !== 'true') await page.click('#billMoreToggle');
}

test.describe('Story 4.1 — Bill capture and AP inbox', () => {
  test.beforeEach(async ({ page }) => {
    page.on('console', (msg) => console.log('BROWSER CONSOLE:', msg.text()));
    page.on('pageerror', (err) => console.error('BROWSER ERROR:', err));
    await page.goto('/?mock=admin');
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });

    // Navigate to Vendor Bills section
    await openAdminPage(page, 'a-finance-bills');
    await page.click('#tabBillQueueAll');
    await expect(page.locator('#a-finance-bills')).toBeVisible();
    await expect(page.locator('#financeBillsContainer')).toBeVisible();
    await expect(page.locator('#financeBillsTableBody tr').first()).toBeVisible({ timeout: 10000 });
  });

  test('AC 1: An approver uploaded bill is saved as Approved (auto) with no client-set status', async ({ page }) => {
    // Open the New bill dialog (single-file capture is its attach row)
    await page.click('#financeRecordBillBtn');
    await expect(page.locator('#billModal')).toBeVisible();

    // Verify modal initialized for capture / upload
    await expect(page.locator('#billCaptureSection')).toBeVisible();

    // Fill bill details
    await page.selectOption('#billVendorId', { index: 1 });
    await page.fill('#billVendorReference', 'CAPTURE-001');
    await openBillMore(page);
    await page.selectOption('#billDepartment', 'Engineering');
    await page.selectOption('#billCategoryId', { label: 'Infrastructure' });
    await page.fill('#billIssueDate', '2026-03-01');
    await page.fill('#billDueDate', '2026-03-31');

    // Add a line item so bill has an amount
    await openBillMore(page);
    await page.click('#billModal button:has-text("Add Line")');
    const firstLineDesc = page.locator('#billLinesBody tr input[type="text"]').first();
    await firstLineDesc.fill('Cloud Server Hosting');
    const firstLinePrice = page.locator('#billLinesBody tr input.bill-price').first();
    await firstLinePrice.fill('1500');
    await firstLinePrice.dispatchEvent('input');

    // The status dropdown is gone: the modal shows a read-only badge (approvers save as Approved)
    await expect(page.locator('#billStatus')).toHaveCount(0);
    await expect(page.locator('#billStatusReadOnlyBadge')).toHaveText('Approved');

    // Save
    await page.click('#billModalSaveBtn');

    // Modal closes upon successful save
    await expect(page.locator('#billModal')).not.toBeVisible();

    // Verify the bill appears in the table
    const createdRow = page.locator('#financeBillsTableBody tr:has-text("CAPTURE-001")');
    await expect(createdRow).toBeVisible();
    // Bills have no review state any more (D-016)
    expect(await createdRow.innerText()).not.toContain('Unreviewed');
    expect(await createdRow.innerText()).toContain('Approved');
  });

  test('AC 2: Low-confidence / missing fields are clearly identified', async ({ page }) => {
    await page.click('#financeRecordBillBtn');
    await expect(page.locator('#billModal')).toBeVisible();

    const missingAlert = page.locator('#billMissingFieldsAlert');
    // Initially Department and Category are empty, so missing fields alert should be visible
    await page.dispatchEvent('#billDepartment', 'change');
    await expect(missingAlert).toBeVisible();
    expect(await missingAlert.innerText()).toContain('Missing required coding');

    // Populate Department, alert should still flag Category
    await openBillMore(page);
    await page.selectOption('#billDepartment', 'Operations');
    await page.dispatchEvent('#billDepartment', 'change');
    await expect(missingAlert).toBeVisible();
    expect(await missingAlert.innerText()).toContain('Category');

    // Populate Category, alert should hide
    await page.selectOption('#billCategoryId', { label: 'Facilities & Maintenance' });
    await expect(missingAlert).not.toBeVisible();

    // Close modal
    await page.click('#billModal .modal-close');
    await expect(page.locator('#billModal')).not.toBeVisible();
  });

  test('AC 3: Likely duplicates are blocked or require authorized override with reason', async ({ page }) => {
    await page.click('#financeRecordBillBtn');
    await expect(page.locator('#billModal')).toBeVisible();

    const dupBanner = page.locator('#billDuplicateBanner');
    await expect(dupBanner).not.toBeVisible();

    // Use vendor 1 and an existing vendor invoice number "AWS-INV-001"
    await page.selectOption('#billVendorId', { index: 1 });
    await page.fill('#billVendorReference', 'AWS-INV-001');
    await page.fill('#billIssueDate', '2026-02-01');
    await page.fill('#billDueDate', '2026-03-01');
    await page.dispatchEvent('#billVendorReference', 'input');

    // Wait for duplicate check debounce
    await page.waitForTimeout(400);
    await expect(dupBanner).toBeVisible();
    expect(await page.locator('#billDuplicateText').innerText()).toContain('Matches existing bill');

    // Try to save without override -> should be blocked
    await openBillMore(page);
    await page.selectOption('#billDepartment', 'Engineering');
    await page.selectOption('#billCategoryId', { label: 'Infrastructure' });
    await page.fill('#billAmount', '1500');
    await page.click('#billModalSaveBtn');
    await expect(page.locator('#billModal')).toBeVisible();

    // Check override checkbox -> reason field becomes visible
    const overrideCheckbox = page.locator('#billDuplicateOverrideCheckbox');
    await overrideCheckbox.check();
    const reasonInput = page.locator('#billDuplicateOverrideReason');
    await expect(reasonInput).toBeVisible();

    // Try to save without reason -> blocked
    await page.click('#billModalSaveBtn');
    await expect(page.locator('#billModal')).toBeVisible();

    // Provide override reason
    await reasonInput.fill('Verified duplicate charge: quarterly adjustment fee authorized by CFO');
    await page.click('#billModalSaveBtn');

    // Modal closes
    await expect(page.locator('#billModal')).not.toBeVisible();
  });

  test('AC 4: Queue counts and statuses update after each transition', async ({ page }) => {
    // Verify AP Inbox Work Queue tabs are present
    await expect(page.locator('#financeBillWorkQueueTabs')).toBeVisible();
    await expect(page.locator('#tabBillQueueAll')).toBeVisible();
    for (const id of ['Attention', 'Overdue', 'ToPay', 'Paid']) {
      await expect(page.locator(`#tabBillQueue${id}`)).toBeVisible();
    }

    // Verify badges contain numbers
    const allBadge = page.locator('#badgeBillQueueAll');
    await expect(allBadge).toBeVisible();
    const allCount = parseInt(await allBadge.innerText(), 10);
    expect(allCount).toBeGreaterThan(0);

    // Filter by "Draft" queue tab (status row stays visible, selection is reflected via aria-selected)
    await page.selectOption('#financeBillStatusFilter', 'draft');
    await expect(page.locator('#financeBillStatusFilter')).toHaveValue('draft');
    await expect(page.locator('#tabBillQueueAll')).toHaveAttribute('aria-selected', 'false');

    // Switch back to "All"
    await page.click('#tabBillQueueAll');
    await expect(page.locator('#tabBillQueueAll')).toHaveAttribute('aria-selected', 'true');
    await expect(page.locator('#financeBillsTableBody tr').first()).toBeVisible();
  });
});
