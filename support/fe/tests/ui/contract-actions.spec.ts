// Moving a deal on from its page (CON-1c) in a real browser. The API is answered here with made-up contracts.
import { expect, test, type Page, type Route } from "@playwright/test";

import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor } from "./roles";

const ID = "00000000-0000-4000-8000-000000000201";
const cover = (state: string, note: string) => ({ state, note, on: null, days: null });
const line = (n: number, site: string, product: string) => ({
  id: `line-${n}`, site_id: `site-${site}`, site_name: site, product_id: `product-${n}`, product_name: product,
  start_date: "2027-01-01", end_date: "2027-12-31", amount: null, cover: cover("none", "proposed"),
});
const DEAL = {
  id: ID, number: "AGR-2026-0311", version: 2, status: "proposed", client_id: "client-1",
  client_name: "Example Hospital", billed_to_id: "client-1" as string | null,
  billed_to_name: "Example Hospital" as string | null, owner_id: "staff-1" as string | null,
  owner_name: "Dina Example" as string | null, follow_up_on: "2027-01-06" as string | null, currency: "EGP",
  pricing: "total", total: "120000.00" as string | null, start_date: "2027-01-01", end_date: "2027-12-31",
  cover: cover("none", "proposed"), sla_policy_name: null, closed_reason: null, closed_by_name: null, closed_on: null,
  lines: [line(1, "Main branch", "Example PACS"), line(2, "East branch", "Example Worklist")],
  history: [{ on: "2026-12-02", kind: "deal_saved", by: null }],
};
const OWNERS = { me: "staff-2", people: [{ id: "staff-1", name: "Dina Example" }, { id: "staff-2", name: "Mona Example" }] };

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

/** `contract` is what the page reads now; a save records its body, answers `reply` and leaves `after` behind. */
async function open(page: Page, contract: object = DEAL, permissions = sessionFor("officer").permissions) {
  const api = { contract, after: null as object | null, reply: { status: 200, body: {} as unknown },
    sent: [] as [string, unknown][], failPage: false };
  await page.route("**/api/session", (r) => json(r, { ...sessionFor("officer"), permissions }));
  await page.route("**/api/agreements/owners", (r) => json(r, OWNERS));
  for (const step of ["agree", "lost", "back-to-proposed", "follow-up"]) {
    await page.route(`**/api/agreements/*/${step}`, (r) => {
      api.sent.push([step, r.request().postDataJSON()]);
      if (api.after) api.contract = api.after;
      return json(r, api.reply.body, api.reply.status);
    });
  }
  await page.route("**/api/agreements/*/files", (r) => r.fulfill({ json: { files: [] } }));
  await page.route("**/api/agreements/*/page", (r) =>
    api.failPage ? json(r, {}, 500) : json(r, api.contract));
  await page.goto(`/contracts/contracts/${ID}`);
  await expect(main(page)).toBeVisible();
  return api;
}

const main = (page: Page) => page.getByTestId("contract-page");
const actions = (page: Page) => page.getByTestId("deal-actions").getByRole("button");
const dialog = (page: Page) => page.locator("dialog[open]");
const press = (page: Page, name: string) => dialog(page).getByRole("button", { name, exact: true }).click();
const start = (page: Page, name: string) =>
  page.getByTestId("deal-actions").getByRole("button", { name }).click();

test("what can be done depends on the status and on the right to write contracts", async ({ page }) => {
  const api = await open(page);
  await expect(actions(page)).toHaveText(["Mark as lost", "Edit deal", "Mark as agreed"]);
  for (const [status, names] of [["agreed", ["Back to proposed"]], ["active", []], ["lost", []]] as const) {
    api.contract = { ...DEAL, status };
    await page.reload();
    await expect(main(page)).toBeVisible();
    await expect(actions(page)).toHaveText([...names]);
  }
  await page.unrouteAll();
  await open(page, DEAL, ["contracts.client.read", "contracts.agreement.read"]);
  await expect(page.getByTestId("deal-actions")).toHaveCount(0);
});

test("mark as agreed: the checklist, the version on the screen, and the page read again", async ({ page }) => {
  const api = await open(page);
  api.after = { ...DEAL, status: "agreed", version: 3 };
  await start(page, "Mark as agreed");
  await expect(dialog(page)).toContainText("2 lines");
  await expect(dialog(page)).toContainText("EGP 120,000 before tax");
  await expect(dialog(page)).toContainText("It is not covered until a manager releases it.");
  await press(page, "Mark as agreed");
  await expect(page.getByRole("status")).toContainText("Next: a manager releases it");
  await expect(actions(page)).toHaveText(["Back to proposed"]);
  expect(api.sent).toEqual([["agree", { version: 2 }]]);
});

