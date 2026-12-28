// Distributors (CLI-5) in a real browser. The API is answered here with made-up data.
import { expect, test, type Page, type Route } from "@playwright/test";

import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor } from "./roles";

const ID = "00000000-0000-4000-8000-0000000000d1";
const LONG = "North Valley Example Radiology Equipment and Medical Information Systems Trading";
const row = (id: string, name: string, extra = {}) => ({ id, name, name_ar: null as string | null, city: "Giza",
  contact_name: "Sara Example" as string | null, contact_phone: "+20 100 000 0001" as string | null, clients: 2, ...extra });
const ROWS = [row(ID, "Atlas Example Trade"), row("d2", LONG, { clients: 1 }),
  row("d3", "شركة النجوم للتوريدات", { clients: 0, contact_name: null, contact_phone: null })];
const company = (extra = {}) => ({
  id: ID, name: "Atlas Example Trade", name_ar: null, legal_name: null, tax_number: null, address: null, city: "Giza",
  phone: "+20 100 000 0009", note: null, archived_at: null as string | null, archived_by: null, added_at: "2027-01-04T08:12:00Z",
  added_by: "Omar Example", version: 1, sites: [{ id: "s1", name: "Main site", city: null, address: null,
    time_zone: "Africa/Cairo", note: null, version: 1 }], contacts: [] as unknown[], products: [], ...extra,
});
const line = (id: string, client: string, product: string, site: string | null = null) => ({ id, client_id: `c-${client}`,
  client_name: client, city: "Tanta", site, product_name: product });
const BOUGHT = { clients: 2, also_client: true, lines: [line("l1", "Cedar Example Hospital", "Example Cloud", "East wing"),
  line("l2", "Cedar Example Hospital", "Example Archive"), line("l3", "Olive Example Clinic", "Example Cloud")] };

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function answer(page: Page, options: { rows?: typeof ROWS; bought?: typeof BOUGHT; permissions?: string[] } = {}) {
  const state = { rows: structuredClone(options.rows ?? ROWS), calls: [] as string[], fail: false };
  const session = sessionFor("officer");
  await page.route("**/api/session", (r) => json(r, options.permissions ? { ...session, permissions: options.permissions } : session));
  await page.route("**/api/distributors", (r) => json(r, { distributors: state.rows }));
  await page.route("**/api/distributors/*", (r) => {
    const id = new URL(r.request().url()).pathname.split("/").pop()!;
    if (r.request().method() === "GET") return json(r, options.bought ?? BOUGHT);
    state.calls.push(`POST distributor ${id}`);
    if (state.fail) return json(r, { detail: "x" }, 500);
    state.rows.push(row(id, "Palm Example Imaging", { clients: 0 }));
    return json(r, company({ id, name: "Palm Example Imaging" }));
  });
  await page.route("**/api/clients/search", (r) => json(r, { total: 1, exact: false,
    clients: [{ id: "p1", name: "Palm Example Imaging", name_ar: null, city: "Alexandria", phone: null, main_contact: null,
      archived: false }] }));
  await page.route("**/api/clients/similar", (r) => json(r, { clients: [] }));
  await page.route("**/api/clients", (r) => {
    const body = r.request().postDataJSON() as { id: string; name: string };
    state.calls.push(`POST client ${body.name}`);
    return json(r, company({ id: body.id, name: body.name, city: null, phone: null }));
  });
  await page.route(`**/api/clients/${ID}**`, (r) => r.request().url().endsWith("opened")
    ? r.fulfill({ status: 204 }) : json(r, company()));
  await page.route("**/api/clients/*/first-contact", (r) => {
    const body = r.request().postDataJSON() as { phone: string };
    state.calls.push(`PUT first-contact ${body.phone}`);
    return json(r, company({ id: r.request().url().split("/").at(-2), name: "Palm", phone: body.phone, version: 3 }));
  });
  await page.clock.setFixedTime("2027-01-05T10:00:00Z");
  return state;
}

const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const dialog = (page: Page) => page.getByRole("dialog").first();

async function search(page: Page, text: string): Promise<void> {
  await button(page, "New distributor").click();
  await dialog(page).getByRole("combobox", { name: "Company" }).fill(text);
}

