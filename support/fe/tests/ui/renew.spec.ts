// "Renew" and "Make a contract" (CON-6) in a real browser. The API is answered here with made-up data; what a renewal
// may be is the backend's (be/tests/test_contracts_renewals.py).
import { expect, test, type Page } from "@playwright/test";

import type { components } from "../../src/api/schema";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

type Line = components["schemas"]["RenewalLine"];
type Prepared = components["schemas"]["Prepared"];

const line = (id: string, more: Partial<Line> = {}): Line => ({
  entitlement_id: id, version: 2, agreement_version: 4, kind: "annual", site_id: "s1", site_name: "Main site",
  original_site_id: "s1", original_site_name: "Main site", product_id: "p1", product_name: "Example Viewer",
  agreement_id: "a1", agreement_number: "AGR-2026-0001", ends_on: "2027-01-15", days_left: 19, amount: "40000.00",
  grace_until: null, renewal: null, ...more,
});
const LINES = [line("e1"), line("e2", { site_id: "s2", site_name: "East", ends_on: "2027-01-20", days_left: 24,
  amount: "14000.00" })];
const FREE = line("f1", { kind: "free_first_year", agreement_id: null, agreement_number: null, agreement_version: null,
  amount: null });

/** What the server would fill the form with for these lines. */
function prepared(ids: string[]): Prepared {
  const found = [...LINES, FREE].filter((one) => ids.includes(one.entitlement_id));
  const priced = found.every((one) => one.amount !== null);
  const total = priced ? String(found.reduce((all, one) => all + Number(one.amount), 0).toFixed(2)) : null;
  return { client_id: "c1", client_name: "Palm Example Imaging", currency: "EGP", billed_to_id: "c1", owner_id: "o2",
    last_total: total, total,
    end_date: "2028-01-15",
    lines: found.map((one) => ({ entitlement_id: one.entitlement_id, version: one.version,
      agreement_version: one.agreement_version, site_name: one.site_name, product_name: one.product_name,
      agreement_number: one.agreement_number, client_product_id: `cp-${one.entitlement_id}`, ends_on: one.ends_on,
      starts_on: one.ends_on === "2027-01-20" ? "2027-01-21" : "2027-01-16", amount: one.amount, currency: "EGP",
      price: one.amount, priced_days: null })) };
}

async function setUp(page: Page, role: RoleName = "officer") {
  const state = { asked: [] as string[][], sent: [] as Record<string, unknown>[], reads: 0,
    reply: null as null | "none" | { status: number; json: object } };
  await page.route("**/api/session", (r) => r.fulfill({ json: sessionFor(role) }));
  await page.route("**/api/renewals?*", (r) => {
    state.reads++;
    const tab = new URL(r.request().url()).searchParams.get("tab")!;
    const rows = [{ client_id: "c1", client_name: "Palm Example Imaging", currency: "EGP", total: "54000.00",
      lines: tab === "yearly" ? LINES : [FREE] }];
    return r.fulfill({ json: { counts: { yearly: 1, free_year: 1, cloud_free: 0 }, rows } });
  });
  await page.route("**/api/renewals/prepare?*", (r) => {
    const ids = new URL(r.request().url()).searchParams.getAll("entitlement_id");
    state.asked.push(ids);
    return r.fulfill({ json: prepared(ids) });
  });
  await page.route("**/api/clients/c1", (r) => r.fulfill({ json: { id: "c1", name: "Palm Example Imaging",
    products: [{ id: "cp-e2", distributor: { id: "d1", name: "Example Distributor", archived: false } }] } }));
  await page.route("**/api/agreements/owners", (r) => r.fulfill({ json: { me: "o1",
    people: [{ id: "o1", name: "Mona Example" }, { id: "o2", name: "Dina Example" }] } }));
  await page.route("**/api/renewals", (r) => {
    state.sent.push(r.request().postDataJSON() as Record<string, unknown>);
    if (state.reply === "none") return r.abort();
    return r.fulfill(state.reply ?? { json: { id: "n1", number: "AGR-2027-0001", status: "proposed" } });
  });
  await page.goto("/contracts/renewals");
  await expect(page.getByRole("table")).toBeVisible();
  return state;
}

