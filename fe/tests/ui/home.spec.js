import { test, expect } from './helpers/test.js';

// SIGN-6c: the home page and its app cards (docs/platform/m2-story-plans.md, round-0 Main mock). The sessions are what
// GET /api/auth/me sends for each person (be/tests/test_home_apps.py checks that side); the page only follows
// landing, apps and hrflow_areas. Made-up people and addresses; nothing leaves the test browser.

const SUPPORT = 'https://support.demo.localhost';
const DESK = { id: 'desk', name: 'Support Desk', url: `${SUPPORT}/desk/` };
const CONTRACTS = { id: 'contracts', name: 'Contracts', url: `${SUPPORT}/contracts/` };

// The suggested roles, as in the SIGN-1a table and support/fe/tests/ui/roles.ts.
const ROLES = {
  'Support agent': ['contracts.client.read', 'contracts.client.write', 'contracts.agreement.read', 'contracts.agreement.write',
    'contracts.billing.request', 'desk.ticket.read', 'desk.ticket.write', 'desk.charge.price', 'desk.connection.read'],
  'Support manager': ['contracts.client.read', 'contracts.client.write', 'contracts.agreement.read', 'contracts.agreement.write',
    'contracts.billing.request', 'contracts.cover.release', 'contracts.trusted_client.manage', 'contracts.unpaid.read',
    'contracts.sla.manage', 'desk.ticket.read', 'desk.ticket.write', 'desk.charge.price', 'desk.release.manage',
    'desk.connection.read', 'desk.charge.waive', 'desk.file.purge'],
  'Contracts officer': ['contracts.client.read', 'contracts.client.write', 'contracts.agreement.read', 'contracts.agreement.write',
    'contracts.billing.request', 'desk.ticket.read'],
  Viewer: ['contracts.client.read', 'contracts.agreement.read', 'desk.ticket.read'],
};
const HRFLOW = { id: 'hrflow', name: 'HRFlow', url: null };

function collectErrors(page) {
  const errors = [];
  page.on('pageerror', (err) => errors.push(String(err)));
  page.on('console', (msg) => { if (msg.type() === 'error' && !msg.location().url.includes('favicon')) errors.push(msg.text()); });
  return errors;
}

// Normal page load (no mock): answers GET /api/auth/me with the session and refuses every other API call, recording
// it (or, with emptyData, answers it with an empty list so a portal can load). The Support site is stubbed so an app
// that opens directly lands on a made-up page.
async function loadWithSession(page, session, { path = '/', emptyData = false } = {}) {
  const otherApiCalls = [];
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === '/api/auth/me') {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(session) });
      return;
    }
    otherApiCalls.push(url.pathname);
    if (emptyData) { await route.fulfill({ status: 200, contentType: 'application/json', body: '[]' }); return; }
    await route.fulfill({ status: 404, contentType: 'application/json', body: '{"detail":"Not found"}' });
  });
  await page.route(`${SUPPORT}/**`, (route) => route.fulfill({ status: 200, contentType: 'text/html', body: '<h1>Support app</h1>' }));
  await page.goto(path, { waitUntil: 'domcontentloaded' });
  return otherApiCalls;
}

const appOnly = (extra = {}) => ({
  portal: 'employee', roles: ['Sample app role'], employee_id: null, name: 'Sam Field',
  permissions: ['contracts.agreement.read', 'desk.ticket.read'], app_links: [], apps: [], hrflow_areas: [], landing: 'home', ...extra,
});

const cardTitles = (page) => page.locator('#homeCards .home-card__title');

