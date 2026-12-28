import { test, expect } from './helpers/test.js';

// SIGN-1b: a second, optional role for Contracts and Support Desk next to the HRFlow role (D-077),
// on the existing Access pages (mock mode, made-up people).

function collectErrors(page) {
  const errors = [];
  page.on('pageerror', (err) => errors.push(String(err)));
  page.on('console', (msg) => { if (msg.type() === 'error' && !msg.location().url.includes('favicon')) errors.push(msg.text()); });
  return errors;
}

async function openUsers(page) {
  await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 10000 });
  await page.click('#systemRailBtn');
  await page.click('#systemNavUsers');
  await expect(page.locator('#a-system-users')).toBeVisible();
  return page.locator('#systemUsersTableBody');
}

test('Choose, change and clear the app role; the HRFlow role stays', async ({ page }) => {
  const errors = collectErrors(page);
  const tbody = await openUsers(page);
  const alexRow = tbody.locator('tr:has-text("Alex Rivera")');
  await expect(alexRow.locator('.badge-role')).toHaveText('HR-Admin');
  await expect(alexRow.locator('.badge-app-role')).toHaveCount(0);

  const modal = page.locator('#assignRolesModal');
  const appChoice = (name) => modal.locator(`#assignAppRoleChecklist input[data-app-role-name="${name}"]`);

  // Choose
  await alexRow.locator('.btn-assign-roles').click();
  await expect(modal).toHaveClass(/active/);
  await expect(modal.locator('#assignRolesChecklist input[data-role-name="HR-Admin"]')).toBeChecked();
  await expect(modal.locator('#assignAppRoleChecklist label:has-text("No app role") input')).toBeChecked();
  // App roles are offered only in the app section, HRFlow roles only in the HRFlow section.
  await expect(modal.locator('#assignRolesChecklist input[data-role-name="Sample desk role"]')).toHaveCount(0);
  await expect(modal.locator('#assignAppRoleChecklist input[data-app-role-name="HR-Admin"]')).toHaveCount(0);
  await appChoice('Sample desk role').check();
  await modal.locator('#assignRolesSaveBtn').click();
  await expect(modal).not.toHaveClass(/active/);
  await expect(alexRow.locator('.badge-role')).toHaveText('HR-Admin');
  await expect(alexRow.locator('.badge-app-role')).toHaveText('Apps: Sample desk role');

  // Change
  await alexRow.locator('.btn-assign-roles').click();
  await expect(appChoice('Sample desk role')).toBeChecked();
  await appChoice('Sample contracts role').check();
  await modal.locator('#assignRolesSaveBtn').click();
  await expect(alexRow.locator('.badge-app-role')).toHaveText('Apps: Sample contracts role');
  await expect(alexRow.locator('.badge-role')).toHaveText('HR-Admin');

  // The role filter finds people by either role.
  await page.selectOption('#systemUsersRoleFilter', 'Sample contracts role');
  await expect(tbody.locator('tr')).toHaveCount(2);
  await page.selectOption('#systemUsersRoleFilter', 'all');

  // Clear
  await alexRow.locator('.btn-assign-roles').click();
  await modal.locator('#assignAppRoleChecklist label:has-text("No app role") input').check();
  await modal.locator('#assignRolesSaveBtn').click();
  await expect(alexRow.locator('.badge-app-role')).toHaveCount(0);
  await expect(alexRow.locator('.badge-role')).toHaveText('HR-Admin');

  expect(errors).toEqual([]);
});

test('An external user keeps at least one role of either area', async ({ page }) => {
  const errors = collectErrors(page);
  const tbody = await openUsers(page);
  const priyaRow = tbody.locator('tr:has-text("Priya Nair")');
  const modal = page.locator('#assignRolesModal');

  // Moving from an HRFlow role to an app role only is allowed.
  await priyaRow.locator('.btn-assign-roles').click();
  await modal.locator('#assignRolesChecklist label:has-text("No HRFlow role") input').check();
  await modal.locator('#assignAppRoleChecklist input[data-app-role-name="Sample desk role"]').check();
  await modal.locator('#assignRolesSaveBtn').click();
  await expect(modal).not.toHaveClass(/active/);
  await expect(priyaRow.locator('.badge-role')).toHaveCount(0);
  await expect(priyaRow.locator('.badge-app-role')).toHaveText('Apps: Sample desk role');

  // Clearing both is refused and nothing changes.
  await priyaRow.locator('.btn-assign-roles').click();
  await modal.locator('#assignAppRoleChecklist label:has-text("No app role") input').check();
  await modal.locator('#assignRolesSaveBtn').click();
  await expect(page.locator('.toast').filter({ hasText: 'An external user must have a role' }).first()).toBeVisible();
  await expect(modal).toHaveClass(/active/);
  await page.click('#assignRolesCancelBtn');
  await expect(priyaRow.locator('.badge-app-role')).toHaveText('Apps: Sample desk role');

  expect(errors).toEqual([]);
});

