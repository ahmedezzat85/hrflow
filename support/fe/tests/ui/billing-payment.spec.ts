// Invoice and payment on the Contracts screens (BIL-3b). The API is answered here with made-up data; which state is
// which, and the sums, are the backend's (be/tests/test_billing_screens.py).
import { expect, test, type Page, type Route } from "@playwright/test";

import type { components } from "../../src/api/schema";
import { unlike } from "./look";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

type Schemas = components["schemas"];

const ID = "00000000-0000-4000-8000-000000000301";
const sent: Schemas["Money"] = { invoice: "sent", payment: "part_paid", reversed: true };
const bill: Schemas["Bill"] = {
  request_id: "request-1", money: sent, billed_to_name: "Example Medical Supplies", asked_on: "2027-01-05",
  number: "INV-EXAMPLE-1", currency: "EGP", total: "60000.00", paid: "20000.00", withheld: "1000.00",
  open: "39000.00", previous_numbers: ["INV-EXAMPLE-0"], link_number: null,
  payments: [
    { id: "1", date: "2027-02-01", amount: "20000.00", withheld: "1000.00", currency: "EGP", paid_by: "stripe_link",
      recorded_by: "Example Accountant", reversed: false, reversed_on: null, reversed_by: null },
    { id: "2", date: "2027-02-03", amount: "500.00", withheld: "0.00", currency: "EGP", paid_by: "bank_transfer",
      recorded_by: "Example Accountant", reversed: true, reversed_on: "2027-02-09", reversed_by: "Example Accountant" },
  ],
  alerts: [{ id: "alert-1", version: 1, amount: "500.00", currency: "EGP", reversed_on: "2027-02-09" }],
};
const PAGE: Schemas["ContractPage"] = {
  id: ID, number: "AGR-2026-0301", version: 4, status: "agreed", client_id: "client-1",
  client_name: "Example Hospital", billed_to_id: "client-9", billed_to_name: "Example Medical Supplies",
  owner_id: null, owner_name: null, follow_up_on: null, currency: "EGP", pricing: "total", total: "54000.00",
  start_date: "2027-01-01", end_date: "2027-12-31", cover: { state: "waiting", note: "waits_release", on: null, days: null },
  sla_policy_name: null, closed_reason: null, closed_by_name: null, closed_on: null, lines: [], history: [],
  money: sent, bills: [bill], closed_alerts: [],
};
const row = (n: number, more: Partial<Schemas["BillingRow"]>): Schemas["BillingRow"] => ({
  agreement_id: `${ID.slice(0, -1)}${n}`, number: `AGR-2026-030${n}`, client_id: `client-${n}`,
  client_name: `Example Hospital ${n}`, billed_to_id: `client-${n}`, billed_to_name: `Example Hospital ${n}`,
  currency: "EGP", total: "54000.00", request_id: `request-${n}`, asked_on: "2027-01-05", ended_on: [], refused: false,
  invoice: "sent", invoice_number: `INV-EXAMPLE-${n}`, payment: "unpaid", open: "61560.00", open_currency: "EGP",
  reversed: false, cover_started_on: null, link_number: null, ...more,
});
const ROWS = [row(1, {}), row(2, { payment: "part_paid", open: "100.50", open_currency: "USD", reversed: true }),
  row(3, { payment: "paid", open: "0.00", cover_started_on: "2027-01-09" }),
  row(4, { invoice: "draft", invoice_number: "DRAFT-4" }), row(5, { invoice: "void", open: null })];

const json = (route: Route, body: unknown) =>
  route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });

async function api(page: Page, role: RoleName = "manager") {
  const state = { asked: [] as string[], noted: [] as object[], page: PAGE };
  await page.route("**/api/session", (r) => json(r, sessionFor(role)));
  await page.route(/\/api\/billing(\?.*)?$/, (r) => {
    state.asked.push(new URL(r.request().url()).search);
    return json(r, { total: ROWS.length, rows: r.request().url().includes("unpaid") ? ROWS.slice(0, 2) : ROWS, to_link: [] });
  });
  await page.route("**/api/billing/contracts/*", (r) => json(r, { version: 4, billed_to_name: "Example Medical Supplies",
    currency: "EGP", total: "0.00", later: 0, refused: [], lines: [] }));
  await page.route("**/api/billing/alerts/*/note", (r) => {
    state.noted.push(r.request().postDataJSON());
    state.page = { ...PAGE, bills: [{ ...bill, alerts: [] }] };
    return json(r, { alert_id: "alert-1" });
  });
  await page.route("**/api/agreements/*/files", (r) => json(r, { files: [] }));
  await page.route("**/api/agreements/*/page", (r) => json(r, state.page));
  return state;
}

