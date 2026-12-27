import { test, expect } from '@playwright/test';

// SIGN-1a: Contracts and Support Desk permissions on the Access page, and the plain page for a person who has
// app permissions only and no employee record (made-up people; the plain page is reached through the normal
// session check with GET /api/auth/me stubbed).

function collectErrors(page) {
  const errors = [];
  page.on('pageerror', (err) => errors.push(String(err)));
  page.on('console', (msg) => { if (msg.type() === 'error' && !msg.location().url.includes('favicon')) errors.push(msg.text()); });
  return errors;
}

const APP_KEYS = ['contracts.agreement.read', 'desk.ticket.read'];

// Normal page load (no mock): answers GET /api/auth/me with the given session and refuses every
// other API call, recording it, so the page goes through its real session check.
async function loadWithSession(page, session) {
  const otherApiCalls = [];
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === '/api/auth/me') {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(session) });
      return;
    }
    otherApiCalls.push(url.pathname);
    await route.fulfill({ status: 404, contentType: 'application/json', body: '{"detail":"Not found"}' });
  });
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  return otherApiCalls;
}

const appOnlySession = (extra = {}) => ({
  portal: 'employee', roles: ['Sample desk role'], employee_id: null, name: 'Sam Field', permissions: APP_KEYS, ...extra,
});

test('App-only person sees a plain page naming their apps as text when no Support address is set', async ({ page }) => {
  const errors = collectErrors(page);
  const otherApiCalls = await loadWithSession(page, appOnlySession({ app_links: [] }));

  const screen = page.locator('#apps-only-screen');
  await expect(screen).toBeVisible({ timeout: 10000 });
  await expect(screen.locator('h1')).toHaveText('HRFlow has nothing for you yet');
  await expect(page.locator('#appsOnlyList li')).toHaveText(['Contracts', 'Support Desk']);
  await expect(page.locator('#appsOnlyList a')).toHaveCount(0);
  await expect(page.locator('#appsOnlyHint')).toHaveText('Open them from the address your administrator gave you.');
  await expect(page.locator('#employee-app')).not.toHaveClass(/active/);
  await expect(page.locator('#admin-app')).not.toHaveClass(/active/);
  await expect(page.locator('#login-screen')).toBeHidden();
  await expect(page.locator('.toast')).toHaveCount(0);
  expect(otherApiCalls).toEqual([]);  // no employee data is loaded
  expect(errors).toEqual([]);

  await page.click('#appsOnlySignOut');
  await expect(screen).toBeHidden();
  await expect(page.locator('#login-screen')).toBeVisible();
});

test('App-only person gets links only to the apps they have when the Support address is set', async ({ page }) => {
  const errors = collectErrors(page);
  const otherApiCalls = await loadWithSession(page, appOnlySession({
    permissions: ['desk.ticket.read'],
    app_links: [{ app: 'desk', name: 'Support Desk', url: 'https://support.demo.localhost:58443/desk' }],
  }));

  await expect(page.locator('#apps-only-screen')).toBeVisible({ timeout: 10000 });
  await expect(page.locator('#appsOnlyList li')).toHaveText(['Support Desk']);
  const link = page.locator('#appsOnlyList a');
  await expect(link).toHaveCount(1);
  await expect(link).toHaveAttribute('href', 'https://support.demo.localhost:58443/desk');
  await expect(page.locator('#appsOnlyHint')).toHaveText('Select an app to open it.');
  expect(otherApiCalls).toEqual([]);
  expect(errors).toEqual([]);
});

test('A link that is not https is shown as text', async ({ page }) => {
  await loadWithSession(page, appOnlySession({
    app_links: [{ app: 'contracts', name: 'Contracts', url: 'javascript:alert(1)' }],
  }));
  await expect(page.locator('#apps-only-screen')).toBeVisible({ timeout: 10000 });
  await expect(page.locator('#appsOnlyList li')).toHaveText(['Contracts', 'Support Desk']);
  await expect(page.locator('#appsOnlyList a')).toHaveCount(0);
});

test('An employee who also has app permissions gets the employee portal, not the plain page', async ({ page }) => {
  const otherApiCalls = await loadWithSession(page, {
    portal: 'employee', roles: ['Employee'], employee_id: 2, name: 'John Doe',
    permissions: ['self.profile.read', ...APP_KEYS],
    app_links: [{ app: 'contracts', name: 'Contracts', url: 'https://support.demo.localhost:58443/contracts' }],
  });
  await expect(page.locator('#employee-app')).toHaveClass(/active/, { timeout: 10000 });
  await expect(page.locator('#apps-only-screen')).toBeHidden();
  await expect.poll(() => otherApiCalls.length).toBeGreaterThan(0);  // the employee data load ran
});

test('Employee and admin mocks never see the app-only page', async ({ page }) => {
  for (const mock of ['employee', 'admin']) {
    await page.goto(`/?mock=${mock}`, { waitUntil: 'domcontentloaded' });
    await expect(page.locator(mock === 'admin' ? '#admin-app' : '#employee-app')).toHaveClass(/active/, { timeout: 10000 });
    await expect(page.locator('#apps-only-screen')).toBeHidden();
  }
});

test('Access page lists the Contracts and Support Desk permissions', async ({ page }) => {
  const errors = collectErrors(page);
  await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 10000 });
  await page.click('#systemRailBtn');
  await page.click('#systemNavRoles');

  // Super-Admin holds every app key.
  const modal = page.locator('#roleModal');
  await page.locator('#rolesTableBody tr:has-text("Super-Admin") .btn-edit-role').click();
  await expect(modal).toHaveClass(/active/);
  await expect(modal.locator('input[data-perm-key^="contracts."]')).toHaveCount(9);
  await expect(modal.locator('input[data-perm-key^="desk."]')).toHaveCount(7);
  await expect(modal.locator('input[data-perm-key="desk.file.purge"]')).toBeChecked();
  await modal.locator('.modal-close').click();

  // HR-Admin holds none, and a new role can pick them; write ticks read of the same item.
  await page.locator('#rolesTableBody tr:has-text("HR-Admin") .btn-edit-role').click();
  await expect(modal.locator('input[data-perm-key^="desk."]:checked')).toHaveCount(0);
  await expect(modal.locator('input[data-perm-key^="contracts."]:checked')).toHaveCount(0);
  await modal.locator('.modal-close').click();

  await page.click('#btnCreateRole');
  await expect(modal).toHaveClass(/active/);
  // SIGN-1b: app keys belong to a Contracts and Support Desk role (D-077).
  await modal.locator('#fRoleArea').selectOption('apps');
  await expect(modal.locator('.perm-group-section', { hasText: 'Support Desk' })).toBeVisible();
  await expect(modal.locator('.perm-group-section', { hasText: 'Contracts' }).first()).toBeVisible();
  await modal.locator('input[data-perm-key="desk.ticket.write"]').check();
  await expect(modal.locator('input[data-perm-key="desk.ticket.read"]')).toBeChecked();
  expect(errors).toEqual([]);
});
