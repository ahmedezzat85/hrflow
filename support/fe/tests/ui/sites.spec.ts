// The list of sites (SYS-2b) and its version filters (SYS-5a) in a real browser, against the built pages. The API is
// answered here with made-up data.
import { expect, test, type Page, type Route } from "@playwright/test";

import en from "../../src/i18n/en.json" with { type: "json" };
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

const cover = (result: string, extra: Record<string, unknown> = {}) => ({
  line_id: "l1", result, reason_code: result === "covered" ? "active" : "no_cover",
  kind: result === "covered" ? "annual" : null, agreement_id: null, agreement_number: null,
  covered_until: result === "covered" ? "2027-06-30" : null, starts_on: null, ended_on: null, refused_on: null,
  in_subscription: false, ...extra,
});
const line = (id: string, name: string, result: string) => ({ product_id: id, product_name: name, cover: cover(result) });
const system = (product: string, release: string | null, behind: boolean | null) =>
  ({ product_id: product, release_id: release, behind });
const site = (id: string, client: string, name: string, extra: Record<string, unknown> = {}) => ({
  id, name, city: null, client_id: `c-${client}`, client_name: client, client_name_ar: null, client_city: "Giza",
  systems: [system("p1", "r2", false)], products: [line("p1", "Example Worklist", "covered")], ...extra,
});
const LIST = {
  products: [
    { id: "p2", name: "Example Archive", releases: [{ id: "a1", number: "12.0", state: "normal", fixed_in: null }] },
    { id: "p1", name: "Example Worklist", releases: [
      { id: "r2", number: "8.1", state: "normal", fixed_in: null },
      { id: "r1", number: "8.0", state: "known_fault", fixed_in: "8.1" }] },
  ],
  sites: [
    site("s1", "Cedar Example Hospital", "East wing", {
      systems: [system("p1", "r2", false), system("p2", "a1", false)],
      products: [line("p2", "Example Archive", "not_covered"), line("p1", "Example Worklist", "covered")] }),
    site("s2", "Cedar Example Hospital", "Outpatient clinic", { systems: [system("p1", "r1", true)] }),
    site("s3", "مركز الأمل التجريبي", "الفرع الرئيسي", { city: "مدينة",
      systems: [system("p1", null, null)], products: [line("p1", "Example Worklist", "not_covered")] }),
  ],
};

const json = (route: Route, body: unknown) =>
  route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });

async function open(page: Page, path = "/desk/sites", role: RoleName = "agent", list: unknown = LIST) {
  await page.route("**/api/session", (r) => json(r, sessionFor(role)));
  await page.route("**/api/agreements/clients", (r) => json(r, { total: 0, rows: [] }));
  await page.route("**/api/desk/sites", (r) => json(r, list));
  await page.route("**/api/desk/sites/*/systems", (r) => json(r, { today: "2026-12-30", systems: [], products: [] }));
  await page.goto(path);
}

const listed = (page: Page) => page.getByTestId("site-list");
const rows = (page: Page) => listed(page).locator("tbody tr");
const count = (page: Page) => page.getByTestId("site-count");
const select = (page: Page, name: string, value: string) =>
  listed(page).locator(`select[name="${name}"]`).selectOption(value);

for (const theme of THEMES) {
  test(`each site says its versions and its cover today (${theme})`, async ({ page }) => {
    await useTheme(page, theme);
    await open(page);
    await expect(count(page)).toHaveText("3 sites with systems, at 2 clients");
    await expect(rows(page).nth(0)).toContainText("Up to date");
    await expect(rows(page).nth(0)).toContainText("2 systems");
    await expect(rows(page).nth(0)).toContainText("Partly covered");
    await expect(rows(page).nth(0)).toContainText("1 of 2 products · Example Archive: no cover yet");
    await expect(rows(page).nth(1)).toContainText("1 of 1 behind");
    await expect(rows(page).nth(1)).toContainText("Example Worklist 8.0");
    await expect(rows(page).nth(1)).toContainText("annual contract until");
    await expect(rows(page).nth(2)).toContainText("Not recorded");
    await expect(rows(page).nth(2)).toContainText("Not covered");
    expect(await unreadable(page)).toEqual([]);
  });
}

