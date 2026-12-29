// Renewals (CON-6) in a real browser: the list and "Not renewing". The API is answered here with made-up data; what is
// on the list is the backend's (be/tests/test_contracts_renewals.py).
import { expect, test, type Page } from "@playwright/test";

import type { components } from "../../src/api/schema";
import { unlike } from "./look";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

type Line = components["schemas"]["RenewalLine"];
type Row = components["schemas"]["RenewalRow"];

const line = (more: Partial<Line> = {}): Line => ({
  entitlement_id: "e1", version: 2, agreement_version: 4, kind: "annual", site_id: "s1", site_name: "Main site",
  original_site_id: "s1", original_site_name: "Main site", product_id: "p1", product_name: "Example Viewer",
  agreement_id: "a1", agreement_number: "AGR-2026-0001", ends_on: "2027-01-15", days_left: 19, amount: "75000.00",
  grace_until: null, renewal: null, ...more,
});
const row = (client_name: string, lines: Line[], more: Partial<Row> = {}): Row =>
  ({ client_id: `c-${client_name.length}`, client_name, currency: "EGP", total: "150000.00", lines, ...more });

const LISTS: Record<string, Row[]> = {
  yearly: [
    row("مستشفى المثال", [line(), line({ entitlement_id: "e2", site_id: "s2", site_name: "East" })]),
    row("Palm Example Imaging", [
      line({ entitlement_id: "e3", days_left: -18, ends_on: "2026-12-09", grace_until: "2027-01-08", agreement_id: "a2", agreement_number: "AGR-2025-0118" }),
      line({ entitlement_id: "e4", days_left: -7, ends_on: "2026-12-20", agreement_id: "a3", agreement_number: "AGR-2025-0119" }),
    ], { total: null }),
    row("Booked Clinic", [line({ entitlement_id: "e5", renewal: { agreement_id: "a9", number: "AGR-2026-0040", status: "proposed" } })]),
  ],
  free_year: [row("Zeina Example Center", [line({ entitlement_id: "f1", kind: "free_first_year", agreement_id: null,
    agreement_number: null, agreement_version: null })], { currency: null, total: null })],
  cloud_free: [row("Harbor Example Hospital", [line({ entitlement_id: "k1", kind: "free", agreement_id: null,
    agreement_number: null, agreement_version: null, days_left: -27, ends_on: "2026-11-30" })], { currency: null, total: null })],
};

async function setUp(page: Page, role: RoleName = "manager") {
  const state = { sent: [] as Record<string, unknown>[], reply: null as null | { status: number; json: object }, reads: 0 };
  await page.route("**/api/session", (r) => r.fulfill({ json: sessionFor(role) }));
  await page.route("**/api/renewals?*", (r) => {
    state.reads++;
    const tab = new URL(r.request().url()).searchParams.get("tab")!;
    return r.fulfill({ json: { counts: { yearly: 3, free_year: 1, cloud_free: 1 }, rows: LISTS[tab] } });
  });
  await page.route("**/api/renewals/not-renewing", (r) => {
    state.sent.push(r.request().postDataJSON() as Record<string, unknown>);
    return r.fulfill(state.reply ?? { json: { client_name: "مستشفى المثال", reason: "Site closed", at: "2026-12-27T10:00:00Z", by: "Mona Example" } });
  });
  await page.goto("/contracts/renewals");
  await expect(page.getByRole("table")).toBeVisible();
  return state;
}

const rows = (page: Page) => page.getByRole("table").locator("tbody tr");
const dialog = (page: Page) => page.getByRole("dialog");
const stops = (page: Page) => page.getByRole("button", { name: /^Not renewing/ });
const tab = (page: Page, name: string) => page.getByRole("button", { name: new RegExp(`^${name}`) }).click();

for (const theme of THEMES) {
  for (const width of [1440, 390]) {
    test(`the three lists are readable and do not scroll sideways (${theme}, ${width} wide)`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await useTheme(page, theme);
      await setUp(page);
      await expect(rows(page)).toHaveCount(3);
      await expect(rows(page).nth(0)).toContainText("AGR-2026-0001 · 2 lines in 2 sites");
      await expect(rows(page).nth(0)).toContainText("19 days15 January 2027");
      await expect(rows(page).nth(0)).toContainText("EGP 150,000");
      await expect(rows(page).nth(1)).toContainText("Ended9 December 2026 to 20 December 2026");
      await expect(rows(page).nth(1)).toContainText("Not priced");
      await expect(rows(page).nth(1)).toContainText("one line in grace until 8 January 2027");
      await expect(rows(page).nth(2)).toContainText("Saved as a deal: AGR-2026-0040");
      await expect(stops(page)).toHaveCount(2); // not where the renewal is booked
      for (const name of ["Yearly contracts", "Free first year", "Cloud or free cover"]) {
        await tab(page, name);
        await expect(page.getByRole("table", { name })).toBeVisible();
        expect(await unreadable(page)).toEqual([]);
        expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
      }
      await expect(rows(page)).toContainText("Free, by our decision");
      await expect(rows(page)).toContainText("Ended 27 days ago30 November 2026");
      expect(await unlike(page)).toEqual([]);
    });
  }
}

