import { test, expect } from '@playwright/test';
import { openAdminPage } from './helpers/admin-nav.js';

// "Today" is fixed at 25 August 2026. Mock commissions: Sarah USD 10,000 (60% Cloud, 40% VoyanceX) and
// EGP 200,000 in Q3 2026, Omar USD 4,000 in July. Mock mode does not prove the backend's split or permissions.
test.describe('Analytics page, Sales performance (D-068)', () => {
  let errors;

  async function open(page) {
    await page.clock.setFixedTime(new Date('2026-08-25T12:00:00'));
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await openAdminPage(page, 'a-finance-analytics');
    await page.locator('#analyticsTabs [data-analytics-tab="performance"]').click();
    await expect(page.locator('#salesBody tr').first()).toBeVisible({ timeout: 10000 });
  }

  const row = (page, name) => page.locator(`#salesBody tr[data-row="${name}"]`);

  test.beforeEach(({ page }) => {
    errors = [];
    page.on('pageerror', (err) => errors.push(err.message));
  });

  test.afterEach(() => expect(errors).toEqual([]));

  test('the team is ranked and the figures tie to the commission rows', async ({ page }) => {
    await open(page);
    await expect(page).toHaveURL(/analytics\/performance/);
    await expect(page.locator('#analyticsFilters')).toBeHidden();
    // opens on the latest finished quarter, which has nothing
    await expect(page.locator('#salesPeriod')).toHaveValue('2026-Q2');
    await expect(page.locator('#salesCardCollected')).toContainText('$0.00');

    await page.locator('#salesPeriod').selectOption('2026-Q3');
    await expect(page.locator('#salesNote')).toContainText('not finished');
    await expect(page.locator('#salesCardCollected')).toContainText('$14,000.00');
    await expect(page.locator('#salesCardCommission')).toContainText('$600.00');
    await expect(page.locator('#salesCardTop')).toContainText('Sarah Connor');
    await expect(page.locator('#salesBody tr').first()).toContainText('Sarah Connor');
    await expect(row(page, 'Sarah Connor')).toContainText('71.4%');
    await expect(row(page, 'Omar Khaled')).toContainText('$4,000.00');
    await expect(page.locator('#salesFoot')).toContainText('$14,000.00');
    await expect(page.locator('#salesProducts [data-product="HRFlow Cloud"]')).toContainText('$6,000.00');
    await expect(page.locator('#salesTrend [data-quarter="2026-Q3"]')).toHaveAttribute('aria-label', /14,000\.00/);

    // one currency at a time
    await page.locator('#salesCurrency [data-currency="EGP"]').click();
    await expect(page.locator('#salesCardCollected')).toContainText('200,000.00');
    await expect(page.locator('#salesCardCommission')).toContainText('6,000.00');
  });

  test('one salesperson: share, customers, change and the link to their commissions', async ({ page }) => {
    await open(page);
    await page.locator('#salesPeriod').selectOption('2026-Q3');
    await row(page, 'Omar Khaled').locator('[data-open-rep]').click();
    await expect(page.locator('#salesTeam [data-rep="2"]')).toHaveAttribute('aria-pressed', 'true');
    await expect(page.locator('#salesCardShare')).toContainText('28.6%');
    await expect(row(page, 'Delta Imaging')).toContainText('$100.00');
    await expect(page.locator('#salesBody tr')).toHaveCount(1);

    await page.locator('#salesOpenCommissions').click();
    await expect(page).toHaveURL(/analytics\/commissions/);
    await expect(page.locator('#commissionRep')).toHaveValue('2');
    await expect(page.locator('#commissionRows tr')).toHaveCount(1);

    await page.locator('#analyticsTabs [data-analytics-tab="performance"]').click();
    await page.locator('#salesTeam [data-rep=""]').click();
    await expect(page.locator('#salesCardTop')).toBeVisible();
    await expect(page.locator('#salesOpenCommissions')).toBeHidden();
  });
});
