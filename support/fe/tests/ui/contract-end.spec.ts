// Ending cover early and cancelling an agreed contract (CON-5b) in a real browser, with made-up answers. What may be
// ended and what it does are the backend's (be/tests/test_contracts_ending_early.py).
import { expect, test, type Page } from "@playwright/test";

import type { components } from "../../src/api/schema";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

type EndState = components["schemas"]["EndState"];

const ID = "00000000-0000-4000-8000-000000000201";
const line = (n: number, site: string, product: string) => ({
  id: `line-${n}`, site_id: `site-${site}`, site_name: site, product_id: `product-${n}`, product_name: product,
  start_date: "2026-07-01", end_date: "2027-06-30", amount: null,
  cover: { state: "covered", note: "until", on: "2027-06-30", days: null },
});
const contract = {
  id: ID, number: "AGR-2026-0298", version: 2, status: "active", client_id: "client-1", client_name: "مركز المثال",
  billed_to_id: null, billed_to_name: null, owner_id: null, owner_name: null, follow_up_on: null, currency: "EGP",
  pricing: "total", total: "186000.00", start_date: "2026-07-01", end_date: "2027-06-30",
  cover: { state: "covered", note: "until", on: "2027-06-30", days: null }, sla_policy_name: "Standard",
  closed_reason: null, closed_by_name: null, closed_on: null,
  lines: [line(1, "East wing", "Example PACS with Long-Term Image Archive"), line(2, "Emergency unit", "Example Dictation")],
  history: [],
};
const state: EndState = { version: 2, earliest_day: "2026-12-27", can_cancel: false,
  lines: contract.lines.map((one) => ({ line_id: one.id, site_name: one.site_name, product_name: one.product_name,
    ends_on: one.end_date, starts_on: one.start_date })) };

async function open(page: Page, { end = state, status = "active", role = "manager" as RoleName,
  answers = [] as { status?: number; json: unknown }[] } = {}) {
  const sent: { path: string; body: unknown }[] = [];
  let now = status;
  await page.route("**/api/session", (route) => route.fulfill({ json: sessionFor(role) }));
  await page.route("**/api/agreements/*/page", (route) => route.fulfill({ json: { ...contract, status: now } }));
  await page.route("**/api/agreements/*/files", (route) => route.fulfill({ json: { files: [] } }));
  await page.route("**/api/agreements/*/release", (route) => route.fulfill({
    json: { version: 2, waiting: [], request: null, kept: null, started_before: true } }));
  await page.route(/\/api\/agreements\/[^/]+\/(end|cancel)$/, (route) => {
    const request = route.request();
    if (request.method() === "GET") return route.fulfill({ json: end });
    const path = new URL(request.url()).pathname.split("/").at(-1)!;
    sent.push({ path, body: request.postDataJSON() });
    const answer = answers.shift() ?? { json: {} };
    if (!answer.status && path === "cancel") now = "cancelled";
    return route.fulfill({ status: answer.status ?? 200, json: answer.json });
  });
  await page.goto(`/contracts/contracts/${ID}`);
  await expect(page.getByTestId("contract-page")).toContainText("AGR-2026-0298");
  return sent;
}

const window_ = (page: Page) => page.getByRole("dialog");
const button = (page: Page, name: string) => window_(page).getByRole("button", { name, exact: true });

for (const theme of THEMES) {
  for (const width of [1440, 390]) {
    test(`the end early window can be read and fits (${theme}, ${width} wide)`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await useTheme(page, theme);
      await open(page);
      await page.getByRole("button", { name: "End early" }).click();
      await window_(page).getByLabel("Chosen lines").check();
      await window_(page).getByRole("checkbox", { name: /East wing/ }).check();
      await window_(page).getByLabel(/^Last covered day/).fill("2026-12-01");
      await expect(window_(page)).toContainText("Choose today, 27 December 2026, or a later day.");
      await expect(button(page, "End 1 line")).toBeDisabled();
      expect(await unreadable(page)).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    });
  }
}

