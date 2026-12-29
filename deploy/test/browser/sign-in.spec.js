// SIGN-2a: a made-up person signs in to HRFlow in a browser through the fake Google and the HTTPS front door.
import { test, expect } from '@playwright/test';

const FAKE_GOOGLE = 'http://127.0.0.1:58082';
const PERSON = { email: 'test.admin@example.test', name: 'Test Admin' }; // made by deploy/test/browser.sh

// Addresses are compared without their query, so a failure message never shows sign-in codes or state.
async function expectAt(page, address) {
  await expect.poll(() => { const u = new URL(page.url()); return u.origin + u.pathname; }).toBe(address);
}

async function setGoogle(request, mode) {
  const res = await request.post(`${FAKE_GOOGLE}/_test/mode`, { form: { mode } });
  expect(res.ok()).toBeTruthy();
}

async function signInAs(page, email, name = '') {
  await page.goto('/');
  await page.locator('a.login-google-btn').click();
  await expectAt(page, `${FAKE_GOOGLE}/o/oauth2/v2/auth`);
  await page.locator('input[name=email]').fill(email);
  await page.locator('input[name=name]').fill(name);
  await page.getByRole('button', { name: 'Continue' }).click();
}

test.afterEach(async ({ request }) => { await setGoogle(request, 'normal'); });

test('a made-up person signs in to HRFlow', async ({ page, context }) => {
  await signInAs(page, PERSON.email, PERSON.name);
  await expectAt(page, 'https://hrflow.demo.localhost:58443/');
  expect(new URL(page.url()).search === '').toBe(true);
  await expect(page.locator('a.login-google-btn')).toHaveCount(0);
  const me = await page.evaluate(async () => (await fetch('/api/auth/me', { credentials: 'same-origin' })).json());
  expect(me.name).toBe(PERSON.name);
  expect(me.roles).toContain('Super-Admin');
  const cookies = await context.cookies('https://hrflow.demo.localhost:58443');
  expect(cookies.map((c) => c.name)).toContain('hrflow_session');
});

test('a test person signs in with one button', async ({ page }) => {
  await page.goto('/');
  await page.locator('a.login-google-btn').click();
  await page.getByRole('button', { name: PERSON.name, exact: true }).click();
  await expectAt(page, 'https://hrflow.demo.localhost:58443/');
  const me = await page.evaluate(async () => (await fetch('/api/auth/me', { credentials: 'same-origin' })).json());
  expect(me.name).toBe(PERSON.name);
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
