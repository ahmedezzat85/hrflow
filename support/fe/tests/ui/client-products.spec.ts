// The products a client uses (CLI-6) in a real browser. The API is answered here with made-up data.
import { expect, test, type Page, type Route } from "@playwright/test";

import { answerCover } from "./cover-mock";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor } from "./roles";

const ID = "00000000-0000-4000-8000-000000000001";
const SELLER = { id: "00000000-0000-4000-8000-0000000000d1", name: "Atlas Example Trade", city: "Giza", archived: false };
const LONG = "RadView Example Enterprise Archive with Long-Term Image Storage and Teleradiology Add-on";
const site = (id: string, name: string) => ({ id, name, city: "Giza", address: null, time_zone: "Africa/Cairo", note: null, version: 1 });
const product = (id: string, name: string, extra = {}) => ({ id, name, code: id, is_supported: true,
  included_in_subscription: false, invoice_as: null, version: 1, ...extra });
const PRODUCTS = [product("p1", "Example Cloud"), product("p2", LONG), product("p3", "Not Supported Example", { is_supported: false })];
type Line = { id: string; site_id: string; product_id: string; product_name: string; product_archived: boolean; bought: string;
  distributor: typeof SELLER | null; installed_on: string | null; version: number };
const line = (id: string, extra: Partial<Line> = {}): Line => ({ id, site_id: "s1", product_id: "p1", product_name: "Example Cloud",
  product_archived: false, bought: "not_set", distributor: null, installed_on: null, version: 1, ...extra });
const client = (sites: ReturnType<typeof site>[], products: Line[]) => ({
  id: ID, name: "River Example Clinic", name_ar: null, legal_name: null, tax_number: null, address: null, city: "Giza",
  phone: null, note: null, archived_at: null as string | null, archived_by: null, added_at: "2027-01-04T08:12:00Z",
  added_by: "Omar Example", version: 1, sites, contacts: [], products,
});
const ONE_SITE = [site("s1", "Main site")];
const TWO_SITES = [site("s1", "Main site"), site("s2", "East wing")];
type Call = { what: string; body: Record<string, unknown> };

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function answer(page: Page, options: { sites?: ReturnType<typeof site>[]; lines?: Line[]; permissions?: string[] } = {}) {
  const state = {
    client: structuredClone(client(options.sites ?? ONE_SITE, options.lines ?? [])),
    calls: [] as Call[], refuse: "",
  };
  const session = sessionFor("agent");
  await answerCover(page);
  await page.route("**/api/session", (r) => json(r, options.permissions ? { ...session, permissions: options.permissions } : session));
  await page.route("**/api/products", (r) => json(r, { products: PRODUCTS }));
  await page.route("**/api/clients/search", (r) => json(r, { total: 1, exact: false,
    clients: [{ ...SELLER, name_ar: null, phone: null, main_contact: null }] }));
  await page.route("**/api/clients/similar", (r) => json(r, { clients: [] }));
  await page.route(`**/api/clients/${ID}**`, async (route) => {
    const request = route.request();
    const [list, id, action] = new URL(request.url()).pathname.replace(`/api/clients/${ID}`, "").slice(1).split("/");
    if (request.method() === "GET") return json(route, state.client);
    if (list === "opened") return route.fulfill({ status: 204 });
    const body = request.postDataJSON() as Record<string, string & number>;
    state.calls.push({ what: [request.method(), list, id, action].filter(Boolean).join(" "), body });
    if (state.refuse) return json(route, { detail: state.refuse }, 422);
    if (list === "sites") {
      state.client.sites = state.client.sites.filter((one) => one.id !== id);
      state.client.products = state.client.products.filter((one) => one.site_id !== id);
      return json(route, state.client);
    }
    const found = state.client.products.find((one) => one.id === (id ?? body.id));
    if (id && found?.version !== body.version) return json(route, { detail: "x", saved_by: "Omar Example", minutes_ago: 1 }, 409);
    if (action === "archive") state.client.products = state.client.products.filter((one) => one !== found);
    else {
      const fields = { site_id: body.site_id, product_id: body.product_id, bought: body.bought,
        product_name: PRODUCTS.find((p) => p.id === body.product_id)?.name ?? found!.product_name,
        distributor: body.distributor_id ? SELLER : null, installed_on: body.installed_on };
      if (found) Object.assign(found, fields, { version: found.version + 1 });
      else state.client.products.push(line(body.id, fields));
    }
    return json(route, state.client);
  });
  await page.clock.setFixedTime("2027-01-05T10:00:00Z");
  return state;
}

const open = async (page: Page, app = "contracts") => {
  await page.goto(`/${app}/clients/${ID}`);
  await expect(page.getByTestId("client-page")).toBeVisible();
};
const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const form = (page: Page) => page.getByRole("dialog").first();
const field = (page: Page, name: string) => page.locator(`[data-testid="product-line-form"] [name="${name}"]`);
const choice = (page: Page, name: string) => form(page).getByText(name, { exact: true });
const send = (page: Page, name: string) => form(page).getByRole("button", { name, exact: true }).click();
const said = (page: Page) => page.getByTestId("client-said");
const block = (page: Page, name: string) => page.getByRole("region", { name, exact: true });
const rows = (page: Page, name: string) => block(page, name).locator("tbody tr");

