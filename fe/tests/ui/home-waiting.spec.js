import { test, expect } from './helpers/test.js';

// SIGN-6e: what waits on each HRFlow home card (docs/platform/m2-story-plans.md; round-0 Main and HomeDown mocks).
// The server counts (be/tests/test_home_waiting.py checks who gets which count); here GET /api/home/waiting answers
// as the server would for each person, and the page only shows it. Made-up people; nothing leaves the test browser.

const SUPPORT = 'https://support.demo.localhost';
const HRFLOW = { id: 'hrflow', name: 'HRFlow', url: null };
const DESK = { id: 'desk', name: 'Support Desk', url: `${SUPPORT}/desk/` };
const CONTRACTS = { id: 'contracts', name: 'Contracts', url: `${SUPPORT}/contracts/` };

const person = (areas, extra = {}) => ({
  portal: 'admin', roles: ['Made-up role'], employee_id: null, name: 'Hany Nasser',
  permissions: ['finance.report.read', 'desk.ticket.read'], app_links: [],
  apps: [HRFLOW, CONTRACTS, DESK], hrflow_areas: areas, landing: 'home', ...extra,
});

const ok = (...items) => ({ state: 'ok', items: items.map(([id, count]) => ({ id, count })) });

// Answers /api/auth/me with the session and /api/home/waiting with the given answers in turn (the last one repeats);
// a path in `data` gets that body; every other call gets an empty list. Returns the waiting calls seen, with every
// path asked for in waits.paths.
async function serve(page, session, answers, data = {}) {
  const waits = [];
  Object.defineProperty(waits, 'paths', { value: [] });  // not enumerable: waits still equals ['GET', ...]
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url());
    waits.paths.push(url.pathname);
    if (url.pathname in data) {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(data[url.pathname]) });
      return;
    }
    if (url.pathname === '/api/auth/me') {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(session) });
      return;
    }
    if (url.pathname === '/api/home/waiting') {
      const a = answers[Math.min(waits.length, answers.length - 1)];
      waits.push(route.request().method());
      if (a.hold) await a.hold;
      await route.fulfill({ status: a.status || 200, contentType: 'application/json', body: JSON.stringify(a.body || {}) });
      return;
    }
    await route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
  });
  await page.route(`${SUPPORT}/**`, (route) => route.fulfill({ status: 200, contentType: 'text/html', body: '<h1>Support app</h1>' }));
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#home-screen')).toBeVisible({ timeout: 15000 });
  return waits;
}

const waitOf = (page, area) => page.locator(`#homeCards [data-waiting="${area}"]`);
const linesOf = (page, area) => waitOf(page, area).locator('.home-wait__item');

function collectErrors(page) {
  const errors = [];
  page.on('pageerror', (err) => errors.push(String(err)));
  page.on('console', (msg) => { if (msg.type() === 'error' && !msg.location().url.includes('favicon')) errors.push(msg.text()); });
  return errors;
}

// Each suggested HRFlow role and what the server counts for it.
const ROLES = [
  ['Finance approver', ['finance'], { finance: ok(['bills_to_approve', 2], ['payment_details_to_verify', 1]) },
    { finance: ['2 bills to approve', '1 vendor payment detail to verify'] }],
  ['Payroll checker', ['payroll'], { payroll: ok(['payroll_runs_to_approve', 1]) }, { payroll: ['1 payroll run to approve'] }],
  ['HR approver', ['hr'], { hr: ok(['requests_to_approve', 3]) }, { hr: ['3 requests to approve'] }],
  ['System administrator', ['system'], { system: ok() }, { system: [] }],
  ['Owner', ['finance', 'hr', 'payroll', 'system'],
    { finance: ok(), payroll: ok(['payroll_runs_to_approve', 1]), hr: ok(['requests_to_approve', 1]), system: ok() },
    { finance: [], payroll: ['1 payroll run to approve'], hr: ['1 request to approve'], system: [] }],
];

