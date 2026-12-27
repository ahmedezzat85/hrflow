// SIGN-4a: a made-up person signed in to Support is archived in HRFlow by the made-up admin; their Support session
// ends within a minute. Runs on the test stack through the HTTPS front door; deploy/test/app_person.py brings the
// person back before each run.
import { test, expect } from '@playwright/test';

const FAKE_GOOGLE = 'http://127.0.0.1:58082';
const HRFLOW = 'https://hrflow.demo.localhost:58443';
const SUPPORT = 'https://support.demo.localhost:58443';
const ADMIN = { email: 'test.admin@example.test', name: 'Test Admin' }; // made by deploy/test/browser.sh
const LEAVER = { email: 'test.leaver@example.test', name: 'Test Leaver' }; // made by deploy/test/app_person.py

// Addresses are compared without their query, so a failure message never shows sign-in codes or state.
async function expectAt(page, address) {
  await expect.poll(() => { const u = new URL(page.url()); return u.origin + u.pathname; }).toBe(address);
}

async function atGoogleSignInAs(page, person) {
  await expectAt(page, `${FAKE_GOOGLE}/o/oauth2/v2/auth`);
  await page.locator('input[name=email]').fill(person.email);
  await page.locator('input[name=name]').fill(person.name);
  await page.getByRole('button', { name: 'Continue' }).click();
}

async function supportSessionStatus(page) {
  return page.evaluate(async () => (await fetch('/api/session', { credentials: 'same-origin' })).status);
}

test('archiving a person in HRFlow ends their Support session within a minute', async ({ browser }) => {
  test.setTimeout(120000);
  const leaverContext = await browser.newContext();
  const adminContext = await browser.newContext();
  try {
    const leaver = await leaverContext.newPage();
    await leaver.goto(`${SUPPORT}/api/session/start?next=/desk`);
    await atGoogleSignInAs(leaver, LEAVER);
    await expectAt(leaver, `${SUPPORT}/desk/`);
    expect(await supportSessionStatus(leaver)).toBe(200);

    const admin = await adminContext.newPage();
    await admin.goto(`${HRFLOW}/`);
    await admin.locator('a.login-google-btn').click();
    await atGoogleSignInAs(admin, ADMIN);
    await expectAt(admin, `${HRFLOW}/`);
    const archived = await admin.evaluate(async (email) => {
      const list = await fetch(`/api/access/users?search=${encodeURIComponent(email)}`, { credentials: 'same-origin' });
      const row = (await list.json()).find((u) => u.email === email);
      if (!row) return 'person not found';
      const r = await fetch(`/api/access/users/${row.id}/archive`, { method: 'POST', credentials: 'same-origin' });
      return r.status;
    }, LEAVER.email);
    expect(archived).toBe(200);

    const started = Date.now();
    await expect.poll(() => supportSessionStatus(leaver), { timeout: 60000, intervals: [1000] }).toBe(401);
    expect(Date.now() - started).toBeLessThan(60000);
  } finally {
    await leaverContext.close();
    await adminContext.close();
  }
});
