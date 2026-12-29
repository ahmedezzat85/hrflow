// Cloud and free cover (CON-13) in a real browser. The API is answered here with made-up data.
import { expect, test, type Page, type Request } from "@playwright/test";

import { answerCover } from "./cover-mock";
import { unlike } from "./look";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

const ID = "00000000-0000-4000-8000-000000000001";
const TODAY = "2026-12-29";

const product = (id: string, product_name: string) => ({ id, site_id: "s1", product_id: id, product_name,
  product_archived: false, bought: "direct", distributor: null, installed_on: null, version: 3 });
const answer = (line_id: string, result: string, reason_code: string, kind: string | null, covered_until: string | null = null) =>
  ({ line_id, result, reason_code, kind, agreement_number: null, covered_until, starts_on: null, ended_on: null, refused_on: null });
const direct = (id: string, kind: string, status: string, start_date: string, end_date: string | null = null) =>
  ({ id, version: 2, kind, status, start_date, end_date });
const manage = (line_id: string, in_subscription: boolean, rows: ReturnType<typeof direct>[] = []) =>
  ({ line_id, today: TODAY, in_subscription, direct: rows });

async function setUp(page: Page, role: RoleName = "manager") {
  const client = {
    id: ID, name: "River Palm Clinic", name_ar: null, legal_name: null, tax_number: null, address: null, city: "Ismailia",
    phone: "+20 100 000 0031", note: null, archived_at: null, archived_by: null, added_at: "2026-12-27T08:12:00Z", added_by: "Omar Example", version: 1,
    sites: [{ id: "s1", name: "Main site", city: "Ismailia", address: null, time_zone: "Africa/Cairo", note: null, version: 1 }],
    contacts: [], products: [product("l1", "Waiting Exchange"), product("l2", "Cloud Archive"), product("l3", "Plain Viewer"), product("l4", "Plain Bridge")],
  };
  const releaser = role === "manager";
  const state = {
    saved: [] as { method: string; path: string; body: Record<string, unknown> }[],
    reply: null as null | { status: number; json: object },
    reads: 0,
    cover: {
      day: TODAY, contracts: [], billed_to: [],
      lines: [answer("l1", "to_confirm", "to_confirm", "cloud"), answer("l2", "not_covered", "refused", "cloud"),
        answer("l3", "covered", "active", "free", "2027-03-31"), answer("l4", "not_covered", "no_cover", null)],
      manage: releaser ? [manage("l1", true, [direct("c1", "cloud", "to_confirm", "2026-12-27")]), manage("l2", true),
        manage("l3", false, [direct("c3", "free", "active", "2026-12-01", "2027-03-31")]), manage("l4", false)] : null,
    },
  };
  await page.route("**/api/session", (r) => r.fulfill({ json: sessionFor(role) }));
  await page.route("**/api/products", (r) => r.fulfill({ json: { products: [] } }));
  await page.route(`**/api/clients/${ID}**`, (r) => (r.request().url().endsWith("/opened") ? r.fulfill({ status: 204 }) : r.fulfill({ json: client })));
  await answerCover(page, () => {
    state.reads++;
    return state.cover;
  });
  await page.route("**/api/contracts/direct-cover**", (r) => {
    const request: Request = r.request();
    state.saved.push({ method: request.method(), path: new URL(request.url()).pathname.replace("/api/contracts/direct-cover", ""),
      body: request.postDataJSON() as Record<string, unknown> });
    return r.fulfill(state.reply ?? { json: { id: "c1", version: 3, line_id: "l1", kind: "cloud", status: "active", start_date: TODAY, end_date: null } });
  });
  return state;
}

const open = async (page: Page, app = "contracts") => {
  await page.goto(`/${app}/clients/${ID}`);
  await expect(page.getByTestId("client-page")).toBeVisible();
  await expect(page.getByText("Reading cover…")).toHaveCount(0);
};
const press = (page: Page, name: string) => page.getByTestId("client-products").getByRole("button", { name, exact: true }).click();
const dialog = (page: Page) => page.getByRole("dialog");
const inDialog = (page: Page, name: string) => dialog(page).getByRole("button", { name, exact: true });
const why = (page: Page) => dialog(page).getByRole("textbox", { name: /^Why\?/ });

