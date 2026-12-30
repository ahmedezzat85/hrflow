import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

// BIL-2a: completing or refusing a draft made from Contracts. Made-up data. Mock mode reproduces the visible rules;
// the locks, permissions and messages are covered by be/tests/test_billing_draft_review.py.
async function open(page, { query = '/?mock=admin&contracts=1', theme = 'light' } = {}) {
  page.errors = [];
  page.on('pageerror', (err) => page.errors.push(String(err)));
  page.on('console', (msg) => { if (msg.type() === 'error' && !msg.location().url.endsWith('/favicon.ico')) page.errors.push(msg.text()); });
  await page.addInitScript((t) => localStorage.setItem('hrflow-theme', t), theme);
  await page.goto(query);
  await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
  await openAdminPage(page, 'a-finance-invoices');
  await expect(page.locator('#financeInvoicesTableBody tr').first()).toBeVisible({ timeout: 10000 });
}

test.afterEach(async ({ page }) => {
  expect(page.errors).toEqual([]);
});

const rows = (page) => page.locator('#financeInvoicesTableBody tr');
const draftRow = (page) => rows(page).filter({ hasText: 'DRAFT-1' });
const window_ = (page) => page.locator('#contractDraftModal');

// The first waiting payer is matched: its draft appears
async function makeDraft(page) {
  await page.locator('#financeWaitingTableBody tr').filter({ hasText: 'AGR-2026-0323' }).locator('.btn-match-payer').click();
  await page.locator('#payerMatchModal .fv-pick', { hasText: 'Create a new customer' }).click();
  await page.locator('#payerMatchSaveBtn').click();
  await expect(draftRow(page)).toBeVisible();
}

for (const theme of ['light', 'dark']) {
  test(`a draft is reviewed and issued (${theme})`, async ({ page }) => {
    await open(page, { theme });
    await makeDraft(page);
    await expect(draftRow(page)).toContainText('AGR-2026-0323 Example Hospital');
    await expect(draftRow(page)).toContainText('From Contracts');
    await expect(draftRow(page).locator('button', { hasText: 'Send' })).toHaveCount(0);

    await draftRow(page).locator('.btn-review-draft').click();
    await expect(window_(page)).toBeVisible();
    await expect(page.locator('#contractDraftFrom')).toContainText('asked by Dina Sami');
    await expect(page.locator('#contractDraftReplaces')).toHaveText('Replaces DRAFT-1.');
    await expect(page.locator('#contractDraftNumber')).toHaveValue('');
    await expect(page.locator('#contractDraftLines')).toContainText('41,000');
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme);

    await page.locator('#contractDraftIssueBtn').click();
    await expect(page.locator('#contractDraftError')).toContainText('own number');
    await page.locator('#contractDraftNumber').fill('INV-2026-900');
    await page.locator('#contractDraftLink').fill('http://pay.example.test/a');
    await page.locator('#contractDraftIssueBtn').click();
    await expect(page.locator('#contractDraftError')).toContainText('https://');
    await page.locator('#contractDraftLink').fill('https://pay.example.test/a');
    await page.locator('#contractDraftIssueBtn').click();
    await expect(window_(page)).toBeHidden();
    await expect(page.locator('#financeContractBanner')).toContainText('INV-2026-900 issued and sent.');
    const sent = rows(page).filter({ hasText: 'INV-2026-900' });
    await expect(sent).toContainText('Sent');
    await expect(sent).not.toContainText('From Contracts');
    await sent.locator('.btn-view-invoice').click();
    await expect(page.locator('#financeDrawerLinksSection a')).toHaveAttribute('href', 'https://pay.example.test/a');
  });
}

test('refusing needs a reason and leaves the All list', async ({ page }) => {
  await open(page);
  await makeDraft(page);
  const before = Number(await page.locator('#badgeQueueAll').textContent());
  await draftRow(page).locator('.btn-review-draft').click();
  await page.locator('#contractDraftRefuseBtn').click();
  await expect(page.locator('#contractRefuseSubtitle')).toContainText('DRAFT-1 · AGR-2026-0323');
  await page.locator('#contractRefuseSubmitBtn').click();
  await expect(page.locator('#contractRefuseError')).toBeVisible();
  await page.locator('#contractRefuseReason').fill('The price does not match the signed offer.');
  await page.locator('#contractRefuseSubmitBtn').click();
  await expect(window_(page)).toBeHidden();
  await expect(page.locator('#financeContractBanner')).toContainText('Sent back to Contracts');
  await expect(draftRow(page)).toHaveCount(0);
  await expect(page.locator('#badgeQueueAll')).toHaveText(String(before - 1));
  await expect(page.locator('#badgeQueueDraft')).toHaveText(await page.locator('#badgeQueueDraft').textContent());
  await page.locator('#tabQueueVoid').click();
  await expect(draftRow(page)).toContainText('Refused');
});