test("no products yet: add one bought through a distributor, chosen with the search box", async ({ page }) => {
  const state = await answer(page);
  await open(page, "desk");
  await expect(block(page, "Products it uses")).toContainText("No products yet");
  await button(page, "Add product").click();
  await expect(field(page, "product_id").locator("option")).toHaveText(["Choose a product", "Example Cloud", LONG]);
  await expect(field(page, "site_id")).toHaveCount(0); // one site: not asked
  await expect(form(page).getByRole("radio", { name: "Not set" })).toBeChecked();
  await field(page, "product_id").selectOption("p1");
  await choice(page, "A distributor").click();
  await button(page, "Choose a distributor").click();
  const picker = page.getByRole("dialog", { name: "Bought through" });
  await expect(picker).toContainText("Example Cloud · River Example Clinic");
  await picker.getByRole("combobox", { name: "Distributor" }).fill("Atl");
  await expect(picker.getByRole("option", { name: /Atlas Example Trade/ })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(picker).toHaveCount(0);
  await expect(page.getByTestId("chosen-distributor")).toContainText("Distributor · Giza");
  await field(page, "installed_on").fill("2026-03-14");
  await send(page, "Add product");
  await expect(said(page)).toContainText("Product added");
  await expect(said(page)).toContainText("River Example Clinic also appears under Atlas Example Trade.");
  await expect(rows(page, "Products it uses")).toContainText(["Atlas Example Trade"]);
  await expect(rows(page, "Products it uses")).toContainText(["14 March 2026"]);
  expect(state.calls).toEqual([{ what: "POST products", body: { id: expect.stringMatching(/^[0-9a-f-]{36}$/), site_id: "s1",
    product_id: "p1", bought: "distributor", distributor_id: SELLER.id, installed_on: "2026-03-14" } }]);
});

test("a distributor that is not there yet is added by its name, and chosen", async ({ page }) => {
  await answer(page);
  const added: Record<string, unknown>[] = [];
  await page.route("**/api/clients", (route) => {
    added.push(route.request().postDataJSON() as Record<string, unknown>);
    return json(route, { ...client(ONE_SITE, []), id: added[0]!.id, name: "New Example Trade", city: null });
  });
  await page.route("**/api/clients/search", (r) => json(r, { total: 0, exact: false, clients: [] }));
  await open(page);
  await button(page, "Add product").click();
  await field(page, "product_id").selectOption("p1");
  await choice(page, "A distributor").click();
  await button(page, "Choose a distributor").click();
  const picker = page.getByRole("dialog", { name: "Bought through" });
  await picker.getByRole("combobox", { name: "Distributor" }).fill("New Example Trade");
  await picker.getByRole("option", { name: /Add .New Example Trade. as new/ }).click();
  await expect(picker).toHaveCount(0);
  await expect(page.getByTestId("chosen-distributor")).toContainText("New Example Trade");
  await expect(field(page, "product_id")).toHaveValue("p1"); // the form under the picker kept what was typed
  expect(added).toEqual([{ id: expect.any(String), name: "New Example Trade", phone: "" }]);
});

test("several sites: a block for each, and its button starts the line there", async ({ page }) => {
  const state = await answer(page, { sites: TWO_SITES, lines: [line("l1", { bought: "direct" })] });
  await open(page);
  await expect(page.getByRole("heading", { name: "Products it uses, by site" })).toBeVisible();
  await expect(rows(page, "Main site")).toContainText(["Direct from us"]);
  await expect(block(page, "East wing")).toContainText("No products yet");
  await expect(page.getByRole("region", { name: "Sites" })).toContainText("1 product");
  await button(page, "Add product at East wing").click();
  await expect(field(page, "site_id")).toHaveValue("s2");
  await field(page, "product_id").selectOption("p1");
  await send(page, "Add product");
  await expect(rows(page, "East wing")).toContainText(["Bought through: not set"]);
  expect(state.calls[0]?.body).toMatchObject({ site_id: "s2", bought: "not_set", distributor_id: "", installed_on: null });
});

test("edit: leaving the distributor clears it, and a product that cannot be chosen any more stays", async ({ page }) => {
  const state = await answer(page, { lines: [line("l1", { product_id: "old", product_name: "Old Example", product_archived: true,
    bought: "distributor", distributor: { ...SELLER, archived: true } })] });
  await open(page);
  await expect(rows(page, "Products it uses")).toContainText(["Archived in HRFlow"]);
  await button(page, "Edit Old Example").click();
  await expect(field(page, "product_id")).toHaveValue("old");
  await expect(page.getByTestId("chosen-distributor")).toContainText("Atlas Example Trade");
  await choice(page, "Direct from us").click();
  await expect(page.getByTestId("chosen-distributor")).toHaveCount(0);
  await send(page, "Save");
  await expect(said(page)).toContainText("Product saved");
  expect(state.calls).toEqual([{ what: "PUT products l1", body: { version: 1, site_id: "s1", product_id: "old", bought: "direct",
    distributor_id: "", installed_on: null } }]);
});

for (const [why, text] of [
  ["product is at this site", "This product is already at this site."],
  ["own distributor", "A client cannot buy through itself."],
  ["distributor is needed", "Choose the distributor."],
  ["product cannot be chosen", "This product cannot be chosen any more."],
] as const) {
  test(`refused: ${why}`, async ({ page }) => {
    const state = await answer(page);
    await open(page);
    state.refuse = why;
    await button(page, "Add product").click();
    await field(page, "product_id").selectOption("p1");
    await send(page, "Add product");
    await expect(form(page).getByTestId("not-saved")).toContainText(text);
    await expect(field(page, "product_id")).toHaveValue("p1");
  });
}

test("someone else saved the line first: both values are shown, and saving again is offered", async ({ page }) => {
  const state = await answer(page, { lines: [line("l1")] });
  await open(page);
  await button(page, "Edit Example Cloud").click();
  Object.assign(state.client.products[0]!, { bought: "distributor", distributor: SELLER, version: 2 });
  await choice(page, "Direct from us").click();
  await send(page, "Save");
  await expect(form(page)).toContainText("Someone else changed this");
  await expect(form(page).locator("[data-saved-value]").first()).toContainText("A distributor");
  await expect(form(page).getByRole("radio", { name: "Direct from us" })).toBeChecked();
  await send(page, "Save again");
  await expect(rows(page, "Products it uses")).toContainText(["Direct from us"]);
});

test("archive: asks first, and the focus is not lost", async ({ page }) => {
  const state = await answer(page, { lines: [line("l1", { version: 2 })] });
  await open(page);
  await button(page, "Archive Example Cloud").click();
  await expect(form(page)).toContainText("Archive this product line?");
  await expect(form(page)).toContainText("It leaves the client page. Its history is kept.");
  await send(page, "Archive line");
  await expect(said(page)).toHaveText("Example Cloud was archived");
  await expect(block(page, "Products it uses")).toContainText("No products yet");
  await expect(button(page, "Add product")).toBeFocused();
  expect(state.calls).toEqual([{ what: "POST products l1 archive", body: { version: 2 } }]);
});

test("archiving a site says that its product lines go with it", async ({ page }) => {
  await answer(page, { sites: TWO_SITES, lines: [line("l1", { site_id: "s2" }), line("l2", { site_id: "s2", product_id: "p2", product_name: LONG })] });
  await open(page);
  await button(page, "Archive East wing").click();
  await expect(form(page)).toContainText("Its 2 product lines are archived with it. Old records keep the site name.");
  await send(page, "Archive site");
  await expect(block(page, "Products it uses")).toContainText("No products yet");
});

test("without the permission the lines can only be read", async ({ page }) => {
  await answer(page, { lines: [line("l1")], permissions: ["contracts.client.read"] });
  await open(page);
  await expect(rows(page, "Products it uses")).toContainText(["Example Cloud"]);
  await expect(button(page, "Add product")).toHaveCount(0);
  await expect(button(page, "Edit Example Cloud")).toHaveCount(0);
  await expect(button(page, "Archive Example Cloud")).toHaveCount(0);
});

test.describe("readable", () => {
  for (const theme of THEMES) {
    for (const width of [1440, 390]) {
      test(`${theme}, ${width} wide`, async ({ page }) => {
        await useTheme(page, theme);
        await page.setViewportSize({ width, height: 900 });
        await answer(page, { sites: TWO_SITES, lines: [
          line("l1", { bought: "distributor", distributor: SELLER, installed_on: "2026-03-14" }),
          line("l2", { product_id: "p2", product_name: LONG, bought: "direct" }),
          line("l3", { product_id: "old", product_name: "Old Example", product_archived: true }),
        ] });
        const problems: Record<string, string[]> = {};
        const look = async (name: string) => {
          problems[name] = await unreadable(page);
          expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), name).toBeLessThanOrEqual(0);
          if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/cli6-${name}-${theme}-${width}.png`, fullPage: true });
        };
        await open(page);
        await look("page");
        await button(page, "Edit Example Cloud").click();
        await expect(page.getByTestId("chosen-distributor")).toBeVisible();
        await look("form");
        await button(page, "Change").click();
        await expect(page.getByRole("option", { name: /Atlas/ })).toBeVisible();
        await look("picker");
        await button(page, "Back").click();
        await send(page, "Cancel");
        await button(page, "Archive Example Cloud").click();
        await look("archive");
        expect(problems).toEqual({ page: [], form: [], picker: [], archive: [] });
      });
    }
  }
});
