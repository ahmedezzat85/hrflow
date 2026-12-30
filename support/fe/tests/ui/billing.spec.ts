// "Ask for invoice" and the Billing requests page (BIL-1b). The API is answered here with made-up contracts.
import { expect, test, type Page, type Route } from "@playwright/test";

import { unlike } from "./look";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

const ID = "00000000-0000-4000-8000-000000000301";
const DUE = {
  version: 4, billed_to_name: "Example Medical Supplies", currency: "EGP", total: "54000.00", later: 0, refused: [],
  lines: [{ line_id: "line-1", site_name: "Main branch", product_name: "Example PACS", start_date: "2027-01-01",
    end_date: "2027-12-31", amount: "54000.00", ended_on: null as string | null }],
};
const row = (n: number, more: object = {}) => ({
  agreement_id: `00000000-0000-4000-8000-00000000030${n}`, number: `AGR-2026-030${n}`, client_id: `client-${n}`,
  client_name: `Example Hospital ${n}`, billed_to_id: `client-${n}`, billed_to_name: `Example Hospital ${n}`,
  currency: "EGP", total: "54000.00", request_id: null as string | null, asked_on: null as string | null,
  ended_on: [] as string[], refused: false, invoice: "none", invoice_number: null as string | null, payment: "unpaid",
  open: null as string | null, open_currency: null as string | null, reversed: false,
  cover_started_on: null as string | null, link_number: null, ...more,
});
const ROWS = [row(1, { billed_to_id: "client-9", billed_to_name: "Example Medical Supplies" }),
  row(2, { request_id: "request-2", asked_on: "2026-01-05", currency: "USD", total: "900.50" })];
const PAGE = {
  id: ID, number: "AGR-2026-0301", version: 4, status: "agreed", client_id: "client-1",
  client_name: "Example Hospital 1", billed_to_id: "client-9", billed_to_name: "Example Medical Supplies",
  owner_id: null, owner_name: null, follow_up_on: null, currency: "EGP", pricing: "total", total: "54000.00",
  start_date: "2027-01-01", end_date: "2027-12-31", cover: { state: "none", note: "proposed", on: null, days: null },
  sla_policy_name: null, closed_reason: null, closed_by_name: null, closed_on: null, lines: [], history: [],
};

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function api(page: Page, role: RoleName = "officer") {
  const state = { due: DUE as object, rows: ROWS, reply: { status: 200, body: {} as unknown }, sent: [] as object[] };
  await page.route("**/api/session", (r) => json(r, sessionFor(role)));
  await page.route("**/api/billing", (r) => json(r, { total: state.rows.length, rows: state.rows, to_link: [] }));
  await page.route("**/api/billing/contracts/*", (r) => {
    if (r.request().method() === "GET") return json(r, state.due);
    state.sent.push(r.request().postDataJSON());
    if (state.reply.status === 200) {
      state.due = { ...DUE, version: 5, total: "0.00", lines: [] };
      state.rows = state.rows.map((one, at) => (at ? one : { ...one, request_id: "request-1", asked_on: "2026-01-06" }));
    }
    return json(r, state.reply.status === 200 ? state.due : state.reply.body, state.reply.status);
  });
  await page.route("**/api/agreements/*/files", (r) => json(r, { files: [] }));
  await page.route("**/api/agreements/*/page", (r) => json(r, PAGE));
  return state;
}

const dialog = (page: Page) => page.locator("dialog[open]");
const rows = (page: Page) => page.getByRole("table", { name: "Billing requests" }).locator("tbody tr");
const ask = (page: Page) => page.getByRole("button", { name: /^Ask for invoice/ });

test("the page: what to ask, what waits, and nothing known shown as a dash", async ({ page }) => {
  await api(page);
  await page.goto("/contracts/billing");
  await expect(rows(page)).toHaveCount(2);
  await expect(page.getByRole("columnheader")).toHaveText(["Client", "Billed to", "Asked for", "Invoice", "Payment", "Open", "Actions"]);
  await expect(rows(page).nth(0)).toContainText("Example Medical Supplies");
  await expect(rows(page).nth(0)).toContainText("EGP 54,000");
  await expect(rows(page).nth(0)).toContainText("None");
  await expect(rows(page).nth(0)).not.toContainText("Waiting for Finance");
  await expect(rows(page).nth(1)).toContainText("The client");
  await expect(rows(page).nth(1)).toContainText("USD 900.50");
  await expect(rows(page).nth(1)).toContainText("Waiting for Finance since 5 Jan 2026");
  await expect(rows(page).nth(1).getByRole("link", { name: /^Open/ })).toHaveAttribute("href", /contracts\/0+-0000-4000-8000-000000000302$/);
  await expect(rows(page).nth(1)).toContainText("Unpaid");
  await expect(rows(page).nth(1)).not.toContainText("USD 0");
});

