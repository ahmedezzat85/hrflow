// The list of tickets (TKT-3) in a real browser, against the built pages. The API is answered here with made-up data;
// the order, the counts and the search are the backend's, tested there.
import { expect, test, type Page } from "@playwright/test";

import { unlike } from "./look";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

const hoursAgo = (hours: number) => new Date(Date.now() - hours * 3_600_000).toISOString();
const row = (n: number, title: string, extra: Record<string, unknown> = {}) => ({
  id: `t${n}`, number: `SUP-2026-00${n}`, title, client_name: "River Example Clinic", site_name: "Main site",
  product_name: "RadView Example" as string | null, status: "open", wait_reason: null, priority: "normal", owned: true,
  owner_name: "Mona Example" as string | null, cover: "covered", may_start: true, since: hoursAgo(26),
  due: due("due", "solution", 600), ...extra,
});
const due = (state: string, clock: string | null = "solution", minutes: number | null = 90, at = 48) =>
  ({ state, clock, minutes, due_at: ["late", "near", "due"].includes(state) ? hoursAgo(-at) : null });
const ROWS = [
  row(41, "Scanner list stays empty after an update", { priority: "critical", cover: "not_covered",
    due: due("late", "first_reply", 40) }),
  row(46, "Images do not open on the ward", { priority: "high", status: "new", owned: false, owner_name: null,
    due: due("near", "first_reply", 25) }),
  row(39, "الصور بطيئة في محطات القراءة", { status: "waiting", wait_reason: "client_reply", cover: "to_confirm",
    product_name: null, due: due("paused") }),
  row(43, "Reports print without the header, and the line under this long title is cut on a narrower screen", {
    status: "waiting", wait_reason: "price_or_payment", cover: "not_covered", may_start: false, paid: "unpaid",
    due: due("not_started") }),
];
const COUNTS = { mine: 3, unassigned: 1, waiting: 2, open: 4, overdue: 1, done: 38 };

interface Ask { tab: string; text: string; priority: string | null; sort: string | null; descending: boolean; page: number }

async function answer(page: Page, role: RoleName = "agent") {
  const state = { rows: ROWS, counts: COUNTS, total: 4, status: 200, asked: [] as Ask[], background: [] as boolean[] };
  await page.route("**/api/session", (r) => r.fulfill({ json: sessionFor(role) }));
  await page.route("**/api/desk/tickets/search", (r) => {
    const ask = r.request().postDataJSON() as Ask;
    state.asked.push(ask);
    state.background.push(r.request().headers()["x-background-refresh"] === "1");
    return state.status === 200
      ? r.fulfill({ json: { rows: state.rows, counts: state.counts, total: state.total, page: ask.page, page_size: 50 } })
      : r.fulfill({ status: state.status, json: { detail: "no" } });
  });
  return state;
}

const queue = (page: Page) => page.getByTestId("ticket-queue");
const pill = (page: Page, name: string) => page.locator(`[data-pill='${name}']`);
const link = (page: Page, id: string) => queue(page).locator(`a[data-ticket='${id}']`);
const box = (page: Page) => page.getByRole("searchbox", { name: "Search tickets" });

