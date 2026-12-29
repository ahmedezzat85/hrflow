import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

// BIL-7: payers of Contracts that wait in Sales invoices, and the matching window. Made-up data.
// Mock mode reproduces the visible rules; the matching itself, permissions and the link switch are covered by
// be/tests/test_billing_payer_match.py. `&contracts=1` is mock mode with the platform link on.
const NOUR = 'مركز النور للأشعة';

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

const rows = (page) => page.locator('#financeWaitingTableBody tr');
const modal = (page) => page.locator('#payerMatchModal');
const pick = (page, text) => modal(page).locator('.fv-pick', { hasText: text });
const match = (page, contract) => rows(page).filter({ hasText: contract }).locator('.btn-match-payer').click();

test.afterEach(async ({ page }) => {
  expect(page.errors).toEqual([]);
});

test('with Contracts off nothing of it shows', async ({ page }) => {
  await open(page, { query: '/?mock=admin' });
  await expect(page.locator('#financeWaitingPayers')).toHaveCount(0);
  await expect(page.locator('#financeMatchedPayersBtn')).toBeHidden();
});

for (const theme of ['light', 'dark']) {
  test(`the waiting list and the window (${theme})`, async ({ page }) => {
    await open(page, { theme });
    await expect(page.locator('#financeWaitingCount')).toHaveText('3 requests from Contracts wait for a customer.');
    await expect(rows(page).first()).toContainText('Atlas Health Trade');
    await expect(rows(page).first()).toContainText('Tax number 300-112-455');
    await expect(rows(page).first()).toContainText('AGR-2026-0323');
    await expect(rows(page).first()).toContainText('Dina Sami');
    await expect(rows(page).first()).toContainText('41,000');
    await expect(rows(page).nth(1)).toContainText('No tax number');

    await match(page, 'AGR-2026-0326');
    await expect(modal(page)).toBeVisible();
    await expect(page.locator('#payerMatchSubtitle')).toContainText('AGR-2026-0326');
    await expect(page.locator('#payerMatchSent')).toContainText('14 Example Street, Giza');
    await expect(pick(page, 'مركز النور للاشعه')).toContainText('Same Arabic name');
    await expect(pick(page, 'مركز النور للاشعه').locator('input')).toBeChecked();
    await expect(pick(page, 'Al Nour Imaging')).toContainText('Similar name');
    await expect(pick(page, 'Create a new customer')).toBeVisible();
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
    await page.keyboard.press('Escape');
    await expect(modal(page)).toBeHidden();
    await expect(rows(page)).toHaveCount(3);
  });
}

test('matching drafts every waiting request of the payer and the choice can be changed', async ({ page }) => {
  await open(page);
  await match(page, 'AGR-2026-0326');
  await modal(page).locator('#payerMatchSaveBtn').click();
  await expect(modal(page)).toBeHidden();
  await expect(rows(page)).toHaveCount(1);
  await expect(page.locator('#financeInvoicesTableBody')).toContainText('DRAFT-2');
  await expect(page.locator('#financeInvoicesTableBody')).toContainText('DRAFT-3');

  await page.click('#financeMatchedPayersBtn');
  const matched = page.locator('#payerMatchesTableBody tr');
  await expect(matched).toContainText([NOUR]);
  await matched.locator('.btn-change-match').click();
  await expect(pick(page, 'مركز النور للاشعه')).toContainText('Current match');
  await pick(page, 'Al Nour Imaging').click();
  await modal(page).locator('#payerMatchSaveBtn').click();
  await expect(modal(page)).toBeHidden();
  await page.click('#financeMatchedPayersBtn');
  await expect(matched).toContainText(['Al Nour Imaging']);
  const drafts = await page.evaluate(() => FinanceMockState.invoices.filter((i) => i.invoice_number.startsWith('DRAFT-')).map((i) => i.customer_id));
  expect(drafts).toEqual([101, 101]); // invoices already made do not change
});

test('a new customer is filled from the details, warned as a duplicate, and created', async ({ page }) => {
  await open(page);
  await match(page, 'AGR-2026-0323');
  await pick(page, 'Create a new customer').click();
  await expect(page.locator('#payerNewName')).toHaveValue('Atlas Health Trade');
  await expect(page.locator('#payerNewTaxId')).toHaveValue('300-112-455');
  await page.fill('#payerNewName', 'مركز النور للاشعه');
  await expect(page.locator('#payerNewDuplicate')).toContainText('Possible duplicate');
  await modal(page).locator('#payerMatchSaveBtn').click(); // the same name is refused, as on the Customers page
  await expect(page.locator('#payerMatchError')).toContainText('already exists');
  await page.fill('#payerNewName', 'Atlas Health Trade');
  await expect(page.locator('#payerNewDuplicate')).toBeHidden();
  await modal(page).locator('#payerMatchSaveBtn').click();
  await expect(modal(page)).toBeHidden();
  await expect(rows(page)).toHaveCount(2);
  await expect(page.locator('#financeInvoicesTableBody')).toContainText('Atlas Health Trade');
});