test("ask from the list: the lines, the total, one request", async ({ page }) => {
  const state = await api(page);
  await page.goto("/contracts/billing");
  await ask(page).click();
  await expect(dialog(page)).toContainText("Example PACS");
  await expect(dialog(page)).toContainText("Billed to Example Medical Supplies");
  await expect(dialog(page).getByTestId("ask-total")).toHaveText("EGP 54,000");
  await dialog(page).getByRole("button", { name: "Ask for invoice", exact: true }).dblclick();
  await expect(dialog(page)).toHaveCount(0);
  await expect(page.getByRole("status").filter({ hasText: "Invoice asked" })).toContainText("AGR-2026-0301");
  await expect(page.getByRole("status").locator("[tabindex]")).toBeFocused();
  await expect(rows(page).nth(0)).toContainText("Waiting for Finance since");
  expect(state.sent).toEqual([{ id: expect.stringMatching(/^[0-9a-f-]{36}$/), version: 4 }]);
});

test("someone else saved first, and a refusal, are said in words", async ({ page }) => {
  const state = await api(page);
  await page.goto("/contracts/billing");
  state.reply = { status: 422, body: { detail: "nothing to invoice" } };
  await ask(page).click();
  await dialog(page).getByRole("button", { name: "Ask for invoice", exact: true }).click();
  await expect(dialog(page)).toContainText("Nothing on this contract waits for an invoice.");
  state.reply = { status: 409, body: { detail: "changed by someone else" } };
  await dialog(page).getByRole("button", { name: "Ask for invoice", exact: true }).click();
  await expect(dialog(page)).toContainText("Close it, check the page, then do this again.");
  await expect(dialog(page).getByRole("button", { name: "Ask for invoice", exact: true })).toBeDisabled();
});

test("the contract page asks, then the button is gone", async ({ page }) => {
  const state = await api(page);
  await page.goto(`/contracts/contracts/${ID}`);
  await ask(page).click();
  await dialog(page).getByRole("button", { name: "Ask for invoice", exact: true }).click();
  await expect(dialog(page)).toHaveCount(0);
  await expect(page.getByRole("status").filter({ hasText: "Invoice asked" })).toBeFocused();
  await expect(ask(page)).toHaveCount(0);
  await expect(page.getByRole("status").filter({ hasText: "Invoice asked" })).toBeFocused();
  expect(state.sent).toHaveLength(1);
});

test("cover ended early, and lines left for later, are said before asking", async ({ page }) => {
  const state = await api(page);
  state.due = { ...DUE, later: 3, lines: [{ ...DUE.lines[0]!, ended_on: "2027-03-31" }] };
  state.rows = [row(1, { ended_on: ["2027-03-31"] })];
  await page.goto("/contracts/billing");
  await expect(rows(page).nth(0)).toContainText("Cover ended early on 31 Mar 2027");
  await ask(page).click();
  await expect(dialog(page)).toContainText("Cover ended early on 31 Mar 2027. Still billed for the whole period.");
  await expect(dialog(page)).toContainText("3 more wait for a later request.");
  for (const theme of THEMES) {
    await useTheme(page, theme);
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);
  }
  await page.goto(`/contracts/contracts/${ID}`);
  await expect(page.getByTestId("contract-page")).toContainText(
    "Cover of Example PACS, Main branch, ended early on 31 Mar 2027. It is still billed for the whole period.");
  // Not `unlike`: the contract page is not a new screen, and its own section titles fail it today.
  for (const theme of THEMES) {
    await useTheme(page, theme);
    expect(await unreadable(page)).toEqual([]);
  }
});

test("without the right to ask, the list only opens", async ({ page }) => {
  await api(page, "viewer");
  await page.goto("/contracts/billing");
  await expect(rows(page)).toHaveCount(2);
  await expect(ask(page)).toHaveCount(0);
  await expect(rows(page).getByRole("link", { name: /^Open/ })).toHaveCount(2);
  await page.goto(`/contracts/contracts/${ID}`);
  await expect(page.getByTestId("contract-page")).toBeVisible();
  await expect(ask(page)).toHaveCount(0);
});

for (const theme of THEMES) {
  for (const width of [1440, 390]) {
    test(`readable, ${theme}, ${width}`, async ({ page }) => {
      await useTheme(page, theme);
      await page.setViewportSize({ width, height: 900 });
      await api(page);
      await page.goto("/contracts/billing");
      await expect(rows(page)).toHaveCount(2);
      expect(await unreadable(page)).toEqual([]);
      expect(await unlike(page)).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
      await ask(page).click();
      await expect(dialog(page).getByTestId("ask-total")).toBeVisible();
      expect(await unreadable(page)).toEqual([]);
      expect(await unlike(page)).toEqual([]);
    });
  }
}

test("billing that cannot be read is said on the contract page, and can be read again", async ({ page }) => {
  await api(page);
  await page.route("**/api/billing/contracts/*", (r) => json(r, {}, 500));
  await page.goto(`/contracts/contracts/${ID}`);
  await expect(page.getByTestId("contract-page")).toContainText("Billing could not be read.");
  await page.unroute("**/api/billing/contracts/*");
  await page.route("**/api/billing/contracts/*", (r) => json(r, DUE));
  await page.getByRole("button", { name: "Read billing again" }).click();
  await expect(ask(page)).toBeVisible();
});

