// One contract's page (CON-1c) in a real browser. The API is answered here with made-up contracts.
import { expect, test, type Page, type Route } from "@playwright/test";

import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor } from "./roles";

const ID = "00000000-0000-4000-8000-000000000201";
const cover = (state: string, note: string, on: string | null = null) => ({ state, note, on, days: null });
const waiting = cover("waiting", "waits_release");
const line = (n: number, site: string, product: string, extra = {}) => ({
  id: `line-${n}`, site_id: `site-${site}`, site_name: site, product_id: `product-${n}`, product_name: product,
  start_date: "2026-12-01", end_date: "2027-11-30", amount: "20000.00" as string | null, cover: waiting, ...extra,
});
const PACS = "Example PACS with Long-Term Image Archive and Teleradiology Add-on";
const AGREED = {
  id: ID, number: "AGR-2026-0311", version: 2, status: "agreed", client_id: "client-1", client_name: "مركز المثال للأشعة",
  billed_to_id: "client-2", billed_to_name: "Example Imaging Supplies", owner_id: "staff-1",
  owner_name: "Dina Example", follow_up_on: null, currency: "EGP", pricing: "total", total: "120000.00",
  start_date: "2026-12-01", end_date: "2027-11-30", cover: waiting, sla_policy_name: "Standard",
  closed_reason: null, closed_by_name: null, closed_on: null,
  lines: [line(1, "Main branch", PACS), line(2, "Main branch", "Example Worklist Connector"),
          line(3, "East branch", PACS)],
  history: [{ on: "2026-12-20", kind: "agreed", by: "Dina Example" }, { on: "2026-12-02", kind: "deal_saved", by: null }],
};

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function answer(page: Page, contract: object = AGREED, status = 200, permissions?: string[]) {
  const session = sessionFor("officer");
  await page.route("**/api/session", (r) => json(r, { ...session, permissions: permissions ?? session.permissions }));
  await page.route("**/api/agreements/*/page", (r) => json(r, status === 200 ? contract : {}, status));
  await page.route("**/api/agreements/*/files", (r) => r.fulfill({ json: { files: [] } }));
  await page.goto(`/contracts/contracts/${ID}`);
}

const main = (page: Page) => page.getByTestId("contract-page");

test("an agreed contract: what it says today, its terms, lines by site and history", async ({ page }) => {
  await answer(page);
  for (const words of ["AGR-2026-0311", "مركز المثال للأشعة", "Agreed", "1 Dec 2026 to 30 Nov 2027",
    "Billed to Example Imaging Supplies", "Not covered yet", "Waits for a manager to release it.", "EGP 120,000",
    "Dina Example", "Standard", "3 lines", "Main branch", "East branch", "In the total"]) {
    await expect(main(page)).toContainText(words);
  }
  await expect(main(page)).not.toContainText("Follow up on");
  await expect(page.getByTestId("contract-history").locator("li")).toHaveText(
    [/20 Dec 2026\s*Marked as agreed by Dina Example/, /2 Dec 2026\s*Saved as a deal/]);
  await page.getByRole("button", { name: "Show the split" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("contract-line").first()).toContainText("EGP 20,000");
  await page.getByRole("button", { name: "Hide the split" }).click();
  await expect(page.getByTestId("contract-line").first()).toContainText("In the total");
});

test("a deal with one date and no payer shows that date, not that it has none", async ({ page }) => {
  await answer(page, { ...AGREED, status: "proposed", billed_to_id: null, billed_to_name: null, end_date: null,
    lines: [{ ...AGREED.lines[0]!, start_date: null }] });
  await expect(main(page)).toContainText("From 1 Dec 2026");
  await expect(main(page)).toContainText("Until 30 Nov 2027");
  await expect(main(page)).not.toContainText("No dates");
});

test("cover that started before the contract was saved here does not turn the saving into a change", async ({ page }) => {
  await answer(page, { ...AGREED, history: [{ on: "2026-12-02", kind: "deal_saved", by: null },
    { on: "2026-01-22", kind: "cover_started", by: null }] });
  await expect(page.getByTestId("contract-history").locator("li")).toHaveText(
    [/Saved as a deal/, /Cover started/]);
});

test("a lost deal says why, and a bare deal has no products yet", async ({ page }) => {
  await answer(page, { ...AGREED, status: "lost", cover: cover("none", "lost"), closed_on: "2026-12-27",
    closed_reason: "The made-up client chose another offer.", closed_by_name: "Dina Example",
    history: [{ on: "2026-12-27", kind: "lost", by: "Dina Example" }] });
  await expect(main(page)).toContainText("The deal was lost.");
  await expect(main(page)).toContainText("The made-up client chose another offer. (Dina Example, 27 December 2026)");
  await expect(main(page)).not.toContainText("SLA policy");

  await page.unrouteAll();
  await answer(page, { ...AGREED, status: "proposed", cover: cover("none", "no_products"), lines: [], total: null,
    start_date: null, end_date: null, billed_to_id: null, billed_to_name: null, follow_up_on: "2027-01-06" });
  for (const words of ["No dates or price yet", "No products yet", "Not priced", "Not chosen", "6 January 2027"]) {
    await expect(main(page)).toContainText(words);
  }
});

test("thirty lines open with the first two sites; the others open from the keyboard", async ({ page }) => {
  const lines = Array.from({ length: 30 }, (_, i) =>
    line(i, `Branch ${String(Math.floor(i / 3) + 1).padStart(2, "0")}`, `Example product ${(i % 3) + 1}`));
  await answer(page, { ...AGREED, lines });
  await expect(main(page)).toContainText("30 lines in 10 sites");
  await expect(page.getByTestId("contract-line")).toHaveCount(6);
  const third = page.getByRole("button", { name: /Branch 03/ });
  await expect(third).toHaveAttribute("aria-expanded", "false");
  await third.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("contract-line")).toHaveCount(9);
  await expect(third).toHaveAttribute("aria-expanded", "true");
});

