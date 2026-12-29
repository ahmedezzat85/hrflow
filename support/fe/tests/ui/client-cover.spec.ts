// Cover on the client page (CON-3b) in a real browser. The API is answered here with made-up data.
import { expect, test, type Page } from "@playwright/test";

import { answerCover, coverOf } from "./cover-mock";
import { unlike } from "./look";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor } from "./roles";

const ID = "00000000-0000-4000-8000-000000000001";

type Why = [product: string, result: string, reason: string, kind: string | null, extra: Record<string, string>, label: string, detail: string];
const CASES: Why[] = [
  ["Annual", "covered", "active", "annual", { agreement_number: "CT-2026-001", covered_until: "2027-06-30" }, "Covered", "contract CT-2026-001 until 30 June 2027"],
  ["Cloud", "covered", "active", "cloud", {}, "Covered", "cloud subscription, no end date"],
  ["Free", "covered", "active", "free", { covered_until: "2027-03-01" }, "Covered", "free, by our decision, until 1 March 2027"],
  ["First year", "covered", "active", "free_first_year", { covered_until: "2027-04-01" }, "Covered", "free first year until 1 April 2027"],
  ["Grace", "covered", "active", "grace", { covered_until: "2027-01-20" }, "Covered", "grace until 20 January 2027"],
  ["Waiting", "to_confirm", "to_confirm", "cloud", {}, "To confirm", "cloud subscription; work can start"],
  ["Release", "not_covered", "waits_release", "annual", { agreement_number: "CT-2027-002" }, "Not covered yet", "contract CT-2027-002 agreed, waits for release"],
  ["Manager", "not_covered", "waits_manager", "free", {}, "Not covered yet", "free, by our decision waits for a manager"],
  ["Ahead", "not_covered", "not_yet_covered", "free", { starts_on: "2027-02-01" }, "Not covered", "free, by our decision covers from 1 February 2027"],
  ["Later", "not_covered", "starts_later", "annual", { agreement_number: "CT-2027-003", starts_on: "2027-02-01" }, "Starts later", "from 1 February 2027, contract CT-2027-003"],
  ["Ended", "not_covered", "ended", "annual", { agreement_number: "CT-2025-004", ended_on: "2026-06-30" }, "Not covered", "contract CT-2025-004 ended on 30 June 2026"],
  ["Lapsed", "not_covered", "never_started", "grace", { ended_on: "2026-06-30" }, "Not covered", "grace was never released and ended on 30 June 2026"],
  ["Refused", "not_covered", "refused", "cloud", { refused_on: "2026-12-01" }, "Not covered", "cloud subscription refused on 1 December 2026"],
  ["Nothing", "not_covered", "no_cover", null, {}, "Not covered", "no cover yet"],
  ["Old", "not_covered", "free_year_over", "free_first_year", {}, "Not covered", "never had a contract; the free first year is over"],
  ["Install", "not_covered", "installation_chargeable", "cloud", {}, "Not covered", "new installations are charged, also under cloud subscription"],
];
const LONG = "RadView Example Enterprise Archive with Long-Term Image Storage and Teleradiology Add-on";

const line = (id: string, product_name: string, site_id = "s1") => ({ id, site_id, product_id: id, product_name,
  product_archived: false, bought: "direct", distributor: null as object | null, installed_on: null as string | null, version: 1 });
const answerFor = (id: string, one: Why) => ({ line_id: id, result: one[1], reason_code: one[2], kind: one[3], agreement_number: null,
  covered_until: null, starts_on: null, ended_on: null, refused_on: null, ...one[4] });
const contract = (number: string, status: string, sites = ["Main site"]) =>
  ({ id: number, number, start_date: "2026-07-01", end_date: "2027-06-30", status, sites,
    never_released_on: null as string | null });

