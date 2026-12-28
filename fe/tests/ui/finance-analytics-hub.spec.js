import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

// The hub (D-069) runs on mock data. Mock mode does not prove the server's permission checks;
// it proves what the home page, the report list, search and Customize show and remember.
test.describe('Analytics hub (D-069)', () => {
  let errors;

  async function open(page) {
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await page.evaluate(() => localStorage.removeItem('hrflow.analytics.hub.v1'));
    await openAdminPage(page, 'a-finance-analytics');
    await expect(page.locator('#analyticsHome')).toBeVisible();
  }

  test.beforeEach(({ page }) => {
    errors = [];
    page.on('pageerror', (err) => errors.push(err.message));
  });

  test.afterEach(() => expect(errors).toEqual([]));

  test('the home page shows the pinned reports and a report opens from the list', async ({ page }) => {
    await open(page);
    await expect(page.locator('#analyticsHomeCards [data-card]')).toHaveCount(4);
    await expect(page.locator('#analyticsHomeCards .fv-an-title')).toHaveText(['Egypt income', 'Egypt income, year so far', 'Revenue', 'Commissions']);
    await page.locator('#analyticsRail [data-report="compare"]').click();
    await expect(page).toHaveURL(/analytics\/compare/);
    await expect(page.locator('#analyticsHome')).toBeHidden();
    await expect(page.locator('#analyticsReportTitle')).toHaveText('Compare');
    await expect(page.locator('#analyticsCrumb')).toContainText('Money in');
    await expect(page.locator('#analyticsRail [aria-current="page"]')).toHaveText('Compare');
  });

  test('the report list switches reports and returns home', async ({ page }) => {
    await open(page);
    await page.locator('#analyticsRail [data-report="revenue"]').click();
    await expect(page.locator('#analyticsCards .fv-card').first()).toBeVisible({ timeout: 10000 });
    await page.locator('#analyticsRail [data-report="commissions"]').click();
    await expect(page.locator('#analyticsReportTitle')).toHaveText('Commissions');
    await expect(page.locator('#analyticsFilters')).toBeHidden();
    await page.locator('#analyticsRailFind').fill('perform');
    await expect(page.locator('#analyticsRail [data-report]')).toHaveText(['Sales performance']);
    await page.locator('#analyticsRailFind').fill('');
    await page.locator('#analyticsRailHome').click();
    await expect(page.locator('#analyticsHome')).toBeVisible();
    await expect(page).not.toHaveURL(/analytics\/\w+/);
  });

  test('a link to a report opens it directly', async ({ page }) => {
    await open(page);
    await page.evaluate(() => { location.hash = '#/finance/analytics/performance'; });
    await expect(page.locator('#analyticsReportTitle')).toHaveText('Sales performance');
  });

  test('search opens a report from the keyboard', async ({ page }) => {
    await open(page);
    await page.keyboard.press('Control+k');
    await expect(page.locator('#analyticsSearchInput')).toBeFocused();
    await page.locator('#analyticsSearchInput').fill('commis');
    await expect(page.locator('#analyticsSearchList [data-found]')).toHaveCount(1);
    await page.keyboard.press('Enter');
    await expect(page.locator('#analyticsReportTitle')).toHaveText('Commissions');
  });

  test('Customize: switch off, switch on from the shelf, pin, and it is remembered', async ({ page }) => {
    await open(page);
    await page.locator('#analyticsCustomizeBtn').click();
    await page.locator('[data-enable="compare"]').uncheck({ force: true });
    await page.locator('[data-pin="compare"]').click();
    await expect(page.locator('[data-pin="compare"]')).toHaveAttribute('aria-pressed', 'true');
    await page.locator('#analyticsCustomizeDone').click();
    const titles = page.locator('#analyticsHomeCards .fv-an-title');
    await expect(titles.filter({ hasText: 'Compare' })).toHaveCount(0);
    await expect(page.locator('#analyticsRail [data-report="compare"]')).toHaveCount(0);
    await page.reload({ waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await openAdminPage(page, 'a-finance-analytics');
    await expect(page.locator('#analyticsRail [data-report="compare"]')).toHaveCount(0);
    // Switching it back on brings it to the list, and its pin brings it to the home page.
    await page.locator('#analyticsCustomizeBtn').click();
    await page.locator('[data-enable="compare"]').check({ force: true });
    await page.locator('#analyticsCustomizeDone').click();
    await expect(page.locator('#analyticsRail [data-report="compare"]')).toHaveCount(1);
    await expect(titles.filter({ hasText: 'Compare' })).toHaveCount(1);
  });

  test('on a phone the report list is in the menu', async ({ page }) => {
    await open(page);
    await page.setViewportSize({ width: 390, height: 800 });
    await page.locator('#analyticsHomeCards [data-open="revenue"]').click();
    await expect(page.locator('#analyticsRail')).not.toBeInViewport();
    await page.locator('#admin-app .hamburger').click();
    await expect(page.locator('#analyticsRail')).toBeInViewport();
    await page.locator('#analyticsRail [data-report="compare"]').click();
    await expect(page.locator('#analyticsReportTitle')).toHaveText('Compare');
    await expect(page.locator('#analyticsRail')).not.toBeInViewport();
  });

  test('Analytics is its own rail item and the menu opens a report from another page', async ({ page }) => {
    await open(page);
    await expect(page.locator('#analyticsRailBtn')).toHaveClass(/active/);
    await expect(page.locator('#adminFinanceNavGroup a[data-page="a-finance-analytics"]')).toHaveCount(0);
    await openAdminPage(page, 'a-finance-dashboard');
    await page.setViewportSize({ width: 390, height: 800 });
    await page.locator('#admin-app .hamburger').click();
    await page.locator('#analyticsRailBtn').click();
    await page.locator('#analyticsRail [data-report="compare"]').click();
    await expect(page.locator('#analyticsReportTitle')).toHaveText('Compare');
    await expect(page).toHaveURL(/#\/finance\/analytics\/compare/);
  });
  test('the browser Back button steps back through the reports and the home page', async ({ page }) => {
    await open(page);
    await page.locator('#analyticsRail [data-report="revenue"]').click();
    await page.locator('#analyticsRail [data-report="compare"]').click();
    await expect(page.locator('#analyticsReportTitle')).toHaveText('Compare');
    await page.goBack();
    await expect(page).toHaveURL(/analytics\/revenue/);
    await expect(page.locator('#analyticsReportTitle')).toHaveText('Revenue');
    await page.goBack();
    await expect(page.locator('#analyticsHome')).toBeVisible();
    await page.goForward();
    await expect(page.locator('#analyticsReportTitle')).toHaveText('Revenue');
    await page.locator('#analyticsRailHome').click();
    await expect(page.locator('#analyticsHome')).toBeVisible();
    await page.goBack();
    await expect(page.locator('#analyticsReportTitle')).toHaveText('Revenue');
  });
});