const dialog = (page: Page) => page.getByRole("dialog");
const press = (page: Page, name: string) => dialog(page).getByRole("button", { name, exact: true }).click();
async function toCheck(page: Page): Promise<void> {
  await page.getByRole("button", { name: /^Renew/ }).click();
  await press(page, "Next: prices");
  await press(page, "Next: dates");
  await press(page, "Next: check");
}

for (const theme of THEMES) {
  for (const width of [1440, 390]) {
    test(`each step is filled, readable and fits (${theme}, ${width} wide)`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await useTheme(page, theme);
      await setUp(page);
      const fits = async () => {
        expect(await unreadable(page)).toEqual([]);
        expect(await dialog(page).evaluate((box) => box.scrollWidth - box.clientWidth)).toBeLessThanOrEqual(0);
      };
      await page.getByRole("button", { name: /^Renew/ }).click();
      await expect(dialog(page)).toContainText("AGR-2026-0001 does not change.");
      await expect(dialog(page)).toContainText("ends 15 January 2027 · new cover from 16 January 2027");
      await expect(dialog(page).getByRole("checkbox")).toHaveCount(2);
      await fits();
      await press(page, "Next: prices");
      await expect(dialog(page)).toContainText("Last time: EGP 54,000.");
      await expect(dialog(page).getByLabel(/^Total/)).toHaveValue("54000.00");
      await expect(dialog(page).getByLabel(/^Main site/)).toHaveValue("40000.00"); // as they were, not an equal share
      await fits();
      await press(page, "Next: dates");
      await expect(dialog(page).getByTestId("renew-starts")).toContainText("21 January 2027");
      await expect(dialog(page).getByLabel("One end date for all lines")).toHaveValue("2028-01-15");
      await fits();
      await press(page, "Next: check");
      await expect(dialog(page).getByTestId("renew-checks")).toContainText("EGP 54,000 before tax");
      await expect(dialog(page)).toContainText("Dina Example"); // who followed the old contract
      await fits();
    });
  }
}

test("a deal needs an owner and a follow-up, sends what was seen and is named above the list", async ({ page }) => {
  const state = await setUp(page);
  await toCheck(page);
  await press(page, "Save as a deal");
  await expect(dialog(page).getByRole("alert")).toBeVisible();
  expect(state.sent).toEqual([]);
  await dialog(page).getByLabel("Follow up on").fill("2027-01-06");
  const before = state.reads;
  await press(page, "Save as a deal");
  await expect(dialog(page)).toBeHidden();
  expect(state.sent).toEqual([{ id: expect.any(String), client_id: "c1", agreed: false, currency: "EGP",
    pricing: "total", total: "54000.00", billed_to_id: "c1", end_date: "2028-01-15", owner_id: "o2",
    follow_up_on: "2027-01-06", lines: [
      { entitlement_id: "e1", version: 2, agreement_version: 4, client_product_id: "cp-e1", amount: "40000.00" },
      { entitlement_id: "e2", version: 2, agreement_version: 4, client_product_id: "cp-e2", amount: "14000.00" }] }]);
  await expect(page.getByTestId("renewals-said")).toContainText("Saved as a deal: AGR-2027-0001");
  await expect(page.getByRole("link", { name: "Open AGR-2027-0001" })).toBeVisible();
  await expect.poll(() => state.reads).toBeGreaterThan(before);
});

test("an unticked line is left out, and the form is filled again for the rest", async ({ page }) => {
  const state = await setUp(page);
  await page.getByRole("button", { name: /^Renew/ }).click();
  await dialog(page).getByRole("checkbox").nth(1).uncheck();
  await press(page, "Next: prices");
  await expect(dialog(page).getByLabel(/^Total/)).toHaveValue("40000.00");
  expect(state.asked).toEqual([["e1", "e2"], ["e1"]]);
  await press(page, "Back");
  await dialog(page).getByRole("checkbox").nth(0).uncheck();
  await press(page, "Next: prices");
  await expect(dialog(page).getByRole("alert")).toContainText("Tick at least one line.");
});