test("confirming says which days stay without cover before it is saved", async ({ page }) => {
  const state = await setUp(page);
  await open(page);
  await expect(page.getByTestId("client-to-confirm")).toContainText("To confirm: work can start");
  await press(page, "Confirm or refuse: Waiting Exchange");
  const start = dialog(page).getByLabel(/^Subscription started/);
  await expect(start).toHaveValue("2026-12-27"); // the day work could start
  await expect(dialog(page).getByTestId("direct-next")).not.toContainText("Not covered");
  await start.fill("2027-01-10");
  await expect(dialog(page).getByTestId("direct-next"))
    .toContainText("Not covered from 27 December 2026 to 9 January 2027, although work could start then.");
  await start.fill("2026-12-20");
  await expect(dialog(page).getByTestId("direct-next")).not.toContainText("Not covered");
  await why(page).fill("Seen in the order list");
  const before = state.reads;
  await inDialog(page, "Confirm").click();
  await expect(dialog(page)).toBeHidden();
  expect(state.saved).toEqual([{ method: "POST", path: "/c1/confirm", body: { start_date: "2026-12-20", check_note: "", reason: "Seen in the order list", version: 2 } }]);
  await expect(page.getByTestId("client-said")).toContainText("ConfirmedRiver Palm Clinic is covered for this product.");
  await expect.poll(() => state.reads).toBeGreaterThan(before);
});

test("refusing from the confirm window needs a reason", async ({ page }) => {
  const state = await setUp(page);
  await open(page);
  await press(page, "Confirm or refuse: Waiting Exchange");
  await inDialog(page, "Refuse").click();
  await expect(dialog(page).getByTestId("direct-next")).toContainText("The product is not covered from now.");
  await why(page).fill("   ");
  await inDialog(page, "Refuse").click();
  await expect(dialog(page).getByRole("alert")).toContainText("Write why.");
  expect(state.saved).toEqual([]);
  await why(page).fill("No order");
  await inDialog(page, "Refuse").click();
  await expect(page.getByTestId("client-said")).toContainText("Refused");
  expect(state.saved[0]).toEqual({ method: "POST", path: "/c1/refuse", body: { reason: "No order", version: 2 } });
});

test("a subscription product is offered cloud cover, another free cover", async ({ page }) => {
  const state = await setUp(page);
  await open(page);
  await press(page, "Set cloud cover: Cloud Archive");
  await expect(dialog(page).getByLabel(/^Covered from/)).toHaveValue(TODAY);
  await why(page).fill("Paid again");
  await inDialog(page, "Set cloud cover").click();
  await expect(page.getByTestId("client-said")).toContainText("Cloud cover setCovered with no end date.");
  await press(page, "Give free cover: Plain Bridge");
  await dialog(page).getByLabel(/^Ends/).fill("2027-01-31");
  await why(page).fill("During the upgrade");
  await inDialog(page, "Give free cover").click();
  await expect(page.getByTestId("client-said")).toContainText("Free cover givenCovered until 31 January 2027.");
  expect(state.saved.map((one) => [one.method, one.path, one.body.kind, one.body.line_id, one.body.version, one.body.end_date]))
    .toEqual([["POST", "", "cloud", "l2", 3, null], ["POST", "", "free", "l4", 3, "2027-01-31"]]);
});

test("change, and end from the same window", async ({ page }) => {
  const state = await setUp(page);
  await open(page);
  await press(page, "Change: Plain Viewer");
  await dialog(page).getByLabel(/^Ends/).fill("2027-01-15");
  await expect(dialog(page).getByTestId("direct-next")).toContainText("Not covered after 15 January 2027.");
  await why(page).fill("Shorter");
  await inDialog(page, "Save").click();
  await expect(page.getByTestId("client-said")).toContainText("SavedCovered until 15 January 2027.");
  await press(page, "Change: Plain Viewer");
  await inDialog(page, "End cover").click();
  await expect(dialog(page).getByLabel(/^Last covered day/)).toHaveValue(TODAY);
  await expect(dialog(page).getByTestId("direct-next")).toContainText("Not covered after this day.");
  await why(page).fill("Done");
  await inDialog(page, "End cover").click();
  await expect(page.getByTestId("client-said")).toContainText("Free cover ended29 December 2026 is the last covered day.");
  expect(state.saved.map((one) => [one.method, one.path])).toEqual([["PUT", "/c3"], ["POST", "/c3/end"]]);
});

test("a refusal by the server is said in the window; a change by someone else reads the page again", async ({ page }) => {
  const state = await setUp(page);
  await open(page);
  state.reply = { status: 422, json: { detail: "already covered", clashes: [] } };
  await press(page, "Give free cover: Plain Bridge");
  await why(page).fill("Because");
  await inDialog(page, "Give free cover").click();
  await expect(dialog(page).getByRole("alert")).toContainText("Another cover of this product is in those days.");
  await expect(why(page)).toHaveValue("Because");
  const before = state.reads;
  state.reply = { status: 409, json: {} };
  await inDialog(page, "Give free cover").click();
  await expect(dialog(page).getByRole("alert")).toContainText("This was changed meanwhile.");
  await expect.poll(() => state.reads).toBeGreaterThan(before);
  // The same id both times: a lost answer does not make two covers.
  expect(state.saved[0]!.body.id).toBe(state.saved[1]!.body.id);
});

