import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

// DOC-ID-1 slice 3 (D-063): a voucher number (YYNNNN) is taken when a bill is approved, shown next to the bill ID and
// searchable. Mock mode reproduces the server rules; the real numbering is covered by be/tests/test_voucher_numbers.py.
test.describe('Voucher numbers on bills', () => {
  test.beforeEach(async ({ page }) => {
    page.on('pageerror', (err) => console.error('BROWSER ERROR:', err));
    await page.goto('/?mock=admin');
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await openAdminPage(page, 'a-finance-bills');
    await page.click('#tabBillQueueAll');
    await expect(page.locator('#financeBillsTableBody tr').first()).toBeVisible({ timeout: 10000 });
  });

  test('a draft has none, approval gives the next number, and the row and search show it', async ({ page }) => {
    const out = await page.evaluate(async () => {
      const draft = (await FinanceApi.uploadBillFiles([new File(['x'], 'scan.pdf', { type: 'application/pdf' })]))[0].bill;
      const draftVoucher = draft.voucher_number || null; // the mock returns live objects: read before the next step
      await FinanceApi.updateBill(draft.id, {
        vendor_id: 1, issue_date: '2026-10-05', due_date: '2026-11-05', category: 'Infrastructure', vendor_reference: 'VCH-777',
        lines: [{ description: 'Hosting', quantity: 1, unit_price: 50, line_total: 50 }],
      });
      const submitted = await FinanceApi.submitBill(draft.id);
      const pendingVoucher = submitted.voucher_number || null;
      const approved = await FinanceApi.approveBill(draft.id, { decision: 'approve' });
      const second = await FinanceApi.createBill({
        vendor_id: 1, issue_date: '2026-10-06', due_date: '2026-11-06', category: 'Infrastructure', vendor_reference: 'VCH-778',
        lines: [{ description: 'More', quantity: 1, unit_price: 20, line_total: 20 }],
      });
      let refused = '';
      try { await FinanceApi.createBill({ vendor_id: 1, voucher_number: '269999', lines: [] }); } catch (e) { refused = String(e.message); }
      return { draft: draftVoucher, pending: pendingVoucher, voucher: approved.voucher_number, next: second.voucher_number, refused };
    });
    expect(out.draft).toBeNull();
    expect(out.pending).toBeNull();
    expect(out.voucher).toMatch(/^\d{2}\d{4}$/);
    expect(Number(out.next)).toBe(Number(out.voucher) + 1);
    expect(out.refused).toContain('voucher_number');

    // The list row shows the voucher next to the bill ID, and searching by it finds the bill
    await page.evaluate(() => loadFinanceBills());
    const row = page.locator('#financeBillsTableBody tr:has-text("VCH-777")');
    const shown = String(Number(out.voucher.slice(2))); // D-075: the sequence alone, no year and no V
    await expect(row).toContainText(` · ${shown}`);
    await expect(row).not.toContainText(`V${out.voucher}`);
    await page.fill('#financeBillSearch', out.next); // the full stored number still finds it
    await page.dispatchEvent('#financeBillSearch', 'input');
    await expect(page.locator('#financeBillsTableBody tr:has-text("VCH-778")')).toBeVisible();
    await expect(page.locator('#financeBillsTableBody tr:has-text("VCH-777")')).toHaveCount(0);
  });
});
