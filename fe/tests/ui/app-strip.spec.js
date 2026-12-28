import { test, expect } from './helpers/test.js';

// SIGN-6d: Contracts and Support Desk on HRFlow's strip, the logo as the way back to Home, and side-menu links in the
// employee portal (the owner's interim choice). The sessions are what GET /api/auth/me sends (be/tests/
// test_home_apps.py); the page only follows `apps` and `landing`. Made-up people; nothing leaves the test browser.

const SUPPORT = 'https://support.demo.localhost';
const HRFLOW = { id: 'hrflow', name: 'HRFlow', url: null };
const contracts = (path = '/contracts/') => ({ id: 'contracts', name: 'Contracts', url: `${SUPPORT}${path}` });
const desk = (path = '/desk/') => ({ id: 'desk', name: 'Support Desk', url: `${SUPPORT}${path}` });

// The suggested app roles, as in support/fe/tests/ui/roles.ts and home.spec.js; each holds keys of both apps.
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
const HR_KEYS = ['hr.employee.read', 'hr.request.read'];

const admin = (extra = {}) => ({
  portal: 'admin', roles: ['HR sample', 'Viewer'], employee_id: 3, name: 'Hany Nasser', permissions: [...HR_KEYS, ...ROLES.Viewer], app_links: [],
  apps: [HRFLOW, contracts(), desk()], hrflow_areas: ['hr'], landing: 'home', ...extra,
});
const employee = (extra = {}) => ({
  portal: 'employee', roles: ['Employee'], employee_id: 2, name: 'John Doe',
  permissions: ['self.profile.read', ...ROLES.Viewer], app_links: [],
  apps: [HRFLOW, contracts(), desk()], hrflow_areas: [], landing: 'portal', ...extra,
});

function collectErrors(page) {
  const errors = [];
  page.on('pageerror', (err) => errors.push(String(err)));
  return errors;
}

// Normal page load: /api/auth/me answers with the session, every other API call with an empty list. The Support
// site is stubbed with a made-up page.
async function open(page, session, path = '/#/hr') {
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url());
    const body = url.pathname === '/api/auth/me' ? JSON.stringify(session) : '[]';
    await route.fulfill({ status: 200, contentType: 'application/json', body });
  });
  await page.route(`${SUPPORT}/**`, (route) => route.fulfill({ status: 200, contentType: 'text/html', body: '<h1>Support app</h1>' }));
  await page.goto(path, { waitUntil: 'domcontentloaded' });
}

const strip = (page) => page.locator('#adminSidebar .rail');
const stripLabels = (page) => strip(page).locator('.rail-btn:visible > span:first-of-type');
const adminReady = (page) => expect(page.locator('#admin-app')).toHaveClass(/active/, { timeout: 15000 });

for (const [role, keys] of Object.entries(ROLES)) {
  test(`${role}: Contracts and Support Desk on the strip, above HRFlow's own areas`, async ({ page }) => {
    const errors = collectErrors(page);
    await open(page, admin({ permissions: [...HR_KEYS, ...keys] }));
    await adminReady(page);
    await expect(stripLabels(page)).toHaveText(['Contracts', 'Support Desk', 'HR']);
    await expect(strip(page).locator('a[data-app="contracts"]')).toHaveAttribute('href', `${SUPPORT}/contracts/`);
    await expect(strip(page).locator('a[data-app="desk"]')).toHaveAttribute('href', `${SUPPORT}/desk/`);
    expect(errors).toEqual([]);
  });
}

test('One app only: just that button, at the address the server gives (Desk settings only)', async ({ page }) => {
  await open(page, admin({ permissions: [...HR_KEYS, 'desk.release.manage'], apps: [HRFLOW, desk('/desk/settings')] }));
  await adminReady(page);
  await expect(stripLabels(page)).toHaveText(['Support Desk', 'HR']);
  await expect(strip(page).locator('a[data-app="desk"]')).toHaveAttribute('href', `${SUPPORT}/desk/settings`);
  await strip(page).locator('a[data-app="desk"]').click();
  await expect(page).toHaveURL(`${SUPPORT}/desk/settings`);
});

