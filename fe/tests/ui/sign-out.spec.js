import { test, expect } from './helpers/test.js';

// SIGN-4b: sign-out in HRFlow's account menu and on the Access page, against stubbed /api routes (made-up people).
// With the platform link off, /api/auth/me does not offer "Sign out everywhere" and nothing changes.

const ADMIN = {
  portal: 'admin', roles: ['Super-Admin'], employee_id: null, name: 'Admin One',
  permissions: ['system.roles.manage', 'system.users.manage'],
};
const USERS = [
  { id: 21, email: 'priya@example.test', name: 'Priya Field', employee_id: null, is_external: true, archived_at: null,
    role: { id: 2, name: 'HR-Admin', system_key: 'hr_admin', area: 'hrflow' }, app_role: null },
  { id: 22, email: 'admin@example.test', name: 'Admin One', employee_id: null, is_external: true, archived_at: null,
    is_self: true, role: { id: 1, name: 'Super-Admin', system_key: 'super_admin', area: 'hrflow' }, app_role: null },
];

const EMPLOYEE = {
  portal: 'employee', roles: ['Employee'], employee_id: 7, name: 'Sam Field', permissions: ['self.profile.read'],
};

// answers: { logout, everywhere } each 200, a status, or 'network' (the request fails).
async function openApp(page, { linked, person = ADMIN, logout = 200, everywhere = 200, theme = 'light' }) {
  const calls = [];
  await page.addInitScript((t) => localStorage.setItem('hrflow-theme', t), theme);
  await page.route('**/api/**', async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const json = (status, body) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
    const answer = (how, body) => (how === 'network' ? route.abort('failed')
      : how === 200 ? json(200, body) : json(how, { detail: 'Made-up failure' }));
    if (req.method() === 'POST') calls.push(url.pathname);
    if (url.pathname === '/api/auth/me') return json(200, linked ? { ...person, sign_out_everywhere: true } : person);
    if (url.pathname === '/api/auth/google/start') {
      return route.fulfill({ status: 200, contentType: 'text/html', body: '<h1>Made-up Google sign-in</h1>' });
    }
    if (url.pathname === '/api/auth/logout') return answer(logout, { message: 'Logged out' });
    if (url.pathname === '/api/auth/logout-everywhere') {
      return answer(everywhere, { message: 'Signed out everywhere', api_tokens_kept: true });
    }
    if (url.pathname === '/api/access/users' && req.method() === 'GET') return json(200, USERS);
    if (/^\/api\/access\/users\/\d+\/sign-out-everywhere$/.test(url.pathname)) {
      return json(200, { message: 'Signed out everywhere', sessions_ended: 2, api_tokens_cancelled: true });
    }
    return json(200, []);
  });
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await expect(page.locator(person === ADMIN ? '#adminSidebar' : '#employee-app')).toBeVisible({ timeout: 10000 });
  return calls;
}

async function openMenu(page, p = 'admin') {
  await page.click(`#${p}AccountBtn`);
  await expect(page.locator(`#${p}AccountPanel`)).toBeVisible();
}

const confirmDialog = (page) => page.locator('#financeConfirmModal');
const signedOut = (page) => page.locator('#signed-out-screen');

for (const theme of ['light', 'dark']) {
  test.describe(theme, () => {
    test('link off: the menu is as today and sign-out shows the usual login screen', async ({ page }) => {
      const calls = await openApp(page, { linked: false, theme });
      await openMenu(page);
      await expect(page.locator('#adminSignOutAllBtn')).toBeHidden();
      await page.click('#adminSignOutBtn');
      await expect(page.locator('#login-screen')).toBeVisible();
      await expect(page.locator('#loginNotice')).toBeHidden();
      await expect(signedOut(page)).toBeHidden();
      await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
      expect(calls).toEqual(['/api/auth/logout']);
    });

    test('link on: Sign out shows the signed-out screen, and Sign in starts Google sign-in', async ({ page }) => {
      const calls = await openApp(page, { linked: true, theme });
      await openMenu(page);
      await expect(page.locator('#adminSignOutAllBtn')).toBeVisible();
      await page.click('#adminSignOutBtn');
      await expect(signedOut(page)).toBeVisible();
      await expect(page.locator('#signedOutTitle')).toHaveText('You are signed out');
      await expect(page.locator('#signedOutText')).toHaveText(
        'You are signed out of HRFlow, Contracts and Support Desk in this browser.');
      await expect(signedOut(page)).toContainText('You sign in once for all your apps.');
      await expect(page.locator('#login-screen')).toBeHidden();
      await expect(page.locator('#admin-app')).not.toHaveClass(/active/);
      await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
      expect(calls).toEqual(['/api/auth/logout']);
      await page.click('#signedOutSignIn');
      await expect(page).toHaveURL(/\/api\/auth\/google\/start\?return_to=/);
    });

    test('link on: Sign out everywhere shows the signed-out-everywhere screen', async ({ page }) => {
      const calls = await openApp(page, { linked: true, theme });
      await openMenu(page);
      await page.click('#adminSignOutAllBtn');
      await confirmDialog(page).locator('#financeConfirmSubmitBtn').click();
      await expect(signedOut(page)).toBeVisible();
      await expect(page.locator('#signedOutTitle')).toHaveText('You are signed out everywhere');
      await expect(page.locator('#signedOutText')).toHaveText('Every browser and every app. Your API tokens still work.');
      await expect(page.locator('#signedOutSignIn')).toBeVisible();
      await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
      expect(calls).toEqual(['/api/auth/logout-everywhere']);
    });
  });
}

