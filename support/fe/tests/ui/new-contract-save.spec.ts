// The new contract form, prices to saving (CON-1d), from the contract list. The API is answered here; made-up data only.
import { expect, test, type Page, type Route } from "@playwright/test";

import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor } from "./roles";

const CLIENT = "00000000-0000-4000-8000-000000000301";
const SAVED = "00000000-0000-4000-8000-000000000401";
const site = (id: string, name: string) =>
  ({ id, name, city: null, address: null, note: null, time_zone: "Africa/Cairo", version: 1 });
const line = (site_id: string, product_id: string, product_name: string) => ({
  id: `${site_id}-${product_id}`, site_id, product_id, product_name, distributor: null, installed_on: null,
  bought: "direct", product_archived: false, version: 1,
});
const PRODUCT = "Example PACS with Long-Term Image Archive and Teleradiology Add-on";
const PAGE = {
  id: CLIENT, name: "Example Hospital", name_ar: null, legal_name: null, tax_number: null, phone: null, city: null,
  address: null, note: null, archived_at: null, archived_by: null, moved_to: null, added_at: "2026-01-01T00:00:00Z",
  added_by: null, version: 1, contacts: [], sites: [site("main", "Main site"), site("east", "East branch")],
  products: [line("main", "pacs", PRODUCT), line("east", "list", "Example Worklist"),
             line("main", "list", "Example Worklist")],
};

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function start(page: Page, permissions = sessionFor("officer").permissions) {
  const api = { client: PAGE as object, covered: [] as object[], sent: [] as Record<string, unknown>[],
    reply: { status: 200, body: { id: SAVED } as unknown } };
  await page.route("**/api/session", (r) => json(r, { ...sessionFor("officer"), permissions }));
  await page.route("**/api/agreements/search", (r) => json(r, { total: 0, rows: [],
    counts: { proposed: 0, agreed: 0, active: 0, ended: 0, lost: 0, cancelled: 0 } }));
  await page.route("**/api/clients/search", (r) => json(r, { total: 1, exact: false, clients: [{ id: CLIENT,
    name: "Example Hospital", name_ar: null, city: null, phone: null, main_contact: null, moved_from: null,
    archived: false }] }));
  await page.route(`**/api/clients/${CLIENT}`, (r) => json(r, api.client));
  await page.route("**/api/products", (r) => json(r, { products: [] }));
  await page.route("**/api/agreements/cover?*", (r) => json(r, { covered: api.covered }));
  await page.route("**/api/agreements/owners", (r) =>
    json(r, { me: "staff-1", people: [{ id: "staff-1", name: "Mona Example" }] }));
  await page.route("**/api/agreements", (r) => {
    api.sent.push(r.request().postDataJSON());
    return json(r, api.reply.body, api.reply.status);
  });
  await page.clock.setFixedTime(new Date("2027-01-01T10:00:00Z"));
  await page.goto("/contracts/contracts");
  return api;
}

const form = (page: Page) => page.getByTestId("new-contract");
const press = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).click();

