// Product versions (SYS-1) in a real browser, against the built pages. The API is answered here with made-up people,
// products and versions; nothing talks to a backend.
import { expect, test, type Page, type Route } from "@playwright/test";

import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type SessionReply } from "./roles";

const LONG = "RadView Example Worklist and Scanner Connector with Long-Term Image Archive for Large Hospitals";

interface Release {
  id: string; number: string; released_on: string; note: string | null; state: string; fault: string | null;
  fixed_in_id: string | null; current: boolean; sites: number; version: number;
}

const release = (number: string, more: Partial<Release> = {}): Release => ({
  id: `r-${number}`, number, released_on: "2026-06-10", note: null, state: "normal", fault: null, fixed_in_id: null,
  current: false, sites: 0, version: 1, ...more,
});
const releases = (): Release[] => [
  release("8.1", { current: true }),
  release("8.0", { state: "known_fault", fault: "Made-up fault after a restart", fixed_in_id: "r-8.1" }),
  release("7.5", { state: "unsupported" }),
];

async function open(page: Page, person: SessionReply, path = "/contracts/settings", list = releases()) {
  const state = {
    releases: list, canAdd: true, installed: 0, saveStatus: 200, detail: "x", onSave: () => {},
    saves: [] as { path: string; body: unknown }[],
  };
  const json = (route: Route, status: number, body: unknown) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
  const versions = () => ({ id: "1", name: LONG, code: "EX-1", can_add: state.canAdd, releases: state.releases,
    installed_sites: state.installed, recorded_sites: state.installed && 6, behind_sites: state.installed && 4, unrecorded_sites: state.installed && 1 });
  await page.route("**/api/session", (route) => json(route, 200, person));
  await page.route("**/api/products", (route) => json(route, 200, { products: [
    { id: "1", name: LONG, code: "EX-1", is_supported: true, included_in_subscription: false, invoice_as: null,
      version: 1 },
    { id: "2", name: "Example Cloud", code: "EX-2", is_supported: true, included_in_subscription: true,
      invoice_as: null, version: 1 },
  ] }));
  await page.route("**/api/desk/products", (route) => json(route, 200, { products: [
    { id: "1", name: LONG, code: "EX-1", current: state.releases[0]?.number ?? null },
  ] }));
  await page.route("**/api/desk/**/*releases**", (route) => answer(route));
  async function answer(route: Route) {
    const request = route.request();
    if (request.method() === "GET") return json(route, 200, versions());
    state.saves.push({ path: `${request.method()} ${new URL(request.url()).pathname}`, body: request.postDataJSON() });
    state.onSave();
    return state.saveStatus === 200 ? json(route, 200, versions())
      : json(route, state.saveStatus, { detail: state.detail, saved_by: "Other Example", minutes_ago: 3 });
  }
  await page.goto(path);
  await page.getByTestId("account-button").waitFor();
  return state;
}

const panel = (page: Page) => page.getByTestId("release-panel");
const form = (page: Page) => page.getByTestId("release-form");
const openVersions = (page: Page) => page.getByRole("button", { name: `Versions of ${LONG}` }).click();
const row = (page: Page, number: string) => panel(page).locator(`[data-release='${number}']`);
const manager = sessionFor("manager");

for (const theme of THEMES) {
  test(`the panel shows the versions, the current one first (${theme})`, async ({ page }) => {
    await useTheme(page, theme);
    await open(page, manager);
    await openVersions(page);
    await expect(row(page, "8.1")).toContainText("Current");
    await expect(row(page, "8.0")).toContainText("Known fault");
    await expect(row(page, "8.0")).toContainText("Made-up fault after a restart · fixed in 8.1");
    await expect(row(page, "7.5")).toContainText("No longer supported");
    await expect(row(page, "8.1")).toContainText("Released 10 June 2026");
    expect(await unreadable(page)).toEqual([]);
    await row(page, "8.0").getByRole("button", { name: "Change version 8.0" }).click();
    await expect(form(page)).toBeVisible();
    expect(await unreadable(page)).toEqual([]);
  });
}

