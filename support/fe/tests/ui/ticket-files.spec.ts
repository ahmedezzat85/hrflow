// The files of a ticket (TKT-6) in a real browser, against the built pages. The API is answered here with made-up data;
// which types are accepted, who may open or delete and the removal itself are the backend's.
import { expect, test, type Page, type Route } from "@playwright/test";

import { unlike } from "./look";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

const ID = "00000000-0000-4000-8000-0000000000a1";

const ticket = {
  id: ID, number: "T-2027-0001", title: "Images do not open", description: "Made-up: the viewer stays grey.",
  status: "open", priority: "normal", came_by: "phone", work_kind: "problem",
  client: { id: "c", name: "River Example Clinic" }, site: { id: "s1", name: "Main site" },
  product_name: "RadView Example", bought: "direct", distributor_name: null, contact: { id: "c1", name: "Dina Example" },
  first_contact_at: "2027-01-04T08:12:00Z", created_at: "2027-01-04T08:12:00Z", created_by: "Mona Example",
  cover: { result: "covered", reason_code: "active", kind: "annual", agreement_id: null, agreement_number: null,
    covered_until: null, starts_on: null, ended_on: null, refused_on: null },
  version: 1,
  around: { site_id: "s1", product_id: "p1", wait_reason: null, close_reason: null, closes_at: null, owner: null,
    needs_bought: false, linked_to: null, duplicate_of: null, history: [], systems: [], earlier: [] },
};

type Entry = Record<string, unknown>;
const fileEntry = (id: string, state: string, extra: Entry = {}, file: Entry = {}): Entry => ({
  id, direction: null, how: null, text: "", at: "2027-01-04T09:00:00Z", author: "Omar Example", mentions: [],
  mentions_me: false,
  file: { id: `f-${id}`, name: "made-up-log.txt", size: 43_008, state, deleted_reason: null, ...file },
  ...extra,
});

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

interface Upload { query: Record<string, string>; name: string; body: string }

async function answer(page: Page, role: RoleName = "agent") {
  const state = {
    client: [] as Entry[], team: [] as Entry[], uploads: [] as Upload[], opened: [] as string[],
    purged: [] as unknown[], refuse: null as null | { status: number; detail: string },
  };
  const thread = () => ({ status: "open", client: state.client, team: state.team, people: [] });
  await page.route("**/api/session", (r) => json(r, sessionFor(role)));
  await page.route("**/api/desk/tickets/*", (r) => json(r, ticket));
  await page.route("**/api/desk/tickets/*/thread", (r) => json(r, thread()));
  await page.route("**/api/desk/tickets/*/files?*", (r) => {
    const request = r.request();
    const query = Object.fromEntries(new URL(request.url()).searchParams);
    const name = decodeURIComponent(request.headers()["x-file-name"]!);
    state.uploads.push({ query, name, body: request.postData() ?? "" });
    if (state.refuse) return json(r, { detail: state.refuse.detail }, state.refuse.status);
    const made = fileEntry(query.id!, "waiting", { direction: query.direction ?? null }, { name, size: request.postDataBuffer()?.length ?? 0 });
    (query.channel === "team" ? state.team : state.client).unshift(made);
    return json(r, thread());
  });
  await page.route("**/api/desk/tickets/*/files/*/open", (r) => {
    state.opened.push(r.request().url());
    return r.fulfill({ status: 200, contentType: "text/plain", body: "made-up" });
  });
  await page.route("**/api/desk/tickets/*/files/*/purge", (r) => {
    state.purged.push(r.request().postDataJSON());
    const gone = (e: Entry) => fileEntry(e.id as string, "deleted", { author: "Mona Example" },
      { name: null, deleted_reason: "It shows a made-up name." });
    state.team = state.team.map(gone);
    return json(r, thread());
  });
  return state;
}