test("the tab's number is the number of rows it shows", async ({ page }) => {
  await open(page);
  await listed(page).getByRole("button", { name: "Behind 1" }).click();
  await expect(rows(page)).toHaveCount(1);
  await expect(count(page)).toHaveText("1 of 3 sites");
  await listed(page).getByRole("button", { name: "All sites 3" }).click();
  await expect(rows(page)).toHaveCount(3);
});

test("search finds by client, site or city, Arabic too however the alef is written", async ({ page }) => {
  await open(page);
  const box = listed(page).getByRole("searchbox");
  for (const [typed, found] of [["cedar", 2], ["outpatient", 1], ["مركز الامل", 1], ["الرئيسى", 1], ["مدينه", 1], ["giza", 2]] as const) {
    await box.fill(typed);
    await expect(rows(page), typed).toHaveCount(found);
  }
  await box.fill("nothing like it");
  await expect(listed(page)).toContainText("No site matches");
  await listed(page).getByRole("button", { name: "Clear the filters" }).click();
  await expect(rows(page)).toHaveCount(3);
  await expect(box).toBeFocused();
});

test("product, version and cover answer which sites run 8.0", async ({ page }) => {
  await open(page);
  await select(page, "product", "p1");
  await expect(rows(page)).toHaveCount(3);
  await expect(rows(page).nth(0)).toContainText("Covered"); // that product's cover, not the site's
  await select(page, "version", "r1");
  await expect(rows(page)).toHaveCount(1);
  await expect(rows(page)).toContainText("Outpatient clinic");
  await expect(rows(page)).toContainText("Behind");
  await expect(rows(page)).toContainText("Known fault · 8.1 fixes it");
  await select(page, "version", "unrecorded");
  await expect(rows(page)).toContainText("الفرع الرئيسي");
  await select(page, "version", "");
  await select(page, "cover", "none");
  await expect(rows(page)).toHaveCount(1);
});

test("a site's name opens its systems; the client's name opens the client", async ({ page }) => {
  await open(page);
  await listed(page).getByRole("button", { name: "East wing" }).click();
  await expect(page.getByTestId("systems-panel")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(rows(page).nth(0).getByRole("link", { name: "Cedar Example Hospital" }))
    .toHaveAttribute("href", "/desk/clients/c-Cedar Example Hospital".replaceAll(" ", "%20"));
});

test("Contracts has the list as a tab of Clients, and a version's link opens it filtered", async ({ page }) => {
  await open(page, "/contracts/clients", "viewer");
  await expect(listed(page)).toHaveCount(0);
  await page.getByRole("button", { name: "Sites", exact: true }).click();
  await expect(rows(page)).toHaveCount(3);
  await page.goto("/contracts/clients?tab=sites&product=p1&release=r1");
  await expect(rows(page)).toHaveCount(1);
  await expect(count(page)).toHaveText("1 of 3 sites");
});

test("no list without the permission to read tickets", async ({ page }) => {
  await page.route("**/api/session", (r) => json(r, { ...sessionFor("viewer"),
    permissions: ["contracts.client.read", "contracts.agreement.read"] }));
  await page.route("**/api/agreements/clients", (r) => json(r, { total: 0, rows: [] }));
  await page.goto("/contracts/clients?tab=sites");
  await expect(page.getByText(en.clients.emptyTitle)).toBeVisible();
  await expect(listed(page)).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Sites", exact: true })).toHaveCount(0);
});

test("with no system anywhere the list says so; on a phone nothing is wider than the screen", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await open(page);
  await expect(rows(page)).toHaveCount(3);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  await page.route("**/api/desk/sites", (r) => json(r, { sites: [], products: [] }));
  await page.reload();
  await expect(listed(page)).toContainText("No sites with systems yet");
});
