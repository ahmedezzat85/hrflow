// The systems at a site (SYS-2a) in a real browser, against the built pages. The API is answered here with made-up data.
import { expect, test, type Page, type Route } from "@playwright/test";

import { answerCover } from "./cover-mock";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

const ID = "00000000-0000-4000-8000-000000000001";
const LONG = "RadView Example Enterprise Archive with Long-Term Image Storage and Teleradiology Add-on";
const SITE = { id: "s1", name: "Main site", city: "Giza", address: null, time_zone: "Africa/Cairo", note: null, version: 1 };
const CLIENT = {
  id: ID, name: "River Example Clinic", name_ar: null, legal_name: null, tax_number: null, address: null, city: "Giza",
  phone: null, note: null, archived_at: null, archived_by: null, added_at: "2027-01-04T08:12:00Z",
  added_by: "Omar Example", version: 1, sites: [SITE], contacts: [], products: [],
};
const cover = (result: string) => ({ line_id: "l1", result, reason_code: result === "covered" ? "active" : "no_cover",
  kind: result === "covered" ? "annual" : null, agreement_id: result === "covered" ? "a1" : null,
  agreement_number: result === "covered" ? "C-0298" : null,
  covered_until: result === "covered" ? "2027-06-30" : null, starts_on: null, ended_on: null, refused_on: null,
  in_subscription: false });
const system = (id: string, extra: Record<string, unknown> = {}) => ({
  id, product_id: "p1", product_name: LONG, name: null as string | null, number: "8.1", behind: false,
  release_state: "normal", fault: null, cover: cover("covered"), last_change: { on: "2026-12-12", by: "Omar Example" },
  last_checked: "2026-12-20", no_longer_in_use_since: null as string | null, version: 1, ...extra,
});
const PRODUCTS = [
  { id: "p1", name: LONG, at_site: true, releases: [{ id: "r2", number: "8.1", current: true }, { id: "r1", number: "8.0", current: false }] },
  { id: "p2", name: "New Example", at_site: false, releases: [] },
];

const entry = (id: string, kind: string, on: string, number: string | null, extra: Record<string, unknown> = {}) => ({
  id, kind, on, number, from_number: null as string | null, note: null as string | null, by: "Omar Example",
  corrected: false, of_settings: false, ...extra,
});
const HISTORY = {
  today: "2026-12-29", id: "y1", product_name: LONG, name: null, number: "8.0", behind: true, current_number: "8.1",
  release_state: "known_fault", fault: "Made-up fault after a restart", fixed_in: "8.1", no_longer_in_use_since: null,
  entries: [
    entry("e3", "upgrade", "2026-08-14", "8.0", { from_number: "7.5", note: "Planned upgrade" }),
    entry("e2", "correction", "2026-05-10", "7.5", { from_number: "8.1", note: "The entry was wrong" }),
    entry("e1", "first_installation", "2026-05-10", "8.1", { corrected: true }),
  ],
  releases: [{ id: "r2", number: "8.1", current: true, state: "normal" },
    { id: "r1", number: "8.0", current: false, state: "known_fault" },
    { id: "r0", number: "7.5", current: false, state: "unsupported" }],
};

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function open(page: Page, role: RoleName = "agent", systems = [system("y1")], app = "desk") {
  const state = { systems, products: PRODUCTS, history: structuredClone(HISTORY), status: 200, detail: "x", onSave: () => {}, saves: [] as { path: string; body: unknown }[] };
  const answer = () => ({ today: "2026-12-29", systems: state.systems, products: state.products });
  await answerCover(page);
  await page.route("**/api/session", (r) => json(r, sessionFor(role)));
  await page.route(`**/api/clients/${ID}**`, (r) => (r.request().method() === "GET" ? json(r, CLIENT) : r.fulfill({ status: 204 })));
  await page.route(/\/api\/desk\/(sites|systems)\//, (route) => {
    const request = route.request();
    const history = /\/(history|records)$/.test(new URL(request.url()).pathname);
    if (request.method() === "GET") return json(route, history ? state.history : answer());
    state.saves.push({ path: `${request.method()} ${new URL(request.url()).pathname}`, body: request.postDataJSON() });
    state.onSave();
    return state.status === 200 ? json(route, history ? state.history : answer())
      : json(route, { detail: state.detail, saved_by: "Other Example", minutes_ago: 2 }, state.status);
  });
  await page.goto(`/${app}/clients/${ID}`);
  await expect(page.getByTestId("client-page")).toBeVisible();
  return state;
}

