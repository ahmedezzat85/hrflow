// The bell and the Notifications page (TKT-7) in a real browser, against the built pages. The API is answered here with
// made-up data; who is told of what is the backend's, tested there.
import { expect, test, type Page } from "@playwright/test";

import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

const row = (n: number, kind: string, extra: Record<string, unknown> = {}) => ({
  id: `n${n}`, kind, ticket_id: `t${n}`, number: `SUP-2026-00${n}`, title: "Images do not open on the ward",
  client_name: "River Example Clinic", owned: true, wait_reason: null, author: "Salma Example" as string | null,
  text: null as string | null, mentions: [] as { id: string; name: string }[], read: false,
  at: new Date().toISOString(), ...extra,
});
const ROWS = [
  row(46, "new_ticket", { owned: false }),
  row(42, "mentioned", { title: "Connector stops after night restart", text: "@Mona Example tell me how it goes.",
    mentions: [{ id: "p1", name: "Mona Example" }] }),
  row(41, "assigned", { title: "Scanner list stays empty after an update" }),
  row(39, "waiting_reminder", { title: "Images load slowly on the reading stations", author: null, read: true,
    wait_reason: "client_reply", at: "2026-03-02T09:00:00Z" }),
];

async function answer(page: Page, role: RoleName = "agent") {
  const state = { rows: ROWS, unread: 3, background: [] as boolean[], read: [] as string[] };
  await page.route("**/api/session", (r) => r.fulfill({ json: sessionFor(role) }));
  await page.route("**/api/desk/notices/count", (r) => r.fulfill({ json: { unread: state.unread } }));
  await page.route("**/api/desk/notices/search", (r) => {
    state.background.push(r.request().headers()["x-background-refresh"] === "1");
    return r.fulfill({ json: { rows: state.rows, unread: state.unread, total: state.rows.length, page: 1, page_size: 50 } });
  });
  await page.route("**/api/desk/notices/read", (r) => {
    state.read.push((r.request().postDataJSON() as { ticket_id: string }).ticket_id);
    state.unread -= 1;
    return r.fulfill({ json: { unread: state.unread } });
  });
  return state;
}

const notices = (page: Page) => page.getByTestId("notices");
const count = (page: Page) => page.getByTestId("notice-count");

test("the bell opens the list, and each kind says what happened", async ({ page }) => {
  const state = await answer(page);
  await page.goto("/desk/sites");
  await expect(count(page)).toHaveText("3");
  await page.getByRole("link", { name: "Notifications, 3 new" }).click();
  await expect(page).toHaveURL(/\/desk\/notifications$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Notifications");
  await expect(notices(page).getByRole("columnheader")).toHaveText(
    ["Ticket", "What and who", "From", "Comment", "New or read", "When"]);
  const rows = notices(page).getByRole("row");
  await expect(rows.nth(1)).toContainText("SUP-2026-0046");
  await expect(rows.nth(1)).toContainText("New ticket. Nobody owns it yet.");
  await expect(rows.nth(1)).toContainText(/Today \d\d:\d\d/);
  await expect(rows.nth(2).getByTestId("mention")).toHaveText("@Mona Example");
  await expect(rows.nth(3)).toContainText("Assigned this ticket to you.");
  await expect(rows.nth(4)).toContainText("Reminder");
  await expect(rows.nth(4)).toContainText("Waiting for the client's reply for 3 working days.");
  await expect(rows.nth(4)).toContainText("2 Mar 2026");
  await expect(rows.nth(4)).toContainText("Read");
  await expect(rows.nth(1)).toContainText("New");
  await expect(notices(page).getByRole("link", { name: "View" })).toHaveCount(0);
  expect(state.background).toEqual([false]);
});

test("an open screen reads again by itself, and opening a ticket reads its notices", async ({ page }) => {
  await page.clock.install();
  const state = await answer(page);
  await page.goto("/desk/notifications");
  await expect(count(page)).toHaveText("3");
  state.unread = 4;
  state.rows = [row(47, "new_ticket", { title: "Just logged" }), ...ROWS];
  await page.clock.runFor(31_000);
  await expect(notices(page)).toContainText("Just logged");
  await expect(count(page)).toHaveText("4");
  expect(state.background).toEqual([false, true]);

  await page.route("**/api/desk/tickets/t46", (r) => r.fulfill({ status: 404, json: { detail: "not found" } }));
  await notices(page).getByRole("link", { name: "SUP-2026-0046" }).click();
  await expect(page).toHaveURL(/\/desk\/tickets\/t46$/);
  expect(state.read).toEqual([]); // a ticket that did not open reads nothing
});

test("nothing to show, and nobody without the permission", async ({ page }) => {
  const state = await answer(page);
  state.rows = [];
  state.unread = 0;
  await page.goto("/desk/notifications");
  await expect(notices(page)).toContainText("No notifications");
  await expect(page.getByTestId("notice-bell")).toBeVisible();
  await expect(count(page)).toHaveCount(0);

  await page.route("**/api/session", (r) => r.fulfill({ json: { ...sessionFor("agent"), permissions: ["desk.release.manage"] } }));
  await page.reload();
  await expect(page.getByTestId("notice-bell")).toHaveCount(0);
  await expect(notices(page)).toHaveCount(0);
});

for (const theme of THEMES) {
  test(`readable, ${theme}`, async ({ page }) => {
    await useTheme(page, theme);
    await answer(page);
    await page.goto("/desk/notifications");
    await expect(count(page)).toHaveText("3");
    await expect(notices(page).getByRole("row")).toHaveCount(5);
    expect(await unreadable(page)).toEqual([]);
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/notices-${theme}.png` });
  });
}

test("on a phone nothing is wider than the screen", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await answer(page);
  await page.goto("/desk/notifications");
  await expect(count(page)).toHaveText("3");
  await expect(notices(page).getByRole("link", { name: "SUP-2026-0046" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/notices-phone.png` });
});

test("a deadline that is near or missed says which clock", async ({ page }) => {
  const state = await answer(page);
  state.rows = [row(46, "deadline_near", { author: null, clock: "first_reply" }),
    row(41, "deadline_missed", { author: null, clock: "solution" })];
  await page.goto("/desk/notifications");
  const rows = notices(page).getByRole("row");
  await expect(rows.nth(1)).toContainText("Deadline");
  await expect(rows.nth(1)).toContainText("The first reply is due soon.");
  await expect(rows.nth(2)).toContainText("The solution deadline was missed.");
});
