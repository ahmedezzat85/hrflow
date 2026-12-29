// "Start the free year" (CON-11) in a real browser. The API is answered here with made-up data.
import { expect, test, type Page } from "@playwright/test";

import { answerCover } from "./cover-mock";
import { unlike } from "./look";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

const ID = "00000000-0000-4000-8000-000000000001";

const product = (id: string, product_name: string, installed_on: string | null) => ({ id, site_id: "s1", product_id: id,
  product_name, product_archived: false, bought: "direct", distributor: null, installed_on, version: 3 });
const answer = (line_id: string, reason_code: string, in_subscription = false) =>
  ({ line_id, result: "not_covered", reason_code, kind: null, agreement_number: null, covered_until: null, starts_on: null,
    ended_on: null, refused_on: null, in_subscription });

async function setUp(page: Page, role: RoleName = "manager") {
  const client = {
    id: ID, name: "River Palm Clinic", name_ar: null, legal_name: null, tax_number: null, address: null, city: "Ismailia",
    phone: "+20 100 000 0031", note: null, archived_at: null, archived_by: null, added_at: "2026-12-27T08:12:00Z", added_by: "Omar Example", version: 1,
    sites: [{ id: "s1", name: "Main site", city: "Ismailia", address: null, time_zone: "Africa/Cairo", note: null, version: 1 }],
    contacts: [], products: [product("l1", "Waiting Exchange", "2026-12-21"), product("l2", "Plain Viewer", null),
      product("l3", "Cloud Archive", null), product("l4", "Plain Bridge", null)],
  };
  const state = {
    sent: [] as Record<string, unknown>[],
    reply: null as null | { status: number; json: object },
    reads: 0,
    cover: { day: "2026-12-29", contracts: [], billed_to: [], manage: null,
      lines: [answer("l1", "none"), answer("l2", "none"), answer("l3", "none", true), answer("l4", "ended")] },
  };
  await page.route("**/api/session", (r) => r.fulfill({ json: sessionFor(role) }));
  await page.route("**/api/products", (r) => r.fulfill({ json: { products: [] } }));
  await page.route(`**/api/clients/${ID}**`, (r) => (r.request().url().endsWith("/opened") ? r.fulfill({ status: 204 }) : r.fulfill({ json: client })));
  await answerCover(page, () => {
    state.reads++;
    return state.cover;
  });
  await page.route("**/api/contracts/free-year", async (r) => {
    const body = r.request().postDataJSON() as { line_id: string };
    state.sent.push(body);
    if (state.reply) return r.fulfill(state.reply);
    return r.fulfill({ status: 201, json: { id: "c1", line_id: body.line_id, start_date: "2026-12-21", end_date: "2027-12-20" } });
  });
  return state;
}

const open = async (page: Page, app = "contracts") => {
  await page.goto(`/${app}/clients/${ID}`);
  await expect(page.getByTestId("client-page")).toBeVisible();
  await expect(page.getByText("Reading cover…")).toHaveCount(0);
};
const starts = (page: Page) => page.getByTestId("client-products").getByRole("button", { name: /^Start the free year/ });
const press = (page: Page, product: string) => page.getByTestId("client-products")
  .getByRole("button", { name: `Start the free year: ${product}`, exact: true }).click();
const dialog = (page: Page) => page.getByRole("dialog");
const go = (page: Page) => dialog(page).getByRole("button", { name: "Start the free year", exact: true });

test("the button is only on lines that never had cover, and only for who may write contracts", async ({ page }) => {
  await setUp(page);
  await open(page);
  await expect(starts(page)).toHaveCount(2); // not where support comes with the subscription, nor after other cover
  await open(page, "desk");
  await expect(starts(page)).toHaveCount(0);
});

