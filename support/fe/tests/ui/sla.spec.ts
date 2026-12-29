// SLA policies and support hours in Settings (CON-7) in a real browser, with made-up answers. The rules themselves are
// the backend's (be/tests/test_contracts_sla.py).
import { expect, test, type Page, type Route } from "@playwright/test";

import type { components } from "../../src/api/schema";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

type Sla = components["schemas"]["Sla"];
type Policy = components["schemas"]["Policy"];

const times = (a: number, b: number, c: number, d: number, e: number, f: number): Policy["targets"] => ({
  critical: { first_reply_minutes: a, solution_minutes: b }, high: { first_reply_minutes: c, solution_minutes: d },
  normal: { first_reply_minutes: e, solution_minutes: f },
});
const standard: Policy = { id: "p1", name: "Standard", version: 1, is_default: true, confirmed: null, used_by: 0,
  targets: times(60, 480, 240, 960, 480, 2400) };
const priority: Policy = { ...standard, id: "p2", name: "Priority", is_default: false, used_by: 2,
  targets: times(30, 240, 120, 480, 240, 1440) };
const sla: Sla = {
  policies: [standard, priority], archived_names: [],
  hours: { version: 1, working_days: [7, 1, 2, 3, 4], day_start: "09:00:00", day_end: "17:00:00",
    time_zone: "Africa/Cairo", confirmed: null },
};

interface Sent { method: string; path: string; body: Record<string, unknown> }

/** Opens the page; `answers` are used for the saves in turn. */
async function open(page: Page, role: RoleName = "manager", answers: { status?: number; json: unknown }[] = [],
                    reads: Sla[] = [sla]) {
  const sent: Sent[] = [];
  let read = 0;
  await page.route("**/api/session", (route) => route.fulfill({ json: sessionFor(role) }));
  await page.route(/\/api\/sla(\/.*)?$/, (route: Route) => {
    const request = route.request();
    if (request.method() === "GET") return route.fulfill({ json: reads[Math.min(read++, reads.length - 1)] });
    sent.push({ method: request.method(), path: new URL(request.url()).pathname, body: request.postDataJSON() });
    const answer = answers.shift() ?? { json: sla };
    return route.fulfill({ status: answer.status ?? 200, json: answer.json });
  });
  await page.goto("/contracts/settings?part=sla");
  await expect(page.getByTestId("support-hours")).toBeVisible();
  return sent;
}

const card = (page: Page, name: string) => page.getByRole("region", { name, exact: true });
const window_ = (page: Page) => page.getByRole("dialog");
const press = (page: Page, name: string) => window_(page).getByRole("button", { name, exact: true }).click();

for (const theme of THEMES) {
  for (const width of [1440, 390]) {
    test(`policies, hours and a window can be read and fit (${theme}, ${width} wide)`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await useTheme(page, theme);
      await open(page);
      await expect(card(page, "Priority")).toContainText("30 min");
      await expect(card(page, "Priority")).toContainText("Used by 2 contracts");
      await expect(page.getByTestId("support-hours")).toContainText("Sunday to Thursday");
      await expect(page.getByTestId("support-hours")).toContainText("Cairo");
      expect(await unreadable(page)).toEqual([]);
      await card(page, "Standard").getByRole("button", { name: "Edit" }).click();
      await expect(window_(page)).toBeVisible();
      expect(await unreadable(page)).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    });
  }
}

test("an officer reads and is offered no change; products stay the first part", async ({ page }) => {
  await open(page, "officer");
  await expect(card(page, "Standard")).toContainText("Not confirmed");
  await expect(page.getByRole("button", { name: /^(Edit|Confirm|Archive|New policy)$/ })).toHaveCount(0);
  await page.route("**/api/products", (route) => route.fulfill({ json: { products: [] } }));
  await page.getByRole("link", { name: "Supported products" }).click();
  await expect(page.getByRole("heading", { name: "Supported products" })).toBeVisible();
});

test("a new policy is typed in hours and sent in minutes, with the reason", async ({ page }) => {
  const sent = await open(page);
  await page.getByTestId("new-policy").click();
  await window_(page).getByLabel("Policy name").fill("Night ward");
  await window_(page).getByLabel("Critical: first reply, hours").fill("0.5");
  await press(page, "Save");
  await expect(window_(page).getByRole("alert")).toContainText("Write the reason.");
  await window_(page).getByLabel("Reason").fill("Made-up reason");
  await window_(page).getByLabel("High: first reply, hours").fill("20");
  await press(page, "Save");
  await expect(window_(page).getByRole("alert")).toContainText("High: the first reply (20 h) cannot be longer");
  expect(sent).toEqual([]);
  await window_(page).getByLabel("High: first reply, hours").fill("4");
  await press(page, "Save");
  await expect(window_(page)).toBeHidden();
  expect(sent).toMatchObject([{ method: "POST", path: "/api/sla/policies", body: {
    name: "Night ward", reason: "Made-up reason",
    targets: { critical: { first_reply_minutes: 30, solution_minutes: 480 } } } }]);
});

test("confirm and archive send the version seen and say what was done", async ({ page }) => {
  const sent = await open(page);
  await card(page, "Standard").getByRole("button", { name: "Confirm" }).click();
  await window_(page).getByLabel("Reason").fill("Agreed");
  await press(page, "Confirm");
  await expect(page.getByRole("status")).toContainText("Standard is confirmed.");
  await card(page, "Priority").getByRole("button", { name: "Archive" }).click();
  await window_(page).getByLabel("Reason").fill("No longer sold");
  await press(page, "Archive");
  await expect(page.getByRole("status")).toContainText("Priority is no longer offered");
  expect(sent).toEqual([
    { method: "POST", path: "/api/sla/policies/p1/confirm", body: { version: 1, reason: "Agreed" } },
    { method: "POST", path: "/api/sla/policies/p2/archive", body: { version: 1, reason: "No longer sold" } },
  ]);
});

test("saved by someone else first: their value is shown, mine stays, and the next save uses their version", async ({ page }) => {
  const theirs: Sla = { ...sla, hours: { ...sla.hours, version: 2, day_end: "18:00:00" } };
  const sent = await open(page, "manager",
    [{ status: 409, json: { detail: "changed", saved_by: "Omar Example", minutes_ago: 2 } }], [sla, theirs]);
  await page.getByTestId("support-hours").getByRole("button", { name: "Edit" }).click();
  await window_(page).getByLabel("From").fill("08:00");
  await window_(page).getByLabel("Reason").fill("Early start");
  await press(page, "Save");
  await expect(window_(page).getByRole("alert")).toContainText("Omar Example saved this 2 minutes ago.");
  await expect(window_(page)).toContainText("Omar Example saved: 18:00");
  await expect(window_(page).getByLabel("From")).toHaveValue("08:00");
  await press(page, "Save again");
  await expect(window_(page)).toBeHidden();
  expect(sent[1]!.body).toEqual({ version: 2, reason: "Early start", working_days: [7, 1, 2, 3, 4],
    day_start: "08:00", day_end: "18:00" });
});

test("a refusal of the server is said in words and the window stays", async ({ page }) => {
  await open(page, "manager", [{ status: 422, json: { detail: "name is taken", priority: null } }]);
  await card(page, "Priority").getByRole("button", { name: "Edit" }).click();
  await window_(page).getByLabel("Reason").fill("Rename");
  await press(page, "Save");
  await expect(window_(page).getByRole("alert")).toContainText("Another policy has this name.");
});
