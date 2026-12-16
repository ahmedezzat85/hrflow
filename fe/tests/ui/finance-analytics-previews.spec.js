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

  test('the Egypt income card shows one currency, a chart and the 12 month figure', async ({ page }) => {
    await open(page);
    const slot = page.locator('#analyticsHome [data-report="income"] .fv-hub-preview');
    await expect(slot.locator('svg.fv-hub-spark')).toBeVisible({ timeout: 10000 });
    await expect(slot.locator('rect')).toHaveCount(12);
    await expect(slot.locator('.fv-hub-preview__cap')).toHaveText('USD in, last 12 months');
    await expect(slot.locator('.fv-hub-preview__fig')).toContainText('$');
  });

  test('every report card gets a preview or none, never a broken one', async ({ page }) => {
    await open(page);
    for (const id of ['income', 'revenue', 'compare', 'performance', 'commissions']) {
      const slot = page.locator(`#analyticsHome [data-report="${id}"] .fv-hub-preview`);
      await expect(slot.locator('.fv-hub-preview__wait')).toHaveCount(0, { timeout: 10000 });
      const shown = await slot.evaluate((el) => !el.classList.contains('is-empty'));
      if (shown) await expect(slot.locator('svg.fv-hub-spark')).toBeVisible();
    }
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