test("chosen lines are ended with a date and a reason, and the page says so", async ({ page }) => {
  const sent = await open(page);
  await page.getByRole("button", { name: "End early" }).click();
  await window_(page).getByLabel("Chosen lines").check();
  await window_(page).getByRole("checkbox", { name: /East wing/ }).check();
  await window_(page).getByLabel(/^Last covered day/).fill("2027-01-15");
  await button(page, "End 1 line").click();
  await expect(window_(page)).toContainText("Write the reason.");
  expect(sent).toEqual([]);
  await window_(page).getByLabel(/^Why\?/).fill("The wing closed");
  await button(page, "End 1 line").click();
  await expect(window_(page)).toBeHidden();
  await expect(page.getByTestId("end-done")).toContainText("Cover was changed");
  expect(sent).toEqual([{ path: "end",
    body: { version: 2, reason: "The wing closed", last_day: "2027-01-15", line_ids: ["line-1"] } }]);
});

test("each line's outcome is shown before saving, and a line lost for good is warned about", async ({ page }) => {
  const lines = [{ ...state.lines[0]!, starts_on: "2027-05-01" }, { ...state.lines[1]!, ends_on: "2027-03-20" }];
  await open(page, { end: { ...state, lines } });
  await page.getByRole("button", { name: "End early" }).click();
  await window_(page).getByLabel(/^Last covered day/).fill("2027-04-04");
  const said = window_(page).getByTestId("end-outcomes");
  await expect(said).toContainText("Long-Term Image Archive: cancelled, its cover had not started");
  await expect(said).toContainText("Example Dictation: no change, ends on 20 March 2027");
  await expect(window_(page)).toContainText("cannot be restored");
  await window_(page).getByLabel(/^Last covered day/).fill("2027-01-15");
  await expect(said).toContainText("Example Dictation: now ends on 15 January 2027");
});

test("a contract whose cover ran out can still be ended while the server offers grace", async ({ page }) => {
  await open(page, { status: "ended", end: { ...state, lines: [{ ...state.lines[0]!, ends_on: "2027-04-24" }] } });
  await expect(page.getByRole("button", { name: "End early" })).toBeVisible();
});

test("the whole contract sends no lines; a refusal is said in the window", async ({ page }) => {
  const sent = await open(page, { answers: [{ status: 422, json: { detail: "date before today" } }] });
  await page.getByRole("button", { name: "End early" }).click();
  await window_(page).getByLabel(/^Last covered day/).fill("2026-12-27");
  await window_(page).getByLabel(/^Why\?/).fill("Closed");
  await button(page, "End the contract").click();
  await expect(window_(page)).toContainText("Choose today or a later day.");
  expect(sent[0]!.body).toMatchObject({ line_ids: null });
});

test("a contract that never started is cancelled with a reason", async ({ page }) => {
  const sent = await open(page, { status: "agreed", end: { ...state, can_cancel: true } });
  await expect(page.getByRole("button", { name: "End early" })).toHaveCount(0);
  await page.getByRole("button", { name: "Cancel contract" }).click();
  await expect(window_(page)).toContainText("The 2 held lines are freed");
  await window_(page).getByLabel(/^Why\?/).fill("Ordered twice");
  await button(page, "Cancel contract").click();
  await expect(window_(page)).toBeHidden();
  await expect(page.getByTestId("end-done")).toContainText("Cancelled");
  expect(sent).toEqual([{ path: "cancel", body: { version: 2, reason: "Ordered twice" } }]);
});

test("changed by someone else: nothing more can be sent", async ({ page }) => {
  await open(page, { answers: [{ status: 409, json: { detail: "changed by someone else" } }] });
  await page.getByRole("button", { name: "End early" }).click();
  await window_(page).getByLabel(/^Last covered day/).fill("2027-01-15");
  await window_(page).getByLabel(/^Why\?/).fill("Closed");
  await button(page, "End the contract").click();
  await expect(window_(page).getByRole("alert")).toBeVisible();
  await expect(button(page, "End the contract")).toBeDisabled();
});

test("only a manager is offered to end or cancel", async ({ page }) => {
  await open(page, { role: "officer" });
  await expect(page.getByRole("button", { name: /End early|Cancel contract/ })).toHaveCount(0);
});