for (const [role, areas, cards, expected] of ROLES) {
  test(`${role}: each HRFlow card shows what waits, or that nothing is waiting`, async ({ page }) => {
    const errors = collectErrors(page);
    const waits = await serve(page, person(areas), [{ body: { cards } }]);
    for (const [area, lines] of Object.entries(expected)) {
      await expect(waitOf(page, area)).toHaveAttribute('data-state', lines.length ? 'waiting' : 'none');
      if (lines.length) await expect(linesOf(page, area).locator('.home-wait__label')).toHaveText(lines);
      else await expect(waitOf(page, area)).toHaveText('Nothing is waiting for you');
    }
    // Contracts and Support Desk show no count yet.
    await expect(page.locator('#homeCards [data-card="contracts"] .home-wait')).toHaveCount(0);
    await expect(page.locator('#homeCards [data-card="desk"] .home-wait')).toHaveCount(0);
    expect(waits).toEqual(['GET']);
    expect(errors).toEqual([]);
  });
}

test('A person who approves nothing (403) sees "Nothing is waiting for you" on every HRFlow card', async ({ page }) => {
  await serve(page, person(['finance', 'system']), [{ status: 403, body: { detail: 'Permission denied' } }]);
  for (const area of ['finance', 'system']) {
    await expect(waitOf(page, area)).toHaveAttribute('data-state', 'none');
    await expect(waitOf(page, area)).toHaveText('Nothing is waiting for you');
  }
  await expect(page.locator('.toast')).toHaveCount(0);
});

test('Lines the page does not know, or with no count, are not shown', async ({ page }) => {
  await serve(page, person(['hr']), [{ body: { cards: { hr: { state: 'ok', items: [
    { id: 'made_up_count', count: 4 }, { id: 'requests_to_approve', count: 0 },
  ] } } } }]);
  await expect(waitOf(page, 'hr')).toHaveAttribute('data-state', 'none');
  await expect(waitOf(page, 'hr')).toHaveText('Nothing is waiting for you');
});

test('A malformed or missing card cannot be checked; its well-formed siblings still show', async ({ page }) => {
  const errors = collectErrors(page);
  await serve(page, person(['finance', 'hr', 'payroll', 'system']), [{ body: { cards: {
    finance: ok(['bills_to_approve', 2]),
    hr: { state: 'ok', items: [null, { id: 'requests_to_approve', count: '<b>2</b>' }] },
    payroll: null,
    // system is missing: the server always answers every card shown
  } } }]);
  await expect(linesOf(page, 'finance').locator('.home-wait__label')).toHaveText(['2 bills to approve']);
  await expect(waitOf(page, 'finance')).toHaveAttribute('data-state', 'waiting');
  for (const area of ['hr', 'payroll', 'system']) {
    await expect(waitOf(page, area)).toHaveAttribute('data-state', 'failed');
    await expect(waitOf(page, area).locator('.home-wait__badge')).toHaveText('Cannot be checked');
    await expect(waitOf(page, area)).not.toContainText('Nothing is waiting');
  }
  expect(errors).toEqual([]);
});

test('One count that fails: that card cannot be checked, the others still show, and Try again asks again', async ({ page }) => {
  const errors = collectErrors(page);
  const first = { cards: { finance: { state: 'failed', items: [{ id: 'payment_details_to_verify', count: 1 }] },
    payroll: ok(['payroll_runs_to_approve', 1]), hr: ok(['requests_to_approve', 3]) } };
  let release;
  const held = new Promise((resolve) => { release = resolve; });
  const second = { hold: held, body: { cards: { ...first.cards, finance: ok(['bills_to_approve', 1], ['payment_details_to_verify', 1]) } } };
  const waits = await serve(page, person(['finance', 'hr', 'payroll']), [{ body: first }, second]);

  const finance = waitOf(page, 'finance');
  await expect(finance).toHaveAttribute('data-state', 'failed');
  await expect(finance.locator('.home-wait__badge')).toHaveText('Cannot be checked');
  await expect(finance.locator('.home-wait__text')).toHaveText('HRFlow could not count this just now. There may be work waiting.');
  await expect(finance.locator('.home-wait__label')).toHaveText(['1 vendor payment detail to verify']);  // what did count
  await expect(linesOf(page, 'payroll').locator('.home-wait__label')).toHaveText(['1 payroll run to approve']);
  await expect(linesOf(page, 'hr').locator('.home-wait__label')).toHaveText(['3 requests to approve']);

  await finance.getByRole('button', { name: 'Try again' }).click();
  await expect(finance).toHaveAttribute('data-state', 'loading');
  await expect(finance).toHaveText('Checking what is waiting...');
  release();
  await expect(finance).toHaveAttribute('data-state', 'waiting');
  await expect(finance.locator('.home-wait__label')).toHaveText(['1 bill to approve', '1 vendor payment detail to verify']);
  await expect(finance).toBeFocused();  // focus stays on the card whose Try again was pressed
  expect(waits).toEqual(['GET', 'GET']);
  expect(errors).toEqual([]);
});

