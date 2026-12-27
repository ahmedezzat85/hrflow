import { test, expect } from '@playwright/test';

// SIGN-1a: Contracts and Support Desk permissions on the Access page, and the plain page for a person who has
// app permissions only and no employee record (mock mode, made-up people).

function collectErrors(page) {
  const errors = [];
  page.on('pageerror', (err) => errors.push(String(err)));
  page.on('console', (msg) => { if (msg.type() === 'error' && !msg.location().url.includes('favicon')) errors.push(msg.text()); });
  return errors;
}

test('App-only person sees a plain page naming their apps and no error', async ({ page }) => {
  const errors = collectErrors(page);
  await page.goto('/?mock=apps', { waitUntil: 'domcontentloaded' });

  const screen = page.locator('#apps-only-screen');
  await expect(screen).toBeVisible({ timeout: 10000 });
  await expect(screen.locator('h1')).toHaveText('HRFlow has nothing for you yet');
  await expect(page.locator('#appsOnlyList li')).toHaveText(['Contracts', 'Support Desk']);
  await expect(page.locator('#employee-app')).not.toHaveClass(/active/);
  await expect(page.locator('#admin-app')).not.toHaveClass(/active/);
  await expect(page.locator('#login-screen')).toBeHidden();
  await expect(page.locator('.toast')).toHaveCount(0);
  expect(errors).toEqual([]);

  // Sign-out leaves the plain page (mock mode has no backend, so the sign-out request itself fails quietly).
  await page.click('#appsOnlySignOut');
  await expect(screen).toBeHidden();
  await expect(page.locator('#login-screen')).toBeVisible();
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
  await expect(modal.locator('.perm-group-section', { hasText: 'Support Desk' })).toBeVisible();
  await expect(modal.locator('.perm-group-section', { hasText: 'Contracts' }).first()).toBeVisible();
  await modal.locator('input[data-perm-key="desk.ticket.write"]').check();
  await expect(modal.locator('input[data-perm-key="desk.ticket.read"]')).toBeChecked();
  expect(errors).toEqual([]);
});
