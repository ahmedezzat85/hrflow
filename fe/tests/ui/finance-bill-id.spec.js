import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

// DOC-ID-1 slice 2: the company's Bill ID (BILL-YYYY-nnnn) is suggested for a new bill, follows the bill-date year,
// and the vendor's own invoice number is a separate field. Mock mode reproduces the server rules (D-062).
test.describe('Bill ID and vendor invoice number', () => {
  test.beforeEach(async ({ page }) => {
    page.on('pageerror', (err) => console.error('BROWSER ERROR:', err));
    await page.goto('/?mock=admin');
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await openAdminPage(page, 'a-finance-bills');
    await page.click('#tabBillQueueAll');
    await expect(page.locator('#financeBillsTableBody tr').first()).toBeVisible({ timeout: 10000 });
  });

  test('a new bill suggests the next Bill ID and the suggestion follows the bill-date year', async ({ page }) => {
    await page.click('#financeRecordBillBtn');
    await expect(page.locator('#billModal')).toBeVisible();
    await expect(page.locator('#billNumber')).toHaveValue(/^BILL-\d{4}-\d{4}$/);
    await expect(page.locator('#billVendorReference')).toHaveValue('');

    await page.fill('#billIssueDate', '2031-03-01');
    await page.dispatchEvent('#billIssueDate', 'change');
    await expect(page.locator('#billNumber')).toHaveValue('BILL-2031-0001');

    // A number the user typed is kept when the date changes
    await page.fill('#billNumber', 'BILL-2031-0042');
    await page.dispatchEvent('#billNumber', 'input');
    await page.fill('#billIssueDate', '2031-04-01');
    await page.dispatchEvent('#billIssueDate', 'change');
    await expect(page.locator('#billNumber')).toHaveValue('BILL-2031-0042');
    await page.click('#billModal .modal-close, #billModal [data-close]').catch(() => {});
  });

  test('the Bill ID is assigned when a draft is submitted, and the vendor invoice number is searchable', async ({ page }) => {
    const result = await page.evaluate(async () => {
      const upload = await FinanceApi.uploadBillFiles([new File(['x'], 'AWS invoice.pdf', { type: 'application/pdf' })]);
      const draft = upload[0].bill;
      const draftNumber = draft.bill_number;
      await FinanceApi.updateBill(draft.id, {
        vendor_id: 1, issue_date: '2026-10-05', due_date: '2026-11-05', category: 'Infrastructure',
        vendor_reference: 'AWS-INV-777', lines: [{ description: 'Hosting', quantity: 1, unit_price: 50, line_total: 50 }],
      });
      const submitted = await FinanceApi.submitBill(draft.id);
      const next = await FinanceApi.getNextBillNumber(2026);
      return { draftNumber, number: submitted.bill_number, vendorReference: submitted.vendor_reference, next: next.bill_number };
    });
    expect(result.draftNumber).toBeNull();
    expect(result.number).toMatch(/^BILL-2026-\d{4}$/);
    expect(result.vendorReference).toBe('AWS-INV-777');
    expect(result.next).not.toBe(result.number);
  });

  test('a Bill ID with another year or one already in use is refused', async ({ page }) => {
    const errors = await page.evaluate(async () => {
      const out = [];
      // bill 2 carries BILL-2026-002 (year 2026); bill 1 already holds BILL-2026-001
      for (const bill_number of ['BILL-2025-0001', 'BILL-2026-0001']) {
        try {
          await FinanceApi.updateBill(2, { bill_number });
          out.push(`accepted ${bill_number}`);
        } catch (err) {
          out.push(String(err.message));
        }
      }
      return out;
    });
    expect(errors[0]).toContain('fixed');
    expect(errors[1]).not.toMatch(/^accepted/);
  });
});