async function toPrices(page: Page, ticks = 3) {
  await press(page, "New contract");
  await page.getByTestId("client-search").fill("Example");
  await expect(page.getByRole("option", { name: /Example Hospital/ })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(form(page).getByRole("button", { name: "Change" })).toBeVisible();
  await press(page, "Next: sites and products");
  await expect(form(page).getByRole("checkbox")).toHaveCount(3);
  for (const box of (await form(page).getByRole("checkbox").all()).slice(0, ticks)) await box.check();
  await press(page, "Next: prices");
}

test("only someone who may write contracts is offered a new contract", async ({ page }) => {
  await start(page, ["contracts.client.read", "contracts.client.write", "contracts.agreement.read"]);
  await expect(page.getByRole("button", { name: "New client" })).toBeVisible();
  await expect(page.getByRole("button", { name: "New contract" })).toHaveCount(0);
});

test("one total, saved as agreed: the amounts travel as text and the contract opens", async ({ page }) => {
  const api = await start(page);
  await toPrices(page);
  await form(page).getByLabel("Total, before tax").fill("100.001");
  await press(page, "Next: dates");
  await expect(form(page).getByRole("alert")).toContainText("at most two decimals");
  for (const misread of ["12,50", "1,00,000", ",500"]) {
    await form(page).getByLabel("Total, before tax").fill(misread);
    await press(page, "Next: dates");
    await expect(form(page).getByRole("alert")).toContainText("at most two decimals");
  }
  await form(page).getByLabel("Total, before tax").fill("90,000.10");
  await press(page, "Next: dates");
  await expect(form(page).getByLabel("Cover starts")).toHaveValue("2027-01-01");
  await press(page, "Next: check");
  await expect(form(page)).toContainText("EGP 90,000.10");
  await press(page, "Save as agreed");
  await expect(page).toHaveURL(new RegExp(`/contracts/contracts/${SAVED}$`));
  expect(api.sent).toEqual([expect.objectContaining({ client_id: CLIENT, agreed: true, currency: "EGP",
    pricing: "total", total: "90000.10", billed_to_id: CLIENT, start_date: "2027-01-01", end_date: "2027-12-31",
    owner_id: null, follow_up_on: null })]);
  expect((api.sent[0]!.lines as { had: unknown }[])[0]!.had).toEqual({ id: "main-pacs", version: 1 });
  expect((api.sent[0]!.lines as { amount: unknown }[]).map((one) => one.amount)).toEqual([null, null, null]);
});

test("a split changed by hand must add up to the total", async ({ page }) => {
  const api = await start(page);
  await toPrices(page);
  await form(page).getByLabel("Total, before tax").fill("100");
  await press(page, "Show the split");
  const shares = form(page).getByRole("listitem").getByRole("textbox");
  await expect(shares.nth(2)).toHaveValue("33.34");
  await shares.first().fill("50");
  await press(page, "Next: dates");
  await expect(form(page).getByRole("alert")).toContainText("adds up to the total");
  await shares.nth(1).fill("16.66");
  await press(page, "Next: dates");
  await press(page, "Next: check");
  await press(page, "Save as agreed");
  await expect.poll(() => api.sent.length).toBe(1);
  expect((api.sent[0]!.lines as { amount: unknown }[]).map((one) => one.amount)).toEqual(["50.00", "16.66", "33.34"]);
});

test("a deal needs an owner and a date; a refusal keeps the form, and a retry keeps the id", async ({ page }) => {
  const api = await start(page);
  await toPrices(page, 1);
  await press(page, "Next: dates");
  await press(page, "Next: check");
  await expect(page.getByRole("button", { name: "Save as agreed" })).toBeDisabled();
  await press(page, "Save as a deal");
  await press(page, "Save deal");
  await expect(form(page).getByRole("alert")).toContainText("Choose the owner and the follow-up date.");
  await form(page).getByLabel("Follow up on").fill("2027-01-10");
  api.reply = { status: 500, body: {} };
  await press(page, "Save deal");
  await expect(form(page).getByRole("alert")).toContainText("it cannot be saved twice");
  api.reply = { status: 422, body: { detail: "owner cannot be chosen" } };
  await press(page, "Save deal");
  await expect(form(page).getByRole("alert")).toContainText("that person cannot be chosen");
  expect(api.sent.map((body) => [body.id, body.agreed, body.total, body.owner_id])).toEqual(
    Array(2).fill([api.sent[0]!.id, false, null, "staff-1"]));
});

test("dates on which a ticked product is covered stop the form", async ({ page }) => {
  const api = await start(page);
  await toPrices(page, 1);
  api.covered = [{ site_id: "main", product_id: "pacs", kind: "free_first_year", agreement_id: null, number: null,
    start_date: "2027-02-01", end_date: "2028-01-31" }];
  await press(page, "Next: dates");
  await expect(form(page).getByRole("alert")).toContainText("covered on these dates");
  await expect(page.getByRole("button", { name: "Next: check" })).toBeDisabled();
  api.covered = [];
  await form(page).getByLabel("Cover ends").fill("2027-01-31");
  await expect(page.getByRole("button", { name: "Next: check" })).toBeEnabled();
});

test("a product changed before saving is not sent; it has to be ticked again", async ({ page }) => {
  const api = await start(page);
  await toPrices(page, 1);
  await press(page, "Next: dates");
  await press(page, "Next: check");
  api.client = { ...PAGE, products: PAGE.products.slice(1) };
  await press(page, "Save as a deal");
  await form(page).getByLabel("Follow up on").fill("2027-01-10");
  await press(page, "Save deal");
  await expect(form(page)).toContainText("What is covered?");
  await expect(form(page)).toContainText("0 lines of cover ticked.");
  expect(api.sent).toEqual([]);
});

test("two products new to the client are told apart by their names", async ({ page }) => {
  const api = await start(page);
  api.client = { ...PAGE, products: [] };
  await page.route("**/api/products", (r) => json(r, { products: ["Viewer", "Archive"].map((name) =>
    ({ id: name, code: name, name: `Example ${name}`, is_supported: true, is_active: true })) }));
  await press(page, "New contract");
  await page.getByTestId("client-search").fill("Example");
  await expect(page.getByRole("option", { name: /Example Hospital/ })).toBeVisible();
  await page.keyboard.press("Enter");
  await press(page, "Next: sites and products");
  const boxes = form(page).getByTestId("contract-site").first().getByRole("checkbox");
  await boxes.nth(1).check();
  await boxes.nth(0).check();
  await press(page, "Next: prices");
  await press(page, "A price for each line");
  const rows = form(page).getByRole("listitem").filter({ has: page.getByRole("textbox") });
  await expect(rows).toContainText(["Example Archive", "Example Viewer"]);
  await rows.nth(0).getByRole("textbox").fill("10");
  await rows.nth(1).getByRole("textbox").fill("20");
  await press(page, "Next: dates");
  await press(page, "Next: check");
  await expect(form(page).getByTestId("check-lines").getByRole("listitem"))
    .toContainText([/Example Archive.*EGP 10/s, /Example Viewer.*EGP 20/s]);
});

test("no answer: sent again as it was; a changed product on the server: ticked again", async ({ page }) => {
  const api = await start(page);
  await toPrices(page, 1);
  await press(page, "Next: dates");
  await press(page, "Next: check");
  await press(page, "Save as a deal");
  await form(page).getByLabel("Follow up on").fill("2027-01-10");
  api.reply = { status: 500, body: {} };
  await press(page, "Save deal");
  await expect(form(page).getByRole("alert")).toContainText("it cannot be saved twice");
  // As if the first press was stored: the client reads differently now, and the same save is still sent.
  api.client = { ...PAGE, products: PAGE.products.slice(1) };
  api.reply = { status: 422, body: { detail: "client products changed" } };
  await press(page, "Save deal");
  await expect(form(page)).toContainText("What is covered?");
  await expect(form(page)).toContainText("0 lines of cover ticked.");
  expect(api.sent).toHaveLength(2);
  expect(api.sent[1]).toEqual(api.sent[0]);
});

const PDF = { name: "made-up.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4 made up") };
const saved = { id: SAVED, number: "AGR-2027-0001", version: 1, status: "agreed", client_id: CLIENT,
  client_name: "Example Hospital", billed_to_id: null, billed_to_name: null, owner_id: null, owner_name: null,
  follow_up_on: null, currency: "EGP", pricing: "total", total: null, start_date: "2027-01-01",
  end_date: "2027-12-31", cover: { state: "waiting", note: "waits_release", on: null, days: null },
  sla_policy_name: null, closed_reason: null, closed_by_name: null, closed_on: null, lines: [], history: [] };