for (const theme of THEMES) {
  for (const width of [1440, 390]) {
    test(`a price for part of a year is suggested for a full year, and said (${theme}, ${width} wide)`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await useTheme(page, theme);
      const state = await setUp(page);
      const found = prepared(["e1", "e2"]);
      Object.assign(found.lines[1]!, { amount: "85.00", price: "1000.00", priced_days: 31 });
      Object.assign(found, { last_total: "40085.00", total: "41000.00" });
      await page.route("**/api/renewals/prepare?*", (r) => r.fulfill({ json: found }));
      await page.getByRole("button", { name: /^Renew/ }).click();
      await press(page, "Next: prices");
      const note = dialog(page).getByTestId("renew-suggested");
      await expect(note.getByRole("listitem")).toHaveCount(1); // the other was for a year
      await expect(note).toContainText("East · Example Viewer");
      await expect(note).toContainText("It was EGP 85 for 31 days. Suggested for a full year: EGP 1,000.");
      await expect(dialog(page)).toContainText("Last time: EGP 40,085.");
      await expect(dialog(page).getByLabel(/^Total/)).toHaveValue("41000.00");
      await expect(dialog(page).getByLabel(/^East/)).toHaveValue("1000.00");
      expect(await unreadable(page)).toEqual([]);
      expect(await dialog(page).evaluate((box) => box.scrollWidth - box.clientWidth)).toBeLessThanOrEqual(0);
      await press(page, "Next: dates");
      await press(page, "Next: check");
      await press(page, "Save as agreed");
      await expect(dialog(page)).toBeHidden();
      expect(state.sent[0]).toMatchObject({ total: "41000.00", lines: [{ amount: "40000.00" }, { amount: "1000.00" }] });
    });
  }
}

test("without a suggestion the price is left empty for a person to type", async ({ page }) => {
  await setUp(page);
  const found = prepared(["e1"]);
  Object.assign(found.lines[0]!, { amount: "3.00", price: null, priced_days: 31 });
  await page.route("**/api/renewals/prepare?*", (r) => r.fulfill({ json: { ...found, last_total: "3.00", total: null } }));
  await page.getByRole("button", { name: /^Renew/ }).click();
  await press(page, "Next: prices");
  await expect(dialog(page).getByTestId("renew-suggested")).toContainText("Type the price for a full year.");
  await expect(dialog(page).getByLabel(/^Total/)).toHaveValue("");
});

test("one line without a suggestion leaves only its own price empty", async ({ page }) => {
  const state = await setUp(page);
  const found = prepared(["e1", "e2"]);
  Object.assign(found.lines[1]!, { amount: "3.00", price: null, priced_days: 31 });
  Object.assign(found, { last_total: "40003.00", total: null });
  await page.route("**/api/renewals/prepare?*", (r) => r.fulfill({ json: found }));
  await page.getByRole("button", { name: /^Renew/ }).click();
  await press(page, "Next: prices");
  await expect(dialog(page).getByLabel(/^Main site/)).toHaveValue("40000.00");
  await expect(dialog(page).getByLabel(/^East/)).toHaveValue("");
  await press(page, "Next: dates");
  await press(page, "Next: check");
  await expect(dialog(page).getByRole("button", { name: "Save as agreed" })).toBeDisabled(); // a price is missing
  await press(page, "Back");
  await press(page, "Back");
  await dialog(page).getByLabel(/^East/).fill("100");
  await press(page, "Next: dates");
  await press(page, "Next: check");
  await press(page, "Save as agreed");
  await expect(dialog(page)).toBeHidden();
  expect(state.sent[0]).toMatchObject({ pricing: "per_line", total: null,
    lines: [{ amount: "40000.00" }, { amount: "100.00" }] });
});

