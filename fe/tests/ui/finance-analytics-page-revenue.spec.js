import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

// Mock data: 2025 has Egypt receipts only; 2026 has both companies and one uncounted 750 USD deposit in March.
test.describe('Analytics page, Revenue (D-068)', () => {
  let errors;

  test.beforeEach(async ({ page }) => {
    errors = [];
    page.on('pageerror', (err) => errors.push(err.message));
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await openAdminPage(page, 'a-finance-analytics');
    await page.locator('[data-report="revenue"]:visible').first().click();
    await expect(page.locator('#analyticsCards .fv-card').first()).toBeVisible({ timeout: 10000 });
    await page.locator('#analyticsGrain [data-grain="year"]').click();
    await page.locator('#analyticsPeriod').selectOption('2026');
    await page.locator('#analyticsCompare').selectOption('2025');
  });

  test.afterEach(() => expect(errors).toEqual([]));

  test('Egypt plus US equals the total, and uncounted money is shown apart', async ({ page }) => {
    await expect(page.locator('#analyticsCard-total')).toContainText('$38,800.00');
    await expect(page.locator('#analyticsCard-local')).toContainText('$16,800.00');
    await expect(page.locator('#analyticsCard-overseas')).toContainText('$22,000.00');
    await expect(page.locator('#analyticsCustomersFoot')).toContainText('$38,800.00');
    await expect(page.locator('#analyticsNotCounted')).toContainText('$750.00');
    await expect(page.locator('#analyticsProducts [data-product="Untagged revenue"]')).toContainText('$300.00');
    await expect(page.locator('#analyticsMonths .fv-an-month')).toHaveCount(12);
    await expect(page.locator('#analyticsCard-product')).toContainText('VoyanceX');
  });

  test('a year with no US receipts says so and gives no US change', async ({ page }) => {
    await expect(page.locator('#analyticsCard-overseas')).toContainText('No US revenue recorded for 2025');
    await expect(page.locator('#analyticsCard-overseas')).not.toContainText('%');
    await expect(page.locator('#analyticsNotes')).toContainText('not like for like');

    await page.locator('#analyticsPeriod').selectOption('2025');
    await expect(page.locator('#analyticsCard-overseas')).toContainText('No US revenue recorded');
    await expect(page.locator('#analyticsCard-overseas')).not.toContainText('$0.00');
  });

  test('company, currency, product and customer filters narrow the figures', async ({ page }) => {
    await page.locator('#analyticsCompany [data-company="local"]').click();
    await expect(page.locator('#analyticsCard-total')).toContainText('$16,800.00');
    await expect(page.locator('#analyticsCustomersBody [data-customer="CareFirst Health"]')).toHaveCount(0);
    await page.locator('#analyticsCompany [data-company="all"]').click();

    await page.locator('#analyticsProduct').selectOption('Cloud');
    await expect(page.locator('#analyticsCard-total')).toContainText('$16,500.00');
    await page.locator('#analyticsProduct').selectOption('');
    await page.locator('#analyticsCustomer').selectOption('CareFirst Health');
    await expect(page.locator('#analyticsCard-total')).toContainText('$22,000.00');
    await page.locator('#analyticsCustomer').selectOption('');

    await page.locator('#analyticsCurrency [data-currency="EGP"]').click();
    await expect(page.locator('#analyticsCard-total')).toContainText('60,000.00');
    await expect(page.locator('#analyticsCard-total')).toContainText('50.0%');
  });

  test('quarters of two years compare, in light and dark', async ({ page }) => {
    await page.locator('#analyticsGrain [data-grain="quarter"]').click();
    await page.locator('#analyticsPeriod').selectOption('2026-Q1');
    await expect(page.locator('#analyticsCompare')).toHaveValue('2025-Q1');
    await expect(page.locator('#analyticsCard-total')).toContainText('$10,800.00');
    await expect(page.locator('#analyticsCompareHead')).toHaveText('Q1 2025');
    await expect(page.locator('#analyticsMonths .fv-an-month.is-selected')).toHaveCount(3);

    await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'));
    await expect(page.locator('#analyticsCard-total')).toBeVisible();
    await page.evaluate(() => document.documentElement.removeAttribute('data-theme'));
  });
});