test("starting it from a known installation date", async ({ page }) => {
  const state = await setUp(page);
  await open(page);
  await press(page, "Waiting Exchange");
  await expect(dialog(page)).toContainText("21 December 2026 to 20 December 2027");
  await expect(dialog(page)).toContainText("It starts on the installation date, 21 December 2026.");
  const before = state.reads;
  await go(page).click();
  await expect(dialog(page)).toBeHidden();
  expect(state.sent).toEqual([{ id: expect.any(String), line_id: "l1", version: 3, installed_on: null }]);
  await expect(page.getByTestId("client-said"))
    .toContainText("Free year savedMain site: Waiting Exchange has free cover from 21 December 2026 to 20 December 2027.");
  await expect.poll(() => state.reads).toBeGreaterThan(before);
});

test("a year that begins later is not said to cover now", async ({ page }) => {
  const state = await setUp(page);
  await open(page);
  await press(page, "Plain Viewer");
  await dialog(page).getByLabel(/^Installation date/).fill("2027-02-12");
  state.reply = { status: 201, json: { id: "c1", line_id: "l2", start_date: "2027-02-12", end_date: "2028-02-11" } };
  await go(page).click();
  const said = page.getByTestId("client-said");
  await expect(said).toContainText("Main site: Plain Viewer has free cover from 12 February 2027 to 11 February 2028.");
  await expect(said).not.toContainText(/started|is covered/);
});

test("the date is asked for when the line has none, and a year that is over is explained", async ({ page }) => {
  const state = await setUp(page);
  await open(page);
  await press(page, "Plain Viewer");
  const date = dialog(page).getByLabel(/^Installation date/);
  await date.fill("2028-02-29");
  await expect(dialog(page)).toContainText("29 February 2028 to 28 February 2029");
  await date.fill("2025-03-01");
  state.reply = { status: 422, json: { detail: "free year is over", installed_on: "2025-03-01", free_until: "2026-02-28" } };
  await go(page).click();
  await expect(dialog(page)).toContainText("The free year is already over");
  await expect(dialog(page)).toContainText("Installed on 1 March 2025. The free year would have ended on 28 February 2026.");
  await expect(dialog(page).getByRole("link", { name: "Go to contracts" })).toHaveAttribute("href", "/contracts/contracts");
  expect(state.sent[0]).toMatchObject({ line_id: "l2", installed_on: "2025-03-01" });
});

test("a refusal is said and the page is read again", async ({ page }) => {
  const state = await setUp(page);
  await open(page);
  await press(page, "Waiting Exchange");
  state.reply = { status: 422, json: { detail: "has had cover" } };
  const before = state.reads;
  await go(page).click();
  await expect(dialog(page).getByRole("alert")).toContainText("This product has had cover, so it gets no free year.");
  await expect.poll(() => state.reads).toBeGreaterThan(before);
});

for (const theme of THEMES) {
  for (const [width, height] of [[1440, 900], [390, 844]] as const) {
    test(`the windows read well, ${theme}, ${width}`, async ({ page }) => {
      await page.setViewportSize({ width, height });
      await useTheme(page, theme);
      const state = await setUp(page, "officer");
      await open(page);
      await expect(starts(page)).toHaveCount(2);
      await page.screenshot({ path: `test-results/free-year-page-${theme}-${width}.png`, fullPage: true });
      for (const [name, productName] of [["known", "Waiting Exchange"], ["date", "Plain Viewer"]] as const) {
        await press(page, productName);
        await expect(go(page)).toBeVisible();
        expect(await unreadable(page)).toEqual([]);
        expect(await unlike(page)).toEqual([]);
        await page.screenshot({ path: `test-results/free-year-${name}-${theme}-${width}.png` });
        if (name === "known") await page.keyboard.press("Escape");
      }
      await dialog(page).getByLabel(/^Installation date/).fill("2025-03-01");
      state.reply = { status: 422, json: { detail: "free year is over", installed_on: "2025-03-01", free_until: "2026-02-28" } };
      await go(page).click();
      await expect(dialog(page)).toContainText("It cannot be started");
      expect(await unreadable(page)).toEqual([]);
      await page.screenshot({ path: `test-results/free-year-over-${theme}-${width}.png` });
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
    });
  }
}