/** To step 4 with the file answers given; returns what was uploaded. */
async function toFile(page: Page, reply: { status: number; body: unknown }) {
  const api = await start(page);
  const uploads: string[] = [];
  await page.route("**/api/agreements/*/page", (r) => json(r, saved));
  await page.route("**/api/agreements/*/files", (r) => json(r, { files: [] }));
  await page.route("**/api/agreements/*/files?*", (r) => {
    uploads.push(`${new URL(r.request().url()).pathname} ${r.request().headers()["x-file-name"]}`);
    return json(r, reply.body, reply.status);
  });
  await toPrices(page, 1);
  await form(page).getByLabel("Total, before tax").fill("100"); // "Save as agreed" needs a price
  await press(page, "Next: dates");
  return { api, uploads };
}

test("an attached file needs the tick, which is for one file, and is sent after saving", async ({ page }) => {
  const { api, uploads } = await toFile(page, { status: 200, body: { files: [] } });
  const field = form(page).locator("input[type=file]");
  const tick = form(page).getByRole("checkbox");
  await expect(tick).toBeDisabled();
  await field.setInputFiles(PDF);
  await tick.check();
  await field.setInputFiles({ ...PDF, name: "other.pdf" });
  await expect(tick).not.toBeChecked();
  await press(page, "Next: check");
  await expect(form(page).getByRole("alert")).toContainText("or remove the file");
  await tick.check();
  await press(page, "Next: check");
  await expect(form(page)).toContainText("Signed contract: other.pdf");
  await press(page, "Back");
  await expect(tick).toBeChecked();
  await press(page, "Next: check");
  expect(uploads).toEqual([]);
  await press(page, "Save as agreed");
  await expect(page).toHaveURL(new RegExp(`/contracts/contracts/${SAVED}$`));
  expect(api.sent).toHaveLength(1);
  expect(uploads).toEqual([`/api/agreements/${SAVED}/files other.pdf`]);
});

