import { test, expect } from './helpers/test.js';
import { openAdminPage } from './helpers/admin-nav.js';

// BIL-8: the invoice form's Customer field searches by name, legal name or tax number (Arabic too),
// puts recently invoiced customers first and works with the keyboard alone. All names are made up.
const EXTRA = [
  { id: 801, name: 'مستشفى النور التخصصي', legal_name: 'شركة النور للخدمات الطبية', tax_id: '201-774-365', is_active: true, default_currency: 'EGP' },
  { id: 802, name: 'أشعة الإسكندرية', legal_name: '', tax_id: '512-083-649', is_active: true, default_currency: 'EGP' },
  { id: 803, name: 'Archived Scan Co', legal_name: '', tax_id: '900-000-001', is_active: false, default_currency: 'USD' },
];

test.describe('BIL-8 — choose a customer quickly', () => {
  let field;
  let options;

  test.beforeEach(async ({ page }) => {
    page.on('pageerror', (err) => console.error('BROWSER ERROR:', err));
    await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 15000 });
    await openAdminPage(page, 'a-finance-invoices');
    await expect(page.locator('#financeInvoicesTableBody tr').first()).toBeVisible();
    await page.evaluate((extra) => {
      localStorage.removeItem('hrflow_invoice_draft');
      FinanceMockState.customers.push(...extra);
    }, EXTRA);
    await page.click('#financeNewInvoiceBtn');
    await expect(page.locator('#invoiceModal')).toBeVisible();
    field = page.getByRole('combobox', { name: /^Customer/ });
    options = page.locator('.hv-ss__list [role="option"]');
    await expect(page.locator('#invoiceCustomerId option[value="801"]')).toBeAttached();
  });

  test('recently invoiced customers come first, then the rest by name; inactive ones are left out', async ({ page }) => {
    await field.click();
    await expect(page.locator('.hv-ss__group')).toHaveText(['Recently invoiced', 'Other customers']);
    const expected = await page.evaluate(async () => {
      const list = await FinanceApi.getCustomers({ is_active: true });
      const byName = (a, b) => a.name.localeCompare(b.name);
      const recent = list.filter((c) => c.last_invoiced_on)
        .sort((a, b) => b.last_invoiced_on.localeCompare(a.last_invoiced_on) || byName(a, b));
      return { recent: recent.length, names: [...recent, ...list.filter((c) => !c.last_invoiced_on).sort(byName)].map((c) => c.name) };
    });
    expect(expected.recent).toBeGreaterThan(0);
    await expect(page.locator('.hv-ss__list .hv-ss__name')).toHaveText(expected.names);
    await expect(options.first().locator('.hv-ss__meta')).toContainText('Invoiced');
    await expect(options.filter({ hasText: 'Archived Scan Co' })).toHaveCount(0);
  });

  test('a list that arrives late keeps what was typed, and says it is loading meanwhile', async ({ page }) => {
    await page.click('#invoiceModal .modal-close');
    await page.evaluate(() => {
      const real = FinanceApi.getCustomers.bind(FinanceApi);
      FinanceApi.getCustomers = async (p) => { await new Promise((r) => { window.releaseCustomers = r; }); return real(p); };
    });
    await page.click('#financeNewInvoiceBtn');
    await page.evaluate(() => { document.getElementById('invoiceCustomerId').innerHTML = '<option value=""></option>'; });
    await field.fill('cres');
    await expect(page.locator('.hv-ss__empty')).toHaveText('Loading…');
    await page.evaluate(() => {
      FinanceMockState.customers.push({ id: 950, name: 'Blue Crescent Imaging', is_active: true });
      window.releaseCustomers();
    });
    await expect(options).toContainText('Never invoiced');
    await expect(field).toHaveValue('cres');
    await expect(options.locator('u')).toHaveText('Cres');
  });

  test('matches part of the name, the legal name and the tax number', async () => {
    await field.fill('care reg');
    await expect(options).toHaveCount(1);
    await expect(options).toContainText('CareFirst Health');

    await field.fill('equipment');
    await expect(options).toContainText('Delta Medical');

    await field.fill('77889900');
    await expect(options).toHaveCount(1);
    await expect(options).toContainText('CareFirst Health');
  });

  test('Arabic spelling variants and Arabic digits match', async () => {
    await field.fill('الاسكندريه');
    await expect(options).toHaveCount(1);
    await expect(options).toContainText('أشعة الإسكندرية');

    await field.fill('للخدمات');
    await expect(options).toContainText('مستشفى النور التخصصي');

    await field.fill('٢٠١٧٧٤');
    await expect(options).toHaveCount(1);
    await expect(options).toContainText('مستشفى النور التخصصي');
  });

  test('the whole choice works from the keyboard', async ({ page }) => {
    await field.focus();
    await page.keyboard.type('مستشفي');
    await page.keyboard.press('Enter');
    await expect(field).toHaveValue('مستشفى النور التخصصي');
    await expect(page.locator('#invoiceCustomerId')).toHaveValue('801');
    await expect(page.locator('#invoiceCurrency')).toHaveValue('EGP');
    await expect(page.locator('#invoiceNumber')).toBeFocused();

    await field.focus();
    await page.keyboard.press('ArrowDown');
    await page.keyboard.press('ArrowDown');
    await expect(options.locator('.hv-ss__name').first()).toBeVisible();
    const second = await page.locator('.hv-ss__item.is-active').getAttribute('data-value');
    await page.keyboard.press('Enter');
    await expect(page.locator('#invoiceCustomerId')).toHaveValue(second);
  });

  test('Escape closes only the list, and leaving keeps the last choice', async ({ page }) => {
    await field.fill('echo');
    await page.keyboard.press('Enter');
    await field.fill('zzz');
    await expect(page.locator('.hv-ss__empty')).toContainText('No customer matches');
    await page.keyboard.press('Escape');
    await expect(page.locator('.hv-ss__list')).toHaveCount(0);
    await expect(page.locator('#invoiceModal')).toBeVisible();
    await expect(field).toHaveValue('Echo Clinics');

    await field.fill('zzz');
    await page.keyboard.press('Tab');
    await expect(field).toHaveValue('Echo Clinics');

    await field.fill('care reg'); // CareFirst's legal name; 'care' alone also matches others
    await page.keyboard.press('Tab');
    await expect(field).toHaveValue('CareFirst Health');

    await field.fill('delta medical');
    await page.locator('#invoiceNotes').click();
    await expect(field).toHaveValue('Delta Medical');

    await field.fill('');
    await page.keyboard.press('Tab');
    await expect(page.locator('#invoiceCustomerId')).toHaveValue('');
  });

  test('saving without a customer marks the field, and markup in a name stays text', async ({ page }) => {
    await page.click('#invoiceModalSaveBtn');
    await expect(field).toHaveAttribute('aria-invalid', 'true');

    await page.evaluate(async () => {
      FinanceMockState.customers.push({ id: 900, name: '<img src=x onerror="window.__xss=1">Evil', is_active: true });
      await _populateInvoiceCustomerDropdown();
    });
    await field.fill('evil');
    await expect(options).toContainText('<img src=x');
    await expect(page.locator('.hv-ss__list img')).toHaveCount(0);
    expect(await page.evaluate(() => window.__xss)).toBeUndefined();
  });

  test('an old draft whose customer is now inactive still shows it, without offering it', async ({ page }) => {
    await page.click('#invoiceModal .modal-close');
    const inv = await page.evaluate(() => {
      const draft = FinanceMockState.invoices.find((i) => i.status === 'draft');
      FinanceMockState.customers.find((c) => c.id === draft.customer_id).is_active = false;
      return draft;
    });
    await page.evaluate((id) => openEditInvoiceModal(id), inv.id);
    await expect(page.locator('#invoiceModal')).toBeVisible();
    await expect(field).toHaveValue(inv.customer_name);
    await expect(page.locator('#invoiceCustomerId')).toHaveValue(String(inv.customer_id));

    await field.click();
    await expect(options.first()).toBeVisible();
    await expect(options.filter({ hasText: inv.customer_name })).toHaveCount(0);
  });

  test('an issued invoice shows its customer, locked', async ({ page }) => {
    await page.click('#invoiceModal .modal-close');
    const inv = await page.evaluate(() => FinanceMockState.invoices.find((i) => i.status === 'sent'));
    await page.evaluate((id) => openEditInvoiceModal(id), inv.id);
    await expect(page.locator('#invoiceModal')).toBeVisible();
    await expect(field).toHaveValue(inv.customer_name);
    await expect(field).toBeDisabled();
  });
});
