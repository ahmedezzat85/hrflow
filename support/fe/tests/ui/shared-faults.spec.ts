// Incident reports and shared faults (OPS-3) in a real browser, against the built pages. The API is answered here with
// made-up data; who may do what and which text is refused are the backend's, tested there.
import { expect, test, type Page, type Route } from "@playwright/test";

import { unlike } from "./look";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

const ID = "00000000-0000-4000-8000-00000000000a";
const FAULT = "00000000-0000-4000-8000-0000000000f1";
const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

const ticket = (around: Record<string, unknown> = {}) => ({
  id: ID, number: "T-2027-0007", title: "Images do not open", description: "Made-up: the viewer stays grey.",
  status: "open", priority: "critical", came_by: "phone", work_kind: "problem",
  client: { id: "c1", name: "River Example Clinic" }, site: { id: "s1", name: "Main site" },
  product_name: "RadView Example", bought: "direct", distributor_name: null, contact: null,
  first_contact_at: "2027-01-04T08:12:00Z", created_at: "2027-01-04T08:12:00Z", created_by: "Mona Example",
  cover: { result: "covered", reason_code: "active", kind: "annual", agreement_id: "a1", agreement_number: "C-0298",
    covered_until: "2027-06-30", starts_on: null, ended_on: null, refused_on: null },
  version: 1,
  around: { site_id: "s1", product_id: "p1", wait_reason: null, close_reason: null, closes_at: null, owner: null,
    needs_bought: false, linked_to: null, duplicate_of: null, history: [], systems: [], earlier: [],
    fault: null, takes_report: true, has_report: false, ...around },
});

const report = {
  ticket_id: ID, number: "T-2027-0007", title: "Images do not open", client: "River Example Clinic", site: "Main site",
  needed: true, takes: true, complete: false, version: 0, impact: "", timeline: "", cause: "", fix: "", follow_up: "",
  started_at: "2027-01-04T08:12:00Z", fixed_at: null, fault: null, names_other_client: [] as string[],
};

const faultTicket = (n: number, client: string, status: string) => ({
  id: `t${n}`, number: `T-2027-000${n}`, title: "Images do not open", client, site: "Main site",
  contact: "Sara Example", status, last_reply_at: n === 1 ? null : "2027-01-04T10:00:00Z",
});
const fault = {
  id: FAULT, number: "SF-007", title: "Viewer stays grey after the update", product_name: "RadView Example",
  lead: "Omar Example", tickets: 3, open: true, since: "2027-01-04T08:12:00Z", ended: null, version: 1, clients: 3,
  working: 1, first_fix_at: null, summary: "", cause: "", fix: "", actions: "", names_client: [] as string[],
  ticket_list: [faultTicket(1, "River Example Clinic", "open"), faultTicket(2, "Hill Example Hospital", "waiting"),
    faultTicket(3, "Lake Example Center", "resolved")],
  notes: [{ id: "n1", ticket_number: "T-2027-0002", by: "Omar Example", at: "2027-01-04T09:30:00Z",
    text: "Made-up note: restarting the service helps for an hour." }],
};

async function answer(page: Page, role: RoleName = "agent") {
  const state = { around: {} as Record<string, unknown>, report, fault, sent: [] as Record<string, unknown>[],
    refuse: true };
  const body = (route: Route) => route.request().postDataJSON() as Record<string, unknown>;
  await page.route("**/api/session", (r) => json(r, sessionFor(role)));
  await page.route("**/api/desk/tickets/*", (r) => json(r, ticket(state.around)));
  await page.route("**/api/desk/tickets/*/steps", (r) => state.refuse
    ? json(r, { detail: "incident report is needed" }, 422)
    : json(r, { ...ticket(state.around), status: "resolved" }));
  await page.route("**/api/desk/tickets/*/sessions", (r) => json(r, {
    sessions: [], total_seconds: 0, may_start: false, versions: null, now: new Date().toISOString() }));
  await page.route("**/api/desk/tickets/*/report", (r) => {
    if (r.request().method() === "PUT") {
      state.sent.push(body(r));
      state.report = { ...state.report, ...body(r), version: 1, complete: true };
      state.around = { ...state.around, has_report: true };
      state.refuse = false;
    }
    return json(r, state.report);
  });
  await page.route("**/api/desk/tickets/*/fault-choices", (r) => json(r, {
    fault: null, product_id: "p1", products: [{ id: "p1", name: "RadView Example" }],
    workers: [{ id: "w1", name: "Mona Example" }], faults: [],
    tickets: [{ id: ID, number: "T-2027-0007", title: "Images do not open", client: "River Example Clinic",
      site: "Main site", product_id: "p1" }, { id: "t9", number: "T-2027-0009", title: "Grey viewer",
      client: "Hill Example Hospital", site: "Main site", product_id: "p1" }],
  }));
  await page.route("**/api/desk/faults", (r) => {
    if (r.request().method() === "GET") return json(r, [state.fault]);
    state.sent.push(body(r));
    return json(r, state.fault);
  });
  await page.route("**/api/desk/faults/*", (r) => json(r, state.fault));
  await page.route("**/api/desk/faults/*/update", (r) => {
    state.sent.push(body(r));
    return json(r, { tickets: 2 });
  });
  await page.route("**/api/desk/faults/*/report", (r) => {
    state.sent.push(body(r));
    state.fault = { ...state.fault, ...body(r), version: 2 };
    return json(r, state.fault);
  });
  return state;
}