test('A new role picks its area; the editor shows only that area\'s permissions', async ({ page }) => {
  const errors = collectErrors(page);
  await page.goto('/?mock=admin', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 10000 });
  await page.click('#systemRailBtn');
  await page.click('#systemNavRoles');

  await page.click('#btnCreateRole');
  const modal = page.locator('#roleModal');
  await expect(modal).toHaveClass(/active/);
  await expect(modal.locator('#fRoleArea')).toHaveValue('hrflow');
  await expect(modal.locator('#fRoleArea')).toBeEnabled();
  await expect(modal.locator('input[data-perm-key^="desk."]')).toHaveCount(0);
  await expect(modal.locator('input[data-perm-key="hr.employee.read"]')).toHaveCount(1);

  await modal.locator('#fRoleArea').selectOption('apps');
  await expect(modal.locator('input[data-perm-key^="hr."]')).toHaveCount(0);
  await expect(modal.locator('input[data-perm-key^="desk."]')).toHaveCount(7);
  await modal.locator('#fRoleName').fill('Desk viewer');
  await modal.locator('input[data-perm-key="desk.ticket.write"]').check();
  await expect(modal.locator('input[data-perm-key="desk.ticket.read"]')).toBeChecked();
  await modal.locator('#roleModalSaveBtn').click();
  await expect(modal).not.toHaveClass(/active/);

  const row = page.locator('#rolesTableBody tr:has-text("Desk viewer")');
  await expect(row).toHaveAttribute('data-role-area', 'apps');
  await expect(row.locator('.role-area-label')).toHaveText('Contracts and Support Desk');

  // Editing keeps the area fixed.
  await row.locator('.btn-edit-role').click();
  await expect(modal.locator('#fRoleArea')).toHaveValue('apps');
  await expect(modal.locator('#fRoleArea')).toBeDisabled();
  await expect(modal.locator('input[data-perm-key^="hr."]')).toHaveCount(0);
  await page.click('#roleModalCancelBtn');

  expect(errors).toEqual([]);
});

// ---------------------------------------------------------------------------
// API mode: a normal page load against stubbed /api routes (no mock data), so the real
// requests, their order and the server's answers drive the Users page.
// ---------------------------------------------------------------------------

const ADMIN_SESSION = {
  portal: 'admin', roles: ['Super-Admin'], employee_id: null, name: 'Admin One',
  permissions: ['system.roles.manage', 'system.users.manage'],
};
const API_ROLES = [
  { id: 2, name: 'HR-Admin', description: 'x', system_key: 'hr_admin', area: 'hrflow', is_locked: false, user_count: 1, permissions: ['hr.employee.read'] },
  { id: 11, name: 'Sample desk role', description: 'x', system_key: null, area: 'apps', is_locked: false, user_count: 0, permissions: ['desk.ticket.read'] },
];
const hrAdmin = { id: 2, name: 'HR-Admin', system_key: 'hr_admin', area: 'hrflow' };
const deskRole = { id: 11, name: 'Sample desk role', system_key: null, area: 'apps' };

function externalUser(id, name, role, appRole) {
  return { id, email: `${name.split(' ')[0].toLowerCase()}@example.test`, name, employee_id: null, employee_name: null,
    is_external: true, archived_at: null, role, app_role: appRole };
}

