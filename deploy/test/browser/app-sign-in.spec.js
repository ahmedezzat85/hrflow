// SIGN-2d: a person signed out of everything opens Support, signs in once at the fake Google through HRFlow, and
// lands in Support with a session. Runs on the test stack through the HTTPS front door.
import { test, expect } from '@playwright/test';

const FAKE_GOOGLE = 'http://127.0.0.1:58082';
const HRFLOW = 'https://hrflow.demo.localhost:58443';
const SUPPORT = 'https://support.demo.localhost:58443';
const AGENT = { email: 'test.agent@example.test', name: 'Test Agent' }; // made by deploy/test/app_person.py

// Addresses are compared without their query, so a failure message never shows sign-in codes or state.
async function expectAt(page, address) {
  await expect.poll(() => { const u = new URL(page.url()); return u.origin + u.pathname; }).toBe(address);
}

// Support's /desk page answers at /desk/ (its page server adds the slash).
async function expectAtDesk(page) {
  await expectAt(page, `${SUPPORT}/desk/`);
}

async function openSupport(page) {
  await page.goto(`${SUPPORT}/api/session/start?next=/desk`);
}

async function atGoogleSignInAs(page, person) {
  await expectAt(page, `${FAKE_GOOGLE}/o/oauth2/v2/auth`);
  await page.locator('input[name=email]').fill(person.email);
  await page.locator('input[name=name]').fill(person.name);
  await page.getByRole('button', { name: 'Continue' }).click();
}

async function supportSession(page) {
  return page.evaluate(async () => {
    const r = await fetch('/api/session', { credentials: 'same-origin' });
    return { status: r.status, body: r.ok ? await r.json() : null };
  });
}

test('a signed-out person opens Support, signs in at Google once and lands in Support', async ({ page, context }) => {
  await openSupport(page);
  await atGoogleSignInAs(page, AGENT);
  await expectAtDesk(page);
  expect(new URL(page.url()).search === '').toBe(true);
  const session = await supportSession(page);
  expect(session.status).toBe(200);
  expect(session.body.name).toBe(AGENT.name);
  expect(session.body.permissions).toEqual(['contracts.client.read', 'desk.ticket.read']);
  expect((await context.cookies(SUPPORT)).map((c) => c.name)).toContain('__Host-support_session');
  expect((await context.cookies(HRFLOW)).map((c) => c.name)).toContain('hrflow_session');

  // Signed in to HRFlow now: a new Support sign-in goes through without Google.
  await context.clearCookies({ domain: 'support.demo.localhost' });
  await openSupport(page);
  await expectAtDesk(page);
  expect((await supportSession(page)).status).toBe(200);
});

test('cancelling at Google shows the HRFlow login page and Support gets no session', async ({ page, context }) => {
  await openSupport(page);
  await expectAt(page, `${FAKE_GOOGLE}/o/oauth2/v2/auth`);
  await page.getByRole('button', { name: 'Cancel' }).click();
  await expectAt(page, `${HRFLOW}/`);
  await expect(page.getByText('Sign-in was cancelled', { exact: false })).toBeVisible();
  expect((await context.cookies(SUPPORT)).map((c) => c.name)).not.toContain('__Host-support_session');
});

test('an unknown person is refused at HRFlow and Support gets no session', async ({ page, context }) => {
  await openSupport(page);
  await atGoogleSignInAs(page, { email: 'nobody@example.test', name: '' });
  await expectAt(page, `${HRFLOW}/`);
  await expect(page.getByText('This Google account is not registered in HRFlow', { exact: false })).toBeVisible();
  expect((await context.cookies(SUPPORT)).map((c) => c.name)).not.toContain('__Host-support_session');
});
