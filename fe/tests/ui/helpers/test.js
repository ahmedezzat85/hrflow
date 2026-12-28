import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { test as base, expect } from '@playwright/test';

// Every spec takes `test` and `expect` from here, not from '@playwright/test' (outside-files.spec.js checks it).
// src/index.html loads its fonts, Font Awesome and Chart.js from outside servers. The tests answer those requests from
// the same versions in node_modules, so that no test needs the internet or fails when one of those servers does.
const folder = (name) => fileURLToPath(new URL(`../../../node_modules/${name}`, import.meta.url));
const TYPES = { css: 'text/css', js: 'text/javascript', woff2: 'font/woff2', ttf: 'font/ttf' };

const FONTS = { Inter: folder('@fontsource-variable/inter'), Sora: folder('@fontsource-variable/sora') };
const fontCss = () => Object.entries(FONTS).map(([family, dir]) => readFileSync(join(dir, 'index.css'), 'utf8')
  .replaceAll(`'${family} Variable'`, `'${family}'`)
  .replaceAll('./files/', `https://fonts.googleapis.com/${family}/files/`)).join('\n');

const OUTSIDE = [
  [/^https:\/\/fonts\.googleapis\.com\/css2\?/, () => ({ body: fontCss(), contentType: TYPES.css })],
  [/^https:\/\/fonts\.googleapis\.com\/(Inter|Sora)\/(files\/[\w-]+\.woff2)$/, (m) => ({ path: join(FONTS[m[1]], m[2]) })],
  [/^https:\/\/cdnjs\.cloudflare\.com\/ajax\/libs\/font-awesome\/6\.5\.1\/((?:css|webfonts)\/[\w.-]+)$/,
    (m) => ({ path: join(folder('@fortawesome/fontawesome-free'), m[1]) })],
  // jsDelivr makes the .min.js name itself; the package's file is already minified
  [/^https:\/\/cdn\.jsdelivr\.net\/npm\/chart\.js@4\.4\.1\/dist\/chart\.umd\.min\.js$/,
    () => ({ path: join(folder('chart.js'), 'dist/chart.umd.js') })],
];

async function answerFromHere(context) {
  for (const [url, answer] of OUTSIDE) {
    await context.route(url, (route) => {
      const file = answer(route.request().url().match(url));
      const contentType = file.contentType || TYPES[file.path.split('.').pop()];
      return route.fulfill({ ...file, contentType, headers: { 'access-control-allow-origin': '*' } });
    });
  }
}

export const test = base.extend({
  // The `page` and `context` of a test, and every context a test opens itself, are made by browser.newContext
  browser: [async ({ browser }, use) => {
    const newContext = browser.newContext.bind(browser);
    browser.newContext = async (options) => {
      const context = await newContext(options);
      await answerFromHere(context);
      return context;
    };
    await use(browser);
    browser.newContext = newContext;
  }, { scope: 'worker' }],
});

export { expect };