test('a cancelled contract is flagged and its reason is filled in', async ({ page }) => {
  await open(page);
  await page.evaluate(() => {
    FinanceMockState.billingRequests[0].cancelled = { by: 'Example Manager', at: '2027-02-01T09:30:00Z', reason: 'Client left' };
  });
  await makeDraft(page);
  await expect(draftRow(page)).toContainText('Contract cancelled');
  await draftRow(page).locator('.btn-review-draft').click();
  await expect(page.locator('#contractDraftCancelled')).toContainText('Client left');
  await page.locator('#contractDraftCancelledRefuse').click();
  await expect(page.locator('#contractRefuseReason')).toHaveValue('The contract was cancelled: Client left');
  await page.locator('#contractRefuseSubmitBtn').click();
  await expect(draftRow(page)).toHaveCount(0);
});

test('the account, channel and notes are kept on the draft', async ({ page }) => {
  await open(page);
  await makeDraft(page);
  await draftRow(page).locator('.btn-review-draft').click();
  const account = await page.locator('#contractDraftAccount option').nth(1).getAttribute('value');
  await page.locator('#contractDraftAccount').selectOption(account);
  await page.locator('#contractDraftChannel').selectOption('local_egp');
  await page.locator('#contractDraftNotes').fill('Made-up note');
  await page.locator('#contractDraftLink').fill('HTTPS://pay.example.test/a');
  await page.locator('#contractDraftSaveBtn').click();
  // the scheme is saved in lower case
  await expect(page.locator('#contractDraftError')).toBeHidden();
  await expect(window_(page)).toBeHidden();
  await draftRow(page).locator('.btn-review-draft').click();
  await expect(page.locator('#contractDraftAccount')).toHaveValue(account);
  await expect(page.locator('#contractDraftChannel')).toHaveValue('local_egp');
  await expect(page.locator('#contractDraftNotes')).toHaveValue('Made-up note');
  await expect(page.locator('#contractDraftLink')).toHaveValue('https://pay.example.test/a');
});

test('the drawer drops the last invoice\'s link when the next one fails to load', async ({ page }) => {
  await open(page);
  await page.evaluate(() => { FinanceMockState.invoices[0].payment_link = 'https://pay.example.test/a'; });
  await page.evaluate(() => FinanceDrawer.open('invoice', FinanceMockState.invoices[0].id));
  await expect(page.locator('#financeDrawerLinksSection a')).toBeVisible();
  await page.evaluate(() => { FinanceApi.getEntityActivity = () => Promise.reject(new Error('Made-up failure')); });
  page.removeAllListeners('console'); // the failure is logged on purpose
  await page.evaluate(() => FinanceDrawer.open('invoice', FinanceMockState.invoices[1].id));
  await expect(page.locator('#financeDrawerLinksSection')).toBeHidden();
  await expect(page.locator('#financeDrawerLinksSection a')).toHaveCount(0);
});

test('a line keeps its product when the product list did not load', async ({ page }) => {
  await open(page, { query: '/?mock=admin' });
  const product = await page.evaluate(() => {
    const invoice = FinanceMockState.invoices.find((i) => i.status === 'draft');
    Object.assign(invoice.lines[0], { product_id: 4242, product_name: 'Example Viewer' });
    FinanceApi.getProducts = () => Promise.reject(new Error('Made-up failure'));
    openEditInvoiceModal(invoice.id);
    return '4242';
  });
  await expect(page.locator('#invoiceLinesBody .inv-product').first()).toHaveValue(product);
});

