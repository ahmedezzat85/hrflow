// A contract's quick view over the list (CON-1c), in a real browser with a made-up contract.
import { expect, test, type Page, type Route } from "@playwright/test";

import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor } from "./roles";

const ID = "00000000-0000-4000-8000-000000000301";
const cover = { state: "none", note: "not_agreed", on: null as string | null, days: null };
const line = (n: number, site: number) => ({
  id: `line-${n}`, site_id: `site-${site}`, site_name: `Site ${site}`, product_id: `product-${n}`,
  product_name: `Example product ${n} with a long name for image archive and teleradiology`,
  start_date: "2027-01-01", end_date: "2027-12-31", amount: null, cover,
});
const CONTRACT = {
  id: ID, number: "AGR-2026-0324", version: 1, status: "proposed", client_id: "client-1",
  client_name: "A Very Long Made-up Name Of A Radiology Center That Does Not Fit In A Narrow Panel, East Branch",
  billed_to_id: null, billed_to_name: null, owner_id: "staff-1", owner_name: "Dina Example",
  follow_up_on: "2027-01-12", currency: "EGP", pricing: "total", total: "54000.00", start_date: "2027-01-01",
  end_date: "2027-12-31", cover, sla_policy_name: null, closed_reason: null, closed_by_name: null, closed_on: null,
  lines: [1, 2, 3, 4, 5, 6].map((n) => line(n, n)),
  history: [{ on: "2026-12-27", kind: "deal_saved", by: "Dina Example" }],
};
const ROW = {
  id: ID, number: CONTRACT.number, status: "proposed", client_id: "client-1", client_name: CONTRACT.client_name,
  sites: ["Site 1"], products: ["Example PACS"], cover, end_date: "2027-12-31", total: "54000.00", currency: "EGP",
};

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function answer(page: Page, options: { permissions?: string[]; status?: number; contract?: typeof CONTRACT } = {}) {
  const seen = { pages: 0 };
  const session = sessionFor("officer");
  await page.route("**/api/session", (r) => json(r, { ...session, permissions: options.permissions ?? session.permissions }));
  await page.route("**/api/agreements/search", (r) =>
    json(r, { counts: { proposed: 1 }, total: 1, rows: [ROW] }));
  await page.route("**/api/agreements/*/page", (r) => {
    seen.pages += 1;
    return json(r, options.status ? {} : options.contract ?? CONTRACT, options.status ?? 200);
  });
  await page.route("**/api/agreements/*/files", (r) => json(r, { files: [] }));
  await page.goto("/contracts/contracts");
  return seen;
}

const link = (page: Page) => page.locator("tbody a");
const panel = (page: Page) => page.getByTestId("quick-view");

test("a click shows the contract beside the list; Escape closes it; the page is one step on", async ({ page }) => {
  await answer(page);
  await link(page).click();
  await expect(page).toHaveURL(/\/contracts\/contracts$/);
  for (const words of ["AGR-2026-0324", "Proposed", "1 Jan 2027 to 31 Dec 2027", "EGP 54,000", "Dina Example",
    "12 January 2027", "Site 4", "Not shown here: other sites 2, lines 2.", "Saved as a deal"]) {
    await expect(panel(page)).toContainText(words);
  }
  await expect(panel(page)).not.toContainText("Site 5");
  await expect(panel(page).getByRole("button", { name: /Add|Replace/ })).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(panel(page)).toHaveCount(0);
  await expect(link(page)).toBeFocused();
  await link(page).press("Enter");
  await panel(page).getByRole("link", { name: "Open full page" }).click();
  await expect(page).toHaveURL(new RegExp(`/contracts/contracts/${ID}$`));
});

test("a proposed deal can be marked as agreed from here, over the panel", async ({ page }) => {
  await answer(page, { contract: { ...CONTRACT, lines: CONTRACT.lines.slice(0, 4) } });
  await link(page).click();
  await panel(page).getByRole("button", { name: "Mark as agreed" }).click();
  await expect(page.getByTestId("deal-step")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("deal-step")).toBeHidden();
  await expect(panel(page)).toBeVisible();
});

test("sites left out: agreeing is for the full page", async ({ page }) => {
  await answer(page);
  await link(page).click();
  await expect(panel(page)).toContainText("To mark this as agreed, open the full page");
  await expect(panel(page).getByRole("button", { name: "Mark as agreed" })).toHaveCount(0);
});

test("lines with other dates or cover each say their own, and all are shown", async ({ page }) => {
  const covered = { state: "covered", note: "until", on: "2027-12-31", days: null };
  await answer(page, { contract: { ...CONTRACT, cover: covered, lines: CONTRACT.lines.map((l, i) => (i === 5
    ? { ...l, start_date: "2027-04-05", cover: { state: "none", note: "ended", on: "2026-12-20", days: null } }
    : { ...l, cover: covered })) } });
  await link(page).click();
  for (const words of ["The cover is not the same on every line", "Site 6", "5 Apr 2027 to 31 Dec 2027",
    "contract ended on 20 December 2026"]) {
    await expect(panel(page)).toContainText(words);
  }
  await expect(panel(page)).not.toContainText("Not shown here");
  await expect(panel(page).getByRole("button", { name: "Mark as agreed" })).toHaveCount(0);
});

test("without the right to change contracts there is no step, and a failed read can be tried again", async ({ page }) => {
  const seen = await answer(page, { permissions: ["contracts.agreement.read"], status: 500 });
  await link(page).click();
  await page.getByRole("button", { name: "Try again" }).click();
  await expect.poll(() => seen.pages).toBe(2);
  await expect(panel(page).getByRole("link", { name: "Open full page" })).toBeVisible();
  await expect(panel(page).getByRole("button", { name: "Mark as agreed" })).toHaveCount(0);
});

test("on a phone the link goes to the page", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await answer(page);
  await link(page).click();
  await expect(page).toHaveURL(new RegExp(`/contracts/contracts/${ID}$`));
});

for (const theme of THEMES) {
  for (const width of [768, 1280]) {
    test(`the panel is readable and nothing is cut, ${theme}, ${width}`, async ({ page }) => {
      await page.setViewportSize({ width, height: 800 });
      await useTheme(page, theme);
      await answer(page);
      await link(page).click();
      await expect(panel(page).getByTestId("contract-history")).toBeVisible();
      expect(await unreadable(page)).toEqual([]);
      const body = panel(page).locator(".dialog-body");
      expect(await body.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
      if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/quick-${theme}-${width}.png` });
    });
  }
}
