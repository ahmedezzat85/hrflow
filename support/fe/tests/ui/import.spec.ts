// Import (CON-9a) in a real browser, against the built pages. The API is answered here with made-up data; the
// checks of the file itself are the backend's (be/tests/test_contract_import_*.py).
import { expect, test, type Page, type Route } from "@playwright/test";

import type { components } from "../../src/api/schema";
import { unlike } from "./look";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type SessionReply } from "./roles";

type Answer = components["schemas"]["PreviewAnswer"];
type Row = components["schemas"]["Row"];

const row = (number: number, more: Partial<Row> = {}): Row => ({
  number, client: "Example Hospital", site: "Main site", product: "Example Archive", situation: "Not invoiced yet",
  situation_key: "not_invoiced", reference: null, file_client: null, file_site: null, grace_end_date: null, start_date: "2026-07-01", end_date: "2027-06-30", currency: "EGP",
  amount: "90000.00", status: "ready", problems: [], notes: [], ...more,
});
const cloud = (number: number, status = "ready") => row(number, {
  client: "مستشفى المثال", situation: "Cloud subscription", situation_key: "cloud", start_date: "2026-03-03",
  end_date: null, currency: null, amount: null, status,
});
const answer = (rows: Row[], chosen?: string): Answer => ({
  rows,
  counts: rows.reduce<Record<string, number>>((all, r) => ({ ...all, [r.status]: (all[r.status] ?? 0) + 1 }), {}),
  seen: "0".repeat(64),
  choices: chosen === undefined ? [] : [{
    key: "example hosp", name: "Example Hosp.", rows: [2, 3], chosen,
    options: [{ id: "c1", name: "Example Hospital", city: "Mansoura", code: null, added: null, sites: [] }],
  }],
});
const good = () => [
  row(2, { situation: "Invoice is in HRFlow", situation_key: "hrflow_invoice", reference: "INV-2026-0001",
    currency: "USD", amount: "2000.50", status: "not_covered_yet" }),
  cloud(3),
  row(4, { status: "already_here" }),
  row(5, { status: "changed", notes: ["This row was imported before with other details. It will not be changed"] }),
];
const bad = () => [
  row(2),
  row(3, { site: null, status: "error", problems: [{ column: "Site", message: "Site is missing" }] }),
  row(7, { status: "error", start_date: null, end_date: null, problems: [
    { column: "Product", message: "Unknown product. Products come from HRFlow" },
    { column: "Start date", message: "Not a date. Type it as 2026-07-01 or 01/07/2026" }] }),
  row(8, { status: "error", start_date: null, problems: [{ column: "Start date", message: "Start date is missing" }] }),
];

/** Answers the session and the preview, one reply for each check; the bodies sent are kept. */
async function open(page: Page, replies: { status?: number; body: unknown }[], person: SessionReply = sessionFor("manager")) {
  const sent: { file: string; choices: Record<string, string> }[] = [];
  const json = (route: Route, status: number, body: unknown) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
  await page.route("**/api/session", (route) => json(route, 200, person));
  await page.route("**/api/contracts/import/preview", (route) => {
    sent.push(route.request().postDataJSON());
    const reply = replies[Math.min(sent.length, replies.length) - 1]!;
    return json(route, reply.status ?? 200, reply.body);
  });
  await page.goto("/contracts/import");
  await page.getByTestId("account-button").waitFor();
  return sent;
}

const pick = (page: Page, size = 4) => page.getByTestId("import-file").setInputFiles(
  { name: "example.xlsx", mimeType: "application/octet-stream", buffer: Buffer.alloc(size, "x") });
const line = (page: Page, number: number) => page.locator(`[data-row='${number}']`);

