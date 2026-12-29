// A proposed deal's products and price, changed from its page (CON-1c), in a real browser. Made-up data only.
import { expect, test, type Page, type Route } from "@playwright/test";

import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor } from "./roles";

const ID = "00000000-0000-4000-8000-000000000201";
const CLIENT = "00000000-0000-4000-8000-000000000301";
const PACS = "Example PACS with Long-Term Image Archive and Teleradiology Add-on";
const NAMES: Record<string, string> = { pacs: PACS, list: "Example Worklist" };
const SITES: Record<string, string> = { main: "Main site", east: "East branch", old: "Main site" };
const client = {
  id: CLIENT, name: "Example Hospital", archived_at: null, version: 1, contacts: [],
  sites: ["main", "east"].map((id) => ({ id, name: SITES[id], city: null, address: null, note: null,
    time_zone: "Africa/Cairo", version: 1 })),
  products: [["main", "pacs"], ["east", "list"]].map(([site_id, product_id]) => ({ id: `${site_id}-${product_id}`,
    site_id, product_id, product_name: NAMES[product_id!], distributor: null, bought: "direct", installed_on: null,
    product_archived: false, version: 1 })),
};
type Line = [site: string, product: string, amount: string | null];
const cover = { state: "none", note: "proposed", on: null, days: null };
/** The page and the deal of one contract. A line at "old" is at a site since joined into the main one. */
function deal(lines: Line[], terms: object = {}) {
  const all = { id: ID, number: "AGR-2026-0311", version: 2, status: "proposed", client_id: CLIENT,
    billed_to_id: CLIENT as string | null, owner_id: "staff-1", follow_up_on: "2027-01-06", currency: "EGP",
    pricing: "total", total: "120000.00" as string | null, start_date: "2027-01-01", end_date: "2027-12-31", ...terms };
  return {
    deal: { ...all, lines: lines.map(([site_id, product_id, amount], n) => ({ id: `line-${n}`, site_id, product_id, amount })) },
    page: { ...all, client_name: "Example Hospital", billed_to_name: all.billed_to_id ? "Example Hospital" : null,
      owner_name: "Dina Example", cover, sla_policy_name: null, closed_reason: null, closed_by_name: null,
      closed_on: null, history: [],
      lines: lines.map(([site, product, amount], n) => ({ id: `line-${n}`, site_id: `site-${site}`,
        site_name: SITES[site], product_id: product, product_name: NAMES[product], start_date: all.start_date,
        end_date: all.end_date, amount, cover })) },
  };
}
const TWO: Line[] = [["old", "list", "60000.00"], ["east", "list", "60000.00"]];

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function open(page: Page, made: ReturnType<typeof deal>, permissions = sessionFor("officer").permissions) {
  const api = { made, sent: [] as unknown[], status: 200, answer: {} as unknown, failDeal: false,
    covered: [] as unknown[], client: structuredClone(client) };
  await page.route("**/api/session", (r) => json(r, { ...sessionFor("officer"), permissions }));
  await page.route("**/api/agreements/*/files", (r) => json(r, { files: [] }));
  await page.route("**/api/agreements/*/page", (r) => json(r, api.made.page));
  await page.route(`**/api/agreements/${ID}`, (r) => {
    if (r.request().method() !== "PUT") return json(r, api.failDeal ? {} : api.made.deal, api.failDeal ? 500 : 200);
    api.sent.push(r.request().postDataJSON());
    return json(r, api.status === 200 ? api.made.deal : api.answer, api.status);
  });
  await page.route(`**/api/clients/${CLIENT}`, (r) => json(r, api.client));
  await page.route("**/api/products", (r) => json(r, { products: Object.entries(NAMES).map(([id, name]) =>
    ({ id, name, code: "EX", is_supported: true })) }));
  await page.route("**/api/agreements/cover?*", (r) => json(r, { covered: api.covered }));
  await page.clock.setFixedTime("2026-12-29T10:00:00Z");
  await page.goto(`/contracts/contracts/${ID}`);
  await expect(page.getByTestId("contract-page")).toBeVisible();
  return api;
}