const dialog = (page: Page) => page.getByRole("dialog");
const press = (page: Page, name: string) => dialog(page).getByRole("button", { name, exact: true }).click();
const actions = (page: Page) => page.getByTestId("ticket-actions");

async function shot(page: Page, name: string) {
  if (process.env.UI_SHOTS) await page.screenshot({ path: `${process.env.UI_SHOTS}/${name}.png` });
}

test("a critical ticket asks for its incident report before it is solved", async ({ page }) => {
  const state = await answer(page);
  state.around = { owner: { id: "me", name: "Mona Example" } };
  await page.goto(`/desk/tickets/${ID}`);
  await actions(page).getByRole("button", { name: "Resolve", exact: true }).click();
  await dialog(page).getByRole("textbox").fill("Restarted the service");
  await press(page, "Resolve");
  const before = page.getByTestId("before-close");
  await expect(before).toContainText("Every critical ticket has one before it closes.");
  await expect(before).not.toContainText("Version record");
  await shot(page, "resolve-blocked");
  await press(page, "Write report");
  const form = page.getByTestId("report-dialog");
  await expect(dialog(page)).toContainText("River Example Clinic");
  await expect(dialog(page).getByRole("button", { name: "Copy report" })).toBeDisabled();
  await press(page, "Save report");
  await expect(form).toContainText("Write the impact, the cause and the fix.");
  await form.getByRole("textbox", { name: "Impact" }).fill("No images on the ward.");
  await form.getByRole("textbox", { name: "Cause" }).fill("A full disk.");
  await form.getByRole("textbox", { name: "Fix", exact: true }).fill("Space was freed.");
  await press(page, "Save report");
  await expect(dialog(page).getByRole("button", { name: "Copy report" })).toBeEnabled();
  expect(state.sent).toHaveLength(1);
  expect(state.sent[0]).toMatchObject({ version: 0, cause: "A full disk.", started_at: report.started_at });
  await shot(page, "report");
  await dialog(page).getByText("Close", { exact: true }).click();
  await expect(before).toContainText("Saved.");
  await expect(before).not.toContainText("One thing is missing");
  await press(page, "Resolve");
  await expect(dialog(page)).toHaveCount(0);
});

test("a shared fault is started from a ticket", async ({ page }) => {
  const state = await answer(page);
  await page.goto(`/desk/tickets/${ID}`);
  await actions(page).locator("summary").click();
  await actions(page).getByRole("button", { name: "Add to shared fault" }).click();
  await expect(dialog(page)).toContainText("Each client keeps their own ticket. They never see each other.");
  await dialog(page).getByRole("textbox", { name: "Title" }).fill("Viewer stays grey");
  await dialog(page).getByText("Hill Example Hospital").click();
  await shot(page, "start-fault");
  await press(page, "Start shared fault");
  await expect(dialog(page)).toHaveCount(0);
  expect(state.sent[0]).toMatchObject({ title: "Viewer stays grey", product_id: "p1", lead_id: "w1",
    ticket_ids: [ID, "t9"] });
});

test("the list, the page of a fault, the message to all and the cause report", async ({ page }) => {
  const state = await answer(page);
  await page.goto("/desk/faults");
  await expect(page.getByTestId("faults")).toContainText("SF-007");
  await shot(page, "faults");
  await page.getByRole("link", { name: "SF-007" }).click();
  const view = page.getByTestId("fault-page");
  await expect(view).toContainText("1 of 3");
  await expect(view).toContainText("Not replied");
  await expect(page.getByTestId("team-notes")).toContainText("restarting the service");
  await shot(page, "fault");

  await view.getByRole("button", { name: "Update all clients" }).click();
  await expect(dialog(page)).toContainText("3 copies to send");
  await dialog(page).getByRole("textbox").fill("We are working on it.");
  await shot(page, "send-all");
  await press(page, "Mark as sent on 3 tickets");
  await expect(dialog(page)).toHaveCount(0);
  expect(state.sent[0]).toMatchObject({ text: "We are working on it." });

  await view.getByRole("button", { name: "Write report" }).click();
  await dialog(page).getByRole("textbox", { name: "Why it happened" }).fill("A full disk.");
  await press(page, "Save report");
  await expect(dialog(page).getByRole("button", { name: "Copy for clients" })).toBeEnabled();
  await shot(page, "cause");
});

test("a reader changes nothing", async ({ page }) => {
  await answer(page, "viewer");
  await page.goto(`/desk/faults/${FAULT}`);
  const view = page.getByTestId("fault-page");
  await expect(view.getByRole("button", { name: "Cause report" })).toBeVisible();
  await expect(view.getByRole("button", { name: "Update all clients" })).toHaveCount(0);
  await expect(view.getByRole("button", { name: /Remove/ })).toHaveCount(0);
});

for (const theme of THEMES) {
  test(`readable, ${theme}`, async ({ page }) => {
    await useTheme(page, theme);
    await answer(page);
    await page.goto(`/desk/faults/${FAULT}`);
    await expect(page.getByTestId("fault-page")).toBeVisible();
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);
    await shot(page, `fault-${theme}`);
    await page.getByRole("button", { name: "Update all clients" }).click();
    await expect(page.getByTestId("update-dialog")).toBeVisible();
    expect(await unreadable(page)).toEqual([]);
    await page.goto(`/desk/tickets/${ID}`);
    await actions(page).getByRole("button", { name: "Incident report" }).click();
    await expect(dialog(page).getByRole("textbox", { name: "Impact" })).toBeVisible();
    expect(await unreadable(page)).toEqual([]);
    await shot(page, `report-${theme}`);
  });
}