const teamTab = (page: Page) => page.getByRole("tab", { name: /Team discussion/ });
const dialog = (page: Page) => page.getByRole("dialog");
const attachButton = (page: Page, composer: "team" | "client") =>
  page.getByTestId(`${composer}-composer`).getByRole("button", { name: "Attach file" });
const tick = (page: Page) => dialog(page).getByRole("checkbox", { name: "I checked: there are no patient details in it" });
const send = (page: Page) => dialog(page).getByRole("button", { name: "Attach", exact: true });
const choose = (page: Page, name: string, buffer = Buffer.from("made-up words")) =>
  dialog(page).locator("input[type=file]").setInputFiles({ name, mimeType: "text/plain", buffer });

async function open(page: Page) {
  await page.goto(`/desk/tickets/${ID}`);
  await expect(page.getByRole("tab", { name: "Client conversation" })).toBeVisible();
}

test("a file is attached only with the tick, and every new choice clears it", async ({ page }) => {
  const state = await answer(page);
  await open(page);
  await teamTab(page).click();
  await attachButton(page, "team").click();
  await expect(dialog(page)).toContainText("T-2027-0001 · added to the team discussion");
  await expect(tick(page)).toBeDisabled();
  await expect(send(page)).toBeDisabled();
  await choose(page, "first.txt");
  await expect(send(page)).toBeDisabled();
  await tick(page).check();
  await expect(send(page)).toBeEnabled();
  await choose(page, "سجل العارض.log");
  await expect(tick(page)).not.toBeChecked();
  await expect(send(page)).toBeDisabled();
  expect(state.uploads).toHaveLength(0);
  await tick(page).check();
  await send(page).click();
  await expect(dialog(page)).toBeHidden();
  const line = page.getByTestId("team-feed").getByTestId("file-line");
  await expect(line).toContainText("سجل العارض.log");
  await expect(line).toContainText("13 B");
  await expect(line).toContainText("Waiting to be checked");
  await expect(line.getByRole("button")).toHaveCount(0); // not found clean, and no right to delete
  expect(state.uploads[0]).toMatchObject({ name: "سجل العارض.log", body: "made-up words",
    query: { channel: "team", no_patient_details: "true" } });
  expect(state.uploads[0]!.query).not.toHaveProperty("direction");
});

test("the client tab says which way a file went, and never that it was sent", async ({ page }) => {
  const state = await answer(page);
  await open(page);
  for (const [mode, direction, label] of [["Reply to client", "out", "For the client"],
    ["Log what they said", "in", "From client"]] as const) {
    await page.getByRole("button", { name: mode, exact: true }).click();
    await attachButton(page, "client").click();
    await expect(dialog(page)).toContainText("added to the client conversation");
    await choose(page, `${direction}.txt`);
    await tick(page).check();
    await send(page).click();
    await expect(dialog(page)).toBeHidden();
    const newest = page.getByTestId("client-feed").getByRole("listitem").first();
    await expect(newest).toContainText(label);
    await expect(newest).not.toContainText("Sent to client");
    expect(state.uploads.at(-1)!.query).toMatchObject({ channel: "client", direction });
  }
});

test("a refused or too large file is said so, and the same file keeps its entry id", async ({ page }) => {
  const state = await answer(page);
  await open(page);
  await teamTab(page).click();
  await attachButton(page, "team").click();
  await choose(page, "large.txt", Buffer.alloc(20 * 1024 * 1024 + 1, "a"));
  await expect(dialog(page)).toContainText("larger than 20 MB");
  await expect(send(page)).toBeDisabled();
  expect(state.uploads).toHaveLength(0);
  for (const [status, detail, words] of [[422, "medical image", "(DICOM). It is not accepted"],
    [422, "type not accepted", "This type of file is not accepted"], [413, "too large", "larger than 20 MB"],
    [500, "", "was not attached"]] as const) {
    state.refuse = { status, detail };
    await choose(page, "made-up.txt");
    await tick(page).check();
    await send(page).click();
    await expect(dialog(page)).toContainText(words);
  }
  await send(page).click(); // a second try of the same file
  await expect.poll(() => state.uploads.length).toBe(5);
  expect(state.uploads[4]!.query.id).toBe(state.uploads[3]!.query.id);
  expect(state.uploads[3]!.query.id).not.toBe(state.uploads[2]!.query.id);
});

