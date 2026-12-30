// The conversation and team discussion of a ticket (TKT-5) in a real browser, against the built pages. The API is
// answered here with made-up data; who may be mentioned, reopening and the rest of the rules are the backend's.
import { expect, test, type Page, type Route } from "@playwright/test";

import { unlike } from "./look";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

const ID = "00000000-0000-4000-8000-0000000000a1";
const TEAM_SECRET = "Made-up: check the disk before we answer";

const ticketOf = (extra: Record<string, unknown> = {}) => ({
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
  ...extra,
});

type Entry = Record<string, unknown>;
const entry = (id: string, text: string, extra: Entry = {}): Entry => ({
  id, direction: null, how: null, text, at: "2027-01-04T09:00:00Z", author: "Omar Example", mentions: [],
  mentions_me: false, ...extra,
});
const PEOPLE = [{ id: "p1", name: "Omar Example" }, { id: "p2", name: "Salma Example" }];

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function answer(page: Page, role: RoleName = "agent") {
  const state = {
    status: "open", client: [] as Entry[], team: [] as Entry[], sent: [] as Record<string, unknown>[],
    steps: [] as unknown[], refuse: "",
  };
  const thread = () => ({ status: state.status, client: state.client, team: state.team,
    people: role === "viewer" ? [] : PEOPLE });
  await page.route("**/api/session", (r) => json(r, sessionFor(role)));
  await page.route("**/api/desk/tickets/*", (r) => json(r, ticketOf({ status: state.status })));
  await page.route("**/api/desk/tickets/*/thread", (r) => json(r, thread()));
  await page.route("**/api/desk/tickets/*/steps", (r) => {
    state.steps.push(r.request().postDataJSON());
    state.status = "open";
    return json(r, ticketOf());
  });
  await page.route("**/api/desk/tickets/*/messages", (r) => {
    const body = r.request().postDataJSON() as Record<string, string> & { mentions: string[] };
    state.sent.push(body);
    if (state.refuse) return json(r, { detail: state.refuse }, 422);
    const made = entry(body.id!, body.text!, { direction: body.direction ?? null, how: body.how ?? null,
      author: "Mona Example", mentions: PEOPLE.filter((p) => body.mentions.includes(p.id)) });
    (body.channel === "team" ? state.team : state.client).unshift(made);
    return json(r, thread());
  });
  return state;
}

const clientTab = (page: Page) => page.getByRole("tab", { name: "Client conversation" });
const teamTab = (page: Page) => page.getByRole("tab", { name: /Team discussion/ });
const teamBox = (page: Page) => page.getByLabel("Comment for the team");
const replyBox = (page: Page) => page.getByRole("textbox", { name: "Reply to client" });

async function open(page: Page) {
  await page.goto(`/desk/tickets/${ID}`);
  await expect(clientTab(page)).toBeVisible();
}

test("a team comment is never in the client tab or in a copied reply", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  const state = await answer(page);
  state.team = [entry("t1", TEAM_SECRET, { mentions_me: true })];
  state.client = [entry("m1", "We are looking into it", { direction: "out" })];
  await open(page);
  const panel = page.locator("#thread-panel-client");
  await expect(panel.getByTestId("mentioned-you")).toContainText("Omar Example mentioned you");
  await expect(panel).not.toContainText(TEAM_SECRET);
  await replyBox(page).fill("Please restart the viewer.");
  await page.getByRole("button", { name: "Copy reply" }).click();
  await expect(page.getByTestId("reply-copied")).toContainText("[T-2027-0001]");
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(copied.replaceAll("\r", "")).toBe("[T-2027-0001] Images do not open\n\nPlease restart the viewer.");
  await panel.getByRole("button", { name: "Open" }).click();
  await expect(teamTab(page)).toHaveAttribute("aria-selected", "true");
  await expect(page.getByTestId("team-feed")).toContainText(TEAM_SECRET);
});

test("a sent reply is added, newest first, and each tab keeps what was typed", async ({ page }) => {
  const state = await answer(page);
  state.client = [entry("m1", "Older words", { direction: "in", how: "email" })];
  await open(page);
  await replyBox(page).fill("Newer words");
  await teamTab(page).click();
  await teamBox(page).fill("half a comment");
  await clientTab(page).click();
  await expect(replyBox(page)).toHaveValue("Newer words");
  await page.getByRole("button", { name: "Mark as sent" }).click();
  await expect(replyBox(page)).toHaveValue("");
  const items = page.getByTestId("client-feed").getByRole("listitem");
  await expect(items.nth(0)).toContainText("Newer words");
  await expect(items.nth(1)).toContainText("Older words");
  await expect(items.nth(2)).toContainText("the viewer stays grey");
  expect(state.sent[0]).toMatchObject({ channel: "client", direction: "out", text: "Newer words" });
});

