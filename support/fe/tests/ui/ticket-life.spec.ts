// The steps of a ticket (TKT-4) in a real browser, against the built pages. The API is answered here with made-up data;
// which step is allowed is the backend's, tested there.
import { expect, test, type Page, type Route } from "@playwright/test";

import { unlike } from "./look";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

const ID = "00000000-0000-4000-8000-00000000000a";
const FIRST = "00000000-0000-4000-8000-00000000000b";
const CLIENT = "00000000-0000-4000-8000-000000000001";

const earlier = { id: FIRST, number: "T-2027-0001", title: "Viewer slow in the morning", status: "closed",
  close_reason: "solved", since: "2027-01-02T09:00:00Z" };
const line = (id: string, kind: string, extra: Record<string, unknown> = {}) => ({
  id, at: "2027-01-04T09:00:00Z", kind, by: "Mona Example", reason: null, before: null, after: null, note: null, ...extra,
});
const around = (extra: Record<string, unknown> = {}) => ({
  site_id: "s1", product_id: "p1", wait_reason: null, close_reason: null, closes_at: null,
  owner: null, needs_bought: false, linked_to: null, duplicate_of: null, history: [],
  systems: [{ product_name: "RadView Example", name: "Reading room", number: "4.1", current_number: "4.3", behind: true }],
  earlier: [earlier], ...extra,
});
const ticket = (extra: Record<string, unknown> = {}) => ({
  id: ID, number: "T-2027-0007", title: "Images do not open", description: "Made-up: the viewer stays grey.",
  status: "new", priority: "normal", came_by: "phone", work_kind: "problem",
  client: { id: CLIENT, name: "River Example Clinic" }, site: { id: "s1", name: "Main site" },
  product_name: "RadView Example", bought: "direct", distributor_name: null, contact: null,
  first_contact_at: "2027-01-04T08:12:00Z", created_at: "2027-01-04T08:12:00Z", created_by: "Mona Example",
  cover: { result: "covered", reason_code: "active", kind: "annual", agreement_id: "a1", agreement_number: "C-0298",
    covered_until: "2027-06-30", starts_on: null, ended_on: null, refused_on: null },
  version: 1, around: around(), ...extra,
});

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function answer(page: Page, first: Record<string, unknown> = {}, role: RoleName = "agent") {
  const state = {
    ticket: ticket(first), steps: [] as Record<string, unknown>[],
    next: {} as Record<string, unknown>, refuse: null as null | { status: number; body: unknown },
  };
  await page.route("**/api/session", (r) => json(r, sessionFor(role)));
  await page.route("**/api/desk/tickets/*", (r) => json(r, state.ticket));
  await page.route("**/api/desk/tickets/*/steps", (r) => {
    state.steps.push(r.request().postDataJSON() as Record<string, unknown>);
    if (state.refuse) return json(r, state.refuse.body, state.refuse.status);
    state.ticket = { ...state.ticket, ...state.next, version: state.ticket.version + 1 };
    return json(r, state.ticket);
  });
  await page.route("**/api/desk/tickets/*/choices", (r) => json(r, {
    version: state.ticket.version, owner_id: null, distributors: [{ id: "d1", name: "Delta Example Trading" }],
    assignees: [{ id: "00000000-0000-4000-8000-0000000000e1", name: "Omar Example", open: 3 }],
  }));
  await page.route("**/api/desk/tickets/*/same-client**", (r) => json(r, [earlier]));
  await page.route("**/api/desk/ticket-form/**", (r) => json(r, {
    client: { id: CLIENT, name: "River Example Clinic" }, sites: [{ id: "s1", name: "Main site" }],
    lines: [{ id: "l1", site_id: "s1", product_id: "p1", product_name: "Cloud Example", bought: "not_set",
      distributor_name: null, cover: state.ticket.cover }],
    products: [], contacts: [], may_add: true,
  }));
  return state;
}

async function open(page: Page) {
  await page.goto(`/desk/tickets/${ID}`);
  await expect(page.getByTestId("ticket-page")).toBeVisible();
}

const actions = (page: Page) => page.getByTestId("ticket-actions");
const button = (page: Page, name: string) => actions(page).getByRole("button", { name, exact: true });
const dialog = (page: Page) => page.getByRole("dialog");
const press = (page: Page, name: string) => dialog(page).getByRole("button", { name, exact: true }).click();
async function more(page: Page, name: string) {
  await actions(page).locator("summary").click();
  await button(page, name).click();
}

