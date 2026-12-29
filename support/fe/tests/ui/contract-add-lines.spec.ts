// Adding a site or product to an active contract (CON-4) in a real browser, with made-up answers. The rules (days,
// prices, what is covered elsewhere, two people at once) are the backend's (be/tests/test_contracts_adding.py).
import { expect, test, type Page } from "@playwright/test";

import type { components } from "../../src/api/schema";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

const ID = "00000000-0000-4000-8000-000000000201";
const contract = {
  id: ID, number: "AGR-2026-0298", version: 2, status: "active", client_id: "client-1", client_name: "مركز المثال",
  billed_to_id: null, billed_to_name: null, owner_id: null, owner_name: null, follow_up_on: null, currency: "EGP",
  pricing: "total", total: "186000.00", start_date: "2026-07-01", end_date: "2027-06-30",
  cover: { state: "covered", note: "until", on: "2027-06-30", days: null }, sla_policy_name: "Standard",
  closed_reason: null, closed_by_name: null, closed_on: null, history: [],
  lines: [{ id: "line-1", site_id: "site-1", site_name: "East wing", product_id: "pacs", product_name: "Example PACS",
    start_date: "2026-07-01", end_date: "2027-06-30", amount: null,
    cover: { state: "covered", note: "until", on: "2027-06-30", days: null } }],
};
const client = {
  id: "client-1", name: "مركز المثال", version: 1, archived_at: null,
  sites: [{ id: "site-1", name: "East wing", time_zone: "Africa/Cairo", version: 1 }],
  products: [{ id: "cp-1", site_id: "site-1", product_id: "pacs", product_name: "Example PACS", bought: "direct",
    distributor: null }],
};
const products = [{ id: "pacs", code: "PACS", name: "Example PACS", is_supported: true },
  { id: "dictation", code: "DICT", name: "Example Dictation with Structured Reporting", is_supported: true }];

async function open(page: Page, { answers = [] as { status?: number; json: unknown }[], role = "manager" as RoleName,
  status = "active", covered = [] as unknown[] } = {}) {
  const sent: components["schemas"]["AddLines"][] = [];
  const asked: string[] = [];
  await page.route("**/api/session", (route) => route.fulfill({ json: sessionFor(role) }));
  await page.route("**/api/agreements/*/page", (route) => route.fulfill({ json: { ...contract, status } }));
  await page.route("**/api/agreements/*/files", (route) => route.fulfill({ json: { files: [] } }));
  await page.route("**/api/agreements/*/release", (route) => route.fulfill({
    json: { version: 2, waiting: [], request: null, kept: null, started_before: true } }));
  await page.route("**/api/clients/client-1", (route) => route.fulfill({ json: client }));
  await page.route("**/api/products", (route) => route.fulfill({ json: { products } }));
  await page.route("**/api/time-zones", (route) => route.fulfill({
    json: [{ id: "Africa/Cairo", offset_minutes: 120 }] }));
  await page.route("**/api/agreements/cover?*", (route) => route.fulfill({ json: { covered } }));
  await page.route("**/api/agreements/*/lines/suggestion?*", (route) => {
    asked.push(new URL(route.request().url()).search);
    return route.fulfill({ json: { currency: "EGP", starts_on: "2026-12-29", ends_on: "2027-06-30", days: 184,
      amount: "23600.00" } });
  });
  await page.route("**/api/agreements/*/lines", (route) => {
    sent.push(route.request().postDataJSON());
    const answer = answers.shift() ?? { json: {} };
    return route.fulfill({ status: answer.status ?? 200, json: answer.json });
  });
  await page.goto(`/contracts/contracts/${ID}`);
  await expect(page.getByTestId("contract-page")).toContainText("AGR-2026-0298");
  return { sent, asked };
}

const window_ = (page: Page) => page.getByRole("dialog").first();
const button = (page: Page) => page.getByRole("button", { name: "Add site or product" });
const send = (page: Page) => window_(page).getByRole("button", { name: "Add to contract", exact: true });
const dictation = (page: Page) => window_(page).getByRole("checkbox", { name: /Example Dictation/ });

for (const theme of THEMES) {
  for (const width of [1440, 390]) {
    test(`the add window can be read and fits (${theme}, ${width} wide)`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await useTheme(page, theme);
      await open(page);
      await button(page).click();
      await dictation(page).check();
      await expect(window_(page)).toContainText("Suggested: EGP 23600.00 for the 184 days left.");
      expect(await unreadable(page)).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    });
  }
}

