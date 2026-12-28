import { test, expect } from './helpers/test.js';

// SIGN-6f: the layout, names, empty page and readability of Home (round-0/home.md, D-088). Made-up people; nothing
// leaves the test browser.

const SUPPORT = 'https://support.demo.localhost';
const APPS = [
  { id: 'contracts', name: 'Contracts', url: `${SUPPORT}/contracts/` },
  { id: 'desk', name: 'Support Desk', url: `${SUPPORT}/desk/` },
];
const AREAS = ['finance', 'payroll', 'hr', 'system'];

// A person with `count` cards: the two apps first, then HRFlow areas.
const person = (count, extra = {}) => ({
  portal: 'admin', roles: ['Made-up role'], employee_id: null, name: 'Hany Nasser',
  permissions: ['finance.report.read', 'desk.ticket.read'], app_links: [],
  apps: [{ id: 'hrflow', name: 'HRFlow', url: null }, ...APPS.slice(0, count)],
  hrflow_areas: AREAS.slice(0, Math.max(0, count - 2)), landing: 'home', ...extra,
});

const WAITING = { finance: { state: 'ok', items: [{ id: 'bills_to_approve', count: 4 }, { id: 'payment_details_to_verify', count: 2 }] },
  payroll: { state: 'ok', items: [] }, hr: { state: 'ok', items: [{ id: 'requests_to_approve', count: 3 }] }, system: { state: 'ok', items: [] } };

async function open(page, session) {
  const asked = [];
  await page.route('**/api/**', async (route) => {
    const path = new URL(route.request().url()).pathname;
    asked.push(path);
    const body = path === '/api/auth/me' ? session : (path === '/api/home/waiting' ? { cards: WAITING } : []);
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
  });
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#home-screen')).toBeVisible({ timeout: 15000 });
  return asked;
}

// Counts in and fonts loaded: nothing moves the cards after this.
async function settled(page) {
  await expect(page.locator('#homeCards [data-waiting="hr"]')).toHaveAttribute('data-state', 'waiting');
  await page.evaluate(() => document.fonts.ready.then(() => null));
}

const boxes = (page) => page.locator('#homeCards .home-card').evaluateAll((els) => els.map((e) => {
  const r = e.getBoundingClientRect();
  return { left: Math.round(r.left), top: Math.round(r.top), width: Math.round(r.width), height: Math.round(r.height), bottom: Math.round(r.bottom) };
}));

// Cards in each row, top to bottom.
function rows(list) {
  const byTop = new Map();
  for (const b of list) byTop.set(b.top, [...(byTop.get(b.top) || []), b]);
  return [...byTop.keys()].sort((a, b) => a - b).map((t) => byTop.get(t));
}

for (const [count, shape, size] of [[2, [2], [340, 436]], [3, [3], [336, 276]], [4, [2, 2], [336, 276]],
  [5, [3, 2], [336, 276]], [6, [3, 3], [336, 276]]]) {
  test(`${count} cards: rows of ${shape.join(' and ')}, centred, equal heights, no scrolling at 1440 x 860`, async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 860 });
    await open(page, person(count));
    await expect(page.locator('#homeCards .home-card')).toHaveCount(count);
    const list = await boxes(page);
    const got = rows(list);
    expect(got.map((r) => r.length)).toEqual(shape);
    for (const row of got) {
      expect(new Set(row.map((b) => b.height)).size).toBe(1);
      const middle = (row[0].left + row[row.length - 1].left + row[row.length - 1].width) / 2;
      expect(Math.abs(middle - 720)).toBeLessThanOrEqual(2);
    }
    expect([list[0].width, list[0].height]).toEqual(size);
    expect(Math.max(...list.map((b) => b.bottom))).toBeLessThanOrEqual(860);
    await expect(page.locator('#homeCards .home-card__open').first()).toBeVisible({ visible: count === 2 });
  });
}

test('Contracts and Support Desk have no waiting part and no placeholder for it', async ({ page }) => {
  await open(page, person(6));
  for (const id of ['contracts', 'desk']) {
    await expect(page.locator(`#homeCards [data-card="${id}"] .home-wait`)).toHaveCount(0);
    await expect(page.locator(`#homeCards [data-card="${id}"]`)).toHaveText(/renewals|shared faults/);
  }
});

test('No app: "No apps yet", Check again asks the server again, Sign out is in the account menu', async ({ page }) => {
  const asked = await open(page, person(0));
  await expect(page.locator('#homeEmpty h2')).toHaveText('No apps yet');
  await expect(page.locator('#homeCards .home-card')).toHaveCount(0);
  const before = asked.filter((p) => p === '/api/auth/me').length;
  await page.getByRole('button', { name: 'Check again' }).click();
  await expect.poll(() => asked.filter((p) => p === '/api/auth/me').length).toBeGreaterThan(before);
  await expect(page.locator('#homeEmpty')).toBeVisible({ timeout: 15000 });
  await page.click('#homeAccountBtn');
  await expect(page.locator('#homeSignOutBtn')).toBeVisible();
});

