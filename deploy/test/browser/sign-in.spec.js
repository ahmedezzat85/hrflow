// SIGN-2a: a made-up person signs in to HRFlow in a browser through the fake Google and the HTTPS front door.
import { test, expect } from '@playwright/test';

const FAKE_GOOGLE = 'http://127.0.0.1:58082';
const PERSON = { email: 'test.admin@example.test', name: 'Test Admin' }; // made by deploy/test/browser.sh

async function setGoogle(request, mode) {
  const res = await request.post(`${FAKE_GOOGLE}/_test/mode`, { form: { mode } });
  expect(res.ok()).toBeTruthy();
}

async function signInAs(page, email, name = '') {
  await page.goto('/');
  await page.locator('a.login-google-btn').click();
  await expect(page).toHaveURL(/127\.0\.0\.1:58082\/o\/oauth2\/v2\/auth/);
  await page.locator('input[name=email]').fill(email);
  await page.locator('input[name=name]').fill(name);
  await page.getByRole('button', { name: 'Continue' }).click();
}

test.afterEach(async ({ request }) => { await setGoogle(request, 'normal'); });

test('a made-up person signs in to HRFlow', async ({ page, context }) => {
  await signInAs(page, PERSON.email, PERSON.name);
  await expect(page).toHaveURL(/^https:\/\/hrflow\.demo\.localhost:58443\/$/);
  await expect(page.locator('a.login-google-btn')).toHaveCount(0);
  const me = await page.evaluate(async () => (await fetch('/api/auth/me', { credentials: 'same-origin' })).json());
  expect(me.name).toBe(PERSON.name);
  expect(me.roles).toContain('Super-Admin');
  const cookies = await context.cookies('https://hrflow.demo.localhost:58443');
  expect(cookies.map((c) => c.name)).toContain('hrflow_session');
});

test('an unknown person is refused with a message', async ({ page }) => {
  await signInAs(page, 'nobody@example.test');
  await expect(page.getByText('This Google account is not registered in HRFlow', { exact: false })).toBeVisible();
});

test('cancelling at Google shows the cancelled message', async ({ page }) => {
  await page.goto('/');
  await page.locator('a.login-google-btn').click();
  await page.getByRole('button', { name: 'Cancel' }).click();
  await expect(page.getByText('Sign-in was cancelled', { exact: false })).toBeVisible();
});

test('Google refusing the code ends in a failed sign-in', async ({ page, request }) => {
  await setGoogle(request, 'refused');
  await signInAs(page, PERSON.email);
  await expect(page.getByText('Sign-in failed. Please try again.')).toBeVisible();
});

test('Google unavailable shows the unavailable message', async ({ page, request }) => {
  await setGoogle(request, 'unavailable');
  await signInAs(page, PERSON.email);
  await expect(page.getByText('Could not reach Google', { exact: false })).toBeVisible();
});