test("a deal with things missing says which, and cannot be agreed", async ({ page }) => {
  await open(page, { ...DEAL, total: "0.00", billed_to_id: null, billed_to_name: null });
  await start(page, "Mark as agreed");
  await expect(dialog(page)).toContainText("Not ready to agree");
  await expect(dialog(page)).toContainText("A total, or a price per line");
  await expect(dialog(page)).toContainText("Who pays");
  await expect(dialog(page).getByRole("button", { name: "Mark as agreed" })).toHaveCount(0);
});

test("mark as lost needs a reason", async ({ page }) => {
  const api = await open(page);
  await start(page, "Mark as lost");
  await dialog(page).getByRole("textbox").fill("   ");
  await press(page, "Mark as lost");
  await expect(dialog(page)).toContainText("Write why it was lost.");
  expect(api.sent).toEqual([]);
  api.after = { ...DEAL, status: "lost", version: 3 };
  await dialog(page).getByRole("textbox").fill("  The made-up client waits for next year. ");
  await press(page, "Mark as lost");
  await expect(dialog(page)).toHaveCount(0);
  await expect(page.getByTestId("deal-actions")).toHaveCount(0);
  expect(api.sent).toEqual([["lost", { version: 2, reason: "The made-up client waits for next year." }]]);
});

test("back to proposed asks for an owner and a date only when the deal has none", async ({ page }) => {
  const agreed = { ...DEAL, status: "agreed" };
  const api = await open(page, agreed);
  api.after = { ...DEAL, version: 3 };
  await start(page, "Back to proposed");
  await expect(dialog(page).getByRole("combobox")).toHaveCount(0);
  await press(page, "Back to proposed");
  await expect(page.getByRole("status")).toContainText("It is a deal again.");

  api.contract = { ...agreed, follow_up_on: null };
  await page.reload();
  await start(page, "Back to proposed");
  await expect(dialog(page).getByRole("combobox")).toContainText("Mona Example");
  await press(page, "Back to proposed");
  await expect(dialog(page)).toContainText("Choose the owner and the follow-up date.");
  await dialog(page).locator("input[type=date]").fill("2027-02-01");
  await press(page, "Back to proposed");
  await expect(dialog(page)).toHaveCount(0);
  expect(api.sent).toEqual([["back-to-proposed", { version: 2 }],
    ["back-to-proposed", { version: 2, owner_id: "staff-2", follow_up_on: "2027-02-01" }]]);
});

test("someone else saved first: the window stops until the page has been looked at again", async ({ page }) => {
  const api = await open(page);
  api.after = { ...DEAL, version: 3, total: "90000.00" };
  api.reply = { status: 409, body: { detail: "changed by someone else", saved_by: "Dina Example", minutes_ago: 1 } };
  await start(page, "Mark as agreed");
  await press(page, "Mark as agreed");
  await expect(dialog(page)).toContainText("Close it, check the page, then do this again.");
  await expect(dialog(page).getByRole("button", { name: "Mark as agreed" })).toBeDisabled();
  await press(page, "Cancel");
  api.reply = { status: 200, body: {} };
  await start(page, "Mark as agreed");
  await expect(dialog(page)).toContainText("EGP 90,000 before tax");
  await press(page, "Mark as agreed");
  await expect(dialog(page)).toHaveCount(0);
  expect(api.sent.map(([, body]) => body)).toEqual([{ version: 2 }, { version: 3 }]);
});

test("a refusal is said in words, with the product that stands in the way", async ({ page }) => {
  const api = await open(page);
  api.reply = { status: 422, body: { detail: "already covered",
    clashes: [{ site_id: "site-East branch", product_id: "product-2", number: "AGR-2026-0007" }] } };
  await start(page, "Mark as agreed");
  await press(page, "Mark as agreed");
  await expect(dialog(page)).toContainText(
    "Already covered for these dates: Example Worklist at East branch, AGR-2026-0007.");
  await press(page, "Cancel");
  await page.unrouteAll();
  const back = await open(page, { ...DEAL, status: "agreed" });
  back.reply = { status: 422, body: { detail: "cover has started" } };
  await start(page, "Back to proposed");
  await press(page, "Back to proposed");
  await expect(dialog(page)).toContainText("Cover has started, so it cannot go back to proposed.");
});