// Every suggested role holds keys of both apps, so each gets the two cards.
for (const [role, permissions] of Object.entries(ROLES)) {
  test(`${role} gets the Contracts and Support Desk cards`, async ({ page }) => {
    const errors = collectErrors(page);
    const otherApiCalls = await loadWithSession(page, appOnly({ roles: [role], permissions, apps: [CONTRACTS, DESK] }));
    await expect(page.locator('#home-screen')).toBeVisible({ timeout: 10000 });
    await expect(page.locator('#homeGreeting')).toHaveText(/^Good (morning|afternoon|evening), Sam$/);
    await expect(page.locator('#homeLead')).toHaveText('Choose an app.');
    await expect(cardTitles(page)).toHaveText(['Contracts', 'Support Desk']);
    await expect(page.locator('#homeCards a[data-app="contracts"]')).toHaveAttribute('href', `${SUPPORT}/contracts/`);
    await expect(page.locator('#homeCards a[data-app="desk"]')).toHaveAttribute('href', `${SUPPORT}/desk/`);
    await expect(page.locator('#homeUserName')).toHaveText('Sam Field');
    await expect(page.locator('[data-account-initials="home"]')).toHaveText('SF');
    await expect(page.locator('#employee-app')).not.toHaveClass(/active/);
    await expect(page.locator('#admin-app')).not.toHaveClass(/active/);
    await expect(page.locator('.toast')).toHaveCount(0);
    expect(otherApiCalls).toEqual([]);  // no HRFlow data is loaded
    expect(errors).toEqual([]);
  });
}

// One app (a made-up role): it opens directly, on the page the server names (its first page this person may open).
for (const [label, permissions, app] of [
  ['Contracts only', ['contracts.client.read', 'contracts.agreement.read'], CONTRACTS],
  ['Desk settings only', ['desk.release.manage'], { id: 'desk', name: 'Support Desk', url: `${SUPPORT}/desk/settings` }],
]) {
  test(`${label}: one app opens directly and there is no home page`, async ({ page }) => {
    await loadWithSession(page, appOnly({ roles: ['Sample one-app role'], permissions, apps: [app], landing: 'app' }));
    await expect(page).toHaveURL(app.url, { timeout: 10000 });
    await expect(page.locator('h1')).toHaveText('Support app');
  });
}

test('An app card opens its app', async ({ page }) => {
  await loadWithSession(page, appOnly({ apps: [CONTRACTS, DESK] }));
  await page.locator('#homeCards a[data-app="desk"]').click();
  await expect(page).toHaveURL(`${SUPPORT}/desk/`);
});

test('With the link off an app-only person gets the home page with no cards', async ({ page }) => {
  const errors = collectErrors(page);
  const otherApiCalls = await loadWithSession(page, appOnly());
  await expect(page.locator('#home-screen')).toBeVisible({ timeout: 10000 });
  await expect(page.locator('#homeCards .home-card')).toHaveCount(0);
  await expect(page.locator('#homeLead')).toBeHidden();
  await expect(page.locator('#homeEmpty')).toBeVisible();
  await expect(page.locator('#homeEmpty h3')).toHaveText('Nothing to open yet');
  expect(otherApiCalls).toEqual([]);
  expect(errors).toEqual([]);

  await page.click('#homeEmptySignOut');
  await expect(page.locator('#home-screen')).toBeHidden();
  await expect(page.locator('#login-screen')).toBeVisible();
});

test('An address that is not https gives no card and opens nothing', async ({ page }) => {
  await loadWithSession(page, appOnly({ apps: [{ id: 'contracts', name: 'Contracts', url: 'javascript:alert(1)' }], landing: 'app' }));
  await expect(page.locator('#home-screen')).toBeVisible({ timeout: 10000 });
  await expect(page.locator('#homeCards .home-card')).toHaveCount(0);
  await expect(page.locator('#homeEmpty')).toBeVisible();
});

test('An app-only person stays on the home page when an HRFlow link is typed', async ({ page }) => {
  await loadWithSession(page, appOnly({ apps: [CONTRACTS, DESK] }));
  await expect(page.locator('#home-screen')).toBeVisible({ timeout: 10000 });
  await page.evaluate(() => { location.hash = '#/finance'; });
  await expect(page.locator('#home-screen')).toBeVisible();
  await expect(page.locator('#admin-app')).not.toHaveClass(/active/);
});

