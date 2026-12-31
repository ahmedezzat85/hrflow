// Manager decisions and unpaid work (PAY-2), against the built pages. The API is answered here with made-up data; who
// may decide, what is owed and when work may start are the backend's and are tested there.
import { expect, test, type Page, type Route } from "@playwright/test";

import { unlike } from "./look";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor } from "./roles";

const ID = "00000000-0000-4000-8000-00000000000a";
const json = (route: Route, body: unknown) =>
  route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });

const row = { ticket_id: ID, number: "T-2027-0044", client_name: "River Example Clinic" };
const decisions = {
  may_release: true, may_waive: true, may_ask_invoice: true,
  waiting: [{ ...row, kind: "release", title: "Scanner stopped", offer_id: "o1", charge_id: null, request_id: "q1",
    amount: "4500.00", currency: "EGP", asked_by: "Dina Example", at: "2027-01-04T09:15:00Z",
    reason: "The scanner cannot be used until this is done", owes: "2000.00", trusted: false, worked_seconds: 0,
    started_at: null }],
  overdue: [{ ...row, title: "Scanner stopped", clock: "solution", minutes: -95, owner_name: "Sam Example" }],
  unpaid: [{ ...row, charge_id: "h1", why: "critical", amount: "2000.00", currency: "EGP", priced: true,
    since: "2027-01-01T09:00:00Z", settle_by: "2027-01-03", overdue: true, owner_name: "Sam Example", closed: true,
    money: "not_asked", invoice_sent: false }],
  waived: [{ ...row, amount: "900.00", currency: "EGP", reason: "Our own update caused the fault",
    by: "Mona Example", at: "2027-01-02T09:00:00Z" }],
  waived_totals: [{ currency: "EGP", amount: "900.00" }],
  not_our_work: [],
};

async function decisionsPage(page: Page) {
  const sent: { url: string; body: unknown }[] = [];
  await page.route("**/api/session", (r) => json(r, sessionFor("manager")));
  await page.route("**/api/desk/decisions", (r) => json(r, decisions));
  await page.route("**/api/desk/tickets/**", (r) => {
    sent.push({ url: new URL(r.request().url()).pathname, body: r.request().postDataJSON() });
    return json(r, {});
  });
  await page.goto("/desk/decisions");
  await expect(page.getByTestId("decisions-page")).toBeVisible();
  return sent;
}

test("a release is decided, and a charge waived, each with a reason", async ({ page }) => {
  const sent = await decisionsPage(page);
  const dialog = page.getByRole("dialog");
  await page.getByTestId("waiting").getByRole("button", { name: "Decide" }).click();
  await expect(dialog).toContainText("The scanner cannot be used");
  await dialog.getByRole("button", { name: "Confirm" }).click();
  await expect(dialog).toContainText("Write the reason.");
  expect(sent).toHaveLength(0);
  await dialog.getByRole("textbox").fill("Made-up: needed today");
  await dialog.getByRole("button", { name: "Confirm" }).click();
  await expect(dialog).toBeHidden();

  await page.getByTestId("unpaid").getByRole("button", { name: "Waive" }).click();
  await dialog.getByRole("textbox").fill("Made-up: our own fault");
  await dialog.getByRole("button", { name: "Waive EGP 2,000" }).click();
  await expect(dialog).toBeHidden();
  expect(sent).toEqual([
    { url: `/api/desk/tickets/${ID}/offers/o1/release`, body: { reason: "Made-up: needed today" } },
    { url: `/api/desk/tickets/${ID}/charges/h1/waive`, body: { reason: "Made-up: our own fault" } },
  ]);
});

for (const theme of THEMES) {
  test(`decisions and unpaid reads well (${theme})`, async ({ page }) => {
    await useTheme(page, theme);
    await decisionsPage(page);
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);
    await page.screenshot({ path: `test-results/decisions-${theme}.png`, fullPage: true });
  });
}