test("the tabs, the columns and the rows", async ({ page }) => {
  const state = await answer(page);
  await page.goto("/desk/");
  await expect(pill(page, "open")).toHaveText("All open 4");
  await expect(pill(page, "open")).toHaveAttribute("aria-pressed", "true");
  await expect(pill(page, "done")).toHaveText("Done 38");
  await expect(queue(page).getByRole("columnheader")).toHaveText(
    ["ID", "Ticket", "Status", "Priority", "Owner", "Covered?", "Start?", "Paid?", "Due↑"]);
  await expect(pill(page, "overdue")).toHaveText("Overdue 1");
  await expect(queue(page).getByRole("row").filter({ hasText: "Unpaid" })).toHaveCount(1);
  const first = queue(page).getByRole("row").nth(1);
  await expect(first).toContainText("2026-0041");
  await expect(first).toContainText("River Example Clinic · Main site · RadView Example");
  await expect(first).toContainText("Not covered");
  await expect(first).toContainText("40 min late");
  await expect(first).toContainText("First reply");
  await expect(queue(page).getByRole("row").nth(2)).toContainText("Nobody");
  await expect(queue(page).getByRole("row").nth(2)).toContainText("25 min left");
  await expect(queue(page).getByRole("row").nth(3)).toContainText("Waiting: client");
  await expect(queue(page).getByRole("row").nth(3)).toContainText("Waiting for client");
  await expect(queue(page).getByRole("row").nth(4)).toContainText("Not yet");
  await expect(queue(page).getByRole("row").nth(4)).toContainText("No work yet");
  await expect(queue(page).getByRole("status")).toHaveText("Showing 1–4 of 4 tickets");
  await expect(queue(page).getByRole("link", { name: "View" })).toHaveCount(0);
  expect(state.asked[0]).toEqual({ tab: "open", text: "", priority: null, sort: null, descending: false, page: 1 });
  expect(state.background).toEqual([false]);
});

test("a tab, the priority, a sort and the search are asked from the backend", async ({ page }) => {
  const state = await answer(page);
  const last = () => state.asked[state.asked.length - 1];
  await page.goto("/desk/?tab=done");
  await expect(pill(page, "done")).toHaveAttribute("aria-pressed", "true");
  await expect(queue(page).getByRole("columnheader", { name: "Due" })).toHaveAttribute("aria-sort", "ascending");
  await pill(page, "waiting").click();
  await expect(page).toHaveURL(/tab=waiting/);
  await page.getByRole("combobox").click();
  await page.getByRole("option", { name: "High" }).click();
  await queue(page).locator("[data-sort='owner']").click();
  await queue(page).locator("[data-sort='owner']").click();
  await expect.poll(last).toEqual(
    { tab: "waiting", text: "", priority: "high", sort: "owner", descending: true, page: 1 });
  await box(page).fill("river");
  await expect.poll(() => last()!.text).toBe("river");
  expect(page.url()).not.toContain("river"); // what is typed can name a person
});

test("the keys move between tickets, open one and reach the search box", async ({ page }) => {
  await answer(page);
  await page.goto("/desk/");
  await expect(link(page, "t41")).toBeVisible();
  await page.keyboard.press("ArrowDown");
  await expect(link(page, "t41")).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(link(page, "t46")).toBeFocused();
  await page.keyboard.press("ArrowUp");
  await page.keyboard.press("ArrowUp");
  await expect(link(page, "t41")).toBeFocused();
  await page.keyboard.press("/");
  await expect(box(page)).toBeFocused();
  await page.keyboard.type("n/"); // typed, not taken as keys
  await expect(box(page)).toHaveValue("n/");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/desk\/tickets\/t41$/);
});

test("N opens New ticket, and only who may write sees the button", async ({ page }) => {
  await answer(page);
  await page.goto("/desk/");
  await expect(queue(page).getByRole("link", { name: "New ticket" })).toBeVisible();
  await page.keyboard.press("n");
  await expect(page).toHaveURL(/\/desk\/new$/);
  await answer(page, "viewer");
  await page.goto("/desk/");
  await expect(link(page, "t41")).toBeVisible();
  await expect(queue(page).getByRole("link", { name: "New ticket" })).toHaveCount(0);
});

test("an open list reads itself again, not as the person's action, and keeps the focus", async ({ page }) => {
  await page.clock.install();
  const state = await answer(page);
  await page.goto("/desk/");
  await link(page, "t46").focus();
  state.rows = [ROWS[1]!, ROWS[0]!];
  await page.clock.runFor(31_000);
  await expect(queue(page).getByRole("row")).toHaveCount(3);
  await expect(link(page, "t46")).toBeFocused();
  expect(state.background).toEqual([false, true]);
  state.status = 500; // a refresh that fails keeps the list
  await page.clock.runFor(30_000);
  await expect.poll(() => state.asked.length).toBe(3);
  await expect(queue(page).getByRole("row")).toHaveCount(3);
});