async function answer(page: Page, cases: Why[] = CASES, options: { contracts?: ReturnType<typeof contract>[]; billed?: string[] } = {}) {
  const lines = cases.map((one, i) => line(`l${i}`, one[0], i % 2 ? "s2" : "s1"));
  if (lines.length > 1) {
    Object.assign(lines[0]!, { installed_on: "2026-03-14", bought: "distributor", distributor: { id: "d1", name: "Atlas Example Trade", city: "Giza", archived: false } });
    lines[1]!.installed_on = "2024-03-12";
  }
  const client = {
    id: ID, name: "River Example Clinic", name_ar: "عيادة النهر التجريبية", legal_name: null, tax_number: null, address: null, city: "Giza",
    phone: "+20 100 000 0001", note: null, archived_at: null, archived_by: null, added_at: "2027-01-04T08:12:00Z", added_by: "Omar Example", version: 1,
    sites: [["s1", "Main site"], ["s2", "East wing"]].map(([id, name]) => ({ id, name, city: "Giza", address: null, time_zone: "Africa/Cairo", note: null, version: 1 })),
    contacts: [{ id: "c1", name: "د. منى المثال", job_title: null, phone: null, email: null, is_main: true, site_id: null, site: null, version: 1 }],
    products: lines,
  };
  const state = {
    client,
    cover: { day: "2027-01-05", lines: cases.map((one, i) => answerFor(`l${i}`, one)),
      contracts: options.contracts ?? [contract("CT-2026-001", "active", ["East wing", "Main site"]), contract("CT-2027-002", "agreed"),
        contract("CT-2025-004", "ended"), contract("CT-2025-005", "cancelled")],
      billed_to: options.billed ?? ["Atlas Example Trade"] },
    failing: false,
  };
  await page.route("**/api/session", (r) => r.fulfill({ json: sessionFor("agent") }));
  await page.route("**/api/products", (r) => r.fulfill({ json: { products: [] } }));
  await page.route(`**/api/clients/${ID}**`, (r) => {
    const path = new URL(r.request().url()).pathname;
    if (path.endsWith("/opened")) return r.fulfill({ status: 204 });
    if (path.endsWith("/archive")) state.client.products = state.client.products.filter((l) => !path.includes(`/${l.id}/`));
    return r.fulfill({ json: state.client });
  });
  await answerCover(page, () => state.cover);
  await page.route("**/api/contracts/clients/*/cover", (r) => (state.failing ? r.fulfill({ status: 500, json: {} }) : r.fallback()));
  return state;
}

const open = async (page: Page, app = "contracts") => {
  await page.goto(`/${app}/clients/${ID}`);
  await expect(page.getByTestId("client-page")).toBeVisible();
};
const row = (page: Page, product: string) => page.getByTestId("client-products").locator("tbody tr")
  .filter({ has: page.getByRole("rowheader", { name: new RegExp(`^${product} `) }) });
const tab = (page: Page, name: string) => page.getByRole("group", { name: "Show products" }).getByRole("button", { name: new RegExp(`^${name} \\d+$`) });
const names = (page: Page) => page.getByTestId("client-products").locator("tbody th > bdi");

test("each line says its cover today and why", async ({ page }) => {
  await answer(page);
  await open(page);
  for (const [product, , , , , label, detail] of CASES) {
    const cell = row(page, product).getByRole("cell").first();
    await expect(cell, product).toHaveText(`${label}${detail}`);
  }
  await expect(row(page, "Annual")).toContainText("Bought through Atlas Example Trade · installed 14 March 2026");
  await expect(row(page, "Cloud")).toContainText("Direct from us · installed 12 March 2024");
  await expect(row(page, "Free")).toContainText("Direct from us · installation date not set");
});

test("the head, who is billed and the tabs", async ({ page }) => {
  await answer(page);
  await open(page);
  await expect(page.getByTestId("client-page")).toContainText("Giza · Contact: د. منى المثال · +20 100 000 0001");
  await expect(page.getByTestId("client-facts")).toContainText("Contracts billed toAtlas Example Trade");
  await expect(page.getByTestId("client-facts")).toContainText("First installedMarch 2024");
  await expect(page.getByText("Cover on 5 January 2027", { exact: true })).toBeVisible();
  await expect(tab(page, "All")).toHaveText("All 16");
  await expect(tab(page, "Not covered")).toHaveText("Not covered 10");
  await expect(tab(page, "To confirm")).toHaveText("To confirm 1");
  await expect(tab(page, "Covered")).toHaveText("Covered 5");
  await tab(page, "To confirm").click();
  await expect(tab(page, "To confirm")).toHaveAttribute("aria-pressed", "true");
  await expect(names(page)).toHaveText(["Waiting"]);
  // Only the site with something to show stays.
  await expect(page.getByRole("region", { name: "Main site", exact: true })).toHaveCount(0);
  await expect(page.getByRole("region", { name: "East wing", exact: true })).toHaveCount(1);
  await tab(page, "Covered").click();
  await expect(names(page)).toHaveCount(5);
  await tab(page, "All").click();
  await expect(names(page)).toHaveCount(16);
});

test("a tab with nothing says so, and a changed line shows all again with its cover read again", async ({ page }) => {
  const state = await answer(page, [CASES[0]!, CASES[13]!]);
  await open(page);
  await tab(page, "To confirm").click();
  await expect(page.getByTestId("client-page")).toContainText("No product matches.");
  await tab(page, "Not covered").click();
  state.cover.lines = [answerFor("l0", CASES[5]!)];
  await page.getByRole("button", { name: "Archive Nothing", exact: true }).click();
  await page.getByRole("button", { name: "Archive line", exact: true }).click();
  await expect(tab(page, "All")).toHaveAttribute("aria-pressed", "true");
  await expect(row(page, "Annual")).toContainText("To confirm");
});