const panel = (page: Page) => page.getByTestId("systems-panel");
const form = (page: Page) => page.getByTestId("system-form");
const openSite = (page: Page) => page.getByRole("button", { name: "Systems at Main site" }).click();
const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
/** Chooses in a dropdown drawn like HRFlow's: its hidden select holds the value. */
const pick = (page: Page, name: string, value: string) => form(page).locator(`select[name="${name}"]`).selectOption(value);

for (const theme of THEMES) {
  test(`each system says its version, cover, last change and last check (${theme})`, async ({ page }) => {
    await useTheme(page, theme);
    await open(page, "agent", [system("y1"),
      system("y2", { name: "Night shift", number: "8.0", behind: true, release_state: "known_fault", fault: "Made-up fault", cover: cover("not_covered") }),
      system("y3", { name: "Old box", number: null, behind: null, release_state: null, last_change: null, last_checked: null }),
      system("y4", { name: "Gone", no_longer_in_use_since: "2026-11-01" })]);
    await openSite(page);
    const card = (name: string) => panel(page).locator(`[data-system="${name}"]`);
    await expect(card(LONG)).toContainText("Current");
    await expect(card(LONG)).toContainText("C-0298");
    await expect(card(LONG)).toContainText("Last change 12 December 2026 · Omar Example · Last checked 20 December 2026");
    await expect(card("Night shift")).toContainText("Behind");
    await expect(card("Night shift")).toContainText("Made-up fault");
    await expect(card("Old box")).toContainText("Not recorded");
    await expect(card("Gone")).toContainText("No longer in use since 1 November 2026");
    await expect(card("Gone").getByRole("button")).toHaveText(["History"]); // no "Edit"
    await expect(panel(page).getByTestId("versions-tile")).toContainText("1 behind");
    expect(await unreadable(page)).toEqual([]);
    await button(page, "Add a system").click();
    await expect(form(page)).toBeVisible();
    expect(await unreadable(page)).toEqual([]);
  });
}

test("adding sends what was chosen, once", async ({ page }) => {
  const state = await open(page, "agent", []);
  await openSite(page);
  await expect(panel(page)).toContainText("Nothing recorded at this site yet");
  await button(page, "Add a system").click();
  await button(page, "Add system").click();
  await expect(page.getByTestId("not-saved")).toContainText("Choose the product and the version");
  await pick(page, "product", "p1");
  await pick(page, "version", "r2");
  await form(page).getByLabel("Installed on (optional)").fill("2026-12-12");
  await form(page).getByLabel("Name to tell two systems apart (optional)").fill("Second server");
  state.onSave = () => { state.systems = [system("y9", { name: "Second server" })]; };
  await button(page, "Add system").click();
  await expect(form(page)).toBeHidden();
  await expect(panel(page)).toContainText("Second server");
  expect(state.saves).toEqual([{ path: "POST /api/desk/sites/s1/systems", body: {
    id: expect.stringMatching(/^[0-9a-f-]{36}$/), product_id: "p1", release_id: "r2", installed_on: "2026-12-12",
    name: "Second server" } }]);
});

test("'I do not know yet' sends no version; a refusal is said in words", async ({ page }) => {
  const state = await open(page);
  await openSite(page);
  await button(page, "Add a system").click();
  await pick(page, "product", "p2"); // new to the client, and this person may add it
  await pick(page, "version", "unknown");
  state.status = 422;
  state.detail = "product cannot be chosen";
  await button(page, "Add system").click();
  await expect(page.getByTestId("not-saved")).toContainText("cannot be chosen any more");
  expect(state.saves[0]).toMatchObject({ body: { product_id: "p2", release_id: "", installed_on: null } });
});

test("without the client permission a new product cannot be chosen", async ({ page }) => {
  await open(page, "agent", []);
  await page.route("**/api/session", (r) => json(r, { ...sessionFor("agent"),
    permissions: ["contracts.client.read", "desk.ticket.read", "desk.ticket.write"] }));
  await page.reload();
  await openSite(page);
  await button(page, "Add a system").click();
  await expect(form(page).locator('select[name="product"] option[value="p2"]')).toBeDisabled();
  await expect(form(page)).toContainText("is added by someone who may change clients");
});