test("a subscription product has no versions to open", async ({ page }) => {
  await open(page, manager);
  await expect(page.getByRole("button", { name: `Versions of ${LONG}` })).toBeVisible();
  await expect(page.getByRole("button", { name: "Versions of Example Cloud" })).toHaveCount(0);
});

test("a person who only reads tickets sees the versions and changes nothing", async ({ page }) => {
  await open(page, sessionFor("viewer"));
  await openVersions(page);
  await expect(row(page, "8.1")).toBeVisible();
  await expect(panel(page).getByRole("button", { name: /add a version|change/i })).toHaveCount(0);
});

test("adding sends the number, date and note once, and the list is what is stored", async ({ page }) => {
  const state = await open(page, manager, "/contracts/settings", []);
  await openVersions(page);
  await expect(panel(page)).toContainText("No versions yet");
  await panel(page).getByRole("button", { name: "Add a version" }).click();
  await page.getByRole("button", { name: "Add version" }).click();
  await expect(page.getByTestId("not-saved")).toContainText("Fill in the fields marked");
  await form(page).getByLabel("Version number").fill("8.2");
  await form(page).getByLabel("Release date").fill("2026-11-02");
  await form(page).getByLabel("What changed").fill("Made-up change");
  state.onSave = () => { state.releases = [release("8.2", { current: true })]; };
  await page.getByRole("button", { name: "Add version" }).click();
  await expect(form(page)).toBeHidden();
  await expect(row(page, "8.2")).toContainText("Current");
  expect(state.saves).toHaveLength(1);
  expect(state.saves[0]).toMatchObject({ path: "POST /api/desk/products/1/releases",
    body: { number: "8.2", released_on: "2026-11-02", note: "Made-up change" } });
});

test("a refusal is said in words and nothing closes", async ({ page }) => {
  const state = await open(page, manager);
  state.saveStatus = 422;
  state.detail = "number is used";
  await openVersions(page);
  await panel(page).getByRole("button", { name: "Add a version" }).click();
  await form(page).getByLabel("Version number").fill("8.1.0");
  await form(page).getByLabel("Release date").fill("2026-11-02");
  await page.getByRole("button", { name: "Add version" }).click();
  await expect(page.getByTestId("not-saved")).toContainText("already has this version number");
});

test("marking a known fault needs what is wrong, and sends every field", async ({ page }) => {
  const state = await open(page, manager);
  await openVersions(page);
  await row(page, "8.1").getByRole("button", { name: "Change version 8.1" }).click();
  await form(page).getByLabel("Known fault").check();
  await page.getByRole("button", { name: "Save" }).click();
  expect(state.saves).toHaveLength(0);
  await form(page).getByLabel("What is wrong?").fill("Made-up fault");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(form(page)).toBeHidden();
  expect(state.saves).toEqual([{ path: "PUT /api/desk/releases/r-8.1", body: { number: "8.1",
    released_on: "2026-06-10", note: "", state: "known_fault", fault: "Made-up fault", fixed_in_id: "", version: 1 } }]);
});

test("when someone saved first, their values are shown and mine stay", async ({ page }) => {
  const state = await open(page, manager);
  await openVersions(page);
  await row(page, "8.1").getByRole("button", { name: "Change version 8.1" }).click();
  await form(page).getByLabel("What changed").fill("Mine");
  state.saveStatus = 409;
  state.onSave = () => { state.releases[0] = release("8.1", { current: true, note: "Theirs", version: 2 }); };
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByTestId("not-saved")).toContainText("Other Example");
  await expect(form(page).getByLabel("What changed")).toHaveValue("Mine");
  await expect(form(page)).toContainText("Theirs");
  state.saveStatus = 200;
  await page.getByRole("button", { name: "Save again" }).click();
  await expect(form(page)).toBeHidden();
  expect(state.saves[1]).toMatchObject({ body: { note: "Mine", version: 2 } });
});

