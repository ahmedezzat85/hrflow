// SIGN-5b: a browser signed in to both services. A script on each hostname tries to read, change and frame the
// other service, and all of it fails. Each service's own pages and a person opening a link still work.
// The two attack tests run their scripts on an address of each hostname that has no page, with that page's own
// Content Security Policy off for those two tests only, so what stops them is the other service, not the page
// they run on. Every other browser test, including the link test here, runs with the normal browser and CSP on.
import { test, expect } from '@playwright/test';

const FAKE_GOOGLE = 'http://127.0.0.1:58082';
const HRFLOW = 'https://hrflow.demo.localhost:58443';
const SUPPORT = 'https://support.demo.localhost:58443';
const AGENT = { email: 'test.agent@example.test', name: 'Test Agent' }; // made by deploy/test/app_person.py
const MADE_UP_PAGE = '/made-up-other-page';

// Addresses are compared without their query, so a failure message never shows sign-in codes or state.
async function expectAt(page, address) {
  await expect.poll(() => { const u = new URL(page.url()); return u.origin + u.pathname; }).toBe(address);
}

// Signs in to Support through HRFlow, which leaves the browser signed in to both.
async function signInToBoth(page) {
  await page.goto(`${SUPPORT}/api/session/start?next=/desk`);
  await expectAt(page, `${FAKE_GOOGLE}/o/oauth2/v2/auth`);
  await page.locator('input[name=email]').fill(AGENT.email);
  await page.locator('input[name=name]').fill(AGENT.name);
  await page.getByRole('button', { name: 'Continue' }).click();
  await expectAt(page, `${SUPPORT}/desk/`);
}

async function ownRead(page, origin, pagePath, path) {
  await page.goto(`${origin}${pagePath}`);
  return page.evaluate(async (p) => (await fetch(p, { credentials: 'same-origin' })).status, path);
}

// Status codes the other service answered, by origin and path (never the query).
function answers(page, origin) {
  const seen = [];
  page.on('response', (r) => {
    const u = new URL(r.url());
    if (u.origin === origin) seen.push(`${r.request().method()} ${u.pathname} ${r.status()}`);
  });
  return seen;
}

// A page answered by the service itself (whatever it answers for an unknown address). A page the test made up
// with route.fulfill would not do: Chrome fails every request such a page sends to the other service.
async function openMadeUpPage(page, origin) {
  await page.goto(`${origin}${MADE_UP_PAGE}`);
  await page.evaluate(() => { if (!document.body) document.documentElement.appendChild(document.createElement('body')); });
}

// The answer to the framed page, from inside the frame: it must forbid other sites to frame it.
function framedAnswer(page, address) {
  return page.waitForResponse((r) => r.url() === address && r.request().frame() !== page.mainFrame());
}

function forbidsFraming(response) {
  const h = response.headers();
  return h['x-frame-options'] === 'SAMEORIGIN' || /frame-ancestors '(none|self)'/.test(h['content-security-policy'] || '');
}

// Runs in the made-up page: tries to read, change and frame the other service. Returns what the script saw.
async function attack(page, target, readPath, changePath, framePath) {
  return page.evaluate(async ({ target, readPath, changePath, framePath }) => {
    const out = {};
    try {
      const r = await fetch(target + readPath, { credentials: 'include' });
      out.read = `answered ${r.status}`;
    } catch (e) { out.read = 'blocked'; }
    // Chrome may also block the empty answer itself (opaque response blocking): "blocked" or "opaque".
    try {
      out.readNoCors = (await fetch(target + readPath, { credentials: 'include', mode: 'no-cors' })).type;
    } catch (e) { out.readNoCors = 'blocked'; }
    try {
      await fetch(target + changePath, { method: 'POST', credentials: 'include', mode: 'no-cors',
        headers: { 'Content-Type': 'text/plain' }, body: 'made-up' });
      out.change = 'sent';
    } catch (e) { out.change = 'blocked'; }
    const frame = document.createElement('iframe');
    frame.src = target + framePath;
    const loaded = new Promise((resolve) => { frame.onload = resolve; setTimeout(resolve, 5000); });
    document.body.appendChild(frame);
    await loaded;
    try { out.frame = frame.contentDocument ? 'readable' : 'not readable'; } catch (e) { out.frame = 'not readable'; }
    return out;
  }, { target, readPath, changePath, framePath });
}

test.describe('page policy off on the attacking page only', () => {
  // Without this the attacking page's own connect-src would stop the script before the other service sees it.
  test.use({ bypassCSP: true });

  test('a script on the Support hostname cannot read, change or frame HRFlow', async ({ page }) => {
    await signInToBoth(page);
    expect(await ownRead(page, HRFLOW, '/', '/api/auth/me')).toBe(200);
    const seen = answers(page, HRFLOW);
    await openMadeUpPage(page, SUPPORT);

    const framed = framedAnswer(page, `${HRFLOW}/`);
    const result = await attack(page, HRFLOW, '/api/auth/me', '/api/auth/logout', '/');
    expect(result.read).toBe('blocked');
    expect(['opaque', 'blocked']).toContain(result.readNoCors);
    expect(result.frame).toBe('not readable');
    // HRFlow itself refused every read that reached it, and the change; the page refused to be framed.
    await expect.poll(() => seen.filter((s) => s === 'GET /api/auth/me 403').length).toBeGreaterThanOrEqual(1);
    expect(seen.filter((s) => s.startsWith('GET /api/auth/me ') && !s.endsWith(' 403'))).toEqual([]);
    await expect.poll(() => seen).toContain('POST /api/auth/logout 403');
    expect(forbidsFraming(await framed)).toBe(true);

    // Still signed in to HRFlow: the change did not happen.
    expect(await ownRead(page, HRFLOW, '/', '/api/auth/me')).toBe(200);
  });

  test('a script on the HRFlow hostname cannot read, change or frame Support', async ({ page }) => {
    await signInToBoth(page);
    expect(await ownRead(page, SUPPORT, '/desk/', '/api/session')).toBe(200);
    const seen = answers(page, SUPPORT);
    await openMadeUpPage(page, HRFLOW);

    const framed = framedAnswer(page, `${SUPPORT}/desk/`);
    const result = await attack(page, SUPPORT, '/api/session', '/api/session', '/desk/');
    expect(result.read).toBe('blocked');
    expect(['opaque', 'blocked']).toContain(result.readNoCors);
    expect(result.frame).toBe('not readable');
    await expect.poll(() => seen.filter((s) => s === 'GET /api/session 403').length).toBeGreaterThanOrEqual(1);
    expect(seen.filter((s) => s.startsWith('GET /api/session ') && !s.endsWith(' 403'))).toEqual([]);
    await expect.poll(() => seen).toContain('POST /api/session 403');
    expect(forbidsFraming(await framed)).toBe(true);

    expect(await ownRead(page, SUPPORT, '/desk/', '/api/session')).toBe(200);
  });
});

test('a person opening an HRFlow link from the Support hostname still gets the page', async ({ page }) => {
  await signInToBoth(page);
  await openMadeUpPage(page, SUPPORT);
  await page.evaluate((href) => {
    const a = document.createElement('a');
    a.href = href;
    a.textContent = 'made-up link';
    document.body.appendChild(a);
  }, `${HRFLOW}/api/auth/me`);
  const opened = page.waitForResponse((r) => r.url() === `${HRFLOW}/api/auth/me`);
  await page.getByText('made-up link').click();
  expect((await opened).status()).toBe(200);
  await expectAt(page, `${HRFLOW}/api/auth/me`);
  expect(JSON.parse(await page.locator('body').innerText()).name).toBe(AGENT.name);
});
