import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

// The bill form's legal entities and its default come from /api/finance/company-defaults (audit 2026-11, M-9),
// not from literals scattered through the script.
test.describe('Bill form legal entity', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await openAdminPage(page, 'a-finance-bills');
  });

  test('a new bill starts on the configured entity and lists every entity', async ({ page }) => {
    await page.evaluate(() => {
      const orig = FinanceApi.getCompanyDefaults;
      FinanceApi.getCompanyDefaults = async () => ({
        ...(await orig.call(FinanceApi)),
        legal_entities: [
          { value: 'Voyance Health Inc', label: 'Voyance Health Inc (US)' },
          { value: 'Voyance Egypt LLC', label: 'Voyance Egypt LLC (EG)' },
          { value: 'Test Entity GmbH', label: 'Test Entity GmbH (DE)' },
        ],
        default_bill_legal_entity: 'Voyance Egypt LLC',
      });
    });
    await page.evaluate(() => openAddBillModal());
    const sel = page.locator('#billLegalEntity');
    await expect(sel.locator('option')).toHaveCount(3);
    await expect(sel).toHaveValue('Voyance Egypt LLC');
    await expect(sel.locator('option[value="Test Entity GmbH"]')).toHaveText('Test Entity GmbH (DE)');
    await page.evaluate(() => typeof closeBillModal === 'function' && closeBillModal());
  });
});
