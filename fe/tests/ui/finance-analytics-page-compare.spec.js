import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

// "Today" is fixed at 15 May 2026, so 2026, H1 2026 and Q2 2026 are unfinished.
// Mock data: 2025 has Egypt receipts only (USD 1,500 a month); 2026 adds the US company.
test.describe('Analytics page, Compare (D-068)', () => {
  let errors;

  async function openAnalytics(page) {
    await openAdminPage(page, 'a-finance-analytics');
    await page.locator('[data-report="revenue"]:visible').first().click();
    await expect(page.locator('#analyticsCards .fv-card').first()).toBeVisible({ timeout: 10000 });
  }

  test.beforeEach(async ({ page }) => {
    errors = [];
    page.on('pageerror', (err) => errors.push(err.message));
    await page.clock.setFixedTime(new Date('2026-05-15T12:00:00'));
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await openAnalytics(page);
    await page.locator('[data-report=\"compare\"]:visible').first().click();
    await expect(page.locator('#compareTable tbody tr').first()).toBeVisible();
  });

  test.afterEach(() => expect(errors).toEqual([]));

  test('opens on the last finished quarter against the year before, and the tab is in the URL', async ({ page }) => {
    await expect(page).toHaveURL(/analytics\/compare/);
    await expect(page.locator('#compareTitle')).toHaveText('Q1 2025 → Q1 2026');
    await expect(page.locator('#compareChange')).toContainText('+$6,300.00');
    await expect(page.locator('#compareChange')).toContainText('140.0%');
    await expect(page.locator('#compareFoot [data-total="2025-Q1"]')).toContainText('$4,500.00');
    await expect(page.locator('#compareFoot [data-total="2026-Q1"]')).toContainText('$10,800.00');
    await expect(page.locator('#comparePanel [data-mover="VoyanceX"]')).toContainText('+$4,500.00');
    await expect(page.locator('#analyticsNotCounted')).toContainText('$750.00');

    await page.locator('[data-report=\"revenue\"]:visible').first().click();
    await expect(page.locator('#analyticsRevenuePane')).toBeVisible();
    await expect(page.locator('#analyticsComparePane')).toBeHidden();
  });

  test('an unfinished year compares only the months finished in both', async ({ page }) => {
    await page.locator('#compareGrain [data-grain="year"]').click();
    await page.locator('#compareHead [data-column="2025"]').click();
    await page.locator('#compareHead [data-column="2026"]').click();
    await expect(page.locator('#compareTitle')).toHaveText('2025 → 2026');
    await expect(page.locator('#compareBasis')).toContainText('Comparing Jan–Apr 2025 with Jan–Apr 2026 only, because 2026 is not finished.');
    await expect(page.locator('#compareChange')).toContainText('+$8,300.00');

    await page.locator('#compareEqual').click();
    await expect(page.locator('#compareBasis')).toHaveText('2026 is not finished, so it counts fewer months.');
    await expect(page.locator('#compareChange')).toContainText('+$20,800.00');
  });

  test('any two columns compare, read from the earlier to the later', async ({ page }) => {
    for (const grain of ['month', 'half', 'quarter']) {
      await page.locator(`#compareGrain [data-grain="${grain}"]`).click();
      await expect(page.locator('#compareHead [aria-pressed="true"]')).toHaveCount(2);
    }
    await page.locator('#compareHead [data-column="2025-Q4"]').click();
    await page.locator('#compareHead [data-column="2025-Q2"]').click();
    await expect(page.locator('#compareTitle')).toHaveText('Q2 2025 → Q4 2025');

    await page.locator('#compareGrain [data-grain="month"]').click();
    await page.locator('#compareHead [data-column="2025-M1"]').click();
    await page.locator('#compareHead [data-column="2026-M5"]').click();
    await expect(page.locator('#compareBasis')).toContainText('no finished month to compare');
  });

  test('company rows and the US filter never show an unrecorded year as zero', async ({ page }) => {
    await page.locator('#compareRows [data-rows="company"]').click();
    const us = page.locator('#compareBody [data-row="US"]');
    await expect(us.locator('td').nth(1)).toHaveText('Not recorded');
    await expect(page.locator('#comparePanel [data-mover="US"]')).toContainText('Not recorded');
    await expect(page.locator('#analyticsNotes')).toContainText('not like for like');

    await page.locator('#analyticsCompany [data-company="overseas"]').click();
    await expect(page.locator('#compareChange')).toContainText('No US revenue recorded for 2025');
    await expect(page.locator('#compareChange')).not.toContainText('%');
    await page.locator('#analyticsCompany [data-company="all"]').click();

    await page.locator('#compareRows [data-rows="customer"]').click();
    await expect(page.locator('#compareBody [data-row="CareFirst Health"]')).toBeVisible();
    await page.locator('#analyticsCurrency [data-currency="EGP"]').click();
    await expect(page.locator('#compareBody [data-row="Delta Medical"]')).toBeVisible();
    await expect(page.locator('#compareBody [data-row="CareFirst Health"]')).toHaveCount(0);
  });

  test('a link to the Compare tab opens it, and the sidebar opens Revenue', async ({ page }) => {
    const url = page.url();
    await openAdminPage(page, 'a-finance-dashboard');
    await openAnalytics(page);
    await expect(page.locator('#analyticsRevenuePane')).toBeVisible();
    await page.goto(url, { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#analyticsComparePane')).toBeVisible({ timeout: 15000 });
  });
});