test('An employee who also has apps gets the employee portal, not the home page', async ({ page }) => {
  const otherApiCalls = await loadWithSession(page, {
    portal: 'employee', roles: ['Employee'], employee_id: 2, name: 'John Doe',
    permissions: ['self.profile.read', 'desk.ticket.read'], app_links: [],
    apps: [HRFLOW, DESK], hrflow_areas: [], landing: 'portal',
  });
  await expect(page.locator('#employee-app')).toHaveClass(/active/, { timeout: 10000 });
  await expect(page.locator('#home-screen')).toBeHidden();
  await expect.poll(() => otherApiCalls.length).toBeGreaterThan(0);  // the employee data load ran
});

test('An admin with apps signs in to the home page, with one card per HRFlow area', async ({ page }) => {
  await loadWithSession(page, {
    portal: 'admin', roles: ['Finance and desk'], employee_id: 3, name: 'Hany Nasser',
    permissions: ['finance.invoice.read', 'finance.payroll.read', 'desk.ticket.read'], app_links: [],
    apps: [HRFLOW, DESK], hrflow_areas: ['finance', 'payroll'], landing: 'home',
  }, { emptyData: true });
  await expect(page.locator('#home-screen')).toBeVisible({ timeout: 15000 });
  await expect(page).toHaveURL(/#\/home$/);
  await expect(cardTitles(page)).toHaveText(['Support Desk', 'Finance', 'Payroll']);
  await expect(page.locator('#homeGreeting')).toHaveText(/, Hany$/);
});

// A real external Finance and Desk person (no employee record, no HR or self keys): every HR endpoint answers 403
// as the server does. Home asks for nothing but the session and what waits (SIGN-6e; 403 for this person, who
// approves nothing), whether opened at /, at #/home or reloaded on Home, and the first Finance card opens Finance
// without an HR request or an error message.
const HR_API = /^\/api\/(employees|requests|insurance|salary|vacation|company-documents|documents)/;
const FINANCE_DESK_PERSON = {
  portal: 'admin', roles: ['Finance sample'], employee_id: null, name: 'Rana Ledger',
  permissions: ['finance.invoice.read', 'finance.customer.read', 'desk.ticket.read'], app_links: [],
  apps: [HRFLOW, DESK], hrflow_areas: ['finance'], landing: 'home',
};

async function routeLikeServer(page, session) {
  const calls = [];
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === '/api/auth/me') {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(session) });
      return;
    }
    calls.push(url.pathname);
    if (HR_API.test(url.pathname) || url.pathname === '/api/home/waiting') {
      await route.fulfill({ status: 403, contentType: 'application/json', body: '{"detail":"Permission denied"}' });
      return;
    }
    await route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
  });
  return calls;
}