for (const [why, answer] of [['the server fails', { status: 500, body: { detail: 'made-up failure' } }],
  ['the answer is not the expected shape', { body: [] }], ['the cards are empty', { body: { cards: {} } }],
  ['the cards are a list', { body: { cards: [] } }], ['the cards are missing', { body: {} }]]) {
  test(`When ${why}, every HRFlow card cannot be checked and the app cards are unchanged`, async ({ page }) => {
    await serve(page, person(['finance', 'payroll']), [answer]);
    for (const area of ['finance', 'payroll']) {
      await expect(waitOf(page, area)).toHaveAttribute('data-state', 'failed');
      await expect(waitOf(page, area).getByRole('button', { name: 'Try again' })).toBeVisible();
    }
    await expect(page.locator('#homeCards a[data-app="desk"]')).toHaveAttribute('href', `${SUPPORT}/desk/`);
  });
}

test('A line opens its HRFlow page, and Home asks again when it opens next', async ({ page }) => {
  const waits = await serve(page, person(['payroll'], { permissions: ['finance.payroll.read', 'finance.payroll.approve'] }),
    [{ body: { cards: { payroll: ok(['payroll_runs_to_approve', 1]) } } }]);
  const line = linesOf(page, 'payroll');
  await expect(line).toHaveAttribute('href', '#/payroll/payroll-runs');
  await line.click();
  await expect(page.locator('#home-screen')).toBeHidden({ timeout: 15000 });
  await expect(page).toHaveURL(/#\/payroll\/payroll-runs/);
  await expect(page.locator('#a-finance-payroll')).toHaveClass(/active/, { timeout: 15000 });
  await page.goBack();
  await expect(page.locator('#home-screen')).toBeVisible();
  await expect.poll(() => waits.length).toBe(2);
  await expect(linesOf(page, 'payroll')).toHaveCount(1);
});

test('A vendor payment verifier opens the Vendors tab from Home, and no bills are asked for', async ({ page }) => {
  const errors = collectErrors(page);
  const waits = await serve(page, person(['finance'], { permissions: ['finance.vendor.read', 'finance.vendor_payment.verify'] }),
    [{ body: { cards: { finance: ok(['payment_details_to_verify', 1]) } } }],
    { '/api/finance/vendors': [{ id: 7, name: 'Made-up Supplies', is_active: true }] });
  const line = linesOf(page, 'finance');
  await expect(line).toHaveAttribute('href', '#/finance/bills/vendors');
  await line.click();
  await expect(page.locator('#home-screen')).toBeHidden({ timeout: 15000 });
  await expect(page.locator('#a-finance-bills')).toHaveClass(/active/, { timeout: 15000 });
  await expect(page.locator('#tabFinanceVendors')).toHaveClass(/active/);
  await expect(page.locator('#financeVendorsContainer')).toBeVisible();
  await expect(page.locator('#financeVendorsTableBody')).toContainText('Made-up Supplies');
  expect(waits.paths.filter((p) => p.startsWith('/api/finance/bills'))).toEqual([]);
  expect(errors).toEqual([]);
});

test('Both Finance lines, one after the other, each open their own tab of the Bills page', async ({ page }) => {
  const errors = collectErrors(page);
  const waits = await serve(page, person(['finance'], { permissions: ['finance.report.read', 'finance.bill.approve',
    'finance.vendor.read', 'finance.vendor_payment.verify'] }),
    [{ body: { cards: { finance: ok(['bills_to_approve', 1], ['payment_details_to_verify', 1]) } } }],
    { '/api/finance/vendors': [{ id: 7, name: 'Made-up Supplies', is_active: true }] });
  const vendorsTab = page.locator('#tabFinanceVendors');
  const billsTab = page.locator('#tabFinanceBills');

  await linesOf(page, 'finance').filter({ hasText: 'vendor payment detail' }).click();
  await expect(page.locator('#a-finance-bills')).toHaveClass(/active/, { timeout: 15000 });
  await expect(vendorsTab).toHaveClass(/active/);
  await expect(page.locator('#financeVendorsContainer')).toBeVisible();
  await page.goBack();
  await expect(page.locator('#home-screen')).toBeVisible();

  const billsAsked = waits.paths.filter((p) => p.startsWith('/api/finance/bills')).length;
  const line = linesOf(page, 'finance').filter({ hasText: 'bill to approve' });
  await expect(line).toHaveAttribute('href', '#/finance/bills/bills');
  await line.click();
  await expect(page.locator('#a-finance-bills')).toHaveClass(/active/, { timeout: 15000 });
  await expect(billsTab).toHaveClass(/active/);
  await expect(vendorsTab).not.toHaveClass(/active/);
  await expect(page.locator('#financeBillsContainer')).toBeVisible();
  await expect(page.locator('#financeVendorsContainer')).toBeHidden();
  await expect.poll(() => waits.paths.filter((p) => p.startsWith('/api/finance/bills')).length).toBeGreaterThan(billsAsked);

  await page.goBack();
  await expect(page.locator('#home-screen')).toBeVisible();
  await linesOf(page, 'finance').filter({ hasText: 'vendor payment detail' }).click();
  await expect(vendorsTab).toHaveClass(/active/, { timeout: 15000 });
  await expect(page.locator('#financeBillsContainer')).toBeHidden();
  expect(errors).toEqual([]);
});

test('Without Home (today\'s portal landing), a #/finance/bills/vendors address opens the Bills page as today', async ({ page }) => {
  const paths = [];
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url());
    paths.push(url.pathname);
    const body = url.pathname === '/api/auth/me'
      ? person(['finance'], { landing: 'portal', apps: [], hrflow_areas: [], permissions: ['finance.report.read',
        'finance.bill.read', 'finance.vendor.read', 'finance.vendor_payment.verify'] })
      : [];
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
  });
  await page.goto('/#/finance/bills/vendors', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#a-finance-bills')).toHaveClass(/active/, { timeout: 15000 });
  await expect(page.locator('#tabFinanceBills')).toHaveClass(/active/);
  await expect(page.locator('#tabFinanceVendors')).not.toHaveClass(/active/);
  await expect.poll(() => paths.filter((p) => p.startsWith('/api/finance/bills')).length).toBeGreaterThan(0);
  expect(paths).not.toContain('/api/home/waiting');
});