test('link on: Sign out everywhere asks first, and Cancel keeps the person signed in', async ({ page }) => {
  const calls = await openApp(page, { linked: true });
  await openMenu(page);
  await page.click('#adminSignOutAllBtn');
  const dialog = confirmDialog(page);
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText('Sign out everywhere?');
  await expect(dialog).toContainText('Every browser and phone, in every app.');
  await expect(dialog).toContainText('API tokens are not cancelled.');
  await page.click('#financeConfirmCancelBtn');
  await expect(dialog).toBeHidden();
  await expect(page.locator('#login-screen')).toBeHidden();
  await expect(signedOut(page)).toBeHidden();
  expect(calls).toEqual([]);
});

for (const failure of [503, 'network']) {
  test(`link on: when Sign out fails (${failure}), the person stays signed in and is told`, async ({ page }) => {
    await openApp(page, { linked: true, logout: failure });
    await openMenu(page);
    await page.click('#adminSignOutBtn');
    await expect(page.locator('.toast').last()).toContainText('Sign-out did not finish');
    await expect(signedOut(page)).toBeHidden();
    await expect(page.locator('#login-screen')).toBeHidden();
    await expect(page.locator('#admin-app')).toHaveClass(/active/);
  });

  test(`link on: when Sign out everywhere fails (${failure}), the person stays signed in and is told`, async ({ page }) => {
    await openApp(page, { linked: true, everywhere: failure });
    await openMenu(page);
    await page.click('#adminSignOutAllBtn');
    await confirmDialog(page).locator('#financeConfirmSubmitBtn').click();
    await expect(page.locator('.toast').last()).toContainText('Sign-out everywhere did not finish');
    await expect(signedOut(page)).toBeHidden();
    await expect(page.locator('#admin-app')).toHaveClass(/active/);
  });
}

test('link on: a session that had already ended goes to the session-expired login screen', async ({ page }) => {
  await openApp(page, { linked: true, everywhere: 401 });
  await openMenu(page);
  await page.click('#adminSignOutAllBtn');
  await confirmDialog(page).locator('#financeConfirmSubmitBtn').click();
  await expect(page.locator('#login-screen')).toBeVisible();
  await expect(page.locator('#loginNotice')).toHaveText(
    'You were signed out after a period of inactivity. Sign in to continue.');
  await expect(signedOut(page)).toBeHidden();
  await expect(page.locator('#admin-app')).not.toHaveClass(/active/);
});

test('employee menu: Sign out everywhere only while linked, then the signed-out-everywhere screen', async ({ page }) => {
  const calls = await openApp(page, { linked: true, person: EMPLOYEE });
  await openMenu(page, 'emp');
  await page.click('#empSignOutAllBtn');
  await confirmDialog(page).locator('#financeConfirmSubmitBtn').click();
  await expect(page.locator('#signedOutTitle')).toHaveText('You are signed out everywhere');
  expect(calls).toEqual(['/api/auth/logout-everywhere']);
});

test('employee menu with the link off: no Sign out everywhere', async ({ page }) => {
  await openApp(page, { linked: false, person: EMPLOYEE });
  await openMenu(page, 'emp');
  await expect(page.locator('#empSignOutAllBtn')).toBeHidden();
  await page.click('#empSignOutBtn');
  await expect(page.locator('#login-screen')).toBeVisible();
  await expect(signedOut(page)).toBeHidden();
});

test('Access page: an administrator signs a person out everywhere, not themselves', async ({ page }) => {
  const calls = await openApp(page, { linked: true });
  await page.click('#systemRailBtn');
  await page.click('#systemNavUsers');
  const tbody = page.locator('#systemUsersTableBody');
  await expect(tbody.locator('tr:has-text("Priya Field")')).toBeVisible();
  await expect(tbody.locator('tr[data-user-id="22"] .btn-sign-out-user')).toHaveCount(0);
  await tbody.locator('tr[data-user-id="21"] .btn-sign-out-user').click();
  const dialog = confirmDialog(page);
  await expect(dialog).toContainText('Their API tokens are cancelled too.');
  await dialog.locator('#financeConfirmSubmitBtn').click();
  await expect(page.locator('.toast').last()).toContainText('Priya Field is signed out everywhere');
  expect(calls).toEqual(['/api/access/users/21/sign-out-everywhere']);
});

test('Access page with the link off: no sign-out action', async ({ page }) => {
  await openApp(page, { linked: false });
  await page.click('#systemRailBtn');
  await page.click('#systemNavUsers');
  await expect(page.locator('#systemUsersTableBody tr:has-text("Priya Field")')).toBeVisible();
  await expect(page.locator('.btn-sign-out-user')).toHaveCount(0);
});

test('home page: the account menu offers Sign out everywhere only while linked', async ({ page }) => {
  const person = {
    portal: 'employee', roles: ['Sample app role'], employee_id: null, name: 'Sam Field',
    permissions: ['contracts.agreement.read', 'desk.ticket.read'], app_links: [], hrflow_areas: [], landing: 'home',
    apps: [{ id: 'contracts', name: 'Contracts', url: 'https://support.demo.localhost/contracts/' },
      { id: 'desk', name: 'Support Desk', url: 'https://support.demo.localhost/desk/' }],
    sign_out_everywhere: true,
  };
  const calls = [];
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url());
    if (route.request().method() === 'POST') calls.push(url.pathname);
    const body = url.pathname === '/api/auth/me' ? person : { message: 'Signed out everywhere', api_tokens_kept: true };
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
  });
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#home-screen')).toBeVisible({ timeout: 10000 });
  await page.click('#homeAccountBtn');
  await page.click('#homeSignOutAllBtn');
  await confirmDialog(page).locator('#financeConfirmSubmitBtn').click();
  await expect(page.locator('#signedOutTitle')).toHaveText('You are signed out everywhere');
  await expect(page.locator('#home-screen')).toBeHidden();
  expect(calls).toEqual(['/api/auth/logout-everywhere']);
});
