// "Ask Finance to link" an imported invoice (BIL-3d). The API is answered here with made-up contracts.
import { expect, test, type Page, type Route } from "@playwright/test";

import type { components } from "../../src/api/schema";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

type Schemas = components["schemas"];

const group = (n: number, more: Partial<Schemas["ToLink"]> = {}): Schemas["ToLink"] => ({
  agreement_id: `00000000-0000-4000-8000-00000000030${n}`, number: `AGR-2026-030${n}`, client_id: `client-${n}`,
  client_name: `Example Hospital ${n}`, billed_to_id: `client-${n}`, billed_to_name: `Example Hospital ${n}`, version: 4,
  currency: "EGP", invoice_number: `INV-EXAMPLE-${n}`, line_ids: [`line-${n}`], total: null, refusal: null, ...more,
});
const GROUPS = [group(1), group(2),
  group(3, { refusal: { request_id: "request-3", by: "Example Accountant", on: "2027-01-05", reason: "No such invoice" } })];

const json = (route: Route, body: unknown) =>
  route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });

async function api(page: Page, role: RoleName = "officer") {
  const state = { groups: GROUPS, sent: [] as { path: string; body: { requests: { invoice_number: string }[] } }[] };
  await page.route("**/api/session", (r) => json(r, sessionFor(role)));
  await page.route("**/api/billing", (r) => json(r, { total: 0, rows: [], to_link: state.groups }));
  await page.route("**/api/billing/contracts/*/link", (r) => {
    const path = new URL(r.request().url()).pathname;
    state.sent.push({ path, body: r.request().postDataJSON() });
    state.groups = state.groups.filter((one) => !path.includes(one.agreement_id));
    return json(r, { asked: 1 });
  });
  return state;
}

const list = (page: Page) => page.getByTestId("to-link").locator("li");
const dialog = (page: Page) => page.locator("dialog[open]");

test("one link is asked, with the number corrected", async ({ page }) => {
  const state = await api(page);
  await page.goto("/contracts/billing");
  await expect(list(page)).toHaveCount(3);
  await expect(list(page).nth(2)).toContainText("Refused by Finance: No such invoice");
  await list(page).nth(2).getByRole("button", { name: /^Ask Finance to link/ }).click();
  const number = dialog(page).getByLabel("Invoice number in HRFlow");
  await expect(number).toHaveValue("INV-EXAMPLE-3");
  await number.fill("INV-EXAMPLE-33");
  for (const theme of THEMES) {
    await useTheme(page, theme);
    expect(await unreadable(page)).toEqual([]);
  }
  await dialog(page).getByRole("button", { name: "Ask Finance to link", exact: true }).dblclick();
  await expect(dialog(page)).toHaveCount(0);
  await expect(page.getByRole("status").filter({ hasText: "Finance asked to link" })).toContainText("AGR-2026-0303");
  await expect(list(page)).toHaveCount(2);
  expect(state.sent).toHaveLength(1);
  expect(state.sent[0]!.body).toEqual({ version: 4, requests: [
    { id: expect.stringMatching(/^[0-9a-f-]{36}$/), invoice_number: "INV-EXAMPLE-33", line_ids: ["line-3"] }] });
});

test("all are asked together, without the refused one", async ({ page }) => {
  const state = await api(page);
  await page.goto("/contracts/billing");
  await page.getByRole("button", { name: "Ask to link all (2)" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Requests sent to Finance: 2." })).toBeVisible();
  await expect(list(page)).toHaveCount(1);
  expect(state.sent.map((one) => one.body.requests[0]!.invoice_number)).toEqual(["INV-EXAMPLE-1", "INV-EXAMPLE-2"]);
});

test("without the right to ask, the list only shows", async ({ page }) => {
  await api(page, "viewer");
  await page.goto("/contracts/billing");
  await expect(list(page)).toHaveCount(3);
  await expect(page.getByRole("button", { name: /link/ })).toHaveCount(0);
});
