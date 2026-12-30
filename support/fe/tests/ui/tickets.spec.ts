// Opening a ticket (TKT-1) in a real browser, against the built pages. The API is answered here with made-up data; the
// cover answer and the rules are the backend's, tested there.
import { expect, test, type Page, type Route } from "@playwright/test";

import { unlike } from "./look";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

const CLIENT = "00000000-0000-4000-8000-000000000001";

const cover = (result: string, reason_code: string, extra: Record<string, unknown> = {}) => ({
  result, reason_code, kind: null as string | null, agreement_id: null, agreement_number: null, covered_until: null,
  starts_on: null, ended_on: null, refused_on: null, ...extra,
});
const ANNUAL = cover("covered", "active", { kind: "annual", agreement_id: "a1", agreement_number: "C-0298",
  covered_until: "2027-06-30" });
const NONE = cover("not_covered", "no_cover");
const CLOUD = cover("to_confirm", "to_confirm", { kind: "cloud" });
const ENDED = cover("not_covered", "ended", { kind: "annual", ended_on: "2026-05-31" });
const CHARGED = cover("not_covered", "installation_chargeable", { kind: "annual" });

const line = (id: string, name: string, answer: unknown, extra: Record<string, unknown> = {}) => ({
  id, site_id: "s1", product_id: `p-${id}`, product_name: name, bought: "direct", distributor_name: null as string | null,
  cover: answer, ...extra,
});
const formOf = (lines = [line("l1", "RadView Example", ANNUAL)], extra: Record<string, unknown> = {}) => ({
  client: { id: CLIENT, name: "River Example Clinic" }, sites: [{ id: "s1", name: "Main site" }], lines,
  products: [{ id: "p-new", name: "Archive Example", cover: NONE }],
  contacts: [{ id: "c1", name: "Dina Example", distributor_name: null },
    { id: "c2", name: "Samir Example", distributor_name: "Delta Example Trading" }],
  may_add: true, ...extra,
});
const ticketOf = (id: string, extra: Record<string, unknown> = {}) => ({
  id, number: "T-2027-0001", title: "Images do not open", description: "Made-up: the viewer stays grey.", status: "new",
  priority: "normal", came_by: "phone", work_kind: "problem", client: { id: CLIENT, name: "River Example Clinic" },
  site: { id: "s1", name: "Main site" }, product_name: "RadView Example", bought: "direct", distributor_name: null,
  contact: null, first_contact_at: "2027-01-04T08:12:00Z", created_at: "2027-01-04T08:12:00Z", created_by: "Mona Example",
  cover: ANNUAL, version: 1,
  around: { site_id: "s1", product_id: null, wait_reason: null, close_reason: null, closes_at: null, owner: null,
    needs_bought: false, linked_to: null, duplicate_of: null, history: [], systems: [], earlier: [] }, ...extra,
});

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function answer(page: Page, role: RoleName = "agent") {
  const state = {
    form: formOf(), ticket: {} as Record<string, unknown>, status: 200, detail: "",
    asked: [] as URLSearchParams[], saves: [] as Record<string, unknown>[], added: [] as unknown[],
  };
  await page.route("**/api/session", (r) => json(r, sessionFor(role)));
  await page.route("**/api/clients/search", (r) => json(r, {
    total: 1, exact: false,
    clients: [{ id: CLIENT, name: "River Example Clinic", name_ar: null, city: "Giza", phone: null, main_contact: null,
      moved_from: null, archived: false }],
  }));
  await page.route("**/api/clients/similar", (r) => json(r, { clients: [] }));
  await page.route("**/api/clients", (r) => {
    const body = r.request().postDataJSON() as { id: string; name: string };
    state.added.push(body);
    return json(r, { id: body.id, name: body.name, sites: [], contacts: [], products: [], version: 1 });
  });
  await page.route("**/api/desk/ticket-form/**", (r) => {
    state.asked.push(new URL(r.request().url()).searchParams);
    return json(r, state.form);
  });
  await page.route("**/api/desk/tickets", async (r) => {
    const body = r.request().postDataJSON() as { id: string };
    state.saves.push(body);
    await new Promise((done) => setTimeout(done, 200));
    return state.status === 200 ? json(r, ticketOf(body.id, state.ticket))
      : json(r, { detail: state.detail }, state.status);
  });
  await page.route("**/api/desk/tickets/*/thread", (r) => json(r, { status: "new", client: [], team: [], people: [] }));
  await page.route("**/api/desk/tickets/*", (r) =>
    json(r, ticketOf(new URL(r.request().url()).pathname.split("/").pop()!, state.ticket)));
  return state;
}