const fits = async (page: Page, width: number) =>
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);

for (const theme of THEMES) {
  for (const width of [1440, 390]) {
    test(`every state on Billing requests (${theme}, ${width} wide)`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await useTheme(page, theme);
      await api(page);
      await page.goto("/contracts/billing");
      const rows = page.getByRole("table", { name: "Billing requests" }).locator("tbody tr");
      await expect(rows).toHaveCount(5);
      await expect(rows.nth(0)).toContainText("Sent");
      await expect(rows.nth(0)).toContainText("INV-EXAMPLE-1");
      await expect(rows.nth(0)).toContainText("Unpaid");
      await expect(rows.nth(0)).toContainText("EGP 61,560");
      await expect(rows.nth(0)).not.toContainText("Waiting for Finance");
      await expect(rows.nth(1)).toContainText("Part paid");
      await expect(rows.nth(1)).toContainText("Payment reversed");
      await expect(rows.nth(1)).toContainText("USD 100.50");
      await expect(rows.nth(2)).toContainText("Paid");
      await expect(rows.nth(2)).toContainText("Cover started on 9 Jan 2027");
      await expect(rows.nth(2)).toContainText("Nothing");
      await expect(rows.nth(3)).toContainText("Draft");
      await expect(rows.nth(4)).toContainText("Void");
      await expect(rows.nth(4)).toContainText("—");
      await expect(page.getByRole("link", { name: /Finance/ })).toHaveCount(0);
      await fits(page, width);
      expect(await unreadable(page)).toEqual([]);
      expect(await unlike(page)).toEqual([]);
    });

    test(`a contract's invoice, payments and a reversed one (${theme}, ${width} wide)`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await useTheme(page, theme);
      const state = await api(page);
      await page.goto(`/contracts/contracts/${ID}`);
      const billing = page.getByTestId("contract-billing");
      await expect(billing).toContainText("INV-EXAMPLE-1");
      await expect(billing).toContainText("Total EGP 60,000 · EGP 20,000 received · Open: EGP 39,000");
      await expect(billing).toContainText("EGP 1,000 tax withheld");
      await expect(billing).toContainText("Replaces invoice INV-EXAMPLE-0");
      await expect(billing).toContainText("Stripe link");
      await expect(billing).toContainText("Reversed on 9 Feb 2027 by Example Accountant");
      await expect(billing).toContainText("A payment of EGP 500 was reversed on 9 February 2027. Cover continues.");
      await fits(page, width);
      expect(await unreadable(page)).toEqual([]);

      // With the keyboard only.
      await billing.getByRole("button", { name: "Note reason" }).focus();
      await page.keyboard.press("Enter");
      const dialog = page.locator("dialog[open]");
      await expect(dialog).toContainText("Example Hospital · AGR-2026-0301 · EGP 500");
      await dialog.getByRole("textbox").fill("A new transfer is on its way");
      await dialog.getByRole("button", { name: "Note reason" }).press("Enter");
      await expect(dialog).toHaveCount(0);
      await expect(billing.getByRole("button", { name: "Note reason" })).toHaveCount(0);
      expect(state.noted).toEqual([{ version: 1, reason: "A new transfer is on its way" }]);
    });
  }
}

test("a refused note reads the page again", async ({ page }) => {
  const state = await api(page);
  await page.route("**/api/billing/alerts/*/note", (r) => {
    state.page = { ...PAGE, bills: [{ ...bill, alerts: [] }] };
    return r.fulfill({ status: 422, contentType: "application/json",
      body: JSON.stringify({ detail: "paid again", missing: [], clashes: [] }) });
  });
  await page.goto(`/contracts/contracts/${ID}`);
  const billing = page.getByTestId("contract-billing");
  await billing.getByRole("button", { name: "Note reason" }).click();
  const dialog = page.locator("dialog[open]");
  await dialog.getByRole("textbox").fill("Made-up reason");
  await dialog.getByRole("button", { name: "Note reason" }).click();
  await expect(dialog).toContainText("The invoice was paid again");
  await expect(billing).not.toContainText("A payment of EGP 500 was reversed");
});