test("take it, wait for the client, and set it back to open", async ({ page }) => {
  const state = await answer(page);
  await open(page);
  await expect(button(page, "Resolve")).toHaveCount(0);
  state.next = { status: "open", around: around({ owner: { id: "me", name: "Mona Example" } }) };
  await button(page, "Take it").click();
  await expect(page.getByTestId("ticket-owner")).toHaveText("Assigned to Mona Example");

  state.next = { status: "waiting", around: around({ wait_reason: "remote_access",
    history: [line("h1", "waiting", { reason: "remote_access", note: "Asked the client's IT." })] }) };
  await button(page, "Wait").click();
  await dialog(page).getByText("Remote access", { exact: true }).click();
  await press(page, "Wait");
  await expect(page.getByTestId("ticket-status")).toContainText("Remote access");
  await expect(page.getByTestId("ticket-history")).toContainText("Mona Example set it to wait: Remote access.");
  await expect(page.getByTestId("ticket-history")).toContainText("Asked the client's IT.");

  state.next = { status: "open", around: around() };
  await button(page, "Set back to Open").click();
  await expect(page.getByTestId("ticket-status")).toHaveText("Open");
  expect(state.steps.map((s) => [s.step, s.version])).toEqual([["take", 1], ["wait", 2], ["open", 3]]);
  expect(state.steps[1]).toMatchObject({ wait_reason: "remote_access" });
});

test("resolving needs a note, and says when it closes by itself", async ({ page }) => {
  const state = await answer(page, { status: "open" });
  await open(page);
  await button(page, "Resolve").click();
  await press(page, "Resolve");
  await expect(dialog(page)).toContainText("Write a note first.");
  expect(state.steps).toHaveLength(0);
  state.next = { status: "resolved", around: around({ closes_at: "2027-01-07T15:00:00Z" }) };
  await dialog(page).getByLabel("What fixed it").fill("Restarted the image service.");
  await press(page, "Resolve");
  await expect(page.getByTestId("closes-at")).toContainText("Closes by itself on");
  await expect(button(page, "It still fails: reopen")).toBeVisible();
  await expect(button(page, "Close now")).toBeVisible();
});

test("an unknown product and who it was bought through are asked before resolving", async ({ page }) => {
  const state = await answer(page, { status: "open", product_name: null, around: around({ product_id: null }) });
  const line = { site_id: "s1", bought: "not_set", distributor_name: null, cover: state.ticket.cover };
  await page.route("**/api/desk/ticket-form/**", (r) => json(r, {  // two, so that none is chosen already
    client: { id: CLIENT, name: "River Example Clinic" }, sites: [{ id: "s1", name: "Main site" }], products: [],
    contacts: [], may_add: true,
    lines: [{ ...line, id: "l1", product_id: "p1", product_name: "Cloud Example" },
      { ...line, id: "l2", product_id: "p2", product_name: "Viewer Example" }],
  }));
  await open(page);
  await expect(page.getByTestId("cannot-close")).toContainText("this ticket cannot close yet");
  await button(page, "Resolve").click();
  await expect(dialog(page).getByRole("radio", { name: /Cloud Example/ })).toBeVisible();
  await press(page, "Resolve");
  await expect(dialog(page)).toContainText("Choose the product first.");
  await expect(dialog(page)).not.toContainText("I do not know yet");
  await dialog(page).getByRole("radio", { name: /Cloud Example/ }).check();
  await expect(dialog(page).getByRole("radio", { name: /I do not know yet/ })).toHaveCount(0);
  await dialog(page).getByLabel("What fixed it").fill("Restarted.");
  state.refuse = { status: 422, body: { detail: "bought through is needed" } };
  await press(page, "Resolve");
  await expect(dialog(page)).toContainText("Say who the product was bought through.");
  state.refuse = null;
  await dialog(page).getByTestId("bought").selectOption("direct");
  await press(page, "Resolve");
  await expect(dialog(page)).toHaveCount(0);
  expect(state.steps.at(-1)).toMatchObject({ step: "resolve", product_id: "p1", site_id: "s1", bought: "direct" });
});

test("closing takes a reason, and a duplicate takes the first ticket", async ({ page }) => {
  const state = await answer(page, { status: "open" });
  await open(page);
  await more(page, "Close ticket");
  await dialog(page).getByTestId("close-reason").selectOption("no_answer");
  await press(page, "Close ticket");
  await expect(dialog(page)).toHaveCount(0);
  expect(state.steps[0]).toMatchObject({ step: "close", close_reason: "no_answer" });

  await more(page, "Mark as duplicate");
  await press(page, "Mark as duplicate");
  await expect(dialog(page)).toContainText("Choose the first ticket.");
  await dialog(page).getByRole("radio", { name: /T-2027-0001/ }).check();
  state.next = { status: "closed", around: around({ close_reason: "duplicate", duplicate_of: earlier }) };
  await press(page, "Mark as duplicate");
  await expect(page.getByTestId("closed-note")).toContainText("Closed: Duplicate.");
  await expect(page.getByTestId("closed-note")).toContainText("The first ticket is T-2027-0001.");
  expect(state.steps[1]).toMatchObject({ step: "duplicate", of_id: FIRST });
});