test("on a phone one site lists its products over one cover", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await answer(page);
  const first = page.getByTestId("contract-line").nth(0);
  await expect(first).toContainText("Example PACS");
  await expect(first.getByText("waits for a manager to release it")).toBeHidden();
  await expect(page.getByTestId("contract-line").nth(1)).toContainText("waits for a manager to release it");
  await expect(page.getByTestId("contract-line").nth(1)).toContainText("1 Dec 2026 to 30 Nov 2027");
});

for (const width of [390, 768, 1280]) {
  test(`${width}px: long names and the largest amount fit`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await answer(page, { ...AGREED, total: "999999999999.99", client_name: "A".repeat(60) + " Made-up Center",
      lines: [line(1, "B".repeat(80), "C".repeat(80), { amount: "999999999999.99" })] });
    await page.getByRole("button", { name: "Show the split" }).click();
    await expect(page.getByTestId("contract-line")).toContainText("EGP 999,999,999,999.99");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    const card = await page.getByTestId("contract-line").locator("td").nth(2).boundingBox();
    expect(card!.x + card!.width).toBeLessThanOrEqual(width);
  });
}

for (const theme of THEMES) {
  test(`${theme}: the page can be read`, async ({ page }) => {
    await useTheme(page, theme);
    await answer(page);
    await expect(main(page)).toBeVisible();
    expect(await unreadable(page)).toEqual([]);
  });
}

test("a contract that is not there, one that did not load, and no permission", async ({ page }) => {
  await answer(page, AGREED, 404);
  await expect(page.getByText("Contract not found")).toBeVisible();
  await page.unrouteAll();
  await answer(page, AGREED, 500);
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
  await page.unrouteAll();
  await answer(page, AGREED, 200, ["contracts.client.read"]);
  await expect(main(page)).toHaveCount(0);
});

test("the list opens a contract from the keyboard", async ({ page }) => {
  await page.route("**/api/agreements/search", (r) => json(r, {
    counts: { proposed: 0, agreed: 1, active: 0, ended: 0, lost: 0, cancelled: 0 }, total: 1,
    rows: [{ ...AGREED, sites: ["Main branch"], products: ["Example PACS"] }] }));
  await page.route("**/api/agreements/*/page", (r) => json(r, AGREED));
  await page.route("**/api/session", (r) => json(r, sessionFor("officer")));
  await page.goto("/contracts/contracts");
  await page.getByRole("link", { name: "مركز المثال للأشعة" }).focus();
  await page.keyboard.press("Enter"); // the quick view first, on a wide screen
  await page.getByRole("link", { name: "Open full page" }).press("Enter");
  await expect(main(page)).toContainText("AGR-2026-0311");
  await expect(page).toHaveURL(new RegExp(`/contracts/contracts/${ID}$`));
});

test("a cancelled line keeps its share in sight, and a refused import is named", async ({ page }) => {
  await answer(page, { ...AGREED, status: "active", cover: cover("covered", "until", "2027-11-30"),
    lines: [line(1, "Main branch", PACS, { cover: cover("covered", "until", "2027-11-30"), amount: "500.00" }),
            line(2, "Main branch", "Example Worklist Connector",
                 { cover: cover("none", "line_cancelled"), amount: "500.00" })],
    total: "1000.00", history: [{ on: "2026-12-21", kind: "import_refused", by: "Dina Example" },
                                { on: "2026-12-02", kind: "deal_saved", by: null }] });
  await page.getByRole("button", { name: "Show the split" }).click();
  await expect(page.getByTestId("contract-line")).toHaveCount(2);
  await expect(page.getByTestId("contract-line").nth(1)).toContainText("cancelled before it started");
  await expect(page.getByTestId("contract-line").nth(1)).toContainText("EGP 500");
  await expect(main(page)).toContainText("Imported cover refused by Dina Example");
});
