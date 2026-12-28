import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

// Egypt income (D-070) on mock data, "today" fixed at 5 October 2026 so Q3 2026 is the latest finished quarter.
// Q3 2026 in USD: invoices 66,000, direct 9,300, US company 30,000, needs review 5,600 (total 110,900).
// Two US transfers were credited in EGP (EGP 2,588,080 for USD 52,000 sent). Mock mode does not prove the server's
// permission checks or that the figures tie to the real profit and loss; the backend tests do that.
test.describe('Analytics, Egypt income (D-070)', () => {
  let errors;

  test.beforeEach(async ({ page }) => {
    errors = [];
    page.on('pageerror', (err) => errors.push(err.message));
    await page.clock.setFixedTime(new Date('2026-10-05T12:00:00'));
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await page.evaluate(() => localStorage.removeItem('hrflow.analytics.hub.v1'));
    await openAdminPage(page, 'a-finance-analytics');
    await page.locator('#analyticsRail [data-report="income"]').click();
    await expect(page.locator('#incomeCards .fv-card').first()).toBeVisible({ timeout: 10000 });
  });

  test.afterEach(() => expect(errors).toEqual([]));

  test('No comparison shows plain figures with no change badges', async ({ page }) => {
    await expect(page.locator('#incomeCard-total')).toContainText('up 26% on Q2 2026');
    await page.locator('#incomeCompare').selectOption('none');
    await expect(page.locator('#incomeCard-total')).toContainText('$110,900');
    await expect(page.locator('#incomeCard-total')).not.toContainText('Q2 2026');
    await expect(page.locator('#incomeChangeCard')).toBeHidden();
    await expect(page.locator('#incomeCard-total')).toContainText('Q3 2026');
    await page.locator('#incomeGrain [data-grain="year"]').click();
    await expect(page.locator('#incomeCompare')).toHaveValue('none');
  });

  test('the four sources, the card figures and the tie to the profit and loss', async ({ page }) => {
    await expect(page).toHaveURL(/analytics\/income/);
    await expect(page.locator('#analyticsReportTitle')).toContainText('Egypt income');
    await expect(page.locator('#analyticsReportTitle')).toContainText('Egypt entity only');
    await expect(page.locator('#incomeCard-total')).toContainText('$110,900');
    await expect(page.locator('#incomeCard-invoices')).toContainText('$66,000');
    await expect(page.locator('#incomeCard-direct')).toContainText('$9,300');
    await expect(page.locator('#incomeCard-us')).toContainText('$30,000');
    await expect(page.locator('#incomeCard-us')).toContainText('$52,000 more was credited in EGP');
    await expect(page.locator('#incomeCards .fv-card')).toHaveCount(4);
    await expect(page.locator('#incomeWaterfall [data-step]')).toHaveCount(6);
    await expect(page.locator('#incomeWaterfall [data-step="us"]')).toContainText('+$10,000');
    await page.locator('#incomeChart [data-chart="source"]').click();
    await expect(page.locator('#incomeBySource [data-source]')).toHaveCount(4);
    await expect(page.locator('#incomeMonths')).toBeHidden();
    await expect(page.locator('#incomeFlow')).toBeHidden();
    await page.locator('#incomeLandingBtn').click();
    await expect(page.locator('#incomeRecon')).toContainText('Ties to the Local profit and loss');
    await expect(page.locator('#incomeRecon')).toContainText('Difference $0.00');
    await expect(page.locator('#incomeRecon')).toContainText('$41,000.00 moved between own accounts');
    await expect(page.locator('#incomeFlow svg')).toBeVisible();
    await expect(page.locator('#analyticsIncomePane')).toContainText('No written services agreement is on file');
  });

  test('needs-review money opens the ledger view filtered, and Classify uses the transaction editor', async ({ page }) => {
    await page.evaluate(() => { window.openEditFinanceTransactionModal = (id) => { window.__classified = id; }; });
    await expect(page.locator('#incomeCard-review')).toContainText('$5,600');
    await page.locator('#incomeReviewBtn').click();
    await expect(page.locator('#incomeTransactions')).toBeVisible();
    await expect(page.locator('#incomeSourceFilter .active')).toContainText('Needs review');
    await expect(page.locator('#incomeRows tr')).toHaveCount(3);
    await expect(page.locator('#incomeRows [data-classify]')).toHaveCount(3);
    await page.locator('#incomeRows [data-classify]').first().click();
    expect(await page.evaluate(() => window.__classified)).toBeTruthy();
    await page.locator('#incomeSourceFilter [data-source-filter="all"]').click();
    await expect(page.locator('#incomeRows tr')).toHaveCount(10);
    await page.locator('#incomeFind').fill('nile');
    await expect(page.locator('#incomeRows tr')).toHaveCount(1);
    await expect(page.locator('#incomeFoot')).toContainText('$24,000.00');
  });

  test('EGP is its own currency, and the transfers show sent and credited', async ({ page }) => {
    await page.locator('#incomeCurrency [data-currency="EGP"]').click();
    await expect(page.locator('#incomeCard-us')).toContainText('2,588,080');
    await expect(page.locator('#incomeCard-total')).toContainText('2,648,080');
    await expect(page.locator('#incomeCard-us')).toContainText('$52,000 sent');
    await expect(page.locator('#incomeReviewBtn')).toHaveCount(0);
    await page.locator('#incomeViews [data-view="transfers"]').click();
    await expect(page.locator('#incomeTransfersBody tr')).toHaveCount(3);
    const row = page.locator('#incomeTransfersBody tr:has-text("TRF-0431")');
    await expect(row).toContainText('49.79');
    await expect(row).toContainText('credited');
    await expect(page.locator('#incomeTransfersBody tr:has-text("TRF-0457")')).toContainText('received');
  });

  test('another period changes the figures, in light and dark', async ({ page }) => {
    await page.locator('#incomePeriod').selectOption('2026-Q2');
    await expect(page.locator('#incomeCard-total')).toContainText('$88,040');
    await expect(page.locator('#incomeRecon')).toContainText('Difference $0.00');
    await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'));
    await expect(page.locator('#incomeCard-total')).toBeVisible();
    await page.evaluate(() => document.documentElement.removeAttribute('data-theme'));
  });

  test('Export Excel downloads the period as a file and is audited', async ({ page }) => {
    const [download] = await Promise.all([page.waitForEvent('download'), page.locator('#incomeExportBtn').click()]);
    expect(download.suggestedFilename()).toBe('egypt-income-2026-07-01_to_2026-09-30.xlsx');
    const audit = await page.evaluate(() => FinanceMockState.reportExportAudits[0]);
    expect(audit.report_key).toBe('income_by_source');
    expect(audit.filters.date_from).toBe('2026-07-01');
  });
});