test("logging what they said on a waiting ticket offers to set it back to Open", async ({ page }) => {
  const state = await answer(page);
  state.status = "waiting";
  await open(page);
  await expect(page.getByTestId("offer-open")).toHaveCount(0);
  await page.getByRole("button", { name: "Log what they said" }).click();
  await page.getByLabel("What the client said").fill("Here are the times");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByTestId("client-feed")).toContainText("phone call");
  expect(state.sent[0]).toMatchObject({ direction: "in", how: "phone", said_at: null });
  await page.getByTestId("offer-open").getByRole("button", { name: "Set back to Open" }).click();
  await expect(page.getByTestId("offer-open")).toHaveCount(0);
  expect(state.steps).toEqual([{ step: "open", version: 1 }]);
});

test("a mention is picked with the keyboard and sent with the comment", async ({ page }) => {
  const state = await answer(page);
  await open(page);
  await teamTab(page).click();
  await teamBox(page).pressSequentially("Ask @sal");
  await expect(page.getByRole("option")).toHaveText([/Salma Example/]);
  await page.keyboard.press("Enter");
  await expect(teamBox(page)).toHaveValue("Ask @Salma Example ");
  await page.getByRole("button", { name: "Mention" }).click();
  await expect(page.getByRole("option")).toHaveCount(2);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("option")).toHaveCount(0);
  await page.keyboard.press("Control+Enter");
  await expect(page.getByTestId("mention")).toHaveText("@Salma Example");
  expect(state.sent[0]).toMatchObject({ channel: "team", mentions: ["p2"] });
});

test("a mention of someone no longer allowed is refused and the words stay", async ({ page }) => {
  const state = await answer(page);
  state.refuse = "cannot be mentioned";
  await open(page);
  await teamTab(page).click();
  await teamBox(page).fill("@Omar Example please look");
  await page.getByRole("button", { name: "Post to team" }).click();
  await expect(page.getByText("can no longer be mentioned")).toBeVisible();
  await expect(teamBox(page)).toHaveValue("@Omar Example please look");
  await page.getByRole("button", { name: "Post to team" }).click();
  await expect.poll(() => state.sent.length).toBe(2);
  expect(state.sent[1]!.id).toBe(state.sent[0]!.id);
});

test("long, Arabic and HTML text are shown as they were typed", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  const state = await answer(page);
  const html = "<img src=x onerror=alert(1)> <b>bold</b>";
  const arabic = "الصور بطيئة جدا منذ الصباح";
  const long = "x".repeat(600);
  state.client = [entry("m1", html, { direction: "in", how: "chat" }), entry("m2", arabic, { direction: "out" }),
    entry("m3", long, { direction: "out" })];
  state.team = [entry("t1", `${html}\n${long}`)];
  await open(page);
  const texts = page.locator("#thread-panel-client").getByTestId("entry-text");
  await expect(texts).toHaveText([html, arabic, long]);
  await expect(texts.locator("img, b")).toHaveCount(0);
  await expect(texts.nth(1)).toHaveCSS("direction", "rtl");
  const wider = () => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(await wider()).toBeLessThanOrEqual(0);
  await teamTab(page).click();
  await expect(page.getByTestId("team-feed").locator("img, b")).toHaveCount(0);
  expect(await wider()).toBeLessThanOrEqual(0);
});

test("a closed ticket takes team comments only, and a reader writes nothing", async ({ page }) => {
  const state = await answer(page);
  state.status = "closed";
  await open(page);
  await expect(page.getByTestId("thread-closed")).toBeVisible();
  await expect(page.getByTestId("client-composer")).toHaveCount(0);
  await teamTab(page).click();
  await expect(page.getByTestId("team-composer")).toBeVisible();

  await page.unrouteAll();
  await answer(page, "viewer");
  await open(page);
  await expect(page.getByTestId("client-composer")).toHaveCount(0);
  await teamTab(page).click();
  await expect(page.getByTestId("team-composer")).toHaveCount(0);
});

for (const theme of THEMES) {
  test(`both tabs are readable and look like HRFlow (${theme})`, async ({ page }) => {
    await useTheme(page, theme);
    const state = await answer(page);
    state.client = [entry("m1", "We are looking into it", { direction: "out" }),
      entry("m2", "It is still slow", { direction: "in", how: "phone" })];
    state.team = [entry("t1", "@Salma Example please look", { mentions_me: true, mentions: [PEOPLE[1]] })];
    await open(page);
    await replyBox(page).fill("Hello");
    await page.getByRole("button", { name: "Copy reply" }).click();
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);
    await page.getByRole("button", { name: "Log what they said" }).click();
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);
    await teamTab(page).click();
    await teamBox(page).pressSequentially("@");
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);
  });
}
