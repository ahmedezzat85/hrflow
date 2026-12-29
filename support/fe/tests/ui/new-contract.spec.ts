// The new contract form, client and products (CON-1d) in a real browser, on the test-only page. Made-up data only.
import { expect, test, type Page, type Route } from "@playwright/test";

import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

const CLIENT = "00000000-0000-4000-8000-000000000301";
const SELLER = { id: "00000000-0000-4000-8000-000000000302", name: "Example Medical Supplies", city: null };
const site = (id: string, name: string) =>
  ({ id, name, city: null, address: null, note: null, time_zone: "Africa/Cairo", version: 1 });
const line = (site_id: string, product_id: string, product_name: string, distributor: object | null = null) => ({
  id: `${site_id}-${product_id}`, site_id, product_id, product_name, distributor, installed_on: null,
  bought: distributor ? "distributor" : "direct", product_archived: false, version: 1,
});
const PACS = "Example PACS with Long-Term Image Archive and Teleradiology Add-on";
const PRODUCTS = [["pacs", PACS], ["list", "Example Worklist"], ["cloud", "Example Cloud Exchange"]].map(([id, name]) =>
  ({ id, name, code: "EX", product_type: "license", is_active: true, is_supported: true, included_in_subscription: false,
    version: 1 }));
const PAGE = {
  id: CLIENT, name: "Example Hospital", name_ar: null, legal_name: null, tax_number: null, phone: null, city: null,
  address: null, note: null, archived_at: null, archived_by: null, moved_to: null, added_at: "2026-01-01T00:00:00Z",
  added_by: null, version: 1, contacts: [], sites: [site("main", "Main site"), site("east", "East branch")],
  products: [line("main", "pacs", PACS, SELLER), line("main", "list", "Example Worklist"),
             line("east", "list", "Example Worklist", SELLER)],
};
const COVERED = [{ site_id: "main", product_id: "list", kind: "free_first_year", agreement_id: null, number: null,
  start_date: "2026-05-15", end_date: "2027-05-14" }];

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function start(page: Page, client: object = PAGE, role: RoleName = "officer",
  permissions: string[] = sessionFor(role).permissions) {
  const asked = { cover: [] as string[], failCover: false, client, covered: COVERED };
  await page.route("**/api/session", (r) => json(r, { ...sessionFor(role), permissions }));
  await page.route("**/api/clients/search", (r) => json(r, { total: 1, exact: false, clients: [{ id: CLIENT,
    name: "Example Hospital", name_ar: null, city: null, phone: null, main_contact: null, moved_from: null,
    archived: false }] }));
  await page.route(`**/api/clients/${CLIENT}`, (r) => json(r, asked.client));
  await page.route("**/api/products", (r) => json(r, { products: PRODUCTS }));
  await page.route("**/api/agreements/cover?*", (r) => {
    asked.cover.push(new URL(r.request().url()).search);
    return asked.failCover ? json(r, {}, 500) : json(r, { covered: asked.covered });
  });
  await page.clock.setFixedTime(new Date("2026-12-31T23:30:00Z")); // already 1 January in Cairo
  await page.goto("/ui-test/contract");
  await page.getByRole("button", { name: "New contract" }).click();
  return asked;
}

const form = (page: Page) => page.getByTestId("new-contract");
async function chosen(page: Page) {
  await expect(page.getByTestId("chosen")).not.toHaveText("");
  return JSON.parse(await page.getByTestId("chosen").innerText());
}
const box = (page: Page, nth: number, name: string) =>
  page.getByTestId("contract-site").nth(nth).getByRole("checkbox", { name: new RegExp(name) });