test("nothing found, no tickets at all, and a failure", async ({ page }) => {
  const state = await answer(page);
  await page.goto("/desk/");
  await expect(link(page, "t41")).toBeVisible();
  state.rows = [];
  state.total = 0;
  await box(page).fill("nothing");
  await expect(queue(page)).toContainText("No ticket matches");
  await page.getByRole("button", { name: "Show all" }).click();
  await expect(box(page)).toHaveValue("");
  state.counts = { mine: 0, unassigned: 0, waiting: 0, open: 0, overdue: 0, done: 0 };
  await page.goto("/desk/");
  await expect(queue(page)).toContainText("No tickets yet");
  state.status = 500;
  await page.goto("/desk/");
  await expect(queue(page).locator("[data-state='error']")).toBeVisible();
});

test("assign from the list: the A key on a ticket, and a button where nobody has it", async ({ page }) => {
  const state = await answer(page);
  const steps: Record<string, unknown>[] = [];
  await page.route("**/api/desk/tickets/*/choices", (r) => r.fulfill({ json: { version: 3, owner_id: null,
    distributors: [], assignees: [{ id: "p1", name: "Omar Example", open: 3 }] } }));
  await page.route("**/api/desk/tickets/*/steps", (r) => {
    steps.push(r.request().postDataJSON() as Record<string, unknown>);
    return r.fulfill({ json: {} });
  });
  await page.goto("/desk/");
  await link(page, "t41").focus();
  await page.keyboard.press("a");
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("radio", { name: /Omar Example/ }).check();
  const before = state.asked.length;
  await dialog.getByRole("button", { name: "Assign", exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect.poll(() => state.asked.length).toBeGreaterThan(before); // the list is read again
  expect(steps).toEqual([{ step: "assign", version: 3, person_id: "p1", note: "" }]);
  await expect(queue(page).locator("[data-assign]")).toHaveCount(0); // only the Unassigned tab has the button
  await pill(page, "unassigned").click();
  await queue(page).locator("[data-assign]").click();
  await expect(dialog).toBeVisible();
});

test("a ticket opened from the list knows the next one", async ({ page }) => {
  await answer(page);
  await page.route("**/api/desk/tickets/t41", (r) => r.fulfill({ json: {
    id: "t41", number: "SUP-2026-0041", title: "Made-up ticket", description: "", status: "open", priority: "normal",
    came_by: "phone", work_kind: "problem", client: null, site: null, product_name: null, bought: null,
    distributor_name: null, contact: null, first_contact_at: hoursAgo(2), created_at: hoursAgo(2),
    created_by: "Mona Example", cover: { result: "covered", reason_code: "active", kind: "annual" }, version: 1,
    around: { site_id: null, product_id: null, wait_reason: null, close_reason: null, closes_at: null, owner: null,
      needs_bought: false, linked_to: null, duplicate_of: null, history: [], systems: [], earlier: [] },
  } }));
  await page.goto("/desk/");
  await link(page, "t41").click();
  await expect(page.getByTestId("ticket-place")).toContainText("1 of 4 in All open");
  await expect(page.getByTestId("ticket-place").getByRole("link", { name: "Next" })).toHaveAttribute("href", /t46$/);
});

for (const theme of THEMES) {
  for (const width of [1440, 1100, 390]) {
    test(`readable and as HRFlow looks, ${theme}, ${width}`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await useTheme(page, theme);
      await answer(page);
      await page.goto("/desk/");
      await expect(link(page, "t41")).toBeVisible();
      expect(await unreadable(page)).toEqual([]);
      expect(await unlike(page)).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    });
  }
}
