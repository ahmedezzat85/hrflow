import { test, expect } from './helpers/test.js';

// SIGN-1a: Contracts and Support Desk permissions on the Access page. The plain page for app-only people that 1a
// added is now the home page (SIGN-6c); its tests are in home.spec.js.

function collectErrors(page) {
  const errors = [];
  page.on('pageerror', (err) => errors.push(String(err)));
  page.on('console', (msg) => { if (msg.type() === 'error' && !msg.location().url.includes('favicon')) errors.push(msg.text()); });
  return errors;
}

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