test("priority and type are changed one after the other", async ({ page }) => {
  const state = await answer(page, { status: "open" });
  await open(page);
  await more(page, "Change priority or type");
  await dialog(page).getByTestId("change-priority").selectOption("critical");
  await dialog(page).getByTestId("change-kind").selectOption("request");
  await press(page, "Save");
  await expect(dialog(page)).toHaveCount(0);
  expect(state.steps.map((s) => [s.step, s.version])).toEqual([["priority", 1], ["work_kind", 2]]);
});

test("assigning, and being told that someone else saved first", async ({ page }) => {
  const state = await answer(page);
  await open(page);
  await button(page, "Assign").click();
  await dialog(page).getByRole("radio", { name: /Omar Example/ }).check();
  state.refuse = { status: 409, body: { detail: "changed by someone else", saved_by: "Sara Example",
    minutes_ago: 3 } };
  await press(page, "Assign");
  await expect(dialog(page)).toContainText("Sara Example");
  state.refuse = null;
  await press(page, "Assign");
  await expect(dialog(page)).toHaveCount(0);
  expect(state.steps.at(-1)).toMatchObject({ step: "assign" });
});

test("a closed ticket only offers a linked one", async ({ page }) => {
  await answer(page, { status: "closed", around: around({ close_reason: "solved" }) });
  await open(page);
  await expect(actions(page).getByRole("button")).toHaveCount(0);
  await expect(actions(page).getByRole("link", { name: "Open a linked ticket" }))
    .toHaveAttribute("href", new RegExp(`linked=${ID}`));
});

test("a reader sees the ticket with no buttons", async ({ page }) => {
  await answer(page, { status: "open" }, "viewer");
  await open(page);
  await expect(actions(page)).toHaveCount(0);
  await expect(page.getByTestId("ticket-system")).toContainText("4.3 is current");
  await expect(page.getByTestId("earlier-tickets")).toContainText("Closed: Solved");
});

for (const theme of THEMES) {
  test(`the ticket and its windows are readable and look like HRFlow (${theme})`, async ({ page }) => {
    await useTheme(page, theme);
    await answer(page, { status: "waiting", priority: "critical", product_name: null, around: around({
      wait_reason: "price_or_payment", owner: { id: "me", name: "Mona Example" },
      history: [line("h1", "priority", { before: "normal", after: "critical" })] }) });
    await open(page);
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);
    await page.screenshot({ path: `test-results/ticket-${theme}.png`, fullPage: true });
    await button(page, "Resolve").click();
    await expect(dialog(page).getByRole("radio", { name: /Cloud Example/ })).toBeVisible();
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);
    await page.screenshot({ path: `test-results/resolve-${theme}.png` });
  });
}

test("on a phone nothing is wider than the screen", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await answer(page, { status: "open" });
  await open(page);
  await actions(page).locator("summary").click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.screenshot({ path: "test-results/ticket-phone.png", fullPage: true });
});

const clock = (state: string, extra: Record<string, unknown> = {}) => ({
  state, due_at: "2027-01-04T12:00:00Z", done_at: null, minutes: 130, percent: 75, near: false, ...extra,
});
const clocks = {
  around_the_clock: false,
  first_reply: clock("met", { done_at: "2027-01-04T09:00:00Z", percent: 100, replied: true }),
  solution: clock("running", { near: true }),
};
const changed = line("h9", "targets", { before: "480/2400", after: "240/960" });

for (const theme of THEMES) {
  for (const width of [1440, 390]) {
    test(`the two deadlines, ${theme}, ${width}`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await useTheme(page, theme);
      await answer(page, { status: "open", clocks, around: around({ history: [changed] }) });
      await open(page);
      const shown = page.getByTestId("ticket-clocks");
      await expect(shown.locator("[data-clock='first_reply']")).toContainText("First reply — Met");
      await expect(shown.locator("[data-clock='solution']")).toContainText("Solution — 2 h 10 min left");
      await expect(shown).toContainText("counts support hours only");
      await expect(page.getByTestId("ticket-page")).toContainText(
        "Deadlines changed: first reply 4 h, solution 16 h (before: first reply 8 h, solution 40 h).");
      expect(await unreadable(page)).toEqual([]);
      expect(await unlike(page)).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    });
  }
}
