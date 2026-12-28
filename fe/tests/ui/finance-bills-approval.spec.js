import { test, expect } from './helpers/test.js';
import { confirmDialog } from './helpers/confirm.js';
import { openAdminPage } from './helpers/admin-nav.js';

// Bills redesign: queues are pills; an exact status comes from the Status menu
const STATUS_BY_TAB = { '#tabBillQueuePendingApproval': 'pending_approval', '#tabBillQueueApproved': 'approved' };
async function selectBillQueue(page, tabSelector) {
  if (STATUS_BY_TAB[tabSelector]) await page.selectOption('#financeBillStatusFilter', STATUS_BY_TAB[tabSelector]);
  else await page.click(tabSelector);
}

test.describe('Story 4.2 — Bill approval and payment', () => {
  test.beforeEach(async ({ page }) => {
    page.on('console', (msg) => console.log('BROWSER CONSOLE:', msg.text()));
    page.on('pageerror', (err) => console.error('BROWSER ERROR:', err));
    await page.goto('/?mock=admin');
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });

    // Navigate to Vendor Bills
    await openAdminPage(page, 'a-finance-bills');
    await page.click('#tabBillQueueAll');
    await expect(page.locator('#a-finance-bills')).toBeVisible();
    await expect(page.locator('#financeBillsContainer')).toBeVisible();
    await expect(page.locator('#financeBillsTableBody tr').first()).toBeVisible({ timeout: 10000 });
  });

  test('AC 1: Bill in pending_approval cannot be scheduled or paid before approval', async ({ page }) => {
    // Switch to Pending Approval queue tab
    await selectBillQueue(page, '#tabBillQueuePendingApproval');
    const billRow = page.locator('#financeBillsTableBody tr:has-text("BILL-2026-005")');
    await expect(billRow).toBeVisible();

    // Verify "Approve" button is present on the unapproved bill
    const approveBtn = billRow.locator('button.btn-approve-bill');
    await expect(approveBtn).toBeVisible();

    // Verify "Pay" and "Schedule" buttons are NOT present while bill is in pending_approval
    const payBtn = billRow.locator('button.btn-pay-bill');
    await expect(payBtn).not.toBeVisible();
    const scheduleBtn = billRow.locator('button.btn-schedule-bill');
    await expect(scheduleBtn).not.toBeVisible();
  });

  test('AC 2: Maker-checker segregation of duties and approval workflow', async ({ page }) => {
    // Filter to BILL-2026-005 in Pending Approval queue
    await selectBillQueue(page, '#tabBillQueuePendingApproval');
    const billRow = page.locator('#financeBillsTableBody tr:has-text("BILL-2026-005")');
    await expect(billRow).toBeVisible();

    // 1. Simulate current user being the creator (mock.creator@hrflow.test)
    await page.evaluate(() => {
      window.currentUser = { email: 'mock.creator@hrflow.test', role: 'admin' };
    });

    // Click Approve button to open modal
    await billRow.locator('button.btn-approve-bill').click();
    await expect(page.locator('#billApprovalModal')).toBeVisible();

    // Verify segregation of duties warning is displayed and submit is disabled
    const warningBanner = page.locator('#billApprovalSelfWarningBanner');
    await expect(warningBanner).toBeVisible();
    expect(await warningBanner.innerText()).toContain('Segregation of Duties Enforced');
    const submitBtn = page.locator('#billApprovalSubmitBtn');
    await expect(submitBtn).toBeDisabled();

    // Close modal
    await page.click('#billApprovalModal .modal-close');
    await expect(page.locator('#billApprovalModal')).not.toBeVisible();

    // 2. Switch to an independent approver (mock.manager@hrflow.test)
    await page.evaluate(() => {
      window.currentUser = { email: 'mock.manager@hrflow.test', role: 'admin' };
    });

    // Open approval modal again
    await billRow.locator('button.btn-approve-bill').click();
    await expect(page.locator('#billApprovalModal')).toBeVisible();
    await expect(page.locator('#billApprovalSelfWarningBanner')).not.toBeVisible();
    await expect(submitBtn).not.toBeDisabled();

    // Test rejection comment requirement: switch to reject without comment
    await page.selectOption('#billApprovalDecision', 'reject');
    await page.click('#billApprovalSubmitBtn');
    // Error toast shown, modal stays open
    await expect(page.locator('#billApprovalModal')).toBeVisible();

    // Now switch back to approve with valid limit
    await page.selectOption('#billApprovalDecision', 'approve');
    await page.fill('#billApproverLimit', '50000');
    await page.fill('#billApprovalComment', 'Approved after PO validation');
    await page.click('#billApprovalSubmitBtn');

    // Modal closes upon successful approval
    await expect(page.locator('#billApprovalModal')).not.toBeVisible();

    // Switch to Approved queue and verify the bill transitioned
    await selectBillQueue(page, '#tabBillQueueApproved');
    const approvedRow = page.locator('#financeBillsTableBody tr:has-text("BILL-2026-005")');
    await expect(approvedRow).toBeVisible();

    // The approved bill's primary action is Pay; Schedule lives in the bill detail
    await expect(approvedRow.locator('button.btn-pay-bill')).toBeVisible();
    await approvedRow.locator('button.btn-view-bill').click();
    await expect(page.locator('button.btn-drawer-schedule')).toBeVisible();
    await page.click('#financeDetailDrawerCloseBtn');
  });

  test('AC 3: Overpayment prevention, partial payment, and balance tracking', async ({ page }) => {
    // Switch to All queue and locate BILL-2026-001 (total: $4,200.00)
    await selectBillQueue(page, '#tabBillQueueAll');
    const billRow = page.locator('#financeBillsTableBody tr:has-text("BILL-2026-001")');
    await expect(billRow).toBeVisible();

    // Click Pay button
    await billRow.locator('button.btn-pay-bill').click();
    await expect(page.locator('#billPaymentModal')).toBeVisible();

    // Verify balance breakdown cards
    await expect(page.locator('#billPaymentTotalDisplay')).toHaveText(/4,200/);
    await expect(page.locator('#billPaymentRemainingDisplay')).toHaveText(/4,200/);

    // 1. Attempt overpayment of $5,000 (exceeds remaining balance of $4,200)
    await page.fill('#billPaymentAmount', '5000');
    await page.selectOption('#billPaymentBankAccountId', { index: 1 });
    await expect(page.locator('#billPaymentTypeId')).not.toHaveValue('');
    await page.click('#billPaymentSubmitBtn');

    // Overpayment blocked, modal remains visible
    await expect(page.locator('#billPaymentModal')).toBeVisible();

    // 2. Record a valid partial payment of $1,500
    await page.fill('#billPaymentAmount', '1500');
    await page.fill('#billPaymentReference', 'WIRE-PARTIAL-101');
    await page.click('#billPaymentSubmitBtn');

    // Modal closes
    await expect(page.locator('#billPaymentModal')).not.toBeVisible();

    // Verify the bill is now displayed with updated balance
    await expect(page.locator('#financeBillsTableBody tr:has-text("BILL-2026-001")')).toBeVisible();

    // Reopen Payment modal to verify remaining balance was deducted
    await page.locator('#financeBillsTableBody tr:has-text("BILL-2026-001") button.btn-pay-bill').click();
    await expect(page.locator('#billPaymentModal')).toBeVisible();

    await expect(page.locator('#billPaymentPaidDisplay')).toHaveText(/1,500/);
    await expect(page.locator('#billPaymentRemainingDisplay')).toHaveText(/2,700/);
    await page.click('#billPaymentModal .modal-close');
  });

  test('AC 4: Schedule approved bill and reverse recorded payment', async ({ page }) => {
    // 1. Schedule BILL-2026-001
    await selectBillQueue(page, '#tabBillQueueAll');
    const billRow = page.locator('#financeBillsTableBody tr:has-text("BILL-2026-001")');
    await expect(billRow).toBeVisible();


    await billRow.locator('button.btn-view-bill').click();
    await expect(page.locator('#financeDetailDrawerOverlay')).toBeVisible();
    await page.locator('button.btn-drawer-schedule').click();
    await expect(page.locator('#billScheduleModal')).toBeVisible();
    await expect(page.locator('#billScheduleBillNumber')).toHaveText('BILL-2026-001');

    await page.fill('#billScheduledPaymentDate', '2026-09-28');
    await page.fill('#billScheduleNotes', 'Batch pay at end of month');
    await page.click('#billScheduleSubmitBtn');
    await expect(page.locator('#billScheduleModal')).not.toBeVisible();

    // 2. View bill detail drawer and verify payments with reversal capability
    // BILL-2026-002 has a recorded payment
    const billSlack = page.locator('#financeBillsTableBody tr:has-text("BILL-2026-002")');
    await expect(billSlack).toBeVisible();
    await billSlack.locator('button.btn-view-bill').click();

    await expect(page.locator('#financeDetailDrawerOverlay')).toBeVisible();
    await expect(page.locator('#financeDetailDrawerTitle')).toContainText('BILL-2026-002');

    // Switch to Related tab where payments are listed
    await page.click('#financeDrawerTablist [data-drawer-tab="related"]');
    const paymentCard = page.locator('#financeDrawerRelatedList .related-record-card:has-text("Payment")').first();
    await expect(paymentCard).toBeVisible();

    // Verify Reverse button is available
    const reverseBtn = paymentCard.locator('button.btn-reverse-payment');
    await expect(reverseBtn).toBeVisible();

    // Reversal asks for a reason in the shared confirmation dialog
    await reverseBtn.click();
    await confirmDialog(page, 'Duplicate batch transmission reversal');

    // Verify reversal reflected
    await expect(page.locator('#financeDrawerRelatedList')).toContainText('REVERSED');
  });
});