test("only a file found clean has Open, and it downloads", async ({ page }) => {
  const state = await answer(page);
  state.team = [fileEntry("a", "ready", {}, { name: "clean.txt" }), fileEntry("b", "waiting"),
    fileEntry("c", "refused", {}, { name: "bad.txt" })];
  await open(page);
  await teamTab(page).click();
  await expect(page.getByRole("button", { name: /^Open / })).toHaveCount(1);
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Open clean.txt" }).click();
  expect((await download).suggestedFilename()).toBe("clean.txt");
  expect(state.opened).toHaveLength(1);
  expect(state.opened[0]).toContain("/files/f-a/open");
  await expect(page.getByTestId("team-feed")).toContainText("Did not pass the check");
  await expect(page.getByRole("button", { name: /for good/ })).toHaveCount(0);
});

test("a manager deletes a file for good, with a reason", async ({ page }) => {
  const state = await answer(page, "manager");
  state.team = [fileEntry("a", "waiting")];
  await open(page);
  await teamTab(page).click();
  await page.getByRole("button", { name: "Delete made-up-log.txt for good" }).click();
  await expect(dialog(page)).toContainText("T-2027-0001 · made-up-log.txt · Support managers only");
  await expect(dialog(page)).toContainText("This cannot be undone");
  const confirm = dialog(page).getByRole("button", { name: "Delete for good" });
  await expect(confirm).toBeDisabled();
  await dialog(page).getByLabel("Why?").fill("It shows a made-up name.");
  await confirm.click();
  await expect(dialog(page)).toBeHidden();
  await expect(page.getByTestId("file-deleted"))
    .toHaveText("A file was deleted for good by Mona Example. Reason: It shows a made-up name.");
  await expect(page.getByTestId("team-feed")).not.toContainText("made-up-log.txt");
  expect(state.purged).toEqual([{ reason: "It shows a made-up name." }]);
});

for (const theme of THEMES) {
  test(`files and their windows are readable and look like HRFlow (${theme})`, async ({ page }) => {
    await useTheme(page, theme);
    const state = await answer(page, "manager");
    state.team = [fileEntry("a", "ready"), fileEntry("b", "waiting"), fileEntry("c", "refused"),
      fileEntry("d", "deleted", {}, { name: null, deleted_reason: "Made-up reason" })];
    state.client = [fileEntry("e", "waiting", { direction: "in" })];
    await open(page);
    expect(await unreadable(page)).toEqual([]);
    await teamTab(page).click();
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);
    await attachButton(page, "team").click();
    await choose(page, "made-up.txt");
    await tick(page).check();
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);
    await dialog(page).getByRole("button", { name: "Cancel" }).click();
    await page.getByRole("button", { name: /^Delete .* for good/ }).first().click();
    await dialog(page).getByLabel("Why?").fill("Made-up reason");
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);
  });
}

test("on a phone nothing is wider than the screen", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  const state = await answer(page, "manager");
  state.team = [fileEntry("a", "ready", {}, { name: `${"x".repeat(180)}.txt` }),
    fileEntry("b", "deleted", {}, { name: null, deleted_reason: "y".repeat(400) })];
  await open(page);
  const wider = () => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  await teamTab(page).click();
  expect(await wider()).toBeLessThanOrEqual(0);
  await attachButton(page, "team").click();
  await choose(page, `${"z".repeat(180)}.txt`);
  expect(await dialog(page).evaluate((d) => d.scrollWidth - d.clientWidth)).toBeLessThanOrEqual(0);
});
