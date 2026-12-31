// Remote sessions and versions (OPS-1, OPS-2) in a real browser, against the built pages. The API is answered here with
// made-up data; who may start, and what is refused, is the backend's, tested there.
import { expect, test, type Page, type Route } from "@playwright/test";

import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

const ID = "00000000-0000-4000-8000-00000000000a";

const ticket = (extra: Record<string, unknown> = {}) => ({
  id: ID, number: "T-2027-0007", title: "Worklist stays empty", description: "Made-up: the list is empty.",
  status: "open", priority: "normal", came_by: "phone", work_kind: "upgrade",
  client: { id: "c1", name: "River Example Clinic" }, site: { id: "s1", name: "Main site" },
  product_name: "RadView Example", bought: "direct", distributor_name: null, contact: null,
  first_contact_at: "2027-01-04T08:12:00Z", created_at: "2027-01-04T08:12:00Z", created_by: "Mona Example",
  cover: { result: "covered", reason_code: "active", kind: "annual", agreement_id: "a1", agreement_number: "C-0298",
    covered_until: "2027-06-30", starts_on: null, ended_on: null, refused_on: null },
  version: 1,
  around: { site_id: "s1", product_id: "p1", wait_reason: null, close_reason: null, closes_at: null, owner: null,
    needs_bought: false, linked_to: null, duplicate_of: null, history: [], systems: [], earlier: [] },
  ...extra,
});

const ago = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();
const one = (extra: Record<string, unknown> = {}) => ({
  id: "00000000-0000-4000-8000-0000000000f1", engineer: "Omar Example", mine: true, contact: "Dr. Sami Example",
  tool: "remote_desktop", started_at: ago(160), ended_at: null, summary: null, version: 1, ...extra,
});
const sessions = (extra: Record<string, unknown> = {}) => ({
  may_start: true, sessions: [] as unknown[], total_seconds: 0, running_elsewhere: null,
  contacts: [{ id: "k1", name: "Dr. Sami Example" }], contact_id: "k1",
  versions: { product_name: "RadView Example", may_install: true, missing: true,
    systems: [{ id: "y1", name: "Reading room", number: "8.0" }],
    releases: [{ id: "r2", number: "8.1", current: true }, { id: "r1", number: "8.0", current: false }] },
  now: new Date().toISOString(), ...extra,
});

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function answer(page: Page, first: Record<string, unknown> = {}, role: RoleName = "agent") {
  const state = {
    ticket: ticket(), sessions: sessions(first), next: {} as Record<string, unknown>,
    sent: [] as { path: string; body: Record<string, unknown> }[], refuse: null as string | null,
  };
  await page.route("**/api/session", (r) => json(r, sessionFor(role)));
  await page.route("**/api/desk/tickets/*", (r) => json(r, state.ticket));
  await page.route(/\/api\/desk\/tickets\/[^/]+\/(sessions.*|version)$/, (r) => {
    if (r.request().method() === "GET") return json(r, state.sessions);
    state.sent.push({ path: new URL(r.request().url()).pathname.split(ID)[1]!, body: r.request().postDataJSON() });
    state.sessions = { ...state.sessions, ...state.next, now: new Date().toISOString() };
    return json(r, state.sessions);
  });
  await page.route("**/api/desk/tickets/*/steps", (r) => {
    state.sent.push({ path: "/steps", body: r.request().postDataJSON() });
    if (state.refuse) return json(r, { detail: state.refuse }, 422);
    state.ticket = ticket({ status: "resolved", version: 2 });
    return json(r, state.ticket);
  });
  return state;
}

async function open(page: Page) {
  await page.goto(`/desk/tickets/${ID}`);
  await expect(page.getByTestId("ticket-page")).toBeVisible();
}

const actions = (page: Page) => page.getByTestId("ticket-actions");
const dialog = (page: Page) => page.getByRole("dialog");
const press = (page: Page, name: string) => dialog(page).getByRole("button", { name, exact: true }).click();

