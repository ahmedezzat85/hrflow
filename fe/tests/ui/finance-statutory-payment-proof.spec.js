import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

const pdf = (name = 'receipt.pdf') => ({ name, mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4 proof') });

// Proof of payment of a statutory remittance, on Spend > Statutory and on the payroll statutory step.
// The stored file, replacement and permissions are covered by be/tests/test_statutory_payment_proof.py.
test.describe('Statutory payment proof: Spend page', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/?mock=admin');
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await openAdminPage(page, 'a-finance-statutory');
    await expect(page.locator('#financeStatutoryTableBody tr').first()).toBeVisible({ timeout: 10000 });
  });

  test('a remitted row without a file shows Missing, and attaching turns it into a file link', async ({ page }) => {
    const row = page.locator('#financeStatutoryTableBody tr:has-text("Sales Tax")');
    await expect(row.locator('.btn-proof-attach')).toHaveText(/Missing/);
    await expect(page.locator('#statPillCountNoProof')).toHaveText('1');
    await row.locator('.btn-proof-attach').click();
    await expect(page.locator('#statutoryProofModal')).toBeVisible();
    await page.click('#statProofSaveBtn');
    await expect(page.locator('#statProofError')).toHaveText('Choose a file first.');
    await page.setInputFiles('#statProofFile', pdf());
    await page.click('#statProofSaveBtn');
    await expect(page.locator('#statutoryProofModal')).toBeHidden();
    await expect(row.locator('.btn-proof-view')).toHaveText(/1 file/);
    await expect(page.locator('#statPillCountNoProof')).toHaveText('0');
  });

  test('the No proof pill lists only remittances missing a file', async ({ page }) => {
    await page.click('#statPillNoProof');
    const rows = page.locator('#financeStatutoryTableBody tr');
    await expect(rows).toHaveCount(1);
    await expect(rows.first()).toContainText('Sales Tax');
  });

  test('a file picked in the Remit dialog is attached to the new payment', async ({ page }) => {
    const row = page.locator('#financeStatutoryTableBody tr:has-text("Withholding Tax")');
    await row.locator('.btn-stat-remit').click();
    await expect(page.locator('#statutorySettleModal')).toBeVisible();
    await page.setInputFiles('#statSettleProof', pdf('wht-advice.pdf'));
    await page.click('#statSettleSaveBtn');
    await expect(page.locator('#statutorySettleModal')).toBeHidden();
    await expect(row.locator('.btn-proof-view')).toHaveText(/1 file/);
  });

  test('a remittance recorded without a file is flagged Missing, not blocked', async ({ page }) => {
    const row = page.locator('#financeStatutoryTableBody tr:has-text("Withholding Tax")');
    await row.locator('.btn-stat-remit').click();
    await page.click('#statSettleSaveBtn');
    await expect(page.locator('#statutorySettleModal')).toBeHidden();
    await expect(row.locator('.btn-proof-attach')).toHaveText(/Missing/);
  });

  test('a rejected file type shows the error in the dialog', async ({ page }) => {
    await page.locator('#financeStatutoryTableBody tr:has-text("Sales Tax") .btn-proof-attach').click();
    await page.setInputFiles('#statProofFile', { name: 'run.exe', mimeType: 'application/octet-stream', buffer: Buffer.from('MZ') });
    // The shared upload control refuses the file, so saving finds nothing chosen
    await expect(page.locator('.hv-file:has(#statProofFile)')).toHaveClass(/is-empty/);
    await page.click('#statProofSaveBtn');
    await expect(page.locator('#statProofError')).toContainText('Choose a file first');
    await page.click('#statutoryProofModal .modal-close');
  });
});

test.describe('Statutory payment proof: payroll step 6', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await openAdminPage(page, 'a-finance-payroll');
    await page.click('#btnOpenCurrentCycle');
    await page.evaluate(() => {
      window._uploads = [];
      window._paid = false;
      const base = { id: 99, obligation_type: 'social_insurance_employee', period: PayrollApp.month, amount_accrued: 2200, currency: 'EGP', notes: 'payroll_run_id:1' };
      FinanceApi.settleStatutoryObligation = async () => { window._paid = true; return { ...base, status: 'remitted', amount_remitted: 2200, payments: [{ payment_id: 501, payment_date: '2026-10-20', amount: 2200, proof: null }] }; };
      FinanceApi.uploadStatutoryPaymentProof = async (id, file) => { window._uploads.push({ id, name: file.name }); window._proof = { id: 1, file_name: file.name }; return {}; };
      FinanceApi.listStatutoryObligations = async () => [window._paid
        ? { ...base, status: 'remitted', amount_remitted: 2200, payments: [{ payment_id: 501, payment_date: '2026-10-20', amount: 2200, proof: window._proof || null }] }
        : { ...base, status: 'accrued', amount_remitted: 0 }];
      PayrollApp.banks = [{ id: 7, name: 'Settling Account', currency: 'EGP', number: '****9988' }];
      PayrollApp.selectedExternalAccountId = 7;
      PayrollApp.fundingSummary = { external: { id: 7, name: 'Settling Account', currency: 'EGP' }, internal: null };
      PayrollApp.setStep(5);
    });
    await expect(page.locator('#payrollScreen6')).toBeVisible();
  });

  test('a file chosen while paying is uploaded and the card then shows Proof attached', async ({ page }) => {
    await page.fill('#p6SiPaymentDate', '2026-10-20');
    await page.setInputFiles('#p6SiProofFile', pdf('gosi.pdf'));
    await page.click('#btnP6SettleSocialIns');
    await expect(page.locator('#p6SiProofSaved')).toContainText('Proof attached');
    await expect(page.locator('#p6SiProofSaved')).toContainText('gosi.pdf');
    expect(await page.evaluate(() => window._uploads)).toEqual([{ id: 501, name: 'gosi.pdf' }]);
    await expect(page.locator('#p6SiProofFile')).toBeHidden();   // paid: no second field, only view / replace
  });

  test('paying without a file shows No proof yet with an Attach proof action', async ({ page }) => {
    await page.fill('#p6SiPaymentDate', '2026-10-20');
    await page.click('#btnP6SettleSocialIns');
    await expect(page.locator('#p6SiProofSaved')).toContainText('No proof yet');
    await expect(page.locator('#p6SiProofSaved').getByRole('button', { name: 'Attach proof' })).toBeVisible();
    expect(await page.evaluate(() => window._uploads.length)).toBe(0);
  });
});