test('A strip button opens its app', async ({ page }) => {
  await open(page, admin());
  await adminReady(page);
  await strip(page).locator('a[data-app="contracts"]').click();
  await expect(page).toHaveURL(`${SUPPORT}/contracts/`);
  await expect(page.locator('h1')).toHaveText('Support app');
});

test('The logo opens Home, and Back returns to the page', async ({ page }) => {
  await open(page, admin());
  await adminReady(page);
  const logo = strip(page).locator('a.rail-logo');
  await expect(logo).toHaveAttribute('href', '#/home');
  await expect(logo).toHaveAccessibleName('Home');
  await logo.click();
  await expect(page.locator('#home-screen')).toBeVisible();
  await expect(page).toHaveURL(/#\/home$/);
  await page.goBack();
  await expect(page.locator('#home-screen')).toBeHidden();
  await expect(page).toHaveURL(/#\/hr/);
});

test('Keyboard: Tab reaches Home and both apps in order, and Enter opens them', async ({ page }) => {
  await open(page, admin());
  await adminReady(page);
  const logo = strip(page).locator('a.rail-logo');
  await logo.focus();
  await expect(logo).toBeFocused();
  const outline = await logo.evaluate((el) => getComputedStyle(el).outlineStyle);
  expect(outline).not.toBe('none');
  await page.keyboard.press('Tab');
  await expect(strip(page).locator('a[data-app="contracts"]')).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(strip(page).locator('a[data-app="desk"]')).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(page.locator('#hrRailBtn')).toBeFocused();
  await logo.focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('#home-screen')).toBeVisible();
  await page.goBack();
  await expect(page.locator('#home-screen')).toBeHidden();
  await strip(page).locator('a[data-app="desk"]').focus();
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(`${SUPPORT}/desk/`);
});

test('With the link off (no apps), a real session shows the strip as today', async ({ page }) => {
  await open(page, admin({ permissions: HR_KEYS, apps: [], hrflow_areas: [], landing: 'portal' }));
  await adminReady(page);
  await expect(strip(page).locator('.rail-app')).toHaveCount(0);
  await expect(strip(page).locator('.rail-logo')).toHaveJSProperty('tagName', 'SPAN');
  await expect(stripLabels(page)).toHaveText(['HR']);
});

test('An address that is not https gives no button', async ({ page }) => {
  await open(page, admin({ apps: [HRFLOW, { ...desk(), url: 'http://support.demo.localhost/desk/' }, { ...contracts(), url: 'javascript:alert(1)' }] }));
  await adminReady(page);
  await expect(strip(page).locator('.rail-app')).toHaveCount(0);
});

// Today's users: the strip and menus are byte for byte what the page draws without a session that has apps.
for (const mock of ['admin', 'hr', 'finance', 'payroll', 'employee']) {
  test(`Today's users see no change: ${mock} mock`, async ({ page }) => {
    await page.goto(`/?mock=${mock}`, { waitUntil: 'domcontentloaded' });
    const app = mock === 'employee' ? '#employee-app' : '#admin-app';
    await expect(page.locator(app)).toHaveClass(/active/, { timeout: 10000 });
    await expect(page.locator('.rail-app, #empAppsNavGroup, a.rail-logo, .nav-app')).toHaveCount(0);
    const rails = await page.evaluate(() => [...document.querySelectorAll('.sidebar .rail')].map((r) => r.children.length));
    expect(rails).toEqual([6, 2]);  // logo + HR, Finance, Payroll, Analytics, System; logo + Me
  });
}

test('An employee with apps gets side-menu links and no Home link', async ({ page }) => {
  const errors = collectErrors(page);
  await open(page, employee(), '/');
  await expect(page.locator('#employee-app')).toHaveClass(/active/, { timeout: 15000 });
  const group = page.locator('#empAppsNavGroup');
  await expect(group.locator('.nav-section-label')).toHaveText('Apps');
  await expect(group.locator('.nav-label')).toHaveText(['Contracts', 'Support Desk']);
  await expect(page.locator('#empSidebar a.rail-logo')).toHaveCount(0);
  await expect(page.locator('.rail-app')).toHaveCount(0);
  await group.locator('a[data-app="desk"]').click();
  await expect(page).toHaveURL(`${SUPPORT}/desk/`);
  expect(errors).toEqual([]);
});

test('An employee with one app gets only that link; an employee without apps gets no group', async ({ page }) => {
  await open(page, employee({ permissions: ['self.profile.read', 'contracts.client.read', 'contracts.agreement.read'], apps: [HRFLOW, contracts()] }), '/');
  await expect(page.locator('#employee-app')).toHaveClass(/active/, { timeout: 15000 });
  await expect(page.locator('#empAppsNavGroup .nav-label')).toHaveText(['Contracts']);
  await page.evaluate(() => SessionInfo.set({ portal: 'employee', roles: [], employee_id: 2, name: 'John Doe', permissions: ['self.profile.read'] }));
  await expect(page.locator('#empAppsNavGroup')).toHaveCount(0);
});

test('Signing out removes the links and the Home logo', async ({ page }) => {
  await open(page, admin());
  await adminReady(page);
  await expect(strip(page).locator('.rail-app')).toHaveCount(2);
  await page.evaluate(() => SessionInfo.clear());
  await expect(page.locator('.rail-app, #empAppsNavGroup, a.rail-logo')).toHaveCount(0);
  await expect(strip(page).locator('.rail-logo')).toHaveJSProperty('tagName', 'SPAN');
});

test('Employee mock with apps', async ({ page }) => {
  await page.goto('/?mock=employee_apps', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#empAppsNavGroup .nav-label')).toHaveText(['Contracts', 'Support Desk'], { timeout: 10000 });
});

for (const theme of ['light', 'dark']) {
  test(`Strip and side menu in ${theme}: app labels look like the strip's own`, async ({ page }) => {
    await page.addInitScript((t) => localStorage.setItem('hrflow-theme', t), theme);
    await page.goto('/?mock=home3#/hr', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 10000 });
    const style = (sel) => page.locator(sel).evaluate((el) => {
      const s = getComputedStyle(el);
      return { color: s.color, size: s.fontSize, weight: s.fontWeight };
    });
    expect(await style('#adminSidebar a[data-app="desk"]')).toEqual(await style('#financeRailBtn'));
    const box = await page.locator('#adminSidebar a[data-app="desk"]').boundingBox();
    const rail = await page.locator('#adminSidebar .rail').boundingBox();
    expect(box.x).toBeGreaterThanOrEqual(rail.x);
    expect(box.x + box.width).toBeLessThanOrEqual(rail.x + rail.width);
  });
}

test('Phone width: the drawer shows the app buttons; the logo closes it and opens Home, whose cards work', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/?mock=home3#/hr', { waitUntil: 'domcontentloaded' });
  await page.locator('#admin-app .hamburger').click({ timeout: 10000 });
  const drawer = page.locator('#adminSidebar');
  const backdrop = page.locator('#adminSidebarBackdrop');
  await expect(drawer).toHaveClass(/open/);
  await expect(backdrop).toHaveClass(/active/);
  await expect(drawer.locator('a[data-app="contracts"]')).toBeVisible();
  await expect(drawer.locator('a[data-app="desk"]')).toBeVisible();
  const box = await drawer.locator('a[data-app="desk"]').boundingBox();
  expect(box.height).toBeGreaterThanOrEqual(44);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  expect(overflow).toBe(false);

  await drawer.locator('a.rail-logo').click();
  await expect(page.locator('#home-screen')).toBeVisible();
  await expect(drawer).not.toHaveClass(/open/);
  await expect(backdrop).not.toHaveClass(/active/);
  await page.locator('#homeCards a[data-app="finance"]').click();
  await expect(page.locator('#home-screen')).toBeHidden();
  await expect(page).toHaveURL(/#\/finance/);
  await expect(page.locator('#a-finance-dashboard')).toHaveClass(/active/);

  // Back to Home with the drawer open: it closes too.
  await page.locator('#admin-app .hamburger').click();
  await expect(drawer).toHaveClass(/open/);
  await page.goBack();
  await expect(page.locator('#home-screen')).toBeVisible();
  await expect(drawer).not.toHaveClass(/open/);
  await expect(backdrop).not.toHaveClass(/active/);
  await page.locator('#homeCards a[data-app="hr"]').click();
  await expect(page).toHaveURL(/#\/hr/);
  await expect(page.locator('#home-screen')).toBeHidden();
});
