import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

// BIL-3d: imported contracts that ask to be linked to an invoice Finance has. Made-up data. Mock mode reproduces the
// visible states; what can be linked, permissions and the messages are covered by be/tests/test_billing_linking.py.

async function open(page, { query = '/?mock=admin&contracts=1', theme = 'light', permissions } = {}) {
  page.errors = [];
  page.on('pageerror', (err) => page.errors.push(String(err)));
  page.on('console', (msg) => { if (msg.type() === 'error' && !msg.location().url.endsWith('/favicon.ico')) page.errors.push(msg.text()); });
  await page.addInitScript((t) => localStorage.setItem('hrflow-theme', t), theme);
  await page.goto(query);
  await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
  if (permissions) await page.evaluate((keys) => { SessionInfo._permissions = keys; }, permissions);
  await openAdminPage(page, 'a-finance-invoices');
  await expect(page.locator('#financeInvoicesTableBody tr').first()).toBeVisible({ timeout: 10000 });
}

const rows = (page) => page.locator('#financeLinksTableBody tr');
const modal = (page) => page.locator('#contractLinkModal');
const review = (page, contract) => rows(page).filter({ hasText: contract }).locator('.btn-review-link').click();

test.afterEach(async ({ page }) => {
  expect(page.errors).toEqual([]);
});

test('with Contracts off nothing of it shows', async ({ page }) => {
  await open(page, { query: '/?mock=admin' });
  await expect(page.locator('#financeWaitingLinks')).toHaveCount(0);
});

for (const theme of ['light', 'dark']) {
  test(`the accountant compares and links (${theme})`, async ({ page }) => {
    await open(page, { theme });
    await expect(page.locator('#financeLinksCount')).toHaveText('2 contracts from Contracts ask to be linked to an invoice.');
    await review(page, 'AGR-2026-0311');
    await expect(modal(page)).toBeVisible();
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
    await expect(page.locator('#contractLinkSubtitle')).toContainText('asked by Dina Sami');
    await expect(page.locator('#contractLinkRows')).toContainText('Not in the import');
    await expect(page.locator('#contractLinkRows')).toContainText('with tax');
    await expect(page.locator('#contractLinkInfo')).toContainText('Linking changes nothing on the invoice.');
    await expect(page.locator('#contractLinkRows .fv-note--warn')).toHaveCount(0);
    await page.locator('#contractLinkSubmitBtn').click();
    await expect(modal(page)).toBeHidden();
    await expect(rows(page)).toHaveCount(1);
    await expect(page.locator('#financeContractBanner')).toContainText('linked to AGR-2026-0311');
    await expect(page.locator('#financeInvoicesTableBody')).toContainText('AGR-2026-0311 Example Scan Center');
  });
}

test('an unknown number can only be refused', async ({ page }) => {
  await open(page);
  await review(page, 'AGR-2026-0312');
  await expect(page.locator('#contractLinkWarning')).toContainText('Finance has no invoice with this number.');
  await expect(page.locator('#contractLinkSubmitBtn')).toBeHidden();
  await page.locator('#contractLinkRefuseBtn').click();
  await page.locator('#contractRefuseReason').fill('Wrong invoice number');
  await page.locator('#contractRefuseSubmitBtn').click();
  await expect(page.locator('#contractRefuseModal')).toBeHidden();
  await expect(modal(page)).toBeHidden();
  await expect(rows(page)).toHaveCount(1);
});

test('a linked invoice that is voided can be unlinked', async ({ page }) => {
  await open(page);
  await review(page, 'AGR-2026-0311');
  await page.locator('#contractLinkSubmitBtn').click();
  await expect(rows(page)).toHaveCount(1);
  const number = await page.evaluate(async () => {
    const invoice = FinanceMockState.invoices.find((i) => i.contract && i.contract.linked);
    Object.assign(invoice, { status: 'void', voided_at: new Date().toISOString() });
    await loadFinanceInvoices();
    return invoice.invoice_number;
  });
  await page.getByRole('button', { name: `Unlink invoice ${number} from its contract` }).click();
  await expect(page.locator('#contractRefuseTitle')).toHaveText('Unlink from the contract');
  await page.locator('#contractRefuseReason').fill('Replaced by a new invoice');
  await page.locator('#contractRefuseSubmitBtn').click();
  await expect(page.locator('#financeContractBanner')).toContainText('Unlinked.');
  await expect(page.locator('.btn-unlink-invoice')).toHaveCount(0);
});

test('without the right to write, the window only shows', async ({ page }) => {
  await open(page, { permissions: ['finance.invoice.read', 'finance.customer.read'] });
  await review(page, 'AGR-2026-0311');
  await expect(modal(page)).toBeVisible();
  await expect(page.locator('#contractLinkSubmitBtn')).toBeHidden();
  await expect(page.locator('#contractLinkRefuseBtn')).toBeHidden();
});

test('what differs is confirmed once more before linking', async ({ page }) => {
  await open(page);
  await page.evaluate(async () => {
    await FinanceApi.getWaitingLinks();
    FinanceMockState.linkRequests[0].payer_name = 'Another Example Payer';
  });
  await review(page, 'AGR-2026-0311');
  await expect(page.locator('#contractLinkRows .fv-note--warn')).toHaveCount(1);
  await expect(page.locator('#contractLinkInfo')).not.toContainText('will remember');
  await expect(page.locator('#contractLinkSubmitBtn')).toBeDisabled();
  await page.locator('#contractLinkConfirmBox').check();
  await page.locator('#contractLinkSubmitBtn').click();
  await expect(modal(page)).toBeHidden();
  await expect(rows(page)).toHaveCount(1);
});
