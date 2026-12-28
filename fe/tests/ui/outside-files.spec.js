import { readdirSync, readFileSync } from 'node:fs';
import { test, expect } from './helpers/test.js';

const HERE = new URL('./', import.meta.url);

test('every spec takes test and expect from helpers/test.js', () => {
  const direct = readdirSync(HERE).filter((name) => name.endsWith('.spec.js')
    && /from ['"]@playwright\/test['"]/.test(readFileSync(new URL(name, HERE), 'utf8')));
  expect(direct).toEqual([]);
});

for (const [name, open] of [
  ['the page of a test', (page) => page],
  ['a context that a test opens itself', async (page, browser) => (await browser.newContext()).newPage()],
]) {
  test(`fonts, icons and charts come from node_modules: ${name}`, async ({ page: own, browser, baseURL }) => {
    const page = await open(own, browser);
    const outside = [];
    page.on('response', async (r) => {
      if (!r.url().startsWith(baseURL) && r.url().startsWith('http')) outside.push([r.url(), r.status(), await r.serverAddr()]);
    });
    await page.goto(`${baseURL}/?mock=admin`);
    const loaded = await page.evaluate(async () => {
      const faces = await Promise.all(['16px Inter', '16px Sora', '900 16px "Font Awesome 6 Free"'].map((f) => document.fonts.load(f, 'A\uf015')));
      return { faces: faces.map((f) => f.length > 0), chart: window.Chart?.version };
    });
    expect(loaded).toEqual({ faces: [true, true, true], chart: '4.4.1' });
    expect(outside.length).toBeGreaterThanOrEqual(6);
    for (const [url, status, server] of outside) expect([url, status, server]).toEqual([url, 200, null]); // no server answered
    if (page !== own) await page.context().close();
  });
}
