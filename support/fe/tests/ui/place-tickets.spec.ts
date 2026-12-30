// Tickets on a client's page and in a site's pane (TKT-8) in a real browser, against the built pages. The API is
// answered here with made-up data; which tickets are listed (a joined site, a moved client) is tested in the backend.
import { expect, test, type Page, type Route } from "@playwright/test";

import { answerCover } from "./cover-mock";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName, type SessionReply } from "./roles";

const ID = "00000000-0000-4000-8000-000000000001";
const SITE = { id: "s1", name: "Main site", city: "Giza", address: null, time_zone: "Africa/Cairo", note: null, version: 1 };
const CLIENT = {
  id: ID, name: "River Example Clinic", name_ar: null, legal_name: null, tax_number: null, address: null, city: "Giza",
  phone: null, note: null, archived_at: null, archived_by: null, added_at: "2027-01-04T08:12:00Z",
  added_by: "Omar Example", version: 1, sites: [SITE], contacts: [], products: [],
};
const ticket = (id: string, extra: Record<string, unknown> = {}) => ({
  id, number: `SUP-2027-000${id.slice(1)}`, title: "Worklist is empty on two workstations", status: "open",
  priority: "high", close_reason: null, site_name: "Main site", product_name: "RadView Example",
  created_at: "2027-01-04T08:12:00Z", ...extra,
});
const TICKETS = [
  ticket("t2"),
  ticket("t1", { title: "Images are slow to open", status: "closed", close_reason: "solved", priority: "normal" }),
];

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function answer(page: Page, session: SessionReply, tickets = TICKETS) {
  const state = { asked: [] as string[], saves: [] as Record<string, unknown>[] };
  await answerCover(page);
  await page.route("**/api/session", (r) => json(r, session));
  await page.route(`**/api/clients/${ID}**`, (r) => json(r, CLIENT));
  await page.route("**/api/desk/sites/*/systems", (r) => json(r, { today: "2027-01-05", systems: [], products: [] }));
  await page.route(/\/api\/desk\/(clients|sites)\/[^/]+\/tickets$/, (r) => {
    const path = new URL(r.request().url()).pathname;
    state.asked.push(path);
    return json(r, { tickets: path.includes("/clients/") ? tickets.filter((one) => one.status !== "closed") : tickets });
  });
  await page.route("**/api/desk/ticket-form/**", (r) => json(r, {
    client: { id: ID, name: CLIENT.name }, sites: [{ id: "s0", name: "Annex" }, { id: "s1", name: "Main site" }],
    lines: [], products: [], contacts: [], may_add: true,
  }));
  await page.route("**/api/desk/tickets", (r) => {
    state.saves.push(r.request().postDataJSON() as Record<string, unknown>);
    return json(r, { detail: "made up" }, 422);
  });
  return state;
}

async function open(page: Page, role: RoleName, app: "contracts" | "desk", tickets = TICKETS) {
  const state = await answer(page, sessionFor(role), tickets);
  await page.goto(`/${app}/clients/${ID}`);
  await expect(page.getByTestId("client-page")).toBeVisible();
  return state;
}

const box = (page: Page) => page.getByTestId("client-tickets");
const panel = (page: Page) => page.getByTestId("systems-panel");
async function support(page: Page) {
  await page.getByRole("button", { name: "Systems at Main site" }).click();
  await panel(page).getByRole("radio", { name: /^Support/ }).check();
}

test("a person with contract permissions only sees no box, and the page asks for no tickets", async ({ page }) => {
  const state = await answer(page, sessionFor("officer", {
    permissions: ["contracts.client.read", "contracts.client.write", "contracts.agreement.read"] }));
  await page.goto(`/contracts/clients/${ID}`);
  await expect(page.getByTestId("client-page")).toBeVisible();
  await expect(box(page)).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Systems at Main site" })).toHaveCount(0);
  await page.waitForLoadState("networkidle");
  expect(state.asked).toEqual([]);
});

for (const theme of THEMES) {
  test(`the box and the Support tab list the tickets (${theme})`, async ({ page }) => {
    await useTheme(page, theme);
    await open(page, "viewer", "contracts");
    await expect(box(page).getByRole("row")).toHaveCount(2); // the head and the one that is not done
    await expect(box(page)).toContainText("Worklist is empty on two workstations");
    await expect(box(page).getByRole("link", { name: "2027-0002" })).toHaveAttribute("href", "/desk/tickets/t2");
    await expect(box(page).getByRole("link", { name: "All open tickets" })).toHaveAttribute("href", "/desk/?tab=open");
    expect(await unreadable(page)).toEqual([]);

    await support(page);
    await expect(panel(page).getByTestId("open-tickets-tile")).toContainText("1");
    await expect(panel(page).getByRole("radio", { name: "Support 2" })).toBeChecked();
    const cards = panel(page).getByTestId("site-tickets").getByRole("listitem");
    await expect(cards).toHaveCount(2);
    await expect(cards.first()).toContainText("Open · High");
    await expect(cards.first()).toContainText("RadView Example · opened 4 January 2027");
    await expect(cards.last()).toContainText("Solved");
    await expect(panel(page)).toContainText("Read only here. The work is done in Support Desk.");
    await expect(panel(page).getByRole("link", { name: "New ticket" })).toHaveCount(0); // may not open one
    expect(await unreadable(page)).toEqual([]);
  });
}

test("in Support Desk the ticket numbers are routes of the app", async ({ page }) => {
  await open(page, "agent", "desk");
  await expect(box(page).getByRole("link", { name: "2027-0002" })).toHaveAttribute("href", "/desk/tickets/t2");
  await support(page);
  await expect(panel(page).getByRole("link", { name: "New ticket" }))
    .toHaveAttribute("href", `/desk/new?client=${ID}&site=s1`);
});

test("a client and a site without tickets say so", async ({ page }) => {
  await open(page, "agent", "contracts", []);
  await expect(box(page)).toContainText("No open tickets");
  await support(page);
  await expect(panel(page)).toContainText("No tickets yet");
  await expect(panel(page).getByRole("radio", { name: "Support 0" })).toBeChecked();
});

test("New ticket from a site is filled in with the client and the site", async ({ page }) => {
  const state = await open(page, "agent", "contracts");
  await support(page);
  await panel(page).getByRole("link", { name: "New ticket" }).click();
  const window_ = page.getByTestId("new-ticket");
  await expect(window_).toContainText("River Example Clinic");
  await expect(window_.getByRole("combobox", { name: "Site" })).toContainText("Main site");
  await window_.getByLabel("Short title").fill("Made-up title");
  await page.getByRole("button", { name: "Open ticket" }).click();
  await expect.poll(() => state.saves.length).toBe(1);
  expect(state.saves[0]).toMatchObject({ client_id: ID, site_id: "s1", product_id: "" });
});