test("who may not release sees the reversal and cannot note it", async ({ page }) => {
  await api(page, "viewer");
  await page.goto(`/contracts/contracts/${ID}`);
  await expect(page.getByTestId("contract-billing")).toContainText("was reversed");
  await expect(page.getByRole("button", { name: "Note reason" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Ask for invoice/ })).toHaveCount(0);
});

test("the start page: unpaid per currency, its list, and the billing lines", async ({ page }) => {
  const state = await api(page);
  const item = (kind: Schemas["AttentionItem"]["kind"], more: Partial<Schemas["AttentionItem"]>) => ({
    kind, client_id: "client-1", client_name: "Example Hospital", agreement_id: ID, number: "AGR-2026-0301",
    on: null, days: null, by: null, sites: ["Main site"], lines: 1, note: null, amount: null, currency: null,
    alert_id: null, version: null, ...more });
  await page.route("**/api/dashboard", (r) => json(r, {
    today: "2027-02-10", covered: 1, not_covered: 1, ending: 0,
    unpaid: [{ currency: "EGP", amount: "90000.00" }, { currency: "USD", amount: "100.50" }],
    attention: [
      item("payment_reversed", { on: "2027-02-09", amount: "500.00", currency: "EGP", alert_id: "alert-1", version: 1 }),
      item("refused", { on: "2027-02-08", note: "Says the clinic pays this one" }),
      item("no_invoice", {}),
    ] }));
  await page.goto("/contracts/");
  const number = page.getByTestId("number-unpaid");
  await expect(number).toContainText("EGP 90,000");
  await expect(number).toContainText("USD 100.50");
  const lines = page.getByRole("region", { name: /Needs attention/ }).getByRole("listitem");
  await expect(lines.nth(0)).toContainText("EGP 500 reversed on 9 February 2027");
  await expect(lines.nth(1)).toContainText("Says the clinic pays this one");
  await expect(lines.nth(1).getByRole("link", { name: /^See why/ })).toHaveAttribute("href", `/contracts/contracts/${ID}`);
  await expect(lines.nth(2)).toContainText("Cover cannot start before payment");
  await expect(lines.nth(2).getByRole("button", { name: /^Ask for invoice/ })).toBeVisible();
  await lines.nth(0).getByRole("button", { name: /^Note reason/ }).click();
  await expect(page.locator("dialog[open]")).toContainText("Why does cover go on?");
  await page.keyboard.press("Escape");

  await number.click();
  await expect(page.getByText("Unpaid on sent invoices")).toBeVisible();
  await expect(page.getByRole("table", { name: "Billing requests" }).locator("tbody tr")).toHaveCount(2);
  expect(state.asked).toContain("?show=unpaid");
  await page.getByRole("link", { name: "Show all requests" }).click();
  await expect(page.getByRole("table", { name: "Billing requests" }).locator("tbody tr")).toHaveCount(5);
});

test("the contract list says invoice and payment, and a dash where nothing is known", async ({ page }) => {
  await api(page);
  const listed = (n: number, money: Schemas["Money"] | null): Schemas["ListRow"] => ({
    id: `a${n}`, number: `AGR-2026-000${n}`, status: "active", client_id: `c${n}`, client_name: `Example ${n}`,
    sites: ["Main site"], products: ["Example Archive"], cover: { state: "covered", note: "until", days: null,
      on: "2027-12-31" }, end_date: "2027-12-31", total: "150.00", currency: "EGP", money });
  await page.route("**/api/agreements/search", (r) => json(r, { total: 2,
    counts: { proposed: 0, agreed: 0, active: 2, ended: 0, lost: 0, cancelled: 0 },
    rows: [listed(1, sent), listed(2, null)] }));
  await page.goto("/contracts/contracts");
  const rows = page.locator("tbody tr");
  await expect(rows.nth(0)).toContainText("Sent");
  await expect(rows.nth(0)).toContainText("Part paid");
  await expect(rows.nth(0)).toContainText("Payment reversed");
  await expect(rows.nth(1)).toContainText("—");
  await expect(rows.nth(1)).not.toContainText("Unpaid");
});