for (const theme of THEMES) {
  test(`choose a file, then check every row (${theme})`, async ({ page }) => {
    await useTheme(page, theme);
    const sent = await open(page, [{ body: answer(good(), "c1") }, { body: answer(good(), "new") }]);
    await expect(page.getByRole("link", { name: "Download the template" }))
      .toHaveAttribute("href", "/api/contracts/import/template");
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);
    // The top bar names the page; no second title repeats it.
    await expect(page.getByRole("main").getByRole("heading", { name: "Import", exact: true })).toHaveCount(0);

    await pick(page);
    await expect(page.getByText("example.xlsx · nothing is saved yet")).toBeVisible();
    expect(sent[0]).toEqual({ file: "eHh4eA==", choices: {} });
    await expect(line(page, 2)).toContainText("Invoice is in HRFlow (INV-2026-0001)");
    await expect(line(page, 2)).toContainText("USD 2,000.50");
    await expect(line(page, 2)).toContainText("until the invoice is matched or released");
    await expect(line(page, 3)).toContainText("from 3 Mar 2026");
    await expect(line(page, 3)).toContainText("No price needed");
    await expect(line(page, 4)).toContainText("skipped");
    await expect(line(page, 5)).toContainText("It will not be changed");
    await expect(page.getByTestId("managers-note")).toContainText("1 row is cloud or free cover");
    await expect(page.getByTestId("managers-note")).toContainText("no further approval is needed. Its dates still apply.");
    await expect(page.getByText("2 rows are new, 1 is already here, 1 was changed since it was imported.")).toBeVisible();
    await expect(page.getByText("Mansoura · already in HRFlow")).toBeVisible();
    await expect(page.getByText("from rows 2 and 3")).toBeVisible();
    await expect(page.getByRole("button", { name: "Import 2 rows" })).toBeVisible();
    await expect(page.getByText("Everything is saved together, or nothing is.")).toBeVisible();
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);

    await expect(page.getByRole("radio", { name: /^Use “Example Hospital”/ })).toBeChecked();
    await page.getByRole("radio", { name: /^New client “Example Hosp.”/ }).check();
    await expect.poll(() => sent[1]?.choices).toEqual({ "example hosp": "new" });
    await expect(page.getByRole("radio", { name: /^New client/ })).toBeChecked();
  });

  test(`errors stop everything, and only those rows are listed (${theme})`, async ({ page }) => {
    await useTheme(page, theme);
    await open(page, [{ body: answer(bad()) }]);
    await pick(page);
    await expect(page.getByTestId("errors-banner")).toContainText("3 rows have errors, so nothing can be imported");
    await expect(page.locator("tbody tr")).toHaveCount(3);
    await expect(line(page, 3)).toContainText("site is empty");
    await expect(line(page, 7)).not.toContainText("start date is empty"); // unreadable, not empty
    await expect(line(page, 8)).toContainText("start date is empty");
    await expect(line(page, 7).getByText("Unknown product", { exact: true })).toBeVisible();
    await expect(line(page, 7)).toContainText("Products come from HRFlow");
    await expect(line(page, 7)).toContainText("Start date · Type it as 2026-07-01 or 01/07/2026");
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);
  });
}

for (const theme of THEMES) {
  test(`on a phone each row is a card in one column (${theme})`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await useTheme(page, theme);
    await open(page, [{ body: answer(good(), "c1") }, { body: answer(bad()) }]);
    const sideways = () => page.evaluate(() => [document.documentElement, ...Array.from(document.querySelectorAll("main, main .card"))]
      .filter((el) => el.scrollWidth > el.clientWidth).map((el) => el.tagName));
    expect(await sideways()).toEqual([]);

    await pick(page);
    await expect(line(page, 2)).toContainText("Row 2");
    for (const label of ["Product", "Situation", "Dates and price"]) {
      await expect(line(page, 2).getByText(label, { exact: true })).toBeVisible();
    }
    // One under the other, all starting at the same edge.
    const cells = await line(page, 2).locator("th, td").evaluateAll((all) =>
      all.map((cell) => cell.getBoundingClientRect()).map((box) => ({ x: box.x, top: box.top, bottom: box.bottom })));
    expect(new Set(cells.map((cell) => cell.x)).size).toBe(1);
    cells.slice(1).forEach((cell, i) => expect(cell.top).toBeGreaterThanOrEqual(cells[i]!.bottom));
    // Still a table to a screen reader.
    await expect(page.getByRole("table", { name: "Check before importing" }).getByRole("row")).toHaveCount(5);
    await expect(page.getByRole("columnheader", { name: "Result" })).toHaveCount(1);
    expect(await sideways()).toEqual([]);
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);

    await pick(page);
    await expect(page.getByTestId("errors-banner")).toBeVisible();
    await expect(line(page, 7)).toContainText("Unknown product");
    expect(await sideways()).toEqual([]);
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);
  });
}