async function toProducts(page: Page) {
  await page.getByTestId("client-search").fill("Example");
  await expect(page.getByRole("option", { name: /Example Hospital/ })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(form(page).getByRole("button", { name: "Change" })).toBeVisible();
  await page.getByRole("button", { name: "Next: sites and products" }).click();
}

test("from the keyboard: a client, ticks, and what is handed on; Back keeps them", async ({ page }) => {
  const asked = await start(page);
  await page.getByRole("button", { name: "Next: sites and products" }).click();
  await expect(form(page).getByRole("alert")).toHaveText("Choose the client.");
  await toProducts(page);
  await expect(form(page)).toContainText("Checked for 1 January 2027 to 31 December 2027.");
  expect(asked.cover).toEqual([`?client_id=${CLIENT}&start_date=2027-01-01&end_date=2027-12-31`]);
  await expect(box(page, 0, "Example Worklist")).toBeDisabled();
  await expect(form(page)).toContainText("Already covered: free first year until 14 May 2027");
  await expect(form(page)).toContainText("Bought through Example Medical Supplies");

  await box(page, 0, "Example PACS").focus();
  await page.keyboard.press("Space");
  await box(page, 1, "Example Worklist").check();
  await expect(form(page)).toContainText("2 lines of cover ticked.");
  await page.getByRole("button", { name: "Back" }).click();
  await page.getByRole("button", { name: "Next: sites and products" }).click();
  await expect(box(page, 0, "Example PACS")).toBeChecked();
  await page.getByRole("button", { name: "Next: prices" }).click();
  expect(await chosen(page)).toEqual({ client_id: CLIENT, billed_to_id: SELLER.id, start_date: "2027-01-01",
    end_date: "2027-12-31", lines: [
      { site_id: "main", product_id: "pacs", bought: "not_set", distributor_id: null },
      { site_id: "east", product_id: "list", bought: "not_set", distributor_id: null }] });
});

test("a product the client does not have, and different payers leave billed to empty", async ({ page }) => {
  await start(page);
  await toProducts(page);
  await box(page, 0, "Example PACS").check();
  await page.getByRole("button", { name: "Add another product at East branch" }).click();
  await box(page, 1, "Example Cloud").check();
  await page.getByRole("button", { name: "Next: prices" }).click();
  const found = await chosen(page);
  expect(found.billed_to_id).toBeNull();
  expect(found.lines[1]).toEqual({ site_id: "east", product_id: "cloud", bought: "direct", distributor_id: null });
});

test("bought through a distributor needs the distributor; no products is allowed", async ({ page }) => {
  await start(page, { ...PAGE, products: [], sites: [PAGE.sites[0]] });
  await toProducts(page);
  await expect(form(page)).toContainText("This client has no products yet.");
  await expect(form(page)).toContainText("0 lines of cover ticked. You can save it as a deal without products.");
  await page.getByRole("button", { name: "Next: prices" }).click();
  expect(await chosen(page)).toMatchObject({ lines: [], billed_to_id: CLIENT });
  await page.getByRole("button", { name: "Back" }).click(); // from the prices
  await page.getByTestId("forget").dispatchEvent("click");

  await box(page, 0, "Example PACS").check();
  await form(page).getByRole("combobox", { name: "Bought through" }).click();
  await page.getByRole("option", { name: "A distributor" }).click();
  await page.getByRole("button", { name: "Next: prices" }).click();
  await expect(form(page).getByRole("alert")).toHaveText("Choose the distributor.");
});

test("without the right to change clients nothing can be added", async ({ page }) => {
  await start(page, PAGE, "officer",
    ["contracts.client.read", "contracts.agreement.read", "contracts.agreement.write", "desk.ticket.read"]);
  await toProducts(page);
  await expect(box(page, 0, "Example PACS")).toBeVisible();
  await expect(form(page).getByRole("button", { name: /Add/ })).toHaveCount(0);
});

test("a cover check that fails can be tried again, and the next step waits for it", async ({ page }) => {
  const asked = await start(page);
  asked.failCover = true;
  await toProducts(page);
  await expect(page.getByRole("button", { name: "Next: prices" })).toBeDisabled();
  asked.failCover = false;
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(box(page, 0, "Example PACS")).toBeVisible();
});

const next = (page: Page) => page.getByRole("button", { name: "Next: prices" });
const back = async (page: Page) => {
  await page.getByRole("button", { name: "Back" }).click();
  await page.getByRole("button", { name: "Next: sites and products" }).click();
};

test("after Back nothing is handed on from the earlier reading", async ({ page }) => {
  const asked = await start(page);
  await toProducts(page);
  await box(page, 0, "Example PACS").check();
  asked.failCover = true;
  await back(page);
  await expect(form(page).getByRole("button", { name: "Try again" })).toBeVisible();
  await expect(next(page)).toBeDisabled();
  asked.failCover = false;
  asked.client = { ...PAGE, archived_at: "2026-12-30T00:00:00Z" };
  await back(page);
  await expect(form(page).getByRole("alert")).toContainText("Example Hospital");
  await expect(next(page)).toBeDisabled();
  await expect(page.getByTestId("chosen")).toHaveText("");
});

test("cover taken meanwhile unticks the line, also one for a product that is new to the client", async ({ page }) => {
  const asked = await start(page);
  await toProducts(page);
  await page.getByRole("button", { name: "Add another product at East branch" }).click();
  await box(page, 1, "Example Cloud").check();
  asked.covered = [...COVERED, { ...COVERED[0]!, site_id: "east", product_id: "cloud" }];
  await next(page).click();
  await expect(form(page).getByRole("alert")).toContainText("so it was unticked");
  await expect(box(page, 1, "Example Cloud")).toBeDisabled();
  await expect(box(page, 1, "Example Cloud")).not.toBeChecked();
  await expect(page.getByTestId("chosen")).toHaveText("");
});

test("a site that is gone takes its ticks with it", async ({ page }) => {
  const asked = await start(page);
  await toProducts(page);
  await box(page, 0, "Example PACS").check();
  await box(page, 1, "Example Worklist").check();
  asked.client = { ...PAGE, sites: [PAGE.sites[0]] };
  await next(page).click();
  await expect(form(page).getByRole("alert")).toContainText("so it was unticked");
  await expect(form(page)).toContainText("1 line of cover ticked.");
  await next(page).click();
  expect((await chosen(page)).lines).toHaveLength(1);
});

test("a ticked purchase that is removed or changes meanwhile must be ticked again", async ({ page }) => {
  const asked = await start(page);
  await toProducts(page);
  await box(page, 0, "Example PACS").check();
  // The client's line is removed; the site and the product in the catalog remain.
  asked.client = { ...PAGE, products: PAGE.products.slice(1) };
  await next(page).click();
  await expect(form(page).getByRole("alert")).toContainText("so it was unticked");
  await expect(form(page)).toContainText("0 lines of cover ticked.");
  await expect(page.getByTestId("chosen")).toHaveText("");

  // Ticked again as a new product, then someone records it with another distributor.
  await page.getByRole("button", { name: "Add another product at Main site" }).click();
  await box(page, 0, "Example PACS").check();
  const other = { ...SELLER, id: "00000000-0000-4000-8000-000000000303", name: "Another Example Supplier" };
  asked.client = PAGE;
  await back(page);
  await expect(box(page, 0, "Example PACS")).not.toBeChecked();
  await box(page, 0, "Example PACS").check();
  asked.client = { ...PAGE, products: [line("main", "pacs", PACS, other), ...PAGE.products.slice(1)] };
  await next(page).click();
  await expect(box(page, 0, "Example PACS")).not.toBeChecked();
  await expect(form(page)).toContainText("Bought through Another Example Supplier");
  await expect(page.getByTestId("chosen")).toHaveText("");
  await box(page, 0, "Example PACS").check();
  await next(page).click();
  expect((await chosen(page)).billed_to_id).toBe(other.id);
});

test("an archived distributor or the client itself is never filled in as payer", async ({ page }) => {
  const gone = { ...SELLER, archived: true };
  const asked = await start(page, { ...PAGE, products: [line("main", "pacs", PACS, gone)] });
  await toProducts(page);
  await box(page, 0, "Example PACS").check();
  await next(page).click();
  expect((await chosen(page)).billed_to_id).toBeNull();
  await page.getByRole("button", { name: "Back" }).click(); // from the prices
  asked.client = { ...PAGE, products: [line("main", "pacs", PACS, { ...SELLER, id: CLIENT })] };
  await back(page);
  await box(page, 0, "Example PACS").check(); // it changed, so it is ticked again
  await page.getByTestId("forget").dispatchEvent("click"); // the window is over the test page
  await next(page).click();
  expect((await chosen(page)).billed_to_id).toBeNull();
  await page.getByRole("button", { name: "Back" }).click();

  // The client is not offered as its own distributor.
  await page.getByRole("button", { name: "Add another product at Main site" }).click();
  await box(page, 0, "Example Cloud").check();
  await form(page).getByRole("combobox", { name: "Bought through" }).click();
  await page.getByRole("option", { name: "A distributor" }).click();
  await form(page).getByRole("button", { name: "Choose the distributor" }).click();
  const picker = page.getByTestId("distributor-picker");
  await picker.getByTestId("client-search").fill("Example");
  await expect(picker.getByRole("option", { name: /Add/ })).toBeVisible();
  await expect(picker.getByRole("option", { name: /Example Hospital/ })).toHaveCount(0);
});

test("more lines than a contract can have are explained, and nothing is handed on", async ({ page }) => {
  const sites = Array.from({ length: 67 }, (_, n) => site(`s${n}`, `Site ${n}`));
  await start(page, { ...PAGE, sites, products: [] });
  await toProducts(page);
  await expect(form(page).getByRole("checkbox")).toHaveCount(201);
  for (const one of await form(page).getByRole("checkbox", { disabled: false }).all()) {
    await one.evaluate((el: HTMLInputElement) => el.click());
  }
  await next(page).click();
  await expect(form(page).getByRole("alert")).toContainText("up to 200 lines, and 201 are ticked");
  await expect(page.getByTestId("chosen")).toHaveText("");
});

test("390px: long names without spaces stay inside the window", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const long = "Averylongnamewithoutanyspaces".repeat(4);
  await start(page, { ...PAGE, name: long, sites: [site("main", long)],
    products: [line("main", "pacs", long, { ...SELLER, name: long })] });
  await toProducts(page);
  await box(page, 0, long).check();
  const body = page.locator("dialog[open] .dialog-body").first();
  expect(await body.evaluate((el) => el.scrollWidth - el.clientWidth)).toBe(0);
  await page.screenshot({ path: "/tmp/m5b-new-long.png" });
});

for (const theme of THEMES) {
  for (const width of [390, 1280]) {
    test(`${theme}, ${width}px: both steps can be read and fit`, async ({ page }) => {
      await page.setViewportSize({ width, height: 844 });
      await useTheme(page, theme);
      await start(page);
      expect(await unreadable(page)).toEqual([]);
      await toProducts(page);
      await box(page, 0, "Example PACS").check();
      expect(await unreadable(page)).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
      await page.screenshot({ path: `/tmp/m5b-new-${theme}-${width}.png` });
    });
  }
}
