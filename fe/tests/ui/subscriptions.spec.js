import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

const open = async (page) => {
  await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
  await openAdminPage(page, 'a-finance-subscriptions');
  await expect(page.locator('#financeSubscriptionsTableBody tr').first()).toBeVisible({ timeout: 10000 });
};
const row = (page, name) => page.locator('#financeSubscriptionsTableBody tr', { hasText: name });
const openSub = async (page, name) => {
  await row(page, name).locator('.btn-sub-open').click();
  await expect(page.locator('#subDetailName')).toHaveText(name);
  await page.locator('#subYearPills [data-year="all"]').click();
};

test.describe('Subscriptions: list and subscription page', () => {
  test.beforeEach(async ({ page }) => { await open(page); });

  test('the list is one table with owner, paid from and no contract fields', async ({ page }) => {
    const table = page.locator('#financeSubscriptionsTableBody');
    await expect(table).toContainText('Sarah Connor');
    await expect(table).toContainText('Engineering');
    await expect(table).not.toContainText('Notice');
    await expect(page.locator('#a-finance-subscriptions table:visible')).toHaveCount(1);
  });

  test('a subscription is added without contract fields', async ({ page }) => {
    await page.click('#financeAddSubscriptionBtn');
    const modal = page.locator('#subscriptionModal');
    await expect(modal).toBeVisible();
    for (const id of ['#subNoticeDays', '#subContractStart', '#subContractEnd', '#subAutoBill']) await expect(page.locator(id)).toHaveCount(0);
    await page.fill('#subName', 'Datadog APM & Logs');
    await page.selectOption('#subVendorId', { index: 1 });
    await page.fill('#subAmount', '12000.00');
    await page.selectOption('#subBillingCycle', 'yearly');
    await page.fill('#subNextRenewal', '2027-12-31');
    await page.fill('#subOwner', 'Elena Vance');
    await page.click('#btnSaveSubscription');
    await expect(modal).not.toBeVisible();
    await expect(row(page, 'Datadog APM & Logs')).toContainText('Elena Vance');
    await expect(row(page, 'Datadog APM & Logs')).toContainText('/mo');
  });

  test('a name opens the page, Back keeps the list filter, and the address opens it again', async ({ page }) => {
    await page.click('#financeSubscriptionStatusPills [data-filter="all"]');
    await page.fill('#financeSubSearch', 'slack');
    await openSub(page, 'Slack Business+');
    await expect(page).toHaveURL(/#\/finance\/subscriptions\/2$/);
    await page.click('#subBackBtn');
    await expect(page.locator('#subListView')).toBeVisible();
    await expect(page.locator('#financeSubSearch')).toHaveValue('slack');
    await expect(page.locator('#financeSubscriptionStatusPills [data-filter="all"]')).toHaveAttribute('aria-pressed', 'true');
    await page.goForward();
    await expect(page.locator('#subDetailName')).toHaveText('Slack Business+');
    await openAdminPage(page, 'a-finance-subscriptions');
    await expect(page.locator('#subListView')).toBeVisible();
  });

  test('the page filters charges by status and search', async ({ page }) => {
    await openSub(page, 'Slack Business+');
    const rows = page.locator('#subChargesBody tr');
    await expect(rows).toHaveCount(2);
    await page.selectOption('#subChargeStatus', 'expected');
    await expect(rows).toHaveCount(1);
    await page.selectOption('#subChargeStatus', 'skipped');
    await expect(page.locator('#subChargesEmpty')).toBeVisible();
    await page.click('#subShowAllBtn');
    await page.locator('#subYearPills [data-year="all"]').click();
    await page.fill('#subChargeSearch', '3 sep');
    await expect(rows).toHaveCount(1);
    await expect(page.locator('#subChargesFooter')).toContainText('total settled');
  });

  test('files open by name, download under the subscription name, and can be removed', async ({ page }) => {
    await openSub(page, 'AWS Cloud Infrastructure');
    await page.locator('#subChargesBody .btn-charge-files').first().click();
    const modal = page.locator('#subFilesModal');
    await expect(modal).toBeVisible();
    await modal.locator('.btn-sub-proof-preview').click();
    const preview = page.locator('#documentPreviewModal');
    await expect(preview).toBeVisible();
    await expect(page.locator('#docPreviewContainer iframe')).toBeVisible();
    await preview.locator('.modal-close').first().click();
    const [download] = await Promise.all([page.waitForEvent('download'), modal.locator('.btn-sub-proof-download').click()]);
    expect(download.suggestedFilename()).toBe('AWS Cloud Infrastructure 2026-09-01.pdf');

    await modal.locator('.btn-sub-proof-remove').click();
    await expect(page.locator('#financeConfirmModal')).toContainText('goes back to "Proof missing"');
    await page.click('#financeConfirmSubmitBtn');
    await expect(modal.locator('#subFilesList li')).toHaveCount(0);
    await expect(page.locator('#subProofsMissing')).toHaveText('1');

    // several files are added as soon as they are picked, and the wrong type never is
    const pdf = (name) => ({ name, mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4') });
    await page.setInputFiles('#subFilesInput', [pdf('one.pdf'), pdf('two.pdf')]);
    await expect(modal.locator('#subFilesList li')).toHaveCount(2);
    await expect(page.locator('#subProofsMissing')).toHaveText('0');
    await page.setInputFiles('#subFilesInput', { name: 'notes.txt', mimeType: 'text/plain', buffer: Buffer.from('x') });
    await expect(modal.locator('#subFilesList li')).toHaveCount(2);
  });

  test('cancel stops the subscription and reactivate starts it from the next renewal after today', async ({ page }) => {
    await openSub(page, 'Slack Business+');
    await page.click('#subCancelBtn');
    await expect(page.locator('#financeConfirmModal')).toContainText('3 Oct 2026');
    await page.click('#financeConfirmSubmitBtn');
    await expect(page.locator('#subReactivateBtn')).toBeVisible();
    await page.click('#subReactivateBtn');
    await page.click('#financeConfirmSubmitBtn');
    await expect(page.locator('#subCancelBtn')).toBeVisible();
    const next = await page.evaluate(() => FinanceMockState.subscriptions.find((s) => s.id === 2).next_renewal_date);
    expect(next > new Date().toISOString().slice(0, 10)).toBe(true);
  });

  test('a saved end date that stops the charges is shown and can be removed', async ({ page }) => {
    await page.evaluate(() => { Object.assign(FinanceMockState.subscriptions.find((s) => s.id === 2), { contract_end_date: '2026-01-01' }); return loadFinanceSubscriptions(); });
    await openSub(page, 'Slack Business+');
    await expect(page.locator('#subContractNotice')).toContainText('1 Jan 2026');
    // an ended contract offers no next renewal
    await page.click('#subDetailSettleBtn');
    await expect(page.locator('#subSettleTarget option[value="next"]')).toHaveCount(0);
    await page.click('#subSettleModal button:has-text("Cancel")');
    await page.click('#subContractClearBtn');
    await expect(page.locator('#subContractNotice')).toBeHidden();
    const sub = await page.evaluate(() => FinanceMockState.subscriptions.find((s) => s.id === 2));
    expect(sub.contract_end_date).toBeNull();
    expect(sub.next_renewal_date > new Date().toISOString().slice(0, 10)).toBe(true);
  });
});