test("saved but the page cannot be read again: old facts and buttons do not stay", async ({ page }) => {
  const api = await open(page);
  await start(page, "Mark as agreed");
  api.failPage = true;
  await press(page, "Mark as agreed");
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
  await expect(main(page)).toHaveCount(0);
});

test("edit deal: owner and date are saved; a clash keeps the typed values", async ({ page }) => {
  const api = await open(page);
  api.after = { ...DEAL, version: 3, follow_up_on: "2027-03-01" };
  api.reply = { status: 409, body: { detail: "changed by someone else", saved_by: "Dina Example", minutes_ago: 1 } };
  await start(page, "Edit deal");
  await dialog(page).getByRole("combobox").click();
  await page.getByRole("option", { name: "Mona Example" }).click();
  await press(page, "Save");
  await expect(dialog(page)).toContainText("Someone else changed this");
  await expect(dialog(page).getByRole("combobox")).toContainText("Mona Example");
  api.reply = { status: 200, body: {} };
  api.after = null;
  await press(page, "Save again");
  await expect(dialog(page)).toHaveCount(0);
  expect(api.sent).toEqual([
    ["follow-up", { version: 2, owner_id: "staff-2", follow_up_on: "2027-01-06" }],
    ["follow-up", { version: 3, owner_id: "staff-2", follow_up_on: "2027-03-01" }]]);
});

test("a late answer of a closed window cannot change what an open one confirms", async ({ page }) => {
  const api = await open(page);
  let answerNow = () => {};
  const held = new Promise<void>((resolve) => (answerNow = resolve));
  await page.route("**/api/agreements/*/follow-up", async (r) => {
    await held;
    api.contract = { ...DEAL, version: 3, lines: [line(9, "Main branch", "Another Example product")] };
    await json(r, { detail: "changed by someone else" }, 409);
  });
  await start(page, "Edit deal");
  await press(page, "Save");
  await press(page, "Cancel");
  await start(page, "Mark as agreed");
  answerNow();
  await expect(dialog(page)).toContainText("Close it, check the page, then do this again.");
  await expect(dialog(page).getByRole("button", { name: "Mark as agreed" })).toBeDisabled();
  expect(api.sent).toEqual([]);
});

test("a refused owner does not let the next save overwrite a date changed meanwhile", async ({ page }) => {
  const api = await open(page);
  api.after = { ...DEAL, version: 3, follow_up_on: "2027-03-01" };
  api.reply = { status: 422, body: { detail: "owner cannot be chosen" } };
  await start(page, "Edit deal");
  await press(page, "Save");
  await expect(dialog(page)).toContainText("That person cannot be chosen as owner.");
  await dialog(page).getByRole("combobox").click();
  await page.getByRole("option", { name: "Mona Example" }).click();
  api.reply = { status: 409, body: { detail: "changed by someone else" } };
  await press(page, "Save");
  await expect(dialog(page).locator("input[type=date]")).toHaveValue("2027-03-01");
  expect(api.sent.map(([, body]) => (body as { version: number }).version)).toEqual([2, 2]);
});

for (const theme of THEMES) {
  for (const width of [390, 1280]) {
    test(`${theme}, ${width}px: the windows can be read and fit, also with long names`, async ({ page }) => {
      await page.setViewportSize({ width, height: 844 });
      await useTheme(page, theme);
      const long = "Averylongnamewithoutanyspaces".repeat(3);
      await open(page, { ...DEAL, client_name: long, billed_to_name: long, follow_up_on: null,
        lines: [line(1, long, long)] });
      for (const [button, shot] of [["Mark as agreed", "agree"], ["Mark as lost", "lost"], ["Edit deal", "edit"]]) {
        await start(page, button!);
        expect(await unreadable(page)).toEqual([]);
        const spill = await dialog(page).evaluate((el) => Math.max(el.scrollWidth - el.clientWidth,
          ...Array.from(el.querySelectorAll(".dialog-body, .dialog-head")).map((one) => one.scrollWidth - one.clientWidth)));
        expect(spill).toBe(0);
        await page.screenshot({ path: `/tmp/m5b-act-${shot}-${theme}-${width}.png` });
        await page.keyboard.press("Escape");
        await expect(dialog(page)).toHaveCount(0);
      }
      await page.screenshot({ path: `/tmp/m5b-act-page-${theme}-${width}.png` });
    });
  }
}