test("the contract after a free year starts the day after it", async ({ page }) => {
  const state = await setUp(page);
  await page.getByRole("button", { name: /^Free first year/ }).click();
  await page.getByRole("button", { name: /^Make a contract/ }).click();
  await expect(dialog(page)).toContainText("New contract");
  await press(page, "Next: prices");
  await press(page, "Next: dates");
  await expect(dialog(page)).toContainText("16 January 2027");
  await dialog(page).getByLabel("End date").fill("2027-01-01");
  await press(page, "Next: check");
  await expect(dialog(page).getByRole("alert")).toContainText("16 January 2027 or later");
  await dialog(page).getByLabel("End date").fill("2027-12-31");
  await press(page, "Next: check");
  await expect(dialog(page).getByRole("button", { name: "Save as agreed" })).toBeDisabled(); // no price
  expect(state.sent).toEqual([]);
});

test("a save with no answer is sent again as it was; someone else first ends the form", async ({ page }) => {
  const state = await setUp(page);
  await toCheck(page);
  state.reply = "none";
  await press(page, "Save as agreed");
  await expect(dialog(page).getByRole("alert")).toBeVisible();
  state.reply = { status: 409, json: { detail: "already renewed", agreement_id: "n2", number: "AGR-2027-0002",
    by: "Mona Example", at: "2026-12-27T10:00:00Z" } };
  await press(page, "Save as agreed");
  await expect(dialog(page)).toContainText("Nothing was saved");
  await expect(dialog(page)).toContainText("Mona Example renewed one or more of these lines on 27 December 2026, as AGR-2027-0002.");
  expect(state.sent[1]).toEqual(state.sent[0]);
  expect(state.sent[0]).toMatchObject({ agreed: true, owner_id: null, follow_up_on: null });
  const before = state.reads;
  await press(page, "Load the latest");
  await expect(dialog(page)).toBeHidden();
  await expect.poll(() => state.reads).toBeGreaterThan(before);
});

test("who may only read cannot renew", async ({ page }) => {
  await setUp(page, "viewer");
  await expect(page.getByRole("button", { name: /^Renew/ })).toHaveCount(0);
});

test("lines that are another client's by now are not renewed under the name on the screen", async ({ page }) => {
  const state = await setUp(page);
  await page.route("**/api/renewals/prepare?*", (r) => r.fulfill({ json: { ...prepared(["f1"]), client_id: "c2",
    client_name: "Other Example Clinic" } }));
  await page.getByRole("button", { name: /^Free first year/ }).click();
  await page.getByRole("button", { name: /^Make a contract/ }).click();
  await expect(dialog(page)).toContainText("Nothing was saved");
  await expect(dialog(page).getByRole("button", { name: /^(Next|Save)/ })).toHaveCount(0);
  const before = state.reads;
  await press(page, "Load the latest");
  await expect.poll(() => state.reads).toBeGreaterThan(before);
  expect(state.sent).toEqual([]);
});

test("a payer whose name could not be read is never billed unseen", async ({ page }) => {
  const state = await setUp(page);
  await page.route("**/api/renewals/prepare?*", (r) =>
    r.fulfill({ json: { ...prepared(["e1", "e2"]), billed_to_id: "old-payer" } }));
  let works = false;
  await page.route("**/api/clients/old-payer", (r) => r.fulfill(works
    ? { json: { id: "old-payer", name: "Example Old Payer", products: [] } } : { status: 500, json: {} }));
  await page.getByRole("button", { name: /^Renew/ }).click();
  await expect(dialog(page).getByRole("alert")).toContainText("could not be read");
  await press(page, "Next: prices");
  await expect(dialog(page).getByRole("alert")).toContainText("could not be read");
  await expect(dialog(page).getByRole("checkbox")).toHaveCount(2); // still on the lines
  works = true;
  await press(page, "Next: prices");
  await expect(dialog(page)).toContainText("Example Old Payer");
  expect(state.sent).toEqual([]);
});