test("the list: each with its city, main contact and number of clients, and one title only", async ({ page }) => {
  await answer(page);
  await page.goto("/contracts/distributors");
  const rows = page.locator("main tbody tr");
  await expect(rows).toHaveCount(3);
  await expect(rows.nth(0)).toContainText("Sara Example");
  await expect(rows.nth(2)).toContainText("None yet");
  await expect(page.locator("main h1, main h2")).toHaveCount(0);
  await rows.nth(0).getByRole("link", { name: "View Atlas Example Trade" }).click();
  await expect(page.getByTestId("distributor-page")).toBeVisible();
});

test("a distributor's page: what was bought through it, each client counted once", async ({ page }) => {
  await answer(page);
  await page.goto(`/contracts/distributors/${ID}`);
  const main = page.getByTestId("distributor-page");
  await expect(main).toContainText("Giza · +20 100 000 0009 · Also a client");
  const bought = page.getByRole("region", { name: "Bought through them" });
  await expect(bought.locator("tbody tr")).toHaveCount(3);
  await expect(bought.locator("tbody tr").first()).toContainText("Tanta · East wing");
  await expect(bought).toContainText("2 clients");
  await expect(button(page, "Edit details")).toBeVisible();
  await expect(main.getByRole("link", { name: "Open as client" })).toHaveAttribute("href", `/contracts/clients/${ID}`);
});

test("nothing bought yet, and without the permission nothing can be changed", async ({ page }) => {
  await answer(page, { bought: { clients: 0, also_client: false, lines: [] }, permissions: ["contracts.client.read"] });
  await page.goto(`/contracts/distributors/${ID}`);
  await expect(page.getByTestId("distributor-page")).toContainText("No client has bought through them yet.");
  await expect(button(page, "Edit details")).toHaveCount(0);
  await page.goto("/contracts/distributors");
  await expect(page.locator("main tbody tr")).toHaveCount(3);
  await expect(button(page, "New distributor")).toHaveCount(0);
});

test("an existing client is made a distributor", async ({ page }) => {
  const state = await answer(page);
  await page.goto("/contracts/distributors");
  await search(page, "Palm");
  await expect(dialog(page).getByRole("option").first()).toContainText("Alexandria · already a client");
  await dialog(page).getByRole("option").first().click();
  await expect(page.getByTestId("chosen-company")).toContainText("Alexandria · stays a client too");
  await button(page, "Make it a distributor").click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.locator("main tbody tr")).toHaveCount(4);
  expect(state.calls).toEqual(["POST distributor p1"]);
});

test("a new name is saved at once as a distributor; phone and contact can follow", async ({ page }) => {
  const state = await answer(page);
  await page.goto("/contracts/distributors");
  await search(page, "Palm");
  await dialog(page).getByRole("option", { name: /as new/ }).click();
  await expect(page.getByTestId("chosen-company")).toContainText("Saved. You can carry on.");
  await dialog(page).getByRole("textbox", { name: /^Phone/ }).fill("+20 100 000 0002");
  await button(page, "Done").click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(state.calls).toEqual(["POST client Palm", expect.stringMatching(/^POST distributor /),
    "PUT first-contact +20 100 000 0002"]);
});

test("not saved: it says so, and the button tries again", async ({ page }) => {
  const state = await answer(page);
  state.fail = true;
  await page.goto("/contracts/distributors");
  await search(page, "Palm");
  await dialog(page).getByRole("option").first().click();
  await button(page, "Make it a distributor").click();
  await expect(dialog(page).getByRole("alert")).toBeVisible();
  state.fail = false;
  await button(page, "Make it a distributor").click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

for (const theme of THEMES) {
  for (const width of [1440, 390]) {
    test(`readable and nothing wider than the screen, ${theme}, ${width} wide`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await useTheme(page, theme);
      await answer(page);
      for (const path of ["/contracts/distributors", `/contracts/distributors/${ID}`]) {
        await page.goto(path);
        await expect(page.locator("main tbody tr").first()).toBeVisible();
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
        expect(await unreadable(page)).toEqual([]);
      }
    });
  }
}