test("a person who only reads tickets changes nothing", async ({ page }) => {
  await open(page, "viewer", [system("y1")], "contracts");
  await openSite(page);
  await expect(panel(page)).toContainText("8.1");
  await expect(panel(page).getByRole("button", { name: /add a system|edit/i })).toHaveCount(0);
  await expect(panel(page).getByRole("link", { name: "C-0298" })).toBeVisible();
});

test("renaming, and someone else saving first", async ({ page }) => {
  const state = await open(page);
  await openSite(page);
  await button(page, `Edit ${LONG}`).click();
  await form(page).getByLabel("Name to tell two systems apart (optional)").fill("Mine");
  state.status = 409;
  state.onSave = () => { state.systems = [system("y1", { name: "Theirs", version: 2 })]; };
  await button(page, "Save").click();
  await expect(page.getByTestId("not-saved")).toContainText("Other Example");
  await expect(form(page)).toContainText("Theirs");
  await expect(form(page).getByLabel("Name to tell two systems apart (optional)")).toHaveValue("Mine");
  state.status = 200;
  await button(page, "Save again").click();
  await expect(form(page)).toBeHidden();
  expect(state.saves[1]).toMatchObject({ path: "PUT /api/desk/systems/y1", body: { name: "Mine", version: 2 } });
});

test("'No longer in use' asks first", async ({ page }) => {
  const state = await open(page);
  await openSite(page);
  await button(page, `Edit ${LONG}`).click();
  await button(page, "No longer in use").click();
  await expect(form(page)).toContainText("cannot be undone");
  expect(state.saves).toHaveLength(0);
  state.onSave = () => { state.systems = [system("y1", { no_longer_in_use_since: "2026-12-29", version: 2 })]; };
  await button(page, "Yes, no longer in use").click();
  await expect(form(page)).toBeHidden();
  await expect(panel(page)).toContainText("No longer in use since 29 December 2026");
  expect(state.saves).toEqual([{ path: "POST /api/desk/systems/y1/retire", body: { version: 1 } }]);
});

test("a changed name is saved or undone before taking out of use", async ({ page }) => {
  await open(page);
  await openSite(page);
  await button(page, `Edit ${LONG}`).click();
  await form(page).getByLabel("Name to tell two systems apart (optional)").fill("Typed");
  await expect(button(page, "No longer in use")).toBeDisabled();
});

test("after a refusal the choices follow what is stored, and the rest stays", async ({ page }) => {
  const state = await open(page);
  await openSite(page);
  await button(page, "Add a system").click();
  await pick(page, "product", "p1");
  await pick(page, "version", "r1");
  await form(page).getByLabel("Name to tell two systems apart (optional)").fill("Kept");
  state.status = 422;
  state.detail = "not a version of the product";
  state.onSave = () => { state.products = [{ ...PRODUCTS[0]!, releases: [PRODUCTS[0]!.releases[0]!] }]; };
  await button(page, "Add system").click();
  await expect(form(page).locator('select[name="version"] option[value="r1"]')).toHaveCount(0);
  await expect(form(page).locator('select[name="version"]')).toHaveValue("");
  await expect(form(page).getByLabel("Name to tell two systems apart (optional)")).toHaveValue("Kept");
});

