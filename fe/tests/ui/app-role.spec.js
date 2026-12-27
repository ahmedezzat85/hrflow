import { test, expect } from '@playwright/test';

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
  await expect(modal.locator('#assignRolesChecklist input[data-role-name="Support agent"]')).toHaveCount(0);
  await expect(modal.locator('#assignAppRoleChecklist input[data-app-role-name="HR-Admin"]')).toHaveCount(0);
  await appChoice('Support agent').check();
  await modal.locator('#assignRolesSaveBtn').click();
  await expect(modal).not.toHaveClass(/active/);
  await expect(alexRow.locator('.badge-role')).toHaveText('HR-Admin');
  await expect(alexRow.locator('.badge-app-role')).toHaveText('Apps: Support agent');

  // Change
  await alexRow.locator('.btn-assign-roles').click();
  await expect(appChoice('Support agent')).toBeChecked();
  await appChoice('Contracts officer').check();
  await modal.locator('#assignRolesSaveBtn').click();
  await expect(alexRow.locator('.badge-app-role')).toHaveText('Apps: Contracts officer');
  await expect(alexRow.locator('.badge-role')).toHaveText('HR-Admin');

  // The role filter finds people by either role.
  await page.selectOption('#systemUsersRoleFilter', 'Contracts officer');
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
  await modal.locator('#assignAppRoleChecklist input[data-app-role-name="Support agent"]').check();
  await modal.locator('#assignRolesSaveBtn').click();
  await expect(modal).not.toHaveClass(/active/);
  await expect(priyaRow.locator('.badge-role')).toHaveCount(0);
  await expect(priyaRow.locator('.badge-app-role')).toHaveText('Apps: Support agent');

  // Clearing both is refused and nothing changes.
  await priyaRow.locator('.btn-assign-roles').click();
  await modal.locator('#assignAppRoleChecklist label:has-text("No app role") input').check();
  await modal.locator('#assignRolesSaveBtn').click();
  await expect(page.locator('.toast').filter({ hasText: 'An external user must have a role' }).first()).toBeVisible();
  await expect(modal).toHaveClass(/active/);
  await page.click('#assignRolesCancelBtn');
  await expect(priyaRow.locator('.badge-app-role')).toHaveText('Apps: Support agent');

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