test("contracts and history", async ({ page }) => {
  await answer(page);
  await open(page);
  const table = page.getByTestId("client-contracts");
  await expect(table.getByRole("heading")).toHaveText("Contracts and history");
  await expect(table.getByRole("columnheader")).toHaveText(["Contract", "Period", "Sites", "Status"]);
  await expect(table.locator("tbody tr")).toHaveCount(4);
  await expect(table.locator("tbody tr").first()).toContainText("CT-2026-001");
  await expect(table.locator("tbody tr").first()).toContainText("1 Jul 2026 to 30 Jun 2027");
  await expect(table.locator("tbody tr").first()).toContainText("East wing, Main site");
  await expect(table.locator(".pill")).toHaveText(["Active", "Agreed", "Ended", "Cancelled"]);
});

test("a contract number opens the contract", async ({ page }) => {
  await answer(page);
  await open(page);
  const link = page.getByTestId("client-contracts").getByRole("link", { name: "CT-2026-001", exact: true });
  await expect(link).toHaveAttribute("href", /^\/contracts\/contracts\/[^/]+$/);
  const to = await link.getAttribute("href");
  await link.click();
  await expect(page).toHaveURL(new RegExp(`${to}$`));
});

test("in Support Desk, which has no contract page, the number is plain text", async ({ page }) => {
  await answer(page);
  await open(page, "desk");
  const table = page.getByTestId("client-contracts");
  await expect(table).toContainText("CT-2026-001");
  await expect(table.getByRole("link")).toHaveCount(0);
});

test("an agreed contract whose dates passed says it was never released", async ({ page }) => {
  await answer(page, [CASES[0]!], { contracts: [{ ...contract("CT-2025-006", "agreed"), never_released_on: "2026-06-30" }] });
  await open(page);
  await expect(page.getByTestId("client-contracts").locator("tbody tr")).toContainText("Agreednever released, ended on 30 June 2026");
});

test("sites on different days: no single date is named", async ({ page }) => {
  const state = await answer(page);
  Object.assign(state.cover, { day: null });
  await open(page);
  await expect(tab(page, "All")).toBeVisible();
  await expect(page.getByText(/cover on \d/i)).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 900 });
  await expect(page.getByText(/cover on \d/i)).toHaveCount(0);
});

test("without the right to read contracts, the server sends no number and the line says annual contract", async ({ page }) => {
  const state = await answer(page, [CASES[0]!], { contracts: [], billed: [] });
  state.cover.lines = [{ ...answerFor("l0", CASES[0]!), agreement_number: null }];
  await open(page, "desk");
  await expect(row(page, "Annual")).toContainText("annual contract until 30 June 2027");
});