// users: the stored state, changed by the PUT handler. onPut(request, body) returns { status, body } or a promise.
async function openUsersApiMode(page, users, onPut, { delayRoles, roles = API_ROLES } = {}) {
  const calls = { put: [], usersLoads: 0 };
  await page.route('**/api/**', async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const json = (status, body) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
    if (url.pathname === '/api/auth/me') return json(200, ADMIN_SESSION);
    if (url.pathname === '/api/access/catalog') return json(200, []);
    if (url.pathname === '/api/access/roles') {
      if (delayRoles) await delayRoles();
      return json(200, roles);
    }
    if (url.pathname === '/api/access/users' && req.method() === 'GET') { calls.usersLoads += 1; return json(200, users); }
    const m = url.pathname.match(/^\/api\/access\/users\/(\d+)\/role$/);
    if (m && req.method() === 'PUT') {
      const body = JSON.parse(req.postData() || '{}');
      calls.put.push({ userId: Number(m[1]), ...body });
      const answer = await onPut(Number(m[1]), body);
      return json(answer.status, answer.body);
    }
    return json(200, []);
  });
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#adminSidebar')).toBeVisible({ timeout: 10000 });
  await page.click('#systemRailBtn');
  await page.click('#systemNavUsers');
  await expect(page.locator('#a-system-users')).toBeVisible();
  return calls;
}

test('API mode: when the second change is refused, the page says which role was saved and shows the stored state', async ({ page }) => {
  const users = [externalUser(21, 'Priya Field', hrAdmin, null)];
  const calls = await openUsersApiMode(page, users, (userId, body) => {
    if (body.area === 'apps' && body.role_id === 11) {
      users[0] = { ...users[0], app_role: deskRole };  // stored
      return { status: 200, body: users[0] };
    }
    return { status: 409, body: { detail: 'Made-up refusal for the test.' } };
  });
  const tbody = page.locator('#systemUsersTableBody');
  const row = tbody.locator('tr:has-text("Priya Field")');
  await expect(row.locator('.badge-role')).toHaveText('HR-Admin');
  const loadsBefore = calls.usersLoads;

  const modal = page.locator('#assignRolesModal');
  await row.locator('.btn-assign-roles').click();
  await expect(modal).toHaveClass(/active/);
  await modal.locator('#assignAppRoleChecklist input[data-app-role-name="Sample desk role"]').check();
  await modal.locator('#assignRolesChecklist label:has-text("No HRFlow role") input').check();
  await page.click('#assignRolesSaveBtn');

  // The new app role goes first and is stored; clearing the HRFlow role is refused.
  await expect(page.locator('.toast-error').last())
    .toHaveText(/App role saved\. HRFlow role not saved: Made-up refusal for the test\./);
  expect(calls.put).toEqual([
    { userId: 21, role_id: 11, area: 'apps' },
    { userId: 21, role_id: null, area: 'hrflow' },
  ]);
  // The list is loaded again and the modal shows what is stored now.
  await expect.poll(() => calls.usersLoads).toBeGreaterThan(loadsBefore);
  await expect(row.locator('.badge-app-role')).toHaveText('Apps: Sample desk role');
  await expect(row.locator('.badge-role')).toHaveText('HR-Admin');
  await expect(modal).toHaveClass(/active/);
  await expect(modal.locator('#assignRolesChecklist input[data-role-name="HR-Admin"]')).toBeChecked();
  await expect(modal.locator('#assignAppRoleChecklist input[data-app-role-name="Sample desk role"]')).toBeChecked();
});

test('API mode: a slow save and a slow modal load never touch the user picked afterwards', async ({ page }) => {
  const users = [externalUser(21, 'Priya Field', hrAdmin, null), externalUser(22, 'Omar Hale', hrAdmin, null)];
  let releasePut;
  const putHeld = new Promise((resolve) => { releasePut = resolve; });
  let holdRoles = false;
  let releaseRoles;
  const calls = await openUsersApiMode(page, users, async (userId, body) => {
    await putHeld;
    const i = users.findIndex(u => u.id === userId);
    users[i] = body.area === 'apps'
      ? { ...users[i], app_role: body.role_id === 11 ? deskRole : null }
      : { ...users[i], role: null };
    return { status: 200, body: users[i] };
  }, { delayRoles: () => (holdRoles ? new Promise((resolve) => { releaseRoles = resolve; }) : null) });

  const modal = page.locator('#assignRolesModal');
  const title = page.locator('#assignRolesModalTitle');

  // Save for Priya is in flight...
  await page.locator('#systemUsersTableBody tr:has-text("Priya Field") .btn-assign-roles').click();
  await expect(title).toHaveText(/Priya Field/);
  await modal.locator('#assignAppRoleChecklist input[data-app-role-name="Sample desk role"]').check();
  await modal.locator('#assignRolesChecklist label:has-text("No HRFlow role") input').check();
  await page.click('#assignRolesSaveBtn');
  await expect.poll(() => calls.put.length).toBe(1);

  // ...while the modal is opened for Omar (through the same function the row button calls).
  await page.evaluate(() => window.openAssignRolesModal(22));
  await expect(title).toHaveText(/Omar Hale/);
  releasePut();

  // Both of Priya's changes went to Priya only, and finishing them does not close Omar's modal.
  await expect(page.locator('#systemUsersTableBody tr:has-text("Priya Field") .badge-app-role')).toHaveText('Apps: Sample desk role');
  expect(calls.put).toEqual([
    { userId: 21, role_id: 11, area: 'apps' },
    { userId: 21, role_id: null, area: 'hrflow' },
  ]);
  expect(users.find(u => u.id === 22)).toMatchObject({ role: hrAdmin, app_role: null });
  await expect(modal).toHaveClass(/active/);
  await expect(title).toHaveText(/Omar Hale/);
  await expect(page.locator('#systemUsersTableBody tr:has-text("Omar Hale") .badge-app-role')).toHaveCount(0);

  // A slow modal load for Priya that finishes after Omar was picked does not replace Omar's modal.
  holdRoles = true;
  const slowOpen = page.evaluate(() => window.openAssignRolesModal(21));
  await expect.poll(() => typeof releaseRoles).toBe('function');
  holdRoles = false;
  await page.evaluate(() => window.openAssignRolesModal(22));
  await expect(title).toHaveText(/Omar Hale/);
  releaseRoles();
  await slowOpen;
  await expect(title).toHaveText(/Omar Hale/);
  await expect(modal.locator('#assignAppRoleChecklist label:has-text("No app role") input')).toBeChecked();
});