test("an officer is told which rows wait for a manager", async ({ page }) => {
  await open(page, [{ body: answer([row(2), cloud(3, "waits_for_manager")]) }], sessionFor("agent"));
  await pick(page);
  await expect(page.getByTestId("managers-note")).toContainText("1 row waits for a manager");
  await expect(line(page, 3)).toContainText("Waits for a manager");
});

test("a file that cannot be read says why, and a choice out of date is asked again", async ({ page }) => {
  const sent = await open(page, [
    { status: 422, body: { detail: "This is not an Excel file (.xlsx)." } },
    { body: answer(good(), "c1") },
    { status: 409, body: { detail: "choices out of date" } },
    { body: answer(good(), "c1") },
  ]);
  await pick(page, 6 * 1024 * 1024);
  await expect(page.getByRole("alert")).toHaveText("The file is larger than 5 MB.");
  expect(sent).toHaveLength(0);
  await pick(page);
  await expect(page.getByRole("alert")).toHaveText("This is not an Excel file (.xlsx).");
  await expect(page.getByRole("button", { name: "Choose file" })).toBeVisible();
  await pick(page);
  await page.getByRole("radio", { name: /^New client/ }).check();
  await expect(page.getByRole("alert")).toContainText("your choices were reset");
  // The message is shown before the next request is certain to have arrived here.
  await expect.poll(() => sent[3]?.choices).toEqual({});
  await expect(page.getByRole("radio", { name: /^Use/ })).toBeChecked();
});

/** Holds each answer of the preview until it is let go; counts the checks sent. */
async function held(page: Page) {
  const state = { sent: 0, answers: [] as ((status: number, body: unknown) => Promise<void>)[] };
  await page.route("**/api/session", (route) => route.fulfill({ json: sessionFor("manager") }));
  await page.route("**/api/contracts/import/preview", (route) => {
    state.sent += 1;
    // A request the page has given up can no longer be answered.
    state.answers.push((status, body) => route.fulfill({ status, json: body }).catch(() => {}));
  });
  await page.goto("/contracts/import");
  await page.getByTestId("account-button").waitFor();
  return state;
}

const leave = (page: Page) => page.getByRole("link", { name: "Dashboard" }).click();

test("while a choice is checked, the earlier result is not shown; a stale choice is reset", async ({ page }) => {
  const state = await held(page);
  await pick(page);
  await expect.poll(() => state.sent).toBe(1);
  await state.answers[0]!(200, answer(good(), "c1"));
  await expect(line(page, 2)).toBeVisible();
  await page.getByRole("radio", { name: /^New client/ }).check();
  await expect.poll(() => state.sent).toBe(2);
  await expect(page.getByText("Checking your file")).toBeVisible();
  await expect(page.locator("tbody tr")).toHaveCount(0);
  await expect(page.getByText("rows are new")).toHaveCount(0);
  await state.answers[1]!(409, { detail: "choices out of date" });
  await expect.poll(() => state.sent).toBe(3);
  await state.answers[2]!(200, answer(good()));
  await expect(page.getByRole("alert")).toContainText("your choices were reset");
  await expect(page.getByRole("radio")).toHaveCount(0);
  await expect(line(page, 2)).toBeVisible();
});