const dialog = (page: Page) => page.locator("dialog[open]");
const press = (page: Page, name: string) => dialog(page).getByRole("button", { name, exact: true }).click();
const boxes = (page: Page, nth: number) => page.getByTestId("contract-site").nth(nth).getByRole("checkbox");

async function toCheck(page: Page) {
  await press(page, "Next: prices");
  await press(page, "Next: dates");
  await press(page, "Next: check");
}

test("products and a price for a deal that has only a client", async ({ page }) => {
  const api = await open(page, deal([], { total: null, billed_to_id: null, start_date: null, end_date: null }));
  await page.getByRole("button", { name: "Add products and price" }).click();
  await expect(dialog(page)).toContainText("AGR-2026-0311 · Example Hospital · Step 1 of 4");
  await boxes(page, 0).first().check();
  await press(page, "Next: prices");
  await dialog(page).getByRole("textbox").first().fill("90,000");
  await press(page, "Next: dates");
  await press(page, "Next: check");
  await expect(dialog(page)).toContainText("The deal stays proposed.");
  api.made = deal([["main", "pacs", "90000.00"]], { total: "90000.00", version: 3 });
  await press(page, "Save changes");
  await expect(dialog(page)).toHaveCount(0);
  await expect(page.getByRole("status")).toHaveText("Deal saved");
  await expect(page.getByTestId("contract-line")).toHaveCount(1);
  expect(api.sent).toEqual([{ version: 2, owner_id: "staff-1", follow_up_on: "2027-01-06", billed_to_id: CLIENT,
    currency: "EGP", pricing: "total", total: "90000.00", start_date: "2026-12-29", end_date: "2027-12-28",
    lines: [{ site_id: "main", product_id: "pacs", bought: "not_set", distributor_id: null, amount: null }] }]);
});

test("what the deal has is kept: a line at a joined site and one covered meanwhile", async ({ page }) => {
  const api = await open(page, deal(TWO));
  api.covered = [{ site_id: "east", product_id: "list", kind: "free", agreement_id: null, number: null,
    start_date: "2026-01-01", end_date: "2027-03-31" }];
  await page.getByRole("button", { name: "Change products and price" }).click();
  await expect(dialog(page).getByRole("checkbox", { checked: true })).toHaveCount(2);
  await expect(dialog(page).getByRole("checkbox", { checked: true }).first()).toBeEnabled();
  await expect(dialog(page)).toContainText("Already on this deal");
  // Nothing new can be added at the site that was joined away.
  await expect(page.getByTestId("contract-site").nth(2).getByRole("button")).toHaveCount(0);
  await press(page, "Next: prices");
  await press(page, "Next: dates");
  await expect(dialog(page)).toContainText("Cover already stands on these dates.");
  await press(page, "Next: check");
  await press(page, "Save changes");
  await expect(dialog(page)).toHaveCount(0);
  const line = (site_id: string) => ({ site_id, product_id: "list", bought: "not_set", distributor_id: null, amount: null });
  expect(api.sent).toEqual([expect.objectContaining({ total: "120000.00", start_date: "2027-01-01",
    lines: [line("old"), line("east")] })]);
});

test("a split someone typed is kept, and must still add up", async ({ page }) => {
  const api = await open(page, deal([["main", "pacs", "100000.00"], ["east", "list", "20000.00"]]));
  await page.getByRole("button", { name: "Change products and price" }).click();
  await toCheck(page);
  await press(page, "Save changes");
  await expect(dialog(page)).toHaveCount(0);
  expect((api.sent[0] as { lines: { amount: string }[] }).lines.map((l) => l.amount)).toEqual(["100000.00", "20000.00"]);
});

test("a line the deal has stays, with its price, when what is known of the purchase changes", async ({ page }) => {
  const api = await open(page, deal([["main", "pacs", "120000.05"], ["east", "list", "15000.10"]],
    { total: "135000.15" }));
  await page.getByRole("button", { name: "Change products and price" }).click();
  await expect(dialog(page).getByRole("checkbox", { checked: true })).toHaveCount(2);
  api.client.products[0]!.bought = "not_set";
  api.client.products.splice(1, 1); // and the other is no longer on the client's list
  await toCheck(page);
  await press(page, "Save changes");
  await expect(dialog(page)).toHaveCount(0);
  expect((api.sent[0] as { lines: { amount: string }[] }).lines.map((l) => l.amount)).toEqual(["120000.05", "15000.10"]);
});