const window_ = (page: Page) => page.getByTestId("new-ticket");
const search = (page: Page) => page.getByTestId("client-search");
const answerBox = (page: Page) => page.getByTestId("ticket-cover");
const products = (page: Page) => page.getByTestId("ticket-products");
const choice = (page: Page, group: string, name: string) =>
  window_(page).getByRole("group", { name: group }).getByText(name, { exact: true });
const openButton = (page: Page) => page.getByRole("button", { name: "Open ticket" });

async function openWindow(page: Page, choose = true) {
  await page.goto("/desk/new");
  await expect(window_(page)).toBeVisible();
  if (!choose) return;
  await page.getByRole("option", { name: /River Example Clinic/ }).click();
  await expect(products(page)).toBeVisible();
}

test("the menu button and the N key open New ticket", async ({ page }) => {
  await answer(page);
  await page.goto("/desk/");
  await page.locator("[data-menu='desk-new']").click();
  await expect(window_(page)).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page).toHaveURL(/\/desk\/$/);
  await page.keyboard.press("n");
  await expect(window_(page)).toBeVisible();
  await expect(search(page)).toBeFocused();
  await page.keyboard.type("n"); // typed into the box, not another window
  await expect(search(page)).toHaveValue("n");
});

test("with the keyboard only, Ctrl+Enter opens the ticket", async ({ page }) => {
  const state = await answer(page);
  await page.goto("/desk/");
  await page.getByTestId("account-button").waitFor();
  await page.keyboard.press("n");
  await expect(search(page)).toBeFocused();
  await expect(page.getByRole("option", { name: /River Example Clinic/ })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(products(page).getByRole("radio", { name: /RadView Example/ })).toBeChecked(); // the only one
  await expect(page.getByLabel("Short title")).toBeFocused();
  await page.keyboard.type("Images do not open");
  await page.keyboard.press("Control+Enter");
  await expect(page.getByTestId("ticket-page")).toBeVisible();
  await expect(page.getByTestId("ticket-number")).toHaveText("T-2027-0001");
  expect(state.saves).toHaveLength(1);
  expect(state.saves[0]).toMatchObject({ client_id: CLIENT, site_id: "s1", product_id: "p-l1", came_by: "phone",
    work_kind: "problem", priority: "normal", first_contact_at: null, title: "Images do not open" });
  await expect(page).toHaveURL(new RegExp(`/desk/tickets/${state.saves[0]!.id as string}$`));
});

test("annual support is covered, and the reason is said before saving", async ({ page }) => {
  await answer(page);
  await openWindow(page);
  await expect(answerBox(page)).toContainText("Covered");
  await expect(answerBox(page)).toContainText("contract C-0298 until 30 June 2027");
  await expect(answerBox(page)).toContainText("Work may start now");
});

test("not covered waits for a price, unless it is critical", async ({ page }) => {
  const state = await answer(page);
  state.form = formOf([line("l1", "RadView Example", NONE)]);
  state.ticket = { priority: "critical", cover: NONE };
  await openWindow(page);
  await expect(answerBox(page)).toContainText("Not covered");
  await expect(answerBox(page)).toContainText("Not yet, a price comes first");
  await choice(page, "How urgent?", "Critical").click();
  await expect(answerBox(page)).toContainText("Critical: work starts now, charged later");
  await page.getByLabel("Short title").fill("Nothing opens");
  await openButton(page).click();
  const band = page.getByTestId("cover-band");
  await expect(band).toContainText("Not covered");
  await expect(band).toContainText("Yes");
  await expect(band).toContainText("charged afterwards");
});

test("cloud through a distributor is to confirm, and its people are offered", async ({ page }) => {
  const state = await answer(page);
  state.form = formOf([line("l1", "Cloud Example", CLOUD, { bought: "distributor", distributor_name: "Delta Example Trading" })]);
  await openWindow(page);
  await expect(answerBox(page)).toContainText("To confirm");
  await expect(answerBox(page)).toContainText("bought through Delta Example Trading");
  await expect(answerBox(page)).toContainText("Work may start now");
  await page.getByLabel("Who contacted us?").fill("Samir Example · Delta Example Trading (distributor)");
  await page.getByLabel("Short title").fill("Cannot sign in");
  await openButton(page).click();
  await expect(page.getByTestId("ticket-page")).toBeVisible();
  expect(state.saves[0]).toMatchObject({ contact_id: "c2", contact_name: "" });
});

test("each product has its own answer at the same site", async ({ page }) => {
  const state = await answer(page);
  state.form = formOf([line("l1", "RadView Example", ANNUAL), line("l2", "Cloud Example", NONE)]);
  await openWindow(page);
  await expect(products(page).getByRole("radio", { checked: true })).toHaveCount(0);
  await products(page).getByRole("radio", { name: /RadView Example/ }).check();
  await expect(answerBox(page)).toContainText("Work may start now");
  await products(page).getByRole("radio", { name: /Cloud Example/ }).check();
  await expect(answerBox(page)).toContainText("a price comes first");
});

test("an earlier first contact and the kind of work ask again", async ({ page }) => {
  const state = await answer(page);
  await openWindow(page);
  expect(state.asked.at(-1)!.get("first_contact_at")).toBeNull();

  state.form = formOf([line("l1", "RadView Example", ENDED)]);
  await choice(page, "First contacted us", "Earlier").click();
  await page.getByLabel("Day").fill("2026-05-20");
  await page.getByLabel("Time").fill("22:40");
  await expect(answerBox(page)).toContainText("ended on 31 May 2026");
  expect(state.asked.at(-1)!.get("first_contact_at")).toBe(new Date("2026-05-20T22:40").toISOString());

  state.form = formOf([line("l1", "RadView Example", CHARGED)]);
  await choice(page, "What kind of work?", "Planned work").click();
  await page.getByLabel("Short title").fill("A second server");
  await openButton(page).click();
  await expect(page.getByTestId("not-saved")).toContainText("new installation or an upgrade");
  await choice(page, "Which planned work?", "New installation").click();
  await expect(answerBox(page)).toContainText("new installations are charged");
  expect(state.asked.at(-1)!.get("work_kind")).toBe("installation");
  state.form = formOf();
  await choice(page, "Which planned work?", "Upgrade").click();
  await expect(answerBox(page)).toContainText("Work may start now");
  expect(state.asked.at(-1)!.get("work_kind")).toBe("upgrade");
  expect(state.saves).toHaveLength(0);
});

test("a time later than now is refused before anything is sent", async ({ page }) => {
  const state = await answer(page);
  await openWindow(page);
  await choice(page, "First contacted us", "Earlier").click();
  await page.getByLabel("Day").fill("2099-01-01");
  await page.getByLabel("Time").fill("10:00");
  await page.getByLabel("Short title").fill("Images do not open");
  await openButton(page).click();
  await expect(page.getByTestId("not-saved")).toContainText("cannot be later than now");
  expect(state.saves).toHaveLength(0);
});

test("missing details are marked to confirm and work may start", async ({ page }) => {
  const state = await answer(page);
  state.form = formOf([line("l1", "RadView Example", ANNUAL), line("l2", "Cloud Example", NONE, { site_id: "s2" })],
    { sites: [{ id: "s1", name: "Main site" }, { id: "s2", name: "Second site" }] });
  state.ticket = { site: null, product_name: null, bought: "not_set", cover: cover("to_confirm", "product_unknown") };
  await openWindow(page);
  await expect(page.getByTestId("ticket-site")).toBeVisible();
  await products(page).getByRole("radio", { name: /I do not know yet/ }).check();
  await expect(answerBox(page)).toContainText("Confirm the product by the next working day.");
  await expect(answerBox(page)).toContainText("Work may start now");
  await page.getByLabel("Short title").fill("Something is slow");
  await openButton(page).click();
  await expect(page.getByTestId("ticket-details").getByText("To confirm")).toHaveCount(3); // site, product, contact
  expect(state.saves[0]).toMatchObject({ product_id: "", site_id: "" });
});

test("a new client is added with only its name", async ({ page }) => {
  const state = await answer(page);
  state.form = formOf([], { sites: [], contacts: [] });
  await openWindow(page, false);
  await search(page).fill("Hill Example Hospital");
  await page.getByTestId("client-add").click();
  await expect(page.getByTestId("ticket-client")).toContainText("Hill Example Hospital");
  await expect(page.getByTestId("ticket-client")).toContainText("added now, name only");
  await expect(products(page).getByRole("radio", { name: /I do not know yet/ })).toBeChecked();
  await page.getByLabel("Short title").fill("First call");
  await openButton(page).click();
  await expect(page.getByTestId("ticket-page")).toBeVisible();
  expect(state.added).toHaveLength(1);
});

test("a second press makes one ticket", async ({ page }) => {
  const state = await answer(page);
  await openWindow(page);
  await page.getByLabel("Short title").fill("Images do not open");
  await page.keyboard.press("Control+Enter");
  await page.keyboard.press("Control+Enter");
  await expect(page.getByTestId("ticket-page")).toBeVisible();
  expect(state.saves).toHaveLength(1);
});

test("a refused save is said, and the next try keeps the same ticket id", async ({ page }) => {
  const state = await answer(page);
  state.status = 422;
  state.detail = "already added";
  await openWindow(page);
  await page.getByLabel("Short title").fill("Images do not open");
  await openButton(page).click();
  await expect(page.getByTestId("not-saved")).toContainText("already opened, with other details");
  await expect(page.getByRole("link", { name: "Open that ticket" })).toBeVisible();
  state.detail = "client is archived";
  await openButton(page).click();
  await expect(page.getByTestId("not-saved")).toContainText("This client is archived.");
  expect(state.saves[1]!.id).toBe(state.saves[0]!.id);
});

test("a reader has no New ticket, by menu or by key", async ({ page }) => {
  await answer(page, "viewer");
  await page.goto("/desk/");
  await page.getByTestId("account-button").waitFor();
  await expect(page.locator("[data-menu='desk-new']")).toHaveCount(0);
  await page.keyboard.press("n");
  await expect(page).toHaveURL(/\/desk\/$/);
  await page.goto("/desk/new");
  await page.getByTestId("account-button").waitFor();
  await expect(window_(page)).toHaveCount(0);
});

for (const theme of THEMES) {
  test(`the window and the ticket are readable and look like HRFlow (${theme})`, async ({ page }) => {
    await useTheme(page, theme);
    const state = await answer(page);
    state.form = formOf([line("l1", "RadView Example", ANNUAL), line("l2", "Cloud Example", NONE)]);
    state.ticket = { priority: "critical", cover: NONE, product_name: null };
    await openWindow(page);
    await products(page).getByRole("radio", { name: /Cloud Example/ }).check();
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);
    await page.getByLabel("Short title").fill("Images do not open");
    await openButton(page).click();
    await expect(page.getByTestId("ticket-page")).toBeVisible();
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);
  });
}

test("on a phone nothing is wider than the screen", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await answer(page);
  const wider = () => page.evaluate(() => [document.documentElement, ...Array.from(document.querySelectorAll("dialog[open] *"))]
    .filter((el) => el.getBoundingClientRect().right > window.innerWidth + 1).length);
  await openWindow(page);
  expect(await wider()).toBe(0);
  await page.getByLabel("Short title").fill("Images do not open");
  await openButton(page).click();
  await expect(page.getByTestId("ticket-page")).toBeVisible();
  expect(await wider()).toBe(0);
});