test("leaving the page while a choice is checked sends nothing more", async ({ page }) => {
  const state = await held(page);
  await pick(page);
  await expect.poll(() => state.sent).toBe(1);
  await state.answers[0]!(200, answer(good(), "c1"));
  await page.getByRole("radio", { name: /^New client/ }).check();
  await expect.poll(() => state.sent).toBe(2);
  const given = page.waitForEvent("requestfailed");
  await leave(page);
  await given;
  await state.answers[1]!(409, { detail: "choices out of date" });
  await page.waitForTimeout(300);
  expect(state.sent).toBe(2);
});

test("leaving the page while the file is read sends nothing", async ({ page }) => {
  await page.addInitScript(() => {
    const read = FileReader.prototype.readAsDataURL;
    FileReader.prototype.readAsDataURL = function (blob: Blob) {
      window.addEventListener("read-now", () => read.call(this, blob), { once: true });
    };
  });
  const state = await held(page);
  await pick(page);
  await leave(page);
  await expect(page.getByTestId("import-file")).toHaveCount(0);
  await page.evaluate(() => window.dispatchEvent(new Event("read-now")));
  await page.waitForTimeout(300);
  expect(state.sent).toBe(0);
});

test("the destination, the grace day and clients of one name are told apart", async ({ page }) => {
  const body = answer([
    row(2, { file_client: "Old Name Hospital", file_site: "East wing" }),
    row(3, { situation: "Expired, in grace", situation_key: "grace", grace_end_date: "2027-07-30", status: "error",
      problems: [{ column: "Client", message: "More than one client fits the name Twin. Choose one on this page" }] }),
  ]);
  const twin = (id: string, sites: string[]) =>
    ({ id, name: "Twin", city: "Cairo", code: id, added: "2026-03-03", sites });
  body.choices = [{ key: "twin", name: "Twin", rows: [3], chosen: null,
    options: [twin("aaaa1111", ["Main site"]), twin("bbbb2222", [])] }];
  await open(page, [{ body }]);
  await pick(page);
  await expect(page.getByText("Choose which client is meant below.")).toBeVisible();
  await expect(page.getByText("More than one client is called “Twin”. Choose one.")).toBeVisible();
  await expect(page.getByRole("radio", { name: /added 3 Mar 2026 · sites: Main site · ID aaaa1111/ })).toBeVisible();
  await expect(page.getByRole("radio", { name: /ID bbbb2222/ })).toBeVisible();
  await expect(line(page, 3)).toContainText("Grace through 30 Jul 2027");
});

test("a row saved elsewhere than the file says shows both", async ({ page }) => {
  await open(page, [{ body: answer([row(2, { client: "Right Hospital", file_client: "Old Name Hospital",
    file_site: "East wing" })]) }]);
  await pick(page);
  await expect(line(page, 2)).toContainText("Right Hospital");
  await expect(line(page, 2)).toContainText(/In the file: Old Name Hospital\s*\/\s*East wing/);
});

const saved: components["schemas"]["ImportAnswer"] = {
  imported: 5, covered: 2, waiting_for_manager: 2, not_covered_yet: 1, not_covered_clients: ["Example Hospital"],
  already_here: 1, changed: 0, contracts_created: 2, without_contract: 3,
};

/** `open` with the save answered too: one reply for each press; a null reply is a lost connection. */
async function saving(page: Page, previews: { status?: number; body: unknown }[],
  replies: ({ status: number; body: unknown } | null)[]) {
  const sent: { id: string; seen: string }[] = [];
  await page.route("**/api/contracts/import", (route) => {
    sent.push(route.request().postDataJSON());
    const reply = replies[Math.min(sent.length, replies.length) - 1];
    return reply ? route.fulfill({ status: reply.status, json: reply.body }) : route.abort();
  });
  const checked = await open(page, previews);
  await pick(page);
  return { sent, checked };
}