test('An external request approver sees the pending requests from Home, without other HR calls', async ({ page }) => {
  const errors = collectErrors(page);
  const waits = await serve(page, person(['hr'], { permissions: ['hr.request.read', 'hr.request.write'] }),
    [{ body: { cards: { hr: ok(['requests_to_approve', 2]) } } }],
    { '/api/requests': [
      { id: 501, employee_name: 'Mona Farid', type: 'Vacation', date: '2026-12-20', status: 'Pending', details: 'Made-up trip' },
      { id: 502, employee_name: 'Karim Adel', type: 'Sick Leave', date: '2026-12-21', status: 'Pending', details: 'Made-up' },
    ] });
  await linesOf(page, 'hr').click();
  await expect(page.locator('#home-screen')).toBeHidden({ timeout: 15000 });
  await expect(page.locator('#a-requests')).toHaveClass(/active/, { timeout: 15000 });
  await expect(page.locator('#requestsTableBody tr')).toHaveCount(2);
  await expect(page.locator('#requestsTableBody')).toContainText('Mona Farid');
  await expect(page.locator('#requestsTableBody')).toContainText('Karim Adel');
  // Approving reloads the request list only.
  const asked = waits.paths.filter((p) => p === '/api/requests').length;
  await page.locator('#requestsTableBody tr').first().getByRole('button', { name: /Approve/ }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Approve request' }).click();
  await expect.poll(() => waits.paths.filter((p) => p === '/api/requests').length).toBe(asked + 1);
  expect(waits.paths.filter((p) => /^\/api\/requests\/50[12]\/action$/.test(p))).toHaveLength(1);
  const hr = waits.paths.filter((p) => p !== '/api/requests' && /^\/api\/(employees|insurance|salary|claims|vacation)/.test(p));
  expect(hr).toEqual([]);
  expect(errors).toEqual([]);
});

test('A person with apps only, or with the link off, is not asked for counts', async ({ page }) => {
  const waits = [];
  await page.route('**/api/home/waiting', (route) => { waits.push(1); route.fulfill({ status: 404, body: '{}' }); });
  await page.goto('/?mock=home2', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#homeCards .home-card')).toHaveCount(2, { timeout: 10000 });
  await expect(page.locator('#homeCards .home-wait')).toHaveCount(0);
  await page.goto('/?mock=home0', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#homeEmpty')).toBeVisible({ timeout: 10000 });
  expect(waits).toEqual([]);
});

test('Mock: home3 shows the drawn counts; home3down has a Payroll card that cannot be checked', async ({ page }) => {
  await page.goto('/?mock=home3', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#home-screen')).toBeVisible({ timeout: 10000 });
  await expect(linesOf(page, 'payroll').locator('.home-wait__label')).toHaveText(['1 payroll run to approve']);
  await expect(linesOf(page, 'hr').locator('.home-wait__label')).toHaveText(['3 requests to approve']);
  await expect(waitOf(page, 'finance')).toHaveText('Nothing is waiting for you');
  await expect(waitOf(page, 'system')).toHaveText('Nothing is waiting for you');
  await page.goto('/?mock=home3down', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#home-screen')).toBeVisible({ timeout: 10000 });
  await expect(waitOf(page, 'payroll')).toHaveAttribute('data-state', 'failed');
  await expect(linesOf(page, 'hr')).toHaveCount(1);
});

test('Keyboard: the card link, each line and Try again are reached in order', async ({ page }) => {
  await page.goto('/?mock=home3down', { waitUntil: 'domcontentloaded' });
  await expect(waitOf(page, 'payroll')).toHaveAttribute('data-state', 'failed', { timeout: 10000 });
  await page.locator('#homeCards a[data-app="payroll"]').focus();
  await page.keyboard.press('Tab');
  await expect(waitOf(page, 'payroll').getByRole('button', { name: 'Try again' })).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(page.locator('#homeCards a[data-app="hr"]')).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(linesOf(page, 'hr')).toBeFocused();
});

// WCAG contrast of the text on its own background, for each kind of line, in light and dark.
function contrastOf(fg, bg) {
  const lum = ([r, g, b]) => {
    const c = [r, g, b].map((v) => { const s = v / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; });
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  };
  const [a, b] = [lum(fg), lum(bg)].sort((x, y) => y - x);
  return (a + 0.05) / (b + 0.05);
}

for (const theme of ['light', 'dark']) {
  test(`Waiting lines in ${theme} are readable`, async ({ page }) => {
    await page.addInitScript((t) => localStorage.setItem('hrflow-theme', t), theme);
    await page.goto('/?mock=home3down', { waitUntil: 'domcontentloaded' });
    await expect(waitOf(page, 'payroll')).toHaveAttribute('data-state', 'failed', { timeout: 10000 });
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
    const pairs = await page.evaluate(() => {
      // The colour a pixel of the element's background shows: its own colour laid over the card's surface.
      const rgba = (s) => (s.match(/[\d.]+/g) || []).map(Number);
      const over = (top, under) => { const a = top.length > 3 ? top[3] : 1; return [0, 1, 2].map((i) => top[i] * a + under[i] * (1 - a)); };
      const card = rgba(getComputedStyle(document.querySelector('#homeCards .home-card')).backgroundColor);
      const pick = (sel) => {
        const el = document.querySelector(sel);
        const cs = getComputedStyle(el);
        return { sel, fg: rgba(cs.color).slice(0, 3), bg: over(rgba(cs.backgroundColor), card) };
      };
      return ['[data-waiting="payroll"] .home-wait__badge', '[data-waiting="payroll"] .home-wait__text',
        '[data-waiting="hr"] .home-wait__item', '[data-waiting="finance"] .home-wait__none'].map((s) => pick(`#homeCards ${s}`));
    });
    for (const p of pairs) expect(contrastOf(p.fg, p.bg), p.sel).toBeGreaterThanOrEqual(4.5);
  });
}

test('Phone width: the waiting lines fit the card', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/?mock=home3down', { waitUntil: 'domcontentloaded' });
  await expect(waitOf(page, 'payroll')).toHaveAttribute('data-state', 'failed', { timeout: 10000 });
  const overflow = await page.evaluate(() => document.getElementById('home-screen').scrollWidth > window.innerWidth);
  expect(overflow).toBe(false);
  const fits = await page.locator('#homeCards .home-wait').evaluateAll((els) => els.every((e) => e.scrollWidth <= e.clientWidth + 1));
  expect(fits).toBe(true);
});