test("a changed site reads the cover again and shows no old answer meanwhile", async ({ page }) => {
  const state = await answer(page, [CASES[0]!]);
  await open(page);
  await expect(row(page, "Annual")).toContainText("Covered");
  let release!: () => void;
  const held = new Promise<void>((done) => (release = done));
  await page.route("**/api/contracts/clients/*/cover", async (r) => {
    await held;
    await r.fallback();
  });
  // Only the site changes: its version does, and no product line.
  await page.route(`**/api/clients/${ID}/sites/s2`, (r) => {
    state.client.sites[1]!.version = 2;
    state.client.sites[1]!.name = "West wing";
    return r.fulfill({ json: state.client });
  });
  state.cover.lines = [answerFor("l0", CASES[13]!)];
  await page.getByRole("button", { name: "Edit East wing", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Save", exact: true }).click();
  await expect(row(page, "Annual")).toContainText("Reading cover…");
  await expect(row(page, "Annual")).not.toContainText("Covered");
  release();
  await expect(row(page, "Annual")).toContainText("no cover yet");
});

test("in Support Desk: cover is shown, without who is billed", async ({ page }) => {
  await answer(page);
  await open(page, "desk");
  await expect(row(page, "Annual")).toContainText("contract CT-2026-001 until 30 June 2027");
  await expect(page.getByTestId("client-facts")).toContainText("First installed");
  await expect(page.getByTestId("client-facts")).not.toContainText("billed to");
});

test("no contracts and no installation date: neither box is there", async ({ page }) => {
  await answer(page, [CASES[13]!], { contracts: [], billed: [] });
  await open(page);
  await expect(row(page, "Nothing")).toContainText("no cover yet");
  await expect(page.getByTestId("client-facts")).toHaveCount(0);
  await expect(page.getByTestId("client-contracts")).toHaveCount(0);
});

test("cover that cannot be read is said, and can be tried again", async ({ page }) => {
  const state = await answer(page);
  state.failing = true;
  await open(page);
  await expect(page.getByRole("alert")).toContainText("Cover could not be read.");
  await expect(row(page, "Annual")).toContainText("Cover could not be read.");
  await expect(page.getByRole("group", { name: "Show products" })).toHaveCount(0);
  state.failing = false;
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(row(page, "Annual")).toContainText("Covered");
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("a product changed between the two reads: both are read again, and no answer is put on the wrong product", async ({ page }) => {
  const state = await answer(page, [CASES[5]!]);
  const before = coverOf(state.client); // the answer was made of the line as it was
  const wrong = { ...state.cover, of: { ...before, lines: before.lines.map((one) => ({ ...one, version: 2, product_id: "other" })) },
    lines: [answerFor("l0", CASES[1]!)] };
  let covers = 0;
  let pages = 0;
  page.on("request", (r) => {
    if (r.method() === "GET" && new URL(r.url()).pathname === `/api/clients/${ID}`) pages++;
  });
  await page.route("**/api/contracts/clients/*/cover", (r) => (++covers === 1 ? r.fulfill({ json: wrong }) : r.fallback()));
  await open(page);
  await expect(row(page, "Waiting")).toContainText("cloud subscription; work can start");
  expect([pages, covers]).toEqual([2, 2]);
});

test("cover that never matches the page is said, after a few tries", async ({ page }) => {
  const state = await answer(page, [CASES[0]!]);
  Object.assign(state.cover, { of: { ...coverOf(state.client), client_version: 9 } });
  let covers = 0;
  page.on("request", (r) => (covers += r.url().endsWith("/cover") ? 1 : 0));
  await open(page);
  await expect(page.getByRole("alert")).toContainText("Cover could not be read.");
  await expect(row(page, "Annual")).not.toContainText("Covered");
  expect(covers).toBe(3);
  delete (state.cover as { of?: unknown }).of;
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(row(page, "Annual")).toContainText("Covered");
});

test("newer versions at every read do not start the tries anew", async ({ page }) => {
  const state = await answer(page, [CASES[0]!]);
  let pages = 0;
  let covers = 0;
  await page.route(`**/api/clients/${ID}`, (r) => {
    state.client.products[0]!.version = ++pages; // every read of the page finds it saved again
    return r.fulfill({ json: state.client });
  });
  await page.route("**/api/contracts/clients/*/cover", (r) => {
    covers++;
    Object.assign(state.cover, { of: { ...coverOf(state.client), client_version: 9 } });
    return r.fallback();
  });
  await open(page);
  await expect(page.getByRole("alert")).toContainText("Cover could not be read.");
  await page.waitForLoadState("networkidle");
  expect([pages, covers]).toEqual([3, 3]);
});

test("on a phone, who is billed and the first installation are one under the other", async ({ page }) => {
  await answer(page, [CASES[0]!, CASES[1]!], { billed: ["Atlas"] });
  for (const width of [390, 420]) {
    await page.setViewportSize({ width, height: 900 });
    await open(page);
    const boxes = page.getByTestId("client-facts").locator(":scope > div");
    await expect(boxes).toHaveCount(2);
    const [billed, installed] = [(await boxes.nth(0).boundingBox())!, (await boxes.nth(1).boundingBox())!];
    expect(installed.y, `${width}`).toBeGreaterThanOrEqual(billed.y + billed.height);
  }
});

test("on a phone, someone who only reads finds the client's phone number", async ({ page }) => {
  await answer(page);
  await page.route("**/api/session", (r) => r.fulfill({ json: sessionFor("agent") }));
  await page.setViewportSize({ width: 390, height: 900 });
  for (const app of ["contracts", "desk"]) {
    await open(page, app);
    await expect(page.getByTestId("client-page").getByText("+20 100 000 0001").filter({ visible: true })).toHaveCount(1);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(page.getByTestId("client-page").getByText("+20 100 000 0001").filter({ visible: true })).toHaveCount(1);
});

test.describe("readable", () => {
  for (const theme of THEMES) {
    for (const width of [1440, 390]) {
      test(`${theme}, ${width} wide`, async ({ page }) => {
        await useTheme(page, theme);
        await page.setViewportSize({ width, height: 900 });
        const state = await answer(page);
        state.client.products[0]!.product_name = LONG;
        await open(page);
        await expect(page.getByTestId("client-contracts")).toBeVisible();
        expect(await unreadable(page)).toEqual([]);
        expect(await unlike(page)).toEqual([]);
        expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
        if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/con3b-${theme}-${width}.png`, fullPage: true });
      });
    }
  }
});