for (const theme of THEMES) {
  test(`import saves every row and says what was saved (${theme})`, async ({ page }) => {
    await useTheme(page, theme);
    const { sent } = await saving(page, [{ body: answer(good()) }], [{ status: 200, body: saved }]);
    await page.getByRole("button", { name: "Import 2 rows" }).click();
    const done = page.getByTestId("import-done");
    await expect(done).toContainText("5 rows imported");
    await expect(done).toContainText("2 rows are covered. 2 wait for a manager. " +
      "1 imported row does not provide cover today. 1 was already here. No invoice or payment was created.");
    await expect(page.getByRole("link", { name: "Open contracts" })).toBeVisible();
    await expect(page.getByRole("listitem").filter({ hasText: "contracts created" })).toContainText("2");
    await expect(page.getByRole("listitem").filter({ hasText: "waiting" })).toContainText("for a manager");
    await expect(page.locator("tbody tr")).toHaveCount(0);
    expect(sent).toHaveLength(1);
    expect(sent[0]!.seen).toBe("0".repeat(64));
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);

    await page.setViewportSize({ width: 390, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  });

  test(`a change meanwhile saves nothing and checks the rows again (${theme})`, async ({ page }) => {
    await useTheme(page, theme);
    const { sent, checked } = await saving(page, [{ body: answer(good()) }],
      [{ status: 409, body: { detail: "check again" } }, { status: 200, body: saved }]);
    await page.getByRole("button", { name: "Import 2 rows" }).click();
    await expect(page.getByTestId("import-failed")).toContainText("Nothing was imported");
    await expect.poll(() => checked.length).toBe(2);
    await expect(line(page, 2)).toBeVisible();
    expect(await unreadable(page)).toEqual([]);
    expect(await unlike(page)).toEqual([]);
    await page.getByRole("button", { name: "Import 2 rows" }).click();
    await expect(page.getByTestId("import-done")).toBeVisible();
    await expect(page.getByTestId("import-failed")).toHaveCount(0);
    expect(sent[1]!.id).not.toBe(sent[0]!.id);
  });
}

test("after a lost answer, pressing again sends the same request", async ({ page }) => {
  const { sent, checked } = await saving(page, [{ body: answer(good()) }], [null, { status: 200, body: saved }]);
  await page.getByRole("button", { name: "Import 2 rows" }).click();
  await expect(page.getByTestId("import-failed")).toContainText("nothing is saved twice");
  await page.getByRole("button", { name: "Import 2 rows" }).click();
  await expect(page.getByTestId("import-done")).toBeVisible();
  expect(sent[1]).toEqual(sent[0]);
  expect(checked).toHaveLength(1);
});

test("who may not add clients is told so, and nothing is saved", async ({ page }) => {
  await saving(page, [{ body: answer(good()) }],
    [{ status: 403, body: { detail: "This file adds clients, which you may not do. Ask someone who can." } }]);
  await page.getByRole("button", { name: "Import 2 rows" }).click();
  await expect(page.getByTestId("import-failed")).toContainText("you may not do");
  await expect(line(page, 2)).toBeVisible();
});

test("rows with errors offer no import", async ({ page }) => {
  await saving(page, [{ body: answer(bad()) }], []);
  await expect(page.getByTestId("errors-banner")).toBeVisible();
  await expect(page.getByRole("button", { name: /^Import \d/ })).toHaveCount(0);
});

test("a row without cover today says nothing about its client or why", async ({ page }) => {
  // Two paid terms of one client, site and product: the current one covers, the future one does not yet.
  const terms = { ...saved, imported: 2, covered: 1, waiting_for_manager: 0, not_covered_yet: 1, already_here: 0 };
  await saving(page, [{ body: answer(good()) }], [{ status: 200, body: terms }]);
  await page.getByRole("button", { name: "Import 2 rows" }).click();
  await expect(page.getByTestId("import-done"))
    .toContainText("1 row is covered. 1 imported row does not provide cover today. No invoice");
  await expect(page.getByRole("listitem").filter({ hasText: "imported row does not provide cover today" }))
    .toContainText("1");
  await expect(page.getByRole("main")).not.toContainText(/Example Hospital|not covered yet|waiting|for invoice/);
});