test("start a session after the two ticks, then end it with the new version", async ({ page }) => {
  const state = await answer(page);
  await open(page);
  await actions(page).getByRole("button", { name: "Start session" }).click();
  await press(page, "Start timer");
  await expect(dialog(page)).toContainText("Tick both lines before you connect.");
  expect(state.sent).toHaveLength(0);
  await dialog(page).getByLabel("I called the IT room and they agreed").check();
  await dialog(page).getByLabel("No patient screens are open").check();
  state.next = { sessions: [one()] };
  await press(page, "Start timer");
  await expect(page.getByTestId("session-running")).toContainText("Session running · Omar Example");
  await expect(page.getByTestId("session-running")).toContainText(/02:4\d:\d\d/);
  expect(state.sent[0]).toMatchObject({ path: "/sessions", body: { tool: "remote_desktop", agreed: true,
    no_patient_screens: true, contact_id: "k1" } });

  await actions(page).getByRole("button", { name: "End session" }).click();
  await press(page, "Save session");
  await expect(dialog(page)).toContainText("Write what was done.");
  await dialog(page).getByLabel("Work done (team note)").fill("Restarted the connector.");
  await dialog(page).getByText("Upgrade", { exact: true }).click();
  await dialog(page).getByTestId("session-release").selectOption("r2");
  const done = one({ ended_at: ago(0), summary: "Restarted the connector." });
  state.next = { sessions: [done], total_seconds: 9600 };
  await press(page, "Save session");
  await expect(page.getByTestId("session-saved")).toContainText("2 h 40 min on this ticket.");
  await expect(page.getByTestId("session-running")).toHaveCount(0);
  await expect(actions(page).getByRole("button", { name: "New session" })).toBeVisible();
  // Times left as they were are not sent.
  expect(state.sent[1]!.body).toMatchObject({ started_at: null, ended_at: null,
    change: { kind: "upgrade", release_id: "r2", system_id: "y1" } });
});

test("an upgrade without a version record is stopped, and the version is recorded from there", async ({ page }) => {
  const state = await answer(page);
  state.refuse = "a version record is needed";
  await open(page);
  await actions(page).getByRole("button", { name: "Resolve", exact: true }).click();
  await dialog(page).getByLabel("What fixed it").fill("Upgraded the viewer.");
  await press(page, "Resolve");
  await expect(page.getByTestId("before-close")).toContainText("One thing is missing");
  await press(page, "Record the version");
  await dialog(page).getByText("Upgrade", { exact: true }).click();
  await dialog(page).getByTestId("session-release").selectOption("r2");
  state.next = { versions: { ...state.sessions.versions, missing: false } };
  await press(page, "Record the version");
  await expect(page.getByTestId("before-close")).toContainText("Saved.");
  state.refuse = null;
  await press(page, "Resolve");
  await expect(page.getByTestId("before-close")).toHaveCount(0);
  await expect(page.getByTestId("ticket-status")).toHaveText("Resolved");
  expect(state.sent.map((s) => s.path)).toEqual(["/steps", "/version", "/steps"]);
});

test("no start when work may not start, and none without the right", async ({ page }) => {
  await answer(page, { may_start: false });
  await open(page);
  await expect(actions(page).getByRole("button", { name: "Resolve", exact: true })).toBeVisible();
  await expect(actions(page).getByRole("button", { name: "Start session" })).toHaveCount(0);
  await expect(page.getByTestId("session-list")).toHaveCount(0);
});

for (const theme of THEMES) {
  test(`readable with a running and an ended session (${theme})`, async ({ page }, info) => {
    await useTheme(page, theme);
    const ended = one({ id: "f2", mine: false, engineer: "Mona Example", started_at: ago(600), ended_at: ago(575),
      summary: "Checked the logs." });
    await answer(page, { sessions: [ended, one()], total_seconds: 1500 });
    await open(page);
    await page.getByTestId("session-list").locator("summary").click();
    await expect(page.getByTestId("session-list")).toContainText("Sessions · 25 min");
    expect(await unreadable(page)).toEqual([]);
    await page.screenshot({ path: info.outputPath("ticket.png"), fullPage: true });
    await actions(page).getByRole("button", { name: "End session" }).click();
    await dialog(page).getByText("Upgrade", { exact: true }).click();
    expect(await unreadable(page)).toEqual([]);
    await page.screenshot({ path: info.outputPath("end.png") });
  });
}
