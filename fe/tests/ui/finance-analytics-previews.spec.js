import { test, expect } from '@playwright/test';
import { openAdminPage } from './helpers/admin-nav.js';

// H5: card previews on the gallery and the link from Egypt income to the Local profit and loss, on mock data with
// "today" fixed at 5 October 2026 (the last 12 finished months are September 2025 to September 2026).
// Mock mode does not prove permission checks or real figures; the report endpoints' own tests do that.
test.describe('Analytics hub, card previews and the profit and loss link (H5)', () => {
  let errors;

  async function open(page) {
    await page.clock.setFixedTime(new Date('2026-10-05T12:00:00'));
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

  test('pinned reports show their headline figure, the first one highlighted', async ({ page }) => {
    await open(page);
    const stats = page.locator('#analyticsHome .fv-hub-stat');
    await expect(stats).toHaveCount(3);
    await expect(stats.first()).toHaveClass(/fv-card--hero/);
    await expect(stats.first().locator('.fv-hub-stat__title')).toHaveText('Egypt income, Q3', { timeout: 10000 });
    await expect(stats.first().locator('.fv-hub-stat__value')).toContainText('$110,900');
    await stats.first().click();
    await expect(page).toHaveURL(/analytics\/income/);
  });

  test('every report card gets a small chart or none, never a broken one', async ({ page }) => {
    await open(page);
    const income = page.locator('#analyticsHome [data-report="income"] .fv-hub-preview');
    await expect(income.locator('rect')).toHaveCount(12, { timeout: 10000 });
    await expect(page.locator('#analyticsHome [data-report="revenue"] .fv-hub-preview polyline')).toHaveCount(1);
  });

  test('a card that is switched off has no preview slot', async ({ page }) => {
    await open(page);
    await page.locator('#analyticsCustomizeBtn').click();
    await page.locator('[data-enable="compare"]').uncheck();
    await page.keyboard.press('Escape');
    await expect(page.locator('#analyticsHome .fv-hub-card.is-off [data-preview]')).toHaveCount(0);
  });

  test('the income report opens the Local profit and loss for its period and currency', async ({ page }) => {
    await open(page);
    await page.locator('#analyticsHome [data-report="income"]').click();
    await expect(page.locator('#incomeCards .fv-card').first()).toBeVisible({ timeout: 10000 });
    await page.locator('#incomePnlLink').click();
    await expect(page).toHaveURL(/reports\/profit-and-loss/);
    await expect(page.locator('#reportShellDateFrom')).toHaveValue('2026-07-01');
    await expect(page.locator('#reportShellDateTo')).toHaveValue('2026-09-30');
    await expect(page.locator('#reportShellCurrency')).toHaveValue('USD');
  });
});

test.describe('Analytics, search keys and phone width', () => {
  async function open(page) {
    await page.clock.setFixedTime(new Date('2026-10-05T12:00:00'));
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await page.evaluate(() => localStorage.removeItem('hrflow.analytics.hub.v1'));
    await openAdminPage(page, 'a-finance-analytics');
    await expect(page.locator('#analyticsHome')).toBeVisible();
  }

  test('Ctrl K opens only the report search and Escape closes it', async ({ page }) => {
    await open(page);
    await page.keyboard.press('Control+k');
    await expect(page.locator('#analyticsSearchModal')).toHaveClass(/active/);
    await expect(page.locator('#commandPaletteInput')).toBeHidden();
    await page.keyboard.press('Escape');
    await expect(page.locator('#analyticsSearchModal')).not.toHaveClass(/active/);
  });

  test('on a phone the Egypt income page is no wider than the screen', async ({ page }) => {
    await open(page);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.locator('#analyticsHome [data-report="income"]').click();
    await expect(page.locator('#incomeCards .fv-card').first()).toBeVisible({ timeout: 10000 });
    const over = await page.evaluate(() => [...document.querySelectorAll('#analyticsReport, #analyticsReport .fv-card, #analyticsReport .fv-an-toolbar')]
      .filter((el) => el.offsetParent && el.getBoundingClientRect().right > window.innerWidth + 1).map((el) => el.id || el.className));
    expect(over).toEqual([]);
  });
});