test('a waiting request can be refused', async ({ page }) => {
  await open(page);
  const waiting = page.locator('#financeWaitingTableBody tr');
  await expect(waiting).toHaveCount(3);
  await waiting.filter({ hasText: 'AGR-2026-0326' }).locator('.btn-refuse-request').click();
  await page.locator('#contractRefuseReason').fill('Wrong payer.');
  await page.locator('#contractRefuseSubmitBtn').click();
  await expect(waiting).toHaveCount(2);
});

// BIL-5: a voided invoice from Contracts is made again
async function issueAndVoid(page) {
  await makeDraft(page);
  await draftRow(page).locator('.btn-review-draft').click();
  await page.locator('#contractDraftNumber').fill('INV-2026-900');
  await page.locator('#contractDraftIssueBtn').click();
  await expect(window_(page)).toBeHidden();
  await page.evaluate(async () => {
    const invoice = FinanceMockState.invoices.find((i) => i.invoice_number === 'INV-2026-900');
    await FinanceApi.voidInvoice(invoice.id, 'Made-up');
    await loadFinanceInvoices();
  });
}

for (const theme of ['light', 'dark']) {
  test(`a voided invoice from Contracts is reissued (${theme})`, async ({ page }) => {
    await open(page, { theme });
    await issueAndVoid(page);
    const old = rows(page).filter({ hasText: 'INV-2026-900' });
    await old.locator('.btn-reissue-invoice').click();
    const dialog = page.locator('#contractReissueModal');
    await expect(dialog).toBeVisible();
    await expect(page.locator('#contractReissueSubtitle')).toContainText('INV-2026-900');
    await expect(page.locator('#contractReissueSubtitle')).toContainText('AGR-2026-0323');
    await expect(page.locator('#contractReissueLines')).toContainText('41,000');
    await expect(page.locator('#contractReissueOld')).toContainText('voided by Sami Fathy. It is kept.');
    await page.locator('#contractReissueSubmitBtn').click();
    await expect(dialog).toBeHidden();
    await expect(page.locator('#financeContractBanner')).toContainText('in place of INV-2026-900');
    await expect(rows(page).filter({ hasText: 'DRAFT-' }).filter({ hasText: 'From Contracts' })).toHaveCount(1);
    await expect(old).toContainText('Void');
    await expect(old.locator('.btn-reissue-invoice')).toHaveCount(0);
  });
}

test('a reissue keeps the channel and account, and an inactive customer is refused', async ({ page }) => {
  await open(page);
  await issueAndVoid(page);
  const result = await page.evaluate(async () => {
    const old = FinanceMockState.invoices.find((i) => i.invoice_number === 'INV-2026-900');
    const account = FinanceMockState.accounts.find((a) => a.currency === 'EGP');
    Object.assign(old, { revenue_channel: 'local_egp', expected_bank_account_id: account.id, has_scan: true, attachment_count: 1 });
    const customer = FinanceMockState.customers.find((c) => c.id === old.customer_id);
    customer.is_active = false;
    const refused = await FinanceApi.reissueBillingRequest(old.contract.request_id, old.id).then(() => '', (e) => e.detail.code);
    customer.is_active = true;
    const made = await FinanceApi.reissueBillingRequest(old.contract.request_id, old.id);
    const invoice = FinanceMockState.invoices.find((i) => i.id === made.invoice_id);
    return { refused, account: account.id, got: [invoice.revenue_channel, invoice.expected_bank_account_id, invoice.has_scan, invoice.attachment_count] };
  });
  expect(result.refused).toBe('customer_inactive');
  expect(result.got).toEqual(['local_egp', result.account, false, 0]);
});

test('an ordinary voided invoice and a refused request have no Reissue', async ({ page }) => {
  await open(page);
  await page.evaluate(async () => {
    const invoice = FinanceMockState.invoices.find((i) => i.status === 'sent' && !i.amount_paid);
    await FinanceApi.voidInvoice(invoice.id, 'Made-up');
    await loadFinanceInvoices();
  });
  await makeDraft(page);
  await draftRow(page).locator('.btn-review-draft').click();
  await page.locator('#contractDraftRefuseBtn').click();
  await page.locator('#contractRefuseReason').fill('Wrong payer.');
  await page.locator('#contractRefuseSubmitBtn').click();
  await page.locator('#tabQueueVoid').click();
  await expect(draftRow(page)).toContainText('Refused');
  await expect(page.locator('.btn-reissue-invoice')).toHaveCount(0);
});
