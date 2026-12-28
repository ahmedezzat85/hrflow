import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

// Analytics: Cash position, Profit and loss summary, Spend by category, Tax and statutory, on mock data with "today"
// fixed at 5 October 2026 (Q3 2026 is the latest finished quarter). The reports arrive switched off. Mock mode does not
// prove the server's figures or permissions; the backend report tests do that.
test.describe('Analytics, the four added reports', () => {
  let errors;

  test.beforeEach(async ({ page }) => {
    errors = [];
    page.on('pageerror', (err) => errors.push(err.message));
    await page.clock.setFixedTime(new Date('2026-10-05T12:00:00'));
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await page.evaluate(() => localStorage.removeItem('hrflow.analytics.hub.v1'));
    await openAdminPage(page, 'a-finance-analytics');
  });

  test.afterEach(() => expect(errors).toEqual([]));

  async function switchOn(page, id) {
    await page.locator('#analyticsCustomizeBtn').click();
    await page.locator(`[data-enable="${id}"]`).check({ force: true });
    await page.locator('#analyticsCustomizeDone').click();
  }

  async function openReport(page, id) {
    await switchOn(page, id);
    await page.locator(`#analyticsRail [data-report="${id}"]`).click();
    await expect(page).toHaveURL(new RegExp(`analytics/${id}`));
    await expect(page.locator('#moreCards .fv-card').first()).toBeVisible({ timeout: 10000 });
  }

  test('they start switched off and arrive one at a time', async ({ page }) => {
    for (const id of ['cash', 'pnl', 'spend', 'tax']) {
      await expect(page.locator(`#analyticsRail [data-report="${id}"]`)).toHaveCount(0);
    }
    await switchOn(page, 'pnl');
    await expect(page.locator('#analyticsRail [data-report="pnl"]')).toHaveCount(1);
    await expect(page.locator('#analyticsRail [data-report="cash"]')).toHaveCount(0);
  });

  test('Cash position shows cash on hand, money in and out, and the accounts', async ({ page }) => {
    await openReport(page, 'cash');
    await expect(page.locator('#analyticsReportTitle')).toContainText('Cash position');
    await expect(page.locator('#moreCards')).toContainText('$650,000');
    await expect(page.locator('#moreCards')).toContainText('$95,000');
    await expect(page.locator('#moreCards')).toContainText('$55,000');
    await expect(page.locator('#moreAnswer')).toContainText('Cash rose $40,000');
    await expect(page.locator('#moreSplit')).toContainText('Cash by account');
  });

  test('Cash position says how long the money lasts and draws each month end', async ({ page }) => {
    await openReport(page, 'cash');
    await expect(page.locator('#moreAnswer')).toContainText(/\$650,000 on hand, about \d+ months? of spending\./);
    await expect(page.locator('#moreTrend .fv-home-axis span')).toHaveCount(9);
    await expect(page.locator('#moreTrend .fv-home-line__now')).toHaveCount(1);
    await expect(page.locator('#moreCards')).toContainText('Months of cover');
    await page.locator('#analyticsRail [data-report="cash"]').click();
    await page.locator('#analyticsPinBtn').click();
    await page.locator('#analyticsRailHome').click();
    const home = page.locator('#analyticsHomeCards [data-card="cash"]');
    await expect(home.locator('.fv-home-card__headline')).toContainText('on hand');
    await expect(home.locator('.fv-home-line__now')).toHaveCount(1);
  });

  test('Profit and loss summary shows revenue, expenses, profit and margin', async ({ page }) => {
    await openReport(page, 'pnl');
    await expect(page.locator('#analyticsReportTitle')).toContainText('Egypt entity only');
    await expect(page.locator('#moreCards')).toContainText('$125,000');
    await expect(page.locator('#moreCards')).toContainText('$68,000');
    await expect(page.locator('#moreCards')).toContainText('$57,000');
    await expect(page.locator('#moreCards')).toContainText('45.6%');
    await expect(page.locator('#moreSplit')).toContainText('Diagnostic Imaging');
    await expect(page.locator('#moreSplit')).toContainText('Cloud Hosting');
  });

  test('Spend by category lists categories and drops the comparison column when asked', async ({ page }) => {
    await openReport(page, 'spend');
    await expect(page.locator('#moreCards')).toContainText('$42,500');
    await expect(page.locator('#moreCards')).toContainText('$28,000');
    await expect(page.locator('#moreTableBody tr')).toHaveCount(5);
    await expect(page.locator('#moreTableHead th')).toHaveCount(5);
    await page.locator('#moreCompare').selectOption('none');
    await expect(page.locator('#moreTableHead th')).toHaveCount(4);
    await expect(page.locator('#moreCards .fv-an-change')).toHaveCount(0);
  });

  test('Tax and statutory shows what was remitted and what is open, and never works out tax', async ({ page }) => {
    await openReport(page, 'tax');
    await expect(page.locator('#moreCards')).toContainText('$3,450');
    await expect(page.locator('#moreCards')).toContainText('$1,500');
    await expect(page.locator('#moreCards')).toContainText('$1,950');
    await expect(page.locator('#moreCards')).toContainText('Withheld by customers');
    await expect(page.locator('#moreTableBody tr')).toHaveCount(3);
    await expect(page.locator('#moreFoot')).toContainText('never works out tax');
  });

  test('the link opens the full report in the Reports page', async ({ page }) => {
    await openReport(page, 'pnl');
    await page.locator('#moreLink').click();
    await expect(page).toHaveURL(/finance-reports|reports/);
  });
});
