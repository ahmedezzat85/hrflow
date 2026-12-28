import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

// The Analytics home page and the link from Egypt income to the Local profit and loss, on mock data with
// "today" fixed at 5 October 2026 (the last 12 finished months are September 2025 to September 2026).
// Mock mode does not prove permission checks or real figures; the report endpoints' own tests do that.
test.describe('Analytics home and the profit and loss link', () => {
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

  const card = (page, kind) => page.locator(`#analyticsHomeCards [data-card="${kind}"]`);

  test('each pinned report answers in one sentence, with its chart', async ({ page }) => {
    await open(page);
    await expect(card(page, 'income').locator('.fv-home-card__headline')).toHaveText('Money in was $110,900 in Q3 2026, up 26% on Q2 2026.', { timeout: 10000 });
    await expect(card(page, 'income').locator('.fv-an-month')).toHaveCount(10);
    await expect(card(page, 'running').locator('.fv-home-card__headline')).toContainText('2025');
    await expect(card(page, 'running').locator('.fv-home-line__now')).toHaveCount(1);
    await expect(card(page, 'revenue').locator('.fv-home-card__headline')).toContainText('Revenue was');
    await card(page, 'income').locator('[data-open="income"]').click();
    await expect(page).toHaveURL(/analytics\/income/);
  });

  test('the period and currency chosen on the home page follow into a report and back', async ({ page }) => {
    await open(page);
    await page.locator('#homeGrain [data-grain="month"]').click();
    await page.locator('#homeCurrency [data-currency="EGP"]').click();
    await expect(card(page, 'income').locator('.fv-home-card__headline')).toContainText('EGP');
    await page.locator('#analyticsRail [data-report="income"]').click();
    await expect(page.locator('#incomeGrain [data-grain="month"]')).toHaveAttribute('aria-pressed', 'true');
    await expect(page.locator('#incomeCurrency [data-currency="EGP"]')).toHaveAttribute('aria-pressed', 'true');
    await page.locator('#incomeGrain [data-grain="year"]').click();
    await page.locator('#analyticsRailHome').click();
    await expect(page.locator('#homeGrain [data-grain="year"]')).toHaveAttribute('aria-pressed', 'true');
    await expect(page.locator('#homeCurrency [data-currency="EGP"]')).toHaveAttribute('aria-pressed', 'true');
  });

  test('what needs attention links to where it is dealt with', async ({ page }) => {
    await open(page);
    await expect(page.locator('#analyticsAttention [data-todo="overdue"]')).toContainText('$45,000');
    await page.locator('#analyticsAttention [data-todo="review"]').click();
    await expect(page.locator('#analyticsReportTitle')).toContainText('Egypt income');
    await expect(page.locator('#incomeTransactions')).toBeVisible();
  });

  test('the income report opens the Local profit and loss for its period and currency', async ({ page }) => {
    await open(page);
    await page.locator('#analyticsRail [data-report="income"]').click();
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
    await page.locator('#admin-app .hamburger').click();
    await page.locator('#analyticsRail [data-report="income"]').click();
    await expect(page.locator('#incomeCards .fv-card').first()).toBeVisible({ timeout: 10000 });
    const over = await page.evaluate(() => [...document.querySelectorAll('#analyticsReport, #analyticsReport .fv-card, #analyticsReport .fv-an-toolbar')]
      .filter((el) => el.offsetParent && el.getBoundingClientRect().right > window.innerWidth + 1).map((el) => el.id || el.className));
    expect(over).toEqual([]);
  });
});