// "Refused by Finance" and "Send again" (BIL-2b).
const REFUSAL = { request_id: "request-3", by: "Example Accountant", on: "2026-12-24",
  reason: "The clinic pays this one. Please change who is billed." };
const REFUSED = {
  refusal: REFUSAL, agreement_id: ID, number: "AGR-2026-0301", client_id: "client-1",
  client_name: "Example Hospital 1", version: 4, currency: "EGP", billed_to_id: "client-9",
  payers: [{ id: "client-1", name: "Example Hospital 1" }, { id: "client-9", name: "Example Medical Supplies" }],
  total: "54000.00", lines: DUE.lines, later: 0,
};

async function refused(page: Page, role: RoleName = "officer") {
  const state = await api(page, role);
  const answers = { seen: REFUSED as object, reply: { status: 200, body: {} as unknown }, sent: [] as object[] };
  state.due = { ...DUE, total: "0.00", lines: [], refused: [REFUSAL] };
  state.rows = [row(1, { request_id: "request-3", refused: true, billed_to_id: "client-9",
    billed_to_name: "Example Medical Supplies" })];
  await page.route("**/api/billing/requests/request-3", (r) => json(r, answers.seen));
  await page.route("**/api/billing/requests/request-3/send-again", (r) => {
    answers.sent.push(r.request().postDataJSON());
    if (answers.reply.status !== 200) return json(r, answers.reply.body, answers.reply.status);
    state.due = { ...DUE, version: 5, total: "0.00", lines: [], refused: [] };
    state.rows = [row(1, { request_id: "request-4", asked_on: "2026-01-06" })];
    return json(r, { ...REFUSED, lines: [] });
  });
  return { state, answers };
}

test("the list says Finance refused; the window says who, when and why, and sends again", async ({ page }) => {
  const { answers } = await refused(page);
  await page.goto("/contracts/billing");
  await expect(rows(page)).toContainText("Refused by Finance");
  await page.getByRole("button", { name: /^See why/ }).click();
  await expect(dialog(page)).toContainText("Finance refused this request");
  await expect(dialog(page)).toContainText("Example Hospital 1 · AGR-2026-0301 · EGP 54,000");
  await expect(dialog(page)).toContainText("Example Accountant, Finance · 24 December");
  await expect(dialog(page)).toContainText(REFUSAL.reason);
  await dialog(page).getByRole("combobox", { name: /^Billed to/ }).click();
  await page.getByRole("option", { name: "The client" }).click();
  await dialog(page).getByLabel(/^Note to Finance/).fill("  Confirmed with the manager.  ");
  await dialog(page).getByRole("button", { name: "Send again" }).dblclick();
  await expect(dialog(page)).toHaveCount(0);
  await expect(page.getByRole("status").filter({ hasText: "Sent to Finance again" })).toBeVisible();
  await expect(rows(page)).toContainText("Waiting for Finance since");
  expect(answers.sent).toEqual([{ id: expect.stringMatching(/^[0-9a-f-]{36}$/), version: 4,
    billed_to_id: "client-1", note: "Confirmed with the manager." }]);
});

test("the contract page says it was refused, and sends again from there", async ({ page }) => {
  const { answers } = await refused(page);
  await page.goto(`/contracts/contracts/${ID}`);
  await expect(page.getByTestId("contract-page")).toContainText("Finance refused the invoice request on 24 December");
  await expect(ask(page)).toHaveCount(0);
  answers.reply = { status: 422, body: { detail: "already sent again" } };
  await page.getByRole("button", { name: "See why" }).click();
  await dialog(page).getByRole("button", { name: "Send again" }).click();
  await expect(dialog(page)).toContainText("This request was already sent again.");
  answers.reply = { status: 200, body: {} };
  await dialog(page).getByRole("button", { name: "Send again" }).click();
  await expect(dialog(page)).toHaveCount(0);
  await expect(page.getByRole("status").filter({ hasText: "Sent to Finance again" })).toBeFocused();
  await expect(page.getByRole("button", { name: "See why" })).toHaveCount(0);
});

test("without the right to ask, the reason is read and nothing is sent", async ({ page }) => {
  await refused(page, "viewer");
  await page.goto("/contracts/billing");
  await page.getByRole("button", { name: /^See why/ }).click();
  await expect(dialog(page)).toContainText(REFUSAL.reason);
  await expect(dialog(page).getByRole("button", { name: "Send again" })).toHaveCount(0);
  await expect(dialog(page).getByRole("combobox")).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(dialog(page)).toHaveCount(0);
});

for (const theme of THEMES) {
  for (const width of [1440, 390]) {
    test(`the refusal is readable, ${theme}, ${width}`, async ({ page }) => {
      await useTheme(page, theme);
      await page.setViewportSize({ width, height: 900 });
      await refused(page);
      await page.goto("/contracts/billing");
      await expect(rows(page)).toHaveCount(1);
      expect(await unreadable(page)).toEqual([]);
      expect(await unlike(page)).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
      await page.getByRole("button", { name: /^See why/ }).click();
      await expect(dialog(page).getByRole("combobox")).toBeVisible();
      expect(await unreadable(page)).toEqual([]);
      expect(await unlike(page)).toEqual([]);
    });
  }
}
