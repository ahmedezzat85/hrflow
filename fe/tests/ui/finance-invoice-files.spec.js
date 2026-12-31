import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

const PDF = { name: 'our-invoice.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4\n%%EOF') };
const PO = { name: 'po-0051479.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4\n%%EOF') };

async function openInvoices(page) {
  await page.goto('/?mock=admin');
  await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
  await openAdminPage(page, 'a-finance-invoices');
  await expect(page.locator('#financeInvoicesTableBody tr').first()).toBeVisible();
}

test('files chosen on a new invoice are attached when it is saved, then viewed and removed', async ({ page }) => {
  const errors = [];
  page.on('pageerror', (err) => errors.push(err.message));
  await openInvoices(page);

  await page.locator('#financeNewInvoiceBtn').click();
  await page.evaluate(() => {
    const sel = document.getElementById('invoiceCustomerId');
    sel.value = [...sel.options].find((o) => o.value).value;
  });
  await page.locator('#invoiceNumber').fill('INV-FILES-1');
  await page.locator('#invoiceDueDate').fill('2027-01-30');
  await page.locator('#invoiceLinesBody input[type="text"]').fill('Service');
  await page.locator('#invoiceFilesInput').setInputFiles([PDF, PO]);
  await expect(page.locator('#invoiceFilesList li')).toHaveCount(2);
  await page.locator('#invoiceSaveDraftBtn').click();

  const row = page.locator('#financeInvoicesTableBody tr:has-text("INV-FILES-1")');
  await expect(row.locator('.btn-invoice-files')).toContainText('2 files');

  await row.locator('.btn-invoice-files').click();
  await expect(page.locator('#financeDrawerAttachmentsList')).toContainText('po-0051479.pdf');
  await page.keyboard.press('Escape');

  await row.locator('button[title="Edit Invoice"]').click();
  await expect(page.locator('#invoiceFilesList li')).toHaveCount(2);
  await page.locator('#invoiceFilesList .btn-file-preview').first().click();
  await expect(page.locator('#docPreviewTitle')).toHaveText('our-invoice.pdf');
  await page.evaluate(() => window.closeModal('documentPreviewModal'));
  await page.locator('#invoiceFilesList .btn-file-delete').first().click();
  await page.getByRole('button', { name: 'Remove File', exact: true }).click();
  await expect(page.locator('#invoiceFilesList li')).toHaveCount(1);
  await expect(row.locator('.btn-invoice-files')).toContainText('1 file');
  expect(errors).toEqual([]);
});