const ticket = {
  id: ID, number: "T-2027-0044", title: "Scanner stopped", description: "Made-up.", status: "open",
  priority: "critical", came_by: "phone", work_kind: "problem", client: { id: "c1", name: "River Example Clinic" },
  site: { id: "s1", name: "Main site" }, product_name: "RadView Example", bought: "direct", distributor_name: null,
  contact: null, first_contact_at: "2027-01-04T08:12:00Z", created_at: "2027-01-04T08:12:00Z",
  created_by: "Mona Example", version: 1,
  cover: { result: "not_covered", reason_code: "no_contract", kind: null, agreement_id: null, agreement_number: null,
    covered_until: null, starts_on: null, ended_on: null, refused_on: null },
  around: { site_id: "s1", product_id: "p1", wait_reason: null, close_reason: null, closes_at: null, owner: null,
    needs_bought: false, linked_to: null, duplicate_of: null, history: [], systems: [], earlier: [] },
};
const offers = {
  money: true, may_price: false, may_answer: false, may_ask_hours: false, paid_time: null, offers: [], held: false,
  may_charge: true, may_ask_release: true, may_release: true, may_waive: true, worked_seconds: 9600, sessions: 2,
  charges: [{ id: "h1", offer_id: null, basis: "critical", unpaid: true, amount: null, currency: null, money: null,
    invoice_sent: false, reversed_at: null, choice: null, waived_at: null, waived_by: null, waived_reason: null,
    may_ask_invoice: false }],
  choices: { rates: [{ currency: "EGP", rate: "1500.00" }], product_name: "RadView Example", site_name: "Main site",
    payers: [{ id: "c1", name: "River Example Clinic", distributor: false }], today: "2027-01-04" },
};

test("a critical job is charged after the work, once", async ({ page }) => {
  const sent: Record<string, unknown>[] = [];
  await page.route("**/api/session", (r) => json(r, sessionFor("manager")));
  await page.route("**/api/desk/tickets/*", (r) => json(r, ticket));
  await page.route("**/api/desk/tickets/*/offers", (r) => json(r, offers));
  await page.route("**/api/desk/tickets/*/offers/charge", (r) => {
    sent.push(r.request().postDataJSON() as Record<string, unknown>);
    return json(r, { ...offers, may_charge: false });
  });
  await page.goto(`/desk/tickets/${ID}`);
  await expect(page.getByTestId("paid")).toContainText("To be priced");
  await page.getByTestId("money-critical").getByRole("button", { name: "Charge for this job" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("2 sessions");
  await dialog.getByRole("spinbutton").first().fill("3");
  await page.screenshot({ path: "test-results/charge-dialog.png" });
  await dialog.getByRole("button", { name: "Copy, mark as sent and ask Finance" }).click();
  await expect(dialog).toBeHidden();
  expect(sent).toHaveLength(1);
  expect(sent[0]).toMatchObject({ kind: "hours", hours: 3, price: "1500.00", currency: "EGP", billed_to_id: "c1" });
});

test("a trusted client's limit is changed with a reason", async ({ page }) => {
  const rows = [{ client_id: "c1", client_name: "River Example Clinic", currency: "EGP", limit: "20000.00",
    used: "7500.00", set_by: "Dina Example", set_at: "2027-01-04T09:00:00Z", version: 1 }];
  const sent: unknown[] = [];
  await page.route("**/api/session", (r) => json(r, sessionFor("manager")));
  await page.route("**/api/contracts/hourly-rates", (r) => json(r, { rates: [] }));
  await page.route("**/api/releases/**", (r) => json(r, { products: [] }));
  await page.route("**/api/desk/trusted-clients", (r) => json(r, { rows, currencies: ["EGP", "USD"] }));
  await page.route("**/api/desk/trusted-clients/*/*", (r) => {
    sent.push(r.request().postDataJSON());
    return json(r, { rows: [{ ...rows[0], limit: "25000.00", version: 2 }], currencies: ["EGP", "USD"] });
  });
  await page.goto("/desk/settings");
  const card = page.getByTestId("trusted-clients");
  await expect(card).toContainText("EGP 7,500 of EGP 20,000");
  await card.getByRole("button", { name: "Change limit" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("spinbutton").fill("25000");
  await dialog.getByRole("textbox").fill("Made-up: pays on time");
  await dialog.getByRole("button", { name: "Save limit" }).click();
  await expect(dialog).toBeHidden();
  await expect(card).toContainText("25,000");
  expect(sent).toEqual([{ limit: "25000", reason: "Made-up: pays on time", version: 1 }]);
  await page.screenshot({ path: "test-results/trusted-clients.png", fullPage: true });
});