test('Names: a long one is cut in the top bar and wraps in the greeting; Arabic stays whole; none leaves it out', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 860 });
  const long = 'Bartholomew'.repeat(12);
  await open(page, person(2, { name: `${long} Example` }));
  const bar = await page.locator('#homeUserName').evaluate((e) => ({ cut: e.scrollWidth > e.clientWidth, ellipsis: getComputedStyle(e).textOverflow }));
  expect(bar).toEqual({ cut: true, ellipsis: 'ellipsis' });
  const hello = await page.locator('#homeGreeting').evaluate((e) => ({ lines: Math.round(e.getBoundingClientRect().height / parseFloat(getComputedStyle(e).lineHeight)), fits: e.scrollWidth <= e.clientWidth }));
  expect(hello.lines).toBeGreaterThan(1);
  expect(hello.fits).toBe(true);

  await open(page, person(2, { name: 'منى عادل' }));
  await expect(page.locator('#homeGreeting bdi')).toHaveText('منى');
  await expect(page.locator('#homeUserName')).toHaveText('منى عادل');

  await open(page, person(2, { name: '' }));
  await expect(page.locator('#homeGreeting')).toHaveText(/^Good (morning|afternoon|evening)$/);
});

test('Reduced motion: the card does not move on hover', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 860 });  // hover() must not have to scroll
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await open(page, person(6));
  await settled(page);
  const card = page.locator('#homeCards [data-card="hr"]');
  const before = await card.boundingBox();
  await card.hover();
  await expect(card).toHaveCSS('transform', 'none');
  expect((await card.boundingBox()).y).toBe(before.y);
});

test('Without reduced motion the card rises 4px on hover', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 860 });  // hover() must not have to scroll
  await open(page, person(6));
  await settled(page);
  const card = page.locator('#homeCards [data-card="hr"]');
  const before = await card.boundingBox();
  await card.hover();
  await expect.poll(async () => Math.round(before.y - (await card.boundingBox()).y)).toBe(4);
});

for (const count of [2, 6]) {
  test(`Phone, ${count} cards: one column, nothing cut, the account button is 44px`, async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await open(page, person(count));
    const list = await boxes(page);
    expect(new Set(list.map((b) => b.left)).size).toBe(1);
    expect(list[0].height).toBeGreaterThanOrEqual(count === 2 ? 132 : 100);
    const cut = await page.locator('#home-screen *').evaluateAll((els) => els
      .filter((e) => e.checkVisibility() && e.getBoundingClientRect().right > window.innerWidth + 0.5).map((e) => e.className));
    expect(cut).toEqual([]);
    const button = await page.locator('#homeAccountBtn').boundingBox();
    expect([button.width, button.height]).toEqual([44, 44]);
  });
}

// Every visible piece of text on the page: at least 12px, and 4.5 or more against what is painted behind it.
function unreadable() {
  const probe = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
  const rgba = (css) => {
    probe.clearRect(0, 0, 1, 1);
    probe.fillStyle = css;
    probe.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = probe.getImageData(0, 0, 1, 1).data;
    return [r, g, b, a / 255];
  };
  const over = (top, under) => [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3]));
  const lum = (c) => {
    const [r, g, b] = c.map((v) => { const s = v / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const bad = [];
  let seen = 0;
  const screen = document.getElementById('home-screen');
  for (const el of screen.querySelectorAll('*')) {
    const text = [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join('').trim();
    if (!text || !el.checkVisibility()) continue;
    seen += 1;
    const layers = [];
    for (let node = el; node; node = node.parentElement) layers.unshift(rgba(getComputedStyle(node).backgroundColor));
    const bg = layers.reduce((under, top) => over(top, under), [255, 255, 255]);
    const style = getComputedStyle(el);
    const [a, b] = [lum(over(rgba(style.color), bg)), lum(bg)].sort((x, y) => y - x);
    const ratio = (a + 0.05) / (b + 0.05);
    if (ratio < 4.5 || parseFloat(style.fontSize) < 12) bad.push(`${text}: ${ratio.toFixed(2)} at ${style.fontSize}`);
  }
  return { bad, seen };
}

for (const theme of ['light', 'dark']) {
  for (const count of [0, 2, 6]) {
    test(`Readable in ${theme} with ${count} cards`, async ({ page }) => {
      await page.addInitScript((t) => localStorage.setItem('hrflow-theme', t), theme);
      await open(page, person(count));
      await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
      if (count === 6) await expect(page.locator('#homeCards [data-waiting="hr"]')).toHaveAttribute('data-state', 'waiting');
      const result = await page.evaluate(unreadable);
      expect(result.seen).toBeGreaterThan(3);
      expect(result.bad).toEqual([]);
    });
  }
}