for (const [status, body, words] of [[500, {}, "the file was not added"],
  [422, { detail: "did not pass the check" }, "The file was refused"]] as const) {
  test(`saved but the file did not go up (${status}): the contract's page says so`, async ({ page }) => {
    const { api } = await toFile(page, { status, body });
    await form(page).locator("input[type=file]").setInputFiles(PDF);
    await form(page).getByRole("checkbox").check();
    await press(page, "Next: check");
    await press(page, "Save as agreed");
    await expect(page.getByTestId("signed-file").getByRole("alert")).toContainText(words);
    expect(api.sent).toHaveLength(1);
  });
}

test("the window cannot be closed while saving or uploading, so the file is not dropped", async ({ page }) => {
  // Two holds, made up front: on a slow machine a request can arrive after the next step of the test.
  let saveNow = () => {};
  let uploadNow = () => {};
  const saveHeld = new Promise<void>((done) => { saveNow = done; });
  const uploadHeld = new Promise<void>((done) => { uploadNow = done; });
  const { api, uploads } = await toFile(page, { status: 200, body: { files: [] } });
  await page.route("**/api/agreements", async (r) => {
    await saveHeld;
    await r.fallback();
  });
  await page.route("**/api/agreements/*/files?*", async (r) => {
    await uploadHeld;
    await r.fallback();
  });
  await form(page).locator("input[type=file]").setInputFiles(PDF);
  await form(page).getByRole("checkbox").check();
  await press(page, "Next: check");
  await press(page, "Save as agreed");
  const window = page.getByRole("dialog");
  const stays = async () => {
    await expect(window.getByRole("button", { name: "Cancel" })).toBeDisabled();
    await expect(window.getByRole("button", { name: "Close" })).toBeDisabled();
    for (let n = 0; n < 3; n++) await page.keyboard.press("Escape");
    await expect(window).toBeVisible();
  };
  await stays();
  saveNow();
  await expect(window).toContainText("Uploading the file");
  await stays();
  uploadNow();
  await expect(page).toHaveURL(new RegExp(`/contracts/contracts/${SAVED}$`));
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect([api.sent.length, uploads.length]).toEqual([1, 1]);
});

test("a removed file is not sent", async ({ page }) => {
  const { uploads } = await toFile(page, { status: 200, body: { files: [] } });
  await form(page).locator("input[type=file]").setInputFiles(PDF);
  await press(page, "Remove the file");
  await press(page, "Next: check");
  await press(page, "Save as agreed");
  await expect(page).toHaveURL(new RegExp(`/contracts/contracts/${SAVED}$`));
  expect(uploads).toEqual([]);
});

for (const theme of THEMES) {
  test(`${theme}: step 4 with a long file name can be read and fits a phone`, async ({ page }) => {
    await useTheme(page, theme);
    await toFile(page, { status: 200, body: { files: [] } });
    await page.setViewportSize({ width: 390, height: 844 });
    await form(page).locator("input[type=file]").setInputFiles({ ...PDF, name: `${"Example-contract-".repeat(8)}.pdf` });
    await form(page).getByRole("checkbox").scrollIntoViewIfNeeded();
    expect(await unreadable(page)).toEqual([]);
    const body = page.locator("dialog[open] .dialog-body").first();
    expect(await body.evaluate((el) => el.scrollWidth - el.clientWidth)).toBe(0);
    await page.screenshot({ path: `/tmp/m5a-new-${theme}.png` });
  });
}

for (const theme of THEMES) {
  for (const width of [390, 1280]) {
    test(`${theme}, ${width}px: prices, dates and check can be read and fit`, async ({ page }) => {
      await useTheme(page, theme);
      await start(page);
      await toPrices(page); // the button is in the list's toolbar, which a phone does not show
      await page.setViewportSize({ width, height: 844 });
      await form(page).getByLabel("Total, before tax").fill("999999999999.99");
      await press(page, "Show the split");
      for (const [step, shot] of [["Next: dates", "prices"], ["Next: check", "dates"], ["", "check"]] as const) {
        expect(await unreadable(page)).toEqual([]);
        const body = page.locator("dialog[open] .dialog-body").first();
        expect(await body.evaluate((el) => el.scrollWidth - el.clientWidth)).toBe(0);
        await page.screenshot({ path: `/tmp/m5b-save-${shot}-${theme}-${width}.png` });
        if (step) await press(page, step);
      }
    });
  }
}