test("a product is added with the suggested price, which can be changed", async ({ page }) => {
  const { sent } = await open(page);
  await button(page).click();
  await expect(send(page)).toBeDisabled();
  // Each step waits, with its own short limit, for what the window should show: a hang then names its step.
  await dictation(page).check({ timeout: 10_000 });
  const price = window_(page).getByLabel(/^Price of/);
  await expect(price).toHaveValue("23600.00");
  await price.fill("20,000", { timeout: 5_000 });
  await expect(send(page)).toBeEnabled();
  await send(page).click({ timeout: 5_000 });
  await expect(window_(page)).toBeHidden();
  expect(sent).toHaveLength(1);
  expect(sent[0]).toMatchObject({ version: 2, new_site: null, lines: [{ site_id: "site-1", product_id: "dictation",
    amount: "20000.00", starts_on: "2026-12-29", end_date: null, bought: "direct", distributor_id: null }] });
});

test("a new site goes with its lines, priced in its time zone", async ({ page }) => {
  const { sent, asked } = await open(page);
  await button(page).click();
  await window_(page).getByRole("combobox", { name: "Site", exact: true }).click();
  await page.getByRole("option", { name: "A new site" }).click();
  await window_(page).getByRole("checkbox", { name: /Example PACS/ }).check();
  await expect(window_(page).getByLabel(/^Price of/)).toHaveValue("23600.00");
  await send(page).click();
  await expect(window_(page)).toContainText("Write the new site's name.");
  await window_(page).getByLabel(/^New site name/).fill("North annex");
  await send(page).click();
  await expect(window_(page)).toBeHidden();
  expect(asked.at(-1)).toContain("time_zone=Africa%2FCairo");
  expect(sent[0]!.new_site).toMatchObject({ name: "North annex", time_zone: "Africa/Cairo" });
  expect(sent[0]!.lines[0]!.site_id).toBe(sent[0]!.new_site!.id);
});

test("a product covered elsewhere cannot be ticked", async ({ page }) => {
  await open(page, { covered: [{ site_id: "site-1", product_id: "dictation", kind: "annual", number: "AGR-2026-0287",
    end_date: "2027-04-30" }] });
  await button(page).click();
  await expect(dictation(page)).toBeDisabled();
  await expect(window_(page)).toContainText("AGR-2026-0287");
});

test("changed by someone else: nothing more can be sent", async ({ page }) => {
  await open(page, { answers: [{ status: 409, json: { detail: "changed by someone else" } }] });
  await button(page).click();
  await dictation(page).check();
  await send(page).click();
  await expect(window_(page).getByRole("alert")).toBeVisible();
  await expect(send(page)).toBeDisabled();
});

test("offered only on an active contract, to those who write contracts", async ({ page }) => {
  await open(page, { status: "agreed" });
  await expect(button(page)).toHaveCount(0);
  await open(page, { role: "viewer" });
  await expect(button(page)).toHaveCount(0);
});

test("a clash that arrives late keeps both ticks and saves nothing until the person unticks it", async ({ page }) => {
  const { sent } = await open(page);
  await page.clock.setFixedTime("2026-12-29T12:00:00Z");
  // The site is a day ahead of Cairo: cover is checked from its day.
  await page.route("**/api/clients/client-1", (route) => route.fulfill({ json: { ...client, products: [],
    sites: [{ ...client.sites[0], time_zone: "Pacific/Kiritimati" }] } }));
  let answer = () => {};
  const held = new Promise<void>((resolve) => { answer = resolve; });
  let asked = "";
  await page.route("**/api/agreements/cover?*", async (route) => {
    asked = route.request().url();
    await held;
    await route.fulfill({ json: { covered: [{ site_id: "site-1", product_id: "pacs", kind: "annual",
      number: "AGR-2026-0287", end_date: "2027-04-30" }] } });
  });
  await button(page).click();
  const pacs = window_(page).getByRole("checkbox", { name: /Example PACS/ });
  await pacs.check();
  await dictation(page).check();
  await expect(send(page)).toBeDisabled(); // not checked yet
  answer();
  await expect(window_(page)).toContainText("Untick it or change the end day.");
  await expect(pacs).toBeChecked();
  await expect(dictation(page)).toBeChecked();
  await expect(send(page)).toBeDisabled();
  expect(asked).toContain("start_date=2026-12-30");
  expect(sent).toEqual([]);
  await pacs.uncheck();
  await send(page).click();
  await expect(window_(page)).toBeHidden();
  expect(sent[0]!.lines.map((line) => line.product_id)).toEqual(["dictation"]);
});