test('API mode: a refused change does not reopen a dialog the person already closed', async ({ page }) => {
  const users = [externalUser(21, 'Priya Field', hrAdmin, null)];
  let releaseRefusal;
  const refusalHeld = new Promise((resolve) => { releaseRefusal = resolve; });
  const calls = await openUsersApiMode(page, users, async (userId, body) => {
    if (body.area === 'apps') {
      users[0] = { ...users[0], app_role: deskRole };
      return { status: 200, body: users[0] };
    }
    await refusalHeld;
    return { status: 409, body: { detail: 'Made-up refusal for the test.' } };
  });
  const modal = page.locator('#assignRolesModal');
  await page.locator('#systemUsersTableBody tr:has-text("Priya Field") .btn-assign-roles').click();
  await expect(modal).toHaveClass(/active/);
  await modal.locator('#assignAppRoleChecklist input[data-app-role-name="Sample desk role"]').check();
  await modal.locator('#assignRolesChecklist label:has-text("No HRFlow role") input').check();
  await page.click('#assignRolesSaveBtn');
  await expect.poll(() => calls.put.length).toBe(2);

  // The person closes the dialog while the second change is still on its way.
  await page.evaluate(() => closeModal('assignRolesModal'));
  await expect(modal).not.toHaveClass(/active/);
  releaseRefusal();

  await expect(page.locator('.toast-error').last())
    .toHaveText(/App role saved\. HRFlow role not saved: Made-up refusal for the test\./);
  await expect(page.locator('#systemUsersTableBody tr:has-text("Priya Field") .badge-app-role')).toHaveText('Apps: Sample desk role');
  // The save has finished (its button is back) and the dialog stayed closed.
  await expect(page.locator('#assignRolesSaveBtn')).toBeEnabled();
  await expect(modal).not.toHaveClass(/active/);
});

test('API mode: a suggested app role is built in but can be deleted, and its button says so', async ({ page }) => {
  const agent = { id: 31, name: 'Support agent', description: 'Suggested: works tickets and contracts, with amounts',
    system_key: 'support_agent', area: 'apps', is_locked: false, user_count: 0, permissions: ['desk.ticket.read'] };
  await openUsersApiMode(page, [], () => ({ status: 200, body: {} }), { roles: [...API_ROLES, agent] });
  await page.click('#systemNavRoles');
  await expect(page.locator('#a-system-roles')).toBeVisible();
  const agentRow = page.locator('#rolesTableBody tr[data-role-id="31"]');
  await expect(agentRow).toContainText('Built-in role');
  const del = agentRow.locator('.btn-delete-role');
  await expect(del).toBeEnabled();
  await expect(del).toHaveAttribute('aria-label', 'Delete role');
  await expect(del).toHaveAttribute('title', 'Delete role');
  // The seeded HR-Admin is unlocked too and says the same.
  await expect(page.locator('#rolesTableBody tr[data-role-id="2"] .btn-delete-role')).toHaveAttribute('aria-label', 'Delete role');
});