test("a deal saved since the page was read is not opened over what the page showed", async ({ page }) => {
  const api = await open(page, deal(TWO));
  api.made = deal(TWO, { billed_to_id: "payer-2", version: 3 });
  const stale = deal(TWO).page;
  let reads = 0;
  await page.route("**/api/agreements/*/page", (r) => json(r, reads++ ? api.made.page : stale));
  await page.getByRole("button", { name: "Change products and price" }).click();
  await expect(dialog(page).getByRole("alert")).toContainText("changed meanwhile");
  await expect(dialog(page).getByRole("button", { name: /^(Next|Save)/ })).toBeDisabled();
  expect(api.sent).toEqual([]);
});

test("from \"not ready to agree\" straight to what is missing", async ({ page }) => {
  await open(page, deal(TWO, { total: null }));
  await page.getByTestId("deal-actions").getByRole("button", { name: "Mark as agreed" }).click();
  await press(page, "Add what is missing");
  await expect(dialog(page)).toContainText("Step 1 of 4");
  await expect(dialog(page)).toHaveCount(1);
});

test("a save that is refused keeps the window and says why", async ({ page }) => {
  const api = await open(page, deal(TWO));
  await page.getByRole("button", { name: "Change products and price" }).click();
  await toCheck(page);
  api.status = 409;
  api.answer = { detail: "changed by someone else", saved_by: "Omar Example", minutes_ago: 2 };
  await press(page, "Save changes");
  await expect(dialog(page).getByRole("alert")).toContainText("Not saved. Someone else changed this deal.");
  api.status = 422;
  api.answer = { detail: "renewal starts are fixed" };
  await press(page, "Save changes");
  await expect(dialog(page).getByRole("alert")).toContainText("A renewed line starts the day after");
  await expect(page.getByRole("status")).toHaveCount(0);
});

test("a deal that cannot be read is not shown as empty", async ({ page }) => {
  const api = await open(page, deal(TWO));
  api.failDeal = true;
  await page.getByRole("button", { name: "Change products and price" }).click();
  await expect(dialog(page).getByRole("alert")).toContainText("The deal could not be read.");
  await expect(dialog(page).getByRole("button", { name: /^Next/ })).toBeDisabled();
});

test("only for a proposed deal, with the right to write contracts", async ({ page }) => {
  const api = await open(page, deal(TWO), ["contracts.client.read", "contracts.agreement.read"]);
  await expect(page.getByRole("button", { name: /products and price/ })).toHaveCount(0);
  api.made = deal(TWO, { status: "agreed" });
  await page.unrouteAll();
  await open(page, api.made);
  await expect(page.getByRole("button", { name: /products and price/ })).toHaveCount(0);
});

for (const theme of THEMES) {
  for (const width of [390, 1280]) {
    test(`readable, ${theme}, ${width}`, async ({ page }) => {
      await useTheme(page, theme);
      await page.setViewportSize({ width, height: 844 });
      const api = await open(page, deal(TWO));
      const shot = async (name: string) => {
        expect(await unreadable(page)).toEqual([]);
        expect(await page.evaluate(() => Array.from(document.querySelectorAll("dialog[open] *, html"))
          .filter((e) => getComputedStyle(e).overflowX !== "visible" && e.clientWidth > 1 && e.scrollWidth > e.clientWidth + 1)
          .map((e) => `${e.tagName} ${e.className} ${e.scrollWidth}>${e.clientWidth}`))).toEqual([]);
        if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/edit-${name}-${theme}-${width}.png` });
      };
      await shot("page");
      api.covered = [{ site_id: "east", product_id: "list", kind: "free", agreement_id: null, number: null,
        start_date: "2026-01-01", end_date: "2027-03-31" }];
      await page.getByRole("button", { name: "Change products and price" }).click();
      await expect(boxes(page, 0).first()).toBeVisible();
      await shot("products");
      await press(page, "Next: prices");
      await press(page, "Next: dates");
      await shot("dates");
      await press(page, "Next: check");
      await shot("check");
    });
  }
}