test('another customer can be searched for', async ({ page }) => {
  await open(page);
  await match(page, 'AGR-2026-0323');
  await modal(page).locator('#payerMatchSearchBtn').click();
  await page.locator('#payerMatchSearchSearch').fill('Delta');
  await page.keyboard.press('Enter');
  await expect(pick(page, 'Delta Medical').locator('input')).toBeChecked();
  await modal(page).locator('#payerMatchSaveBtn').click();
  await expect(modal(page)).toBeHidden();
  await expect(rows(page)).toHaveCount(2);
});

test('someone else matched first: the choice is refused', async ({ page }) => {
  await open(page);
  await match(page, 'AGR-2026-0326');
  await expect(modal(page)).toBeVisible();
  await page.evaluate(() => FinanceApi.matchPayer(2, { customer_id: 102, expected_customer_id: null }));
  await modal(page).locator('#payerMatchSaveBtn').click();
  await expect(page.locator('#payerMatchError')).toContainText("already matched to 'Al Nour Imaging'");
  await expect(pick(page, 'Al Nour Imaging')).toContainText('Current match'); // the window shows it as it is now
  await expect(rows(page)).toHaveCount(1);
});

test('only a clear first candidate is chosen already', async ({ page }) => {
  await open(page);
  const none = async () => {
    await expect(modal(page).locator('input[name="payerChoice"]:checked')).toHaveCount(0);
    await expect(modal(page).locator('#payerMatchSaveBtn')).toBeDisabled();
    await page.keyboard.press('Escape');
    await expect(modal(page)).toBeHidden();
  };
  // only a similar name
  await page.evaluate(() => { FinanceMockState.customers.find((c) => c.id === 101).name = 'Unrelated Trading'; });
  await match(page, 'AGR-2026-0326');
  await expect(pick(page, 'Al Nour Imaging')).toContainText('Similar name');
  await none();
  // two with one tax number
  await page.evaluate(() => { [101, 102].forEach((id) => { FinanceMockState.customers.find((c) => c.id === id).tax_id = '300-112-455'; }); });
  await match(page, 'AGR-2026-0323');
  await expect(modal(page).locator('.fv-pick', { hasText: 'Same tax number' })).toHaveCount(2);
  await none();
});

test('a bilingual name is warned as a duplicate', async ({ page }) => {
  await open(page);
  await page.evaluate(() => { FinanceMockState.customers.find((c) => c.id === 102).name = 'Acme Trading (شركة أكمي)'; });
  await match(page, 'AGR-2026-0323');
  await pick(page, 'Create a new customer').click();
  await page.fill('#payerNewName', 'Acme Trading');
  await expect(page.locator('#payerNewDuplicate')).toContainText('Acme Trading (');
});

test('a draft that was not made stays listed and can be made again', async ({ page }) => {
  await open(page);
  await page.evaluate(() => { FinanceMockState.failDraftFor = [3]; });
  await match(page, 'AGR-2026-0326');
  await modal(page).locator('#payerMatchSaveBtn').click();
  await expect(rows(page)).toHaveCount(2);
  const left = rows(page).filter({ hasText: 'AGR-2026-0329' });
  await expect(left).toContainText('the draft was not made');
  // the customer is deactivated meanwhile: refused, and the list shows why
  await page.evaluate(() => { FinanceMockState.failDraftFor = []; FinanceMockState.customers.find((c) => c.id === 101).is_active = false; });
  await left.locator('.btn-match-payer', { hasText: 'Make draft' }).click();
  await expect(left).toContainText('which is inactive');
  await expect(left.locator('.btn-match-payer')).toHaveText('Match');
  await page.evaluate(() => { FinanceMockState.customers.find((c) => c.id === 101).is_active = true; });
  await page.evaluate(() => FinancePayers.load());
  await left.locator('.btn-match-payer', { hasText: 'Make draft' }).click();
  await expect(rows(page)).toHaveCount(1);
  await expect(page.locator('#financeInvoicesTableBody')).toContainText('DRAFT-3');
});

test('without permission to change customers the window is read only', async ({ page }) => {
  await open(page, { permissions: ['finance.invoice.read', 'finance.invoice.write', 'finance.customer.read'] });
  await expect(rows(page).first().locator('.btn-match-payer')).toHaveText('View');
  await match(page, 'AGR-2026-0326');
  await expect(page.locator('#payerMatchReadOnly')).toBeVisible();
  await expect(modal(page).locator('#payerMatchSaveBtn')).toBeHidden();
  await expect(modal(page).locator('#payerMatchSearchBtn')).toBeHidden();
  await expect(pick(page, 'Create a new customer')).toHaveCount(0);
  await expect(modal(page).locator('input[name="payerChoice"]').first()).toBeDisabled();
});

test('phone width: the list and the window fit', async ({ page }) => {
  await open(page);
  await page.setViewportSize({ width: 390, height: 800 });
  await match(page, 'AGR-2026-0326');
  await expect(modal(page).locator('#payerMatchSaveBtn')).toBeInViewport();
  const wide = await modal(page).locator('.modal-body').evaluate((el) => el.scrollWidth - el.clientWidth);
  expect(wide).toBeLessThanOrEqual(1);
});
