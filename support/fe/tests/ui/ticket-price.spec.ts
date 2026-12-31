// The price of work no contract covers (PAY-1), against the built pages. The API is answered here with made-up data;
// who may send or accept a price, and when work may start, are the backend's and are tested there.
import { expect, test, type Page, type Route } from "@playwright/test";

import { unlike } from "./look";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

const ID = "00000000-0000-4000-8000-00000000000a";

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

const ticket = {
  id: ID, number: "T-2027-0044", title: "Printer does not print studies", description: "Made-up.",
  status: "open", priority: "normal", came_by: "phone", work_kind: "problem",
  client: { id: "c1", name: "River Example Clinic" }, site: { id: "s1", name: "Main site" },
  product_name: "RadView Example", bought: "direct", distributor_name: null, contact: null,
  first_contact_at: "2027-01-04T08:12:00Z", created_at: "2027-01-04T08:12:00Z", created_by: "Mona Example",
  cover: { result: "not_covered", reason_code: "no_contract", kind: null, agreement_id: null, agreement_number: null,
    covered_until: null, starts_on: null, ended_on: null, refused_on: null },
  version: 1,
  around: { site_id: "s1", product_id: "p1", wait_reason: null, close_reason: null, closes_at: null, owner: null,
    needs_bought: false, linked_to: null, duplicate_of: null, history: [], systems: [], earlier: [] },
};

const offer = {
  id: "o1", kind: "hours", extra: false, hours: 3, amount: "4500.00", rate: "1500.00", currency: "EGP",
  billed_to: "River Example Clinic", state: "sent", current: true, money: null, started: false, sent_at: "2027-01-04T09:00:00Z",
  sent_by: "Dina Example", answered_at: null, answered_how: null, answered_name: null, paid_on: null,
  agreement_id: null, agreement_number: null,
};

const none = {
  money: true, may_price: true, may_answer: true, may_ask_hours: false, paid_time: null, offers: [] as unknown[],
  held: false, charges: [] as unknown[], may_charge: false, may_ask_release: false, may_release: false, may_waive: false,
  worked_seconds: 0, sessions: 0,
  choices: { rates: [{ currency: "EGP", rate: "1500.00" }, { currency: "USD", rate: "60.00" }],
    payers: [{ id: "c1", name: "River Example Clinic", distributor: false }],
    product_name: "RadView Example", site_name: "Main site", today: "2027-01-04" },
};

async function answer(page: Page, offers: Record<string, unknown> = none, role: RoleName = "manager") {
  const state = { offers, sent: [] as Record<string, unknown>[] };
  await page.route("**/api/session", (r) => json(r, sessionFor(role)));
  await page.route("**/api/desk/tickets/*", (r) => json(r, ticket));
  await page.route("**/api/desk/tickets/*/offers", (r) => {
    if (r.request().method() === "POST") {
      state.sent.push(r.request().postDataJSON() as Record<string, unknown>);
      state.offers = { ...none, may_price: false, offers: [offer] };
    }
    return json(r, state.offers);
  });
  return state;
}

async function open(page: Page) {
  await page.goto(`/desk/tickets/${ID}`);
  await expect(page.getByTestId("ticket-page")).toBeVisible();
}

const dialog = (page: Page) => page.getByRole("dialog");
const paid = (page: Page) => page.getByTestId("paid");

test("set a price for paid hours: the rate fills in and it is sent once", async ({ page }) => {
  const state = await answer(page);
  await open(page);
  await expect(paid(page)).toContainText("Not priced");
  await page.getByTestId("price-next").getByRole("button", { name: "Set price" }).click();
  await dialog(page).getByRole("spinbutton").first().fill("3");
  await expect(dialog(page).getByTestId("price-total")).toContainText("EGP 4,500");
  await page.screenshot({ path: "test-results/price-dialog.png" });
  await dialog(page).getByRole("button", { name: "Copy and mark as sent" }).click();
  await expect(dialog(page)).toBeHidden();
  expect(state.sent).toHaveLength(1);
  expect(state.sent[0]).toMatchObject({ kind: "hours", hours: 3, price: "1500.00", currency: "EGP",
    billed_to_id: "c1" });
  await expect(page.getByTestId("ticket-price")).toContainText("EGP 4,500");
  await expect(paid(page)).toContainText("Nothing to pay until accepted.");
});

for (const theme of THEMES) {
  test(`an accepted price with its paid time nearly used reads well (${theme})`, async ({ page }) => {
    await useTheme(page, theme);
    await answer(page, { ...none, may_price: false, may_answer: false, may_ask_hours: true,
      paid_time: { bought_hours: 3, asked_hours: 3, unpaid_hours: 0, ended_seconds: 9600, running_since: [],
        now: "2027-01-04T12:00:00Z" },
      offers: [{ ...offer, state: "accepted", money: "paid", started: true, answered_name: "Sam Example",
        answered_how: "phone", answered_at: "2027-01-04T10:00:00Z" }] });
    await open(page);
    await expect(page.getByTestId("paid-time-warning")).toBeVisible();
    await expect(paid(page)).toContainText("Paid");
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);
    await page.screenshot({ path: `test-results/price-paid-${theme}.png`, fullPage: true });
  });
}

test("the price of one hour is changed in the settings", async ({ page }) => {
  const rates = [{ currency: "EGP", rate: "1500.00", set_by: "Dina Example", set_at: "2027-01-04T09:00:00Z",
    version: 1 }, { currency: "USD", rate: null, set_by: null, set_at: null, version: 0 }];
  const sent: unknown[] = [];
  await page.route("**/api/session", (r) => json(r, sessionFor("manager")));
  await page.route("**/api/contracts/hourly-rates", (r) => json(r, { rates }));
  await page.route("**/api/contracts/hourly-rates/*", (r) => {
    sent.push(r.request().postDataJSON());
    return json(r, { rates: [{ ...rates[0], rate: "1600.00", version: 2 }, rates[1]] });
  });
  await page.route("**/api/releases/**", (r) => json(r, { products: [] }));
  await page.goto("/desk/settings");
  const card = page.getByTestId("paid-hours");
  await card.getByRole("row", { name: /EGP/ }).getByRole("button", { name: "Change" }).click();
  await card.getByRole("spinbutton").fill("1600");
  await card.getByRole("button", { name: "Save" }).click();
  await expect(card).toContainText("1,600");
  expect(sent).toEqual([{ rate: "1600", version: 1 }]);
  await page.screenshot({ path: "test-results/price-settings.png", fullPage: true });
});