// Home is up and the sign-in run is over: the portal waits behind Home (nothing started) and the loader is gone.
async function expectHomeSettled(page) {
  await expect(page.locator('#home-screen')).toBeVisible({ timeout: 10000 });
  await expect(page).toHaveURL(/#\/home$/);
  await expect.poll(() => page.evaluate(() => HomePage.portalPending())).toBe(true);
  await expect(page.locator('#appLoader')).toBeHidden();
}

for (const [how, path, reload] of [['at /', '/', false], ['at #/home', '/#/home', false], ['reloaded on Home', '/', true]]) {
  test(`Finance and Desk person without HR, ${how}: Home loads nothing else, and Finance opens without HR requests or errors`, async ({ page }) => {
    const errors = [];
    page.on('pageerror', (err) => errors.push(String(err)));
    const calls = await routeLikeServer(page, FINANCE_DESK_PERSON);
    await page.goto(path, { waitUntil: 'domcontentloaded' });
    if (reload) {
      await expectHomeSettled(page);
      await page.reload({ waitUntil: 'domcontentloaded' });
    }
    await expectHomeSettled(page);
    await expect(cardTitles(page)).toHaveText(['Support Desk', 'Finance']);
    await expect(page.locator('#homeCards [data-waiting="finance"]')).toHaveText('Nothing is waiting for you');
    expect(calls.filter((p) => p !== '/api/home/waiting')).toEqual([]);
    expect(calls).toContain('/api/home/waiting');
    await expect(page.locator('.toast')).toHaveCount(0);

    const overview = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/finance/reports/summary');
    await page.locator('#homeCards a[data-app="finance"]').click();
    await overview;
    await expect(page.locator('#home-screen')).toBeHidden();
    await expect(page.locator('#a-finance-dashboard')).toHaveClass(/active/, { timeout: 15000 });
    await expect(page).toHaveURL(/#\/finance/);
    await expect.poll(() => page.evaluate(() => HomePage.portalPending())).toBe(false);
    await expect(page.locator('#appLoader')).toBeHidden();
    expect(calls.filter((p) => HR_API.test(p))).toEqual([]);
    await expect(page.locator('.toast')).toHaveCount(0);
    await expect(page.locator('#adminUserName')).toHaveText('Rana Ledger');
    expect(errors).toEqual([]);
  });
}

// Back to Home while the portal is still loading: Home stays, and the page that started the load does not open
// under the Home address when the load ends.
test('Back to Home while HRFlow is still loading keeps Home', async ({ page }) => {
  const errors = [];
  page.on('pageerror', (err) => errors.push(String(err)));
  let release;
  const held = new Promise((resolve) => { release = resolve; });
  let heldSeen = false;
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === '/api/auth/me') {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({
        portal: 'admin', roles: ['HR and desk'], employee_id: 4, name: 'Mona Adel',
        permissions: ['hr.employee.read', 'desk.ticket.read'], app_links: [],
        apps: [HRFLOW, DESK], hrflow_areas: ['hr'], landing: 'home',
      }) });
      return;
    }
    if (url.pathname.startsWith('/api/employees') && !heldSeen) { heldSeen = true; await held; }
    await route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
  });
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await expectHomeSettled(page);

  await page.locator('#homeCards a[data-app="hr"]').click();
  await expect.poll(() => heldSeen).toBe(true);
  await page.goBack();
  await expect(page).toHaveURL(/#\/home$/);
  release();
  await expect.poll(() => page.evaluate(() => HomePage.portalPending())).toBe(false);
  await expect(page.locator('#appLoader')).toBeHidden();
  await expect(page.locator('#home-screen')).toBeVisible();
  await expect(page).toHaveURL(/#\/home$/);
  await expect(page.locator('#admin-app')).toHaveJSProperty('inert', true);

  // The portal is loaded now; the card opens HR at once.
  await page.locator('#homeCards a[data-app="hr"]').click();
  await expect(page.locator('#home-screen')).toBeHidden();
  await expect(page).toHaveURL(/#\/hr/);
  expect(errors).toEqual([]);
});

// A person without HR first loads the Finance overview; the saved link still wins (router fix, routing.spec.js).
test('An admin with apps who opens a saved link gets that page, not the home page', async ({ page }) => {
  await loadWithSession(page, {
    portal: 'admin', roles: ['Finance and desk'], employee_id: 3, name: 'Hany Nasser',
    permissions: ['finance.invoice.read', 'finance.payroll.read', 'desk.ticket.read'], app_links: [],
    apps: [HRFLOW, DESK], hrflow_areas: ['finance', 'payroll'], landing: 'home',
  }, { path: '/#/payroll', emptyData: true });
  await expect(page.locator('#a-finance-payroll')).toHaveClass(/active/, { timeout: 15000 });
  await expect(page).toHaveURL(/#\/payroll/);
  await expect(page.locator('#home-screen')).toBeHidden();
});

test('Mock with every app: cards in the design order; an area card opens HRFlow and Back returns home', async ({ page }) => {
  const errors = collectErrors(page);
  await page.goto('/?mock=home3', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#home-screen')).toBeVisible({ timeout: 10000 });
  await expect(cardTitles(page)).toHaveText(['Contracts', 'Support Desk', 'Finance', 'Payroll', 'HR', 'System']);
  await expect(page.locator('#admin-app')).toHaveJSProperty('inert', true);

  await page.locator('#homeCards a[data-app="finance"]').click();
  await expect(page.locator('#home-screen')).toBeHidden();
  await expect(page).toHaveURL(/#\/finance/);
  await expect(page.locator('#admin-app')).toHaveJSProperty('inert', false);
  await expect(page.locator('#adminSidebar')).toBeVisible();

  await page.goBack();
  await expect(page.locator('#home-screen')).toBeVisible();
  expect(errors).toEqual([]);
});

test('A saved link still opens its page, not the home page', async ({ page }) => {
  await page.goto('/?mock=home3#/hr', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 10000 });
  await expect(page).toHaveURL(/#\/hr/);
  await expect(page.locator('#home-screen')).toBeHidden();
  // #/home still brings it back for a person who has it (SIGN-6d links to it).
  await page.evaluate(() => { location.hash = '#/home'; });
  await expect(page.locator('#home-screen')).toBeVisible();
});

test('Today\'s users see no change: admin and employee mocks get no home page, and #/home is no route for them', async ({ page }) => {
  for (const mock of ['admin', 'hr', 'employee']) {
    await page.goto(`/?mock=${mock}`, { waitUntil: 'domcontentloaded' });
    await expect(page.locator(mock === 'employee' ? '#employee-app' : '#admin-app')).toHaveClass(/active/, { timeout: 10000 });
    await expect(page.locator('#home-screen')).toBeHidden();
  }
  await page.goto('/?mock=admin#/home', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#admin-app')).toHaveClass(/active/, { timeout: 10000 });
  await expect(page.locator('#home-screen')).toBeHidden();
  await expect(page).not.toHaveURL(/#\/home$/);
});

test('Mocks with one and two apps', async ({ page }) => {
  await page.goto('/?mock=home1', { waitUntil: 'domcontentloaded' });
  await expect(cardTitles(page)).toHaveText(['Support Desk'], { timeout: 10000 });
  await page.goto('/?mock=home2', { waitUntil: 'domcontentloaded' });
  await expect(cardTitles(page)).toHaveText(['Contracts', 'Support Desk'], { timeout: 10000 });
  await page.goto('/?mock=home0', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#homeEmpty')).toBeVisible({ timeout: 10000 });
});

for (const theme of ['light', 'dark']) {
  test(`Home in ${theme}: readable cards and the account menu switches the theme`, async ({ page }) => {
    await page.addInitScript((t) => localStorage.setItem('hrflow-theme', t), theme);
    await page.goto('/?mock=home3', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#home-screen')).toBeVisible({ timeout: 10000 });
    const colours = await page.evaluate(() => {
      const card = document.querySelector('#homeCards .home-card');
      const title = card.querySelector('.home-card__title');
      return { theme: document.documentElement.dataset.theme || 'light', bg: getComputedStyle(card).backgroundColor, fg: getComputedStyle(title).color };
    });
    expect(colours.theme).toBe(theme);
    expect(colours.bg).not.toBe(colours.fg);

    await page.click('#homeAccountBtn');
    await expect(page.locator('#homeAccountPanel')).toBeVisible();
    const other = theme === 'light' ? 'dark' : 'light';
    await page.locator(`#homeAccountPanel [data-theme-choice="${other}"]`).click();
    await expect(page.locator('html')).toHaveAttribute('data-theme', other);
    await page.keyboard.press('Escape');
    await expect(page.locator('#homeAccountPanel')).toBeHidden();
  });
}

test('Phone width: one card per row and no sideways scroll', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/?mock=home3', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#home-screen')).toBeVisible({ timeout: 10000 });
  const boxes = await page.locator('#homeCards .home-card').evaluateAll((els) => els.map((e) => e.getBoundingClientRect().left));
  expect(new Set(boxes).size).toBe(1);
  const overflow = await page.evaluate(() => document.getElementById('home-screen').scrollWidth > window.innerWidth);
  expect(overflow).toBe(false);
});