test("the keyboard opens the site and the form, and Escape closes one window at a time", async ({ page }) => {
  await open(page);
  await page.getByRole("button", { name: "Systems at Main site" }).focus();
  await page.keyboard.press("Enter");
  await expect(panel(page)).toBeVisible();
  await button(page, "Add a system").focus();
  await page.keyboard.press("Enter");
  await expect(form(page)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(form(page)).toBeHidden();
  await expect(panel(page)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(panel(page)).toBeHidden();
  await expect(page.getByRole("button", { name: "Systems at Main site" })).toBeFocused();
});

test("on a phone nothing is wider than the screen", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await open(page);
  await openSite(page);
  await expect(panel(page)).toContainText("8.1");
  expect(await panel(page).evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
  await button(page, "Add a system").click();
  expect(await form(page).evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
});

const history = (page: Page) => page.getByTestId("system-history");
const record = (page: Page) => page.getByTestId("record-form");
const openHistory = async (page: Page) => {
  await openSite(page);
  await button(page, `History of ${LONG}`).click();
  await expect(history(page)).toContainText("Version history");
};

for (const theme of THEMES) {
  test(`the history says what runs now, the fault and every record (${theme})`, async ({ page }) => {
    await useTheme(page, theme);
    await open(page);
    await openHistory(page);
    await expect(history(page).getByTestId("runs-now")).toContainText("8.0");
    await expect(history(page).getByTestId("runs-now")).toContainText("8.1 is current");
    await expect(history(page)).toContainText("8.0 has a known fault: Made-up fault after a restart 8.1 fixes it.");
    await expect(history(page).locator("[data-entry='upgrade']")).toContainText("Upgrade 7.5 → 8.0");
    await expect(history(page).locator("[data-entry='correction']")).toContainText("Correction 8.1 → 7.5");
    await expect(history(page).locator("[data-entry='first_installation'] s")).toHaveText("8.1");
    expect(await unreadable(page)).toEqual([]);
    await button(page, "Record a change").click();
    await expect(record(page)).toBeVisible();
    expect(await unreadable(page)).toEqual([]);
  });
}

test("recording an upgrade says what will run, and sends it once", async ({ page }) => {
  const state = await open(page);
  await openHistory(page);
  await button(page, "Record a change").click();
  await button(page, "Save record").click();
  await expect(page.getByTestId("not-saved")).toContainText("Fill in the fields marked");
  await record(page).locator('select[name="version"]').selectOption("r2");
  await expect(record(page).getByTestId("after-saving")).toContainText("Runs now: 8.0. After saving: 8.1.");
  await record(page).getByLabel("Date").fill("2026-01-01"); // before a later record: what runs now stays
  await expect(record(page).getByTestId("after-saving")).toHaveCount(0);
  await record(page).getByLabel("Date").fill("2026-12-27");
  state.onSave = () => { state.history.number = "8.1"; state.history.behind = false; };
  await button(page, "Save record").click();
  await expect(record(page)).toBeHidden();
  await expect(history(page).getByTestId("runs-now")).toContainText("Current");
  expect(state.saves).toEqual([{ path: "POST /api/desk/systems/y1/records", body: {
    id: expect.stringMatching(/^[0-9a-f-]{36}$/), kind: "upgrade", release_id: "r2", happened_on: "2026-12-27",
    note: "", corrects_id: "" } }]);
});

test("a correction names the wrong record, needs a note and sends no date", async ({ page }) => {
  const state = await open(page);
  await openHistory(page);
  await button(page, "Record a change").click();
  await record(page).getByLabel("Correction").check();
  await expect(record(page).getByLabel("Date")).toHaveCount(0);
  await expect(record(page).locator('select[name="corrects"] option')).toHaveCount(3); // not the corrected one
  await record(page).locator('select[name="corrects"]').selectOption("e3");
  await record(page).locator('select[name="version"]').selectOption("r0");
  await button(page, "Save record").click();
  await expect(page.getByTestId("not-saved")).toContainText("A note is needed");
  await record(page).getByLabel("Note").fill("Made-up reason");
  state.status = 422;
  state.detail = "not an entry to correct";
  await button(page, "Save record").click();
  await expect(page.getByTestId("not-saved")).toContainText("corrected meanwhile");
  await expect(record(page).getByLabel("Note")).toHaveValue("Made-up reason");
  expect(state.saves[0]).toMatchObject({ body: { kind: "correction", release_id: "r0", happened_on: null, corrects_id: "e3" } });
});

test("a settings change asks for no version; a viewer records nothing", async ({ page }) => {
  await open(page);
  await openHistory(page);
  await button(page, "Record a change").click();
  await record(page).getByLabel("Settings change").check();
  await expect(record(page).locator('select[name="version"]')).toHaveCount(0);
  await page.route("**/api/session", (r) => json(r, sessionFor("viewer")));
  await page.reload();
  await openHistory(page);
  await expect(button(page, "Record a change")).toHaveCount(0);
});

test("back returns to the list and its History button; on a phone nothing is wider than the screen", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await open(page);
  await openHistory(page);
  await expect(button(page, "‹ Systems")).toBeFocused();
  expect(await panel(page).evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
  await button(page, "Record a change").click();
  expect(await record(page).evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
  await page.keyboard.press("Escape");
  await button(page, "‹ Systems").click();
  await expect(button(page, `History of ${LONG}`)).toBeFocused();
});