test("not renewing needs a reason and sends what was seen", async ({ page }) => {
  const state = await setUp(page, "officer");
  await stops(page).first().click();
  await expect(dialog(page)).toContainText("مستشفى المثال");
  await expect(dialog(page).getByTestId("stop-lines").getByRole("listitem")).toHaveText([
    "AGR-2026-0001 · Main site · Example Viewer · ends 15 January 2027",
    "AGR-2026-0001 · East (was Main site) · Example Viewer · ends 15 January 2027"]);
  await dialog(page).getByRole("button", { name: "Take off the list" }).click();
  expect(state.sent).toEqual([]);
  await dialog(page).getByLabel(/^Why/).fill("  Site closed ");
  const before = state.reads;
  await dialog(page).getByRole("button", { name: "Take off the list" }).click();
  await expect(dialog(page)).toBeHidden();
  expect(state.sent).toEqual([{ reason: "Site closed", lines: [
    { entitlement_id: "e1", version: 2, agreement_version: 4 }, { entitlement_id: "e2", version: 2, agreement_version: 4 }] }]);
  await expect(page.getByTestId("renewals-said")).toContainText("مستشفى المثال, by Mona Example today: Site closed");
  await expect.poll(() => state.reads).toBeGreaterThan(before);
});

test("something that changed meanwhile is said, the list is read again and nothing more is sent", async ({ page }) => {
  const state = await setUp(page);
  state.reply = { status: 409, json: { detail: "changed meanwhile" } };
  await stops(page).first().click();
  await dialog(page).getByLabel(/^Why/).fill("Site closed");
  const before = state.reads;
  await dialog(page).getByRole("button", { name: "Take off the list" }).click();
  await expect(dialog(page).getByRole("alert")).toContainText("changed while the window was open");
  await expect(dialog(page).getByRole("button", { name: "Take off the list" })).toBeDisabled();
  await expect.poll(() => state.reads).toBeGreaterThan(before);
});

test("who may only read has no buttons; an officer leaves the end date to a manager", async ({ page }) => {
  await setUp(page, "viewer");
  await expect(stops(page)).toHaveCount(0);
  await tab(page, "Cloud or free cover");
  await expect(rows(page)).toContainText("A manager decides");
  await expect(page.getByRole("button", { name: /^Change the end date/ })).toHaveCount(0);
});

test("a manager changes the end date in the window of the client's page", async ({ page }) => {
  await setUp(page);
  await page.route("**/api/contracts/clients/*/cover", (r) => r.fulfill({ json: { manage: [{ line_id: "l1", today: "2026-12-27",
    version: 1, in_subscription: false, direct: [{ id: "k1", version: 5, line_id: "l1", kind: "free", status: "active",
      start_date: "2026-06-01", end_date: "2026-11-30" }] }] } }));
  await tab(page, "Cloud or free cover");
  await page.getByRole("button", { name: /^Change the end date/ }).click();
  await expect(dialog(page)).toContainText("Harbor Example Hospital · Main site · Example Viewer");
  await expect(dialog(page).getByLabel(/^Ends/)).toHaveValue("2026-11-30");
});

test("grace that has not begun is only given; a booked line is not named as leaving the list", async ({ page }) => {
  await setUp(page);
  await page.route("**/api/renewals?*", (r) => r.fulfill({ json: { counts: { yearly: 2, free_year: 0, cloud_free: 0 },
    rows: [
      row("Ahead Example Clinic", [line({ entitlement_id: "g1", days_left: 10, grace_until: "2027-04-24" })]),
      row("Half Booked Center", [
        line({ entitlement_id: "b1", renewal: { agreement_id: "a9", number: "AGR-2026-0040", status: "agreed" } }),
        line({ entitlement_id: "b2", agreement_id: "a2", agreement_number: "AGR-2026-0002" })]),
    ] } }));
  await page.reload();
  await expect(rows(page).nth(0)).toContainText("grace given until 24 April 2027");
  await expect(rows(page).nth(0)).not.toContainText("in grace");
  await stops(page).nth(1).click();
  await expect(dialog(page).getByTestId("stop-lines").getByRole("listitem")).toHaveText(
    ["AGR-2026-0002 · Main site · Example Viewer · ends 15 January 2027"]);
  await expect(dialog(page)).not.toContainText("AGR-2026-0001");
  await expect(dialog(page)).not.toContainText("AGR-2026-0040");
});