test("without the right to decide there are no buttons, only who decides", async ({ page }) => {
  await setUp(page, "officer");
  await open(page);
  await expect(page.getByTestId("client-products")).toContainText("A manager decides");
  await expect(page.getByTestId("client-products").getByRole("button", { name: /Confirm|Refuse|cover|Change/ })).toHaveCount(0);
  await expect(page.locator("[data-menu='contracts-waiting']")).toHaveCount(0);
});

test("Support Desk has no cover buttons", async ({ page }) => {
  await setUp(page);
  await open(page, "desk");
  await expect(page.getByTestId("client-products").getByRole("button", { name: /Confirm|Refuse|cover|Change/ })).toHaveCount(0);
});

const waits = (id: string, client_name: string, late: number) => ({ id, version: 1, line_id: `line-${id}`, client_id: ID, client_name,
  site_name: "Main site", joined_from_site_name: null as string | null, product_name: "Waiting Exchange", bought: "distributor",
  distributor_name: "Atlas Example Trade" as string | null, added_on: "2026-12-21", start_date: "2026-12-21", added_by: "Omar Example",
  answer_by: "2026-12-30", late_working_days: late });

async function setUpList(page: Page) {
  const state = await setUp(page);
  const rows = [waits("a", "Palm Bay Imaging", 3), waits("b", "مستشفى الكوكب الأزرق التخصصي", 1), waits("c", "River Palm Clinic", 0)];
  await page.route("**/api/contracts/waiting", (r) => r.fulfill({ json: { rows } }));
  return { state, rows };
}
const rowsOf = (page: Page) => page.getByRole("table", { name: "To confirm" }).locator("tbody tr");

test("the waiting list: late ones say by how much, and an answered one leaves", async ({ page }) => {
  const { state, rows } = await setUpList(page);
  await page.goto("/contracts/waiting");
  await expect(rowsOf(page)).toHaveCount(3);
  await expect(rowsOf(page).nth(0)).toContainText("Late3 working days");
  await expect(rowsOf(page).nth(1)).toContainText("Late1 working day");
  await expect(rowsOf(page).nth(2)).toContainText("Newanswer by 30 December 2026");
  await expect(rowsOf(page).nth(0)).toContainText("Main site · bought through Atlas Example Trade");
  await rowsOf(page).nth(0).getByRole("button", { name: /^Confirm:/ }).click();
  await expect(inDialog(page, "Refuse")).toHaveCount(0);
  await dialog(page).getByLabel(/^Subscription started/).fill("2026-12-24");
  await expect(dialog(page).getByTestId("direct-next")).toContainText("Not covered from 21 December 2026 to 23 December 2026");
  await why(page).fill("Seen");
  rows.shift();
  await inDialog(page, "Confirm").click();
  await expect(rowsOf(page)).toHaveCount(2);
  await expect(page.getByRole("status")).toContainText("ConfirmedCovered from 24 December 2026.");
  await rowsOf(page).nth(0).getByRole("button", { name: /^Refuse:/ }).click();
  await why(page).fill("No order");
  rows.length = 0;
  await inDialog(page, "Refuse").click();
  await expect(page.getByText("Nothing is waiting")).toBeVisible();
  expect(state.saved.map((one) => one.path)).toEqual(["/a/confirm", "/b/refuse"]);
});

test.describe("readable", () => {
  for (const theme of THEMES) {
    for (const width of [1440, 390]) {
      test(`${theme}, ${width} wide`, async ({ page }) => {
        await useTheme(page, theme);
        await page.setViewportSize({ width, height: 900 });
        await setUpList(page);
        const check = async (name: string) => {
          expect(await unreadable(page)).toEqual([]);
          expect(await unlike(page)).toEqual([]);
          expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
          if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/con13-${name}-${theme}-${width}.png`, fullPage: name !== "window" });
        };
        await page.goto("/contracts/waiting");
        await expect(rowsOf(page)).toHaveCount(3);
        await check("list");
        await open(page);
        await check("client");
        await press(page, "Confirm or refuse: Waiting Exchange");
        await dialog(page).getByLabel(/^Subscription started/).fill("2027-01-10");
        await check("window");
      });
    }
  }
});