test("removing asks the service, which may refuse", async ({ page }) => {
  const state = await open(page, manager);
  state.saveStatus = 422;
  state.detail = "release is used";
  await openVersions(page);
  await row(page, "7.5").getByRole("button", { name: "Change version 7.5" }).click();
  await page.getByRole("button", { name: /^Remove/ }).click();
  await expect(page.getByTestId("not-saved")).toContainText("A site has had this version");
  expect(state.saves).toEqual([{ path: "POST /api/desk/releases/r-7.5/remove", body: { version: 1 } }]);
});

test("a removed version leaves the list", async ({ page }) => {
  const state = await open(page, manager);
  await openVersions(page);
  await row(page, "7.5").getByRole("button", { name: "Change version 7.5" }).click();
  state.onSave = () => { state.releases = state.releases.slice(0, 2); };
  await page.getByRole("button", { name: /^Remove/ }).click();
  await expect(form(page)).toBeHidden();
  await expect(row(page, "7.5")).toHaveCount(0);
});

test("a removal that came second offers no save again", async ({ page }) => {
  const state = await open(page, manager);
  await openVersions(page);
  await row(page, "7.5").getByRole("button", { name: "Change version 7.5" }).click();
  state.saveStatus = 409;
  state.onSave = () => { state.releases[2] = release("7.5", { note: "Theirs", version: 2 }); };
  await page.getByRole("button", { name: /^Remove/ }).click();
  await expect(form(page)).toContainText("It was not removed");
  await expect(page.getByRole("button", { name: "Save again" })).toHaveCount(0);
});

test("a typed fault stays in sight when the state was saved meanwhile", async ({ page }) => {
  const state = await open(page, manager);
  await openVersions(page);
  await row(page, "8.0").getByRole("button", { name: "Change version 8.0" }).click();
  await form(page).getByLabel("What is wrong?").fill("Mine");
  state.saveStatus = 409;
  state.onSave = () => { state.releases[1] = release("8.0", { version: 2 }); };
  await page.getByRole("button", { name: "Save" }).click();
  await expect(form(page).getByLabel("What is wrong?")).toHaveValue("Mine");
  await expect(form(page).getByLabel("Known fault")).toBeChecked();
});

test("Support Desk's settings list the products with their current version", async ({ page }) => {
  await open(page, manager, "/desk/settings");
  await expect(page.locator("[data-product='1']")).toContainText("Current: 8.1");
  await page.getByRole("button", { name: LONG }).click();
  await expect(row(page, "8.1")).toBeVisible();
});

test("a release keeper with no client permission reaches the versions in Contracts", async ({ page }) => {
  await open(page, sessionFor("viewer", { permissions: ["contracts.sla.manage", "desk.release.manage"] }));
  await expect(page.getByRole("button", { name: LONG })).toBeVisible();
});

test("a long product name fits a phone", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await open(page, manager);
  await openVersions(page);
  await expect(row(page, "8.1")).toBeVisible();
  for (const box of [panel(page), row(page, "8.0")]) {
    expect(await box.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
  }
  await panel(page).getByRole("button", { name: "Add a version" }).click();
  await expect(form(page)).toBeVisible();
  expect(await form(page).evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
});

test("the panel says where the product is installed, what a new version would do, and links the sites", async ({ page }) => {
  const state = await open(page, manager, "/contracts/settings", [release("8.1", { current: true, sites: 3 }),
    release("8.0", { sites: 1 })]);
  state.installed = 7;
  await openVersions(page);
  await expect(panel(page).getByTestId("installed")).toHaveText("Installed at 7 sites · 4 behind · 1 site not recorded");
  await expect(row(page, "8.1")).toContainText("3 sites");
  await expect(row(page, "8.0")).toContainText("1 site");
  await panel(page).getByRole("button", { name: "Add a version" }).click();
  await expect(form(page)).toContainText("would then show as behind: 6.");
});

test("a version's number of sites opens the list filtered to it", async ({ page }) => {
  await open(page, manager, "/contracts/settings", [release("8.1", { current: true, sites: 3 })]);
  await openVersions(page);
  await expect(panel(page).getByRole("link", { name: "3 sites on 8.1: open the list" }))
    .toHaveAttribute("href", /\/contracts\/clients\?tab=sites&product=1&release=/);
});